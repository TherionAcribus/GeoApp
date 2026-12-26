from __future__ import annotations

import logging
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request
from sqlalchemy.orm import selectinload

from ..database import db
from ..geocaches.models import Geocache, Note, GeocacheNote, NoteRevision, GeocachePersonalNoteRevision
from ..geocaches.archive_service import ArchiveService
from ..services.geocaching_personal_notes import (
    GC_PERSONAL_NOTE_MAX_CHARS,
    GeocachingPersonalNotesClient,
    PersonalNoteFetchError,
)
from ..utils.dates import as_utc, isoformat_utc

bp = Blueprint("notes", __name__)
logger = logging.getLogger(__name__)

# Valeurs legitimes pour source et note_type.
# source : 'user' (saisie manuelle via UI/agent doc) ou 'earthcoach' (synthese EarthCoach).
# note_type : 'user' (note personnelle), 'system' (note technique/generee, incl.
# EarthCoach), 'clue', 'calculation', 'result' (carnet de resolution) et les
# statuts d'hypothese 'hypothesis*'.
_ALLOWED_NOTE_SOURCES = {"user", "earthcoach"}
_ALLOWED_NOTE_TYPES = {
    "user",
    "system",
    "clue",
    "calculation",
    "result",
    "hypothesis",
    "hypothesis_validated",
    "hypothesis_rejected",
}

# Filet de sécurité : nombre de révisions conservées par note / par géocache.
# Les contenus sont petits (2500 caractères max pour GC.com), le plafond évite
# juste l'accumulation sans fin sur les notes très remaniées.
_MAX_NOTE_REVISIONS = 20
_MAX_GC_NOTE_REVISIONS = 20


def _serialize_note(note: Note, assoc: GeocacheNote | None = None) -> dict:
    """Note sérialisée avec son état d'épinglage pour la liaison considérée."""
    data = note.to_dict()
    data['pinned'] = bool(assoc and assoc.pinned_at)
    return data


def _export_note(note: Note, assoc: GeocacheNote) -> dict:
    """Note sérialisée pour l'export : tout ce qu'il faut pour la recréer.

    L'id interne est exclu volontairement — il est propre à la base d'origine
    et n'a aucun sens à la réimportation dans une autre instance.
    """
    return {
        'content': note.content,
        'note_type': note.note_type,
        'source': note.source,
        'source_plugin': note.source_plugin,
        'created_at': isoformat_utc(note.created_at),
        'updated_at': isoformat_utc(note.updated_at),
        'pinned': bool(assoc.pinned_at),
    }


def _export_entry(geocache: Geocache, rows: list[tuple[Note, GeocacheNote]]) -> dict:
    """Entrée d'export d'une cache : contexte + note GC.com + notes du carnet."""
    return {
        'gc_code': geocache.gc_code,
        'name': geocache.name,
        'gc_personal_note': geocache.gc_personal_note,
        'notes': [_export_note(note, assoc) for note, assoc in rows],
    }


def _export_payload(entries: list[dict]) -> dict:
    """Enveloppe uniforme : un seul format pour l'export d'une cache ou global,
    l'import n'aura qu'un cas à gérer."""
    return {
        'format': 'geoapp-carnet-export',
        'version': 1,
        'exported_at': isoformat_utc(datetime.now(timezone.utc)),
        'geocaches': entries,
    }


def _export_response(payload: dict, filename: str):
    response = jsonify(payload)
    response.headers['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def _geocache_note_rows(geocache_id: int) -> list[tuple[Note, GeocacheNote]]:
    """Notes d'une cache dans l'ordre canonique d'affichage (épinglées en tête)."""
    return (
        db.session.query(Note, GeocacheNote)
        .join(GeocacheNote, GeocacheNote.note_id == Note.id)
        .filter(GeocacheNote.geocache_id == geocache_id)
        .order_by(GeocacheNote.pinned_at.desc().nullslast(), Note.created_at.desc())
        .all()
    )


def _snapshot_note_revision(note: Note, kind: str, geocache_id) -> None:
    """Archive le contenu actuel d'une note avant modification ou suppression."""
    db.session.add(NoteRevision(
        note_id=note.id,
        geocache_id=geocache_id,
        kind=kind,
        content=note.content,
        note_type=note.note_type,
        source=note.source,
        source_plugin=note.source_plugin,
    ))
    db.session.flush()
    stale = (
        NoteRevision.query
        .filter_by(note_id=note.id)
        .order_by(NoteRevision.created_at.desc(), NoteRevision.id.desc())
        .offset(_MAX_NOTE_REVISIONS)
        .all()
    )
    for rev in stale:
        db.session.delete(rev)


def _archive_gc_personal_note(geocache: Geocache, new_content: str) -> None:
    """Archive la note GC.com actuelle si l'envoi va l'écraser ou l'effacer.

    GC.com ne conserve aucun historique : sans cette copie, un envoi destructeur
    est irreversible. Rien n'est archivé si la note était vide ou inchangée.
    """
    previous = geocache.gc_personal_note or ""
    if not previous.strip() or previous == new_content:
        return
    db.session.add(GeocachePersonalNoteRevision(geocache_id=geocache.id, content=previous))
    db.session.flush()
    stale = (
        GeocachePersonalNoteRevision.query
        .filter_by(geocache_id=geocache.id)
        .order_by(GeocachePersonalNoteRevision.created_at.desc(), GeocachePersonalNoteRevision.id.desc())
        .offset(_MAX_GC_NOTE_REVISIONS)
        .all()
    )
    for rev in stale:
        db.session.delete(rev)


def _push_content_to_geocaching(geocache: Geocache, payload_content: str):
    """Envoie un contenu vers la note perso GC.com : validation, push réseau,
    archivage de la version écrasée, mise à jour du cache local et de l'archive.

    Retourne (réponse d'erreur JSON, statut) ou (None, None) en cas de succès.
    """
    if len(payload_content) > GC_PERSONAL_NOTE_MAX_CHARS:
        return jsonify({
            "error": (
                f"La note dépasse la limite de {GC_PERSONAL_NOTE_MAX_CHARS} caractères de Geocaching.com "
                f"({len(payload_content)} caractères) — raccourcissez-la avant l'envoi."
            )
        }), 400

    client = GeocachingPersonalNotesClient()
    result = client.update_personal_note(geocache.gc_code, payload_content)
    if not result.get('ok'):
        detail = result.get('error') or 'erreur inconnue'
        return jsonify({"error": f"Echec de l'envoi vers Geocaching.com : {detail}"}), 502

    # Archiver AVANT d'écraser le cache local : c'est la dernière occasion de
    # connaître la version précédente.
    _archive_gc_personal_note(geocache, payload_content)

    geocache.gc_personal_note = payload_content
    geocache.gc_personal_note_last_pushed_at = datetime.now(timezone.utc)
    db.session.commit()

    # Même raisonnement que pour l'import : l'archive doit refléter la
    # note qui vient d'être poussée vers GC.com.
    ArchiveService.sync_from_geocache(geocache)
    return None, None


@bp.get("/api/notes")
def list_all_notes():
    """Carnet global : toutes les notes, toutes géocaches confondues.

    Chaque note porte le contexte de sa géocache (code, nom, statut de
    résolution, zone) — le filtrage fin (catégorie, zone, état…) est fait
    côté client, les volumes de notes personnelles restant modestes.
    Tri : plus récemment modifiée d'abord.
    """
    try:
        from ..models import Zone

        rows = (
            db.session.query(Note, Geocache, Zone.name, GeocacheNote)
            .join(GeocacheNote, GeocacheNote.note_id == Note.id)
            .join(Geocache, Geocache.id == GeocacheNote.geocache_id)
            .join(Zone, Zone.id == Geocache.zone_id)
            .order_by(Note.updated_at.desc())
            .all()
        )
        notes = []
        for note, geocache, zone_name, assoc in rows:
            item = _serialize_note(note, assoc)
            item['geocache'] = {
                'id': geocache.id,
                'gc_code': geocache.gc_code,
                'name': geocache.name,
                'solved': geocache.solved,
                'zone_id': geocache.zone_id,
                'zone_name': zone_name,
            }
            notes.append(item)
        return jsonify({"notes": notes})
    except Exception as e:  # pragma: no cover
        logger.error("Error listing all notes: %s", e)
        raise


@bp.get("/api/geocaches/<int:geocache_id>/notes")
def get_geocache_notes(geocache_id: int):
    try:
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({"error": "Geocache not found"}), 404

        # Épinglées en tête (récemment épinglée d'abord), puis chronologique.
        rows = _geocache_note_rows(geocache_id)

        return jsonify(
            {
                "geocache_id": geocache.id,
                "gc_code": geocache.gc_code,
                "name": geocache.name,
                "gc_personal_note": geocache.gc_personal_note,
                "gc_personal_note_synced_at": isoformat_utc(geocache.gc_personal_note_synced_at),
                "gc_personal_note_last_pushed_at": isoformat_utc(geocache.gc_personal_note_last_pushed_at),
                "notes": [_serialize_note(note, assoc) for note, assoc in rows],
            }
        )
    except Exception as e:  # pragma: no cover
        logger.error("Error fetching notes for geocache %s: %s", geocache_id, e)
        raise


@bp.post("/api/geocaches/<int:geocache_id>/notes")
def create_geocache_note(geocache_id: int):
    try:
        # Eager-load waypoints (utilise par ArchiveService) pour eviter un
        # lazy-load lors du snapshot archive. Les notes seront deja en session.
        geocache = (
            Geocache.query
            .options(selectinload(Geocache.waypoints))
            .get(geocache_id)
        )
        if not geocache:
            return jsonify({"error": "Geocache not found"}), 404

        data = request.get_json(silent=True) or {}
        content = (data.get("content") or "").strip()
        if not content:
            return jsonify({"error": "content is required"}), 400

        note_type = data.get("note_type")
        if note_type is not None and not isinstance(note_type, str):
            return jsonify({"error": "note_type must be a string"}), 400
        note_type = (note_type or "user").strip() or "user"
        source = (data.get("source") or "user").strip() or "user"
        source_plugin = data.get("source_plugin")

        if note_type not in _ALLOWED_NOTE_TYPES:
            return jsonify({"error": f"note_type must be one of {sorted(_ALLOWED_NOTE_TYPES)}"}), 400
        if source not in _ALLOWED_NOTE_SOURCES:
            return jsonify({"error": f"source must be one of {sorted(_ALLOWED_NOTE_SOURCES)}"}), 400

        note = Note(content=content, note_type=note_type, source=source, source_plugin=source_plugin)
        db.session.add(note)
        db.session.flush()

        link = GeocacheNote(geocache_id=geocache.id, note_id=note.id)
        db.session.add(link)
        db.session.commit()

        ArchiveService.sync_from_geocache(geocache)

        return jsonify({"note": note.to_dict(), "geocache_id": geocache.id}), 201
    except Exception as e:  # pragma: no cover
        logger.error("Error creating note for geocache %s: %s", geocache_id, e)
        db.session.rollback()
        raise


@bp.put("/api/notes/<int:note_id>")
def update_note(note_id: int):
    try:
        note = db.session.get(Note, note_id)
        if not note:
            return jsonify({"error": "Note not found"}), 404

        if note.source != "user":
            return jsonify({"error": "Only user notes can be edited"}), 400

        data = request.get_json(silent=True) or {}

        # Validation de note_type avant toute mutation (content inclus) : un
        # type invalide ne doit pas modifier partiellement la note.
        if "note_type" in data:
            note_type = data.get("note_type")
            if not isinstance(note_type, str):
                return jsonify({"error": "note_type must be a string"}), 400
            note_type = note_type.strip()
            if note_type:
                if note_type not in _ALLOWED_NOTE_TYPES:
                    return jsonify({"error": f"note_type must be one of {sorted(_ALLOWED_NOTE_TYPES)}"}), 400
            else:
                note_type = None

        if "content" in data:
            content = (data.get("content") or "").strip()
            if not content:
                return jsonify({"error": "content cannot be empty"}), 400
            if content != note.content:
                # Filet de sécurité : l'ancien contenu est archivé avant
                # écrasement. Les transitions de type seul (hypothèses) ne sont
                # pas snapshotées — elles sont réversibles depuis l'UI.
                first_link = GeocacheNote.query.filter_by(note_id=note_id).first()
                _snapshot_note_revision(note, 'edit', first_link.geocache_id if first_link else None)
            note.content = content

        if "note_type" in data and note_type:
            note.note_type = note_type

        db.session.commit()

        # Sync archive for all geocaches linked to this note (batch load +
        # eager-loading des relations pour ArchiveService).
        linked_ids = [link.geocache_id for link in GeocacheNote.query.filter_by(note_id=note_id).all()]
        if linked_ids:
            linked_geocaches = (
                Geocache.query
                .options(selectinload(Geocache.notes), selectinload(Geocache.waypoints))
                .filter(Geocache.id.in_(linked_ids))
                .all()
            )
            for gc in linked_geocaches:
                ArchiveService.sync_from_geocache(gc)

        return jsonify({"note": note.to_dict()})
    except Exception as e:  # pragma: no cover
        logger.error("Error updating note %s: %s", note_id, e)
        db.session.rollback()
        raise


@bp.delete("/api/notes/<int:note_id>")
def delete_note(note_id: int):
    try:
        note = db.session.get(Note, note_id)
        if not note:
            return jsonify({"error": "Note not found"}), 404

        # On capture les geocaches liees avant suppression : la sync archive
        # (comme pour create/update) doit s'y refaire apres commit, sans quoi
        # l'archive conserverait une note qui n'existe plus.
        linked_geocache_ids = [
            link.geocache_id
            for link in GeocacheNote.query.filter_by(note_id=note_id).all()
        ]

        # Filet de sécurité : la note supprimée reste restaurable.
        _snapshot_note_revision(note, 'delete', linked_geocache_ids[0] if linked_geocache_ids else None)

        GeocacheNote.query.filter_by(note_id=note_id).delete()
        db.session.delete(note)
        db.session.commit()

        # Batch load des geocaches liees avec eager-loading des relations
        # utilisees par ArchiveService (notes, waypoints) pour eviter du
        # lazy-loading N+1 lors du snapshot archive.
        if linked_geocache_ids:
            linked_geocaches = (
                Geocache.query
                .options(selectinload(Geocache.notes), selectinload(Geocache.waypoints))
                .filter(Geocache.id.in_(linked_geocache_ids))
                .all()
            )
            for gc in linked_geocaches:
                ArchiveService.sync_from_geocache(gc)

        return jsonify({"deleted": True})
    except Exception as e:  # pragma: no cover
        logger.error("Error deleting note %s: %s", note_id, e)
        db.session.rollback()
        raise


@bp.put("/api/geocaches/<int:geocache_id>/notes/<int:note_id>/pin")
def set_note_pin(geocache_id: int, note_id: int):
    """Épingle ou désépingle une note pour cette géocache.

    L'épinglage est une métadonnée d'organisation propre à la liaison
    (cache, note) — pas du contenu : pas de snapshot de révision ni de
    synchronisation d'archive.
    """
    try:
        payload = request.get_json(silent=True) or {}
        pinned = payload.get('pinned')
        if not isinstance(pinned, bool):
            return jsonify({"error": "pinned must be a boolean"}), 400

        assoc = GeocacheNote.query.filter_by(geocache_id=geocache_id, note_id=note_id).first()
        if not assoc:
            return jsonify({"error": "Note not found for this geocache"}), 404

        assoc.pinned_at = datetime.now(timezone.utc) if pinned else None
        db.session.commit()

        note = db.session.get(Note, note_id)
        return jsonify({"note": _serialize_note(note, assoc)})
    except Exception as e:  # pragma: no cover
        logger.error("Error pinning note %s for geocache %s: %s", note_id, geocache_id, e)
        db.session.rollback()
        raise


@bp.get("/api/geocaches/<int:geocache_id>/notes/export")
def export_geocache_notes(geocache_id: int):
    """Export JSON du carnet d'une cache — format structuré, réimportable."""
    try:
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({"error": "Geocache not found"}), 404

        entry = _export_entry(geocache, _geocache_note_rows(geocache_id))
        date_suffix = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        return _export_response(
            _export_payload([entry]),
            f'carnet-{geocache.gc_code}-{date_suffix}.json',
        )
    except Exception as e:  # pragma: no cover
        logger.error("Error exporting notes for geocache %s: %s", geocache_id, e)
        raise


def _parse_import_datetime(value) -> datetime | None:
    """Parse une date ISO d'export ; tolérant — None si illisible."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    # La base stocke des dates naives en UTC : conversion avant suppression du
    # fuseau, sinon une date à offset (+02:00) garderait son heure locale.
    return as_utc(parsed).replace(tzinfo=None)


@bp.post("/api/notes/import")
def import_notes():
    """Import par lot du carnet au format geoapp-carnet-export.

    Sémantique :
    - caches inconnues ignorées, listées dans le rapport — jamais bloquant ;
    - doublons exacts (même contenu sur la même cache) ignorés : l'import est rejouable ;
    - note perso GC.com : ne remplit que les caches sans note locale, jamais d'écrasement ;
    - dates et épinglage restaurés fidèlement.
    """
    try:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or payload.get('format') != 'geoapp-carnet-export':
            return jsonify({"error": "invalid format: expected geoapp-carnet-export"}), 400
        version = payload.get('version')
        if not isinstance(version, int) or version < 1 or version > 1:
            return jsonify({"error": f"unsupported export version: {version}"}), 400
        entries = payload.get('geocaches')
        if not isinstance(entries, list):
            return jsonify({"error": "geocaches must be a list"}), 400

        report = {
            'imported_notes': 0,
            'skipped_duplicates': 0,
            'personal_notes_imported': 0,
            'personal_notes_skipped': 0,
            'unknown_caches': [],
            'errors': [],
        }
        touched_geocaches: dict[int, Geocache] = {}

        for entry in entries:
            if not isinstance(entry, dict):
                report['errors'].append('entrée de cache invalide (pas un objet)')
                continue
            gc_code = entry.get('gc_code')
            if not gc_code:
                report['errors'].append('entrée de cache sans gc_code')
                continue

            # gc_code n'est unique que par zone : en cas de doublon inter-zones,
            # la première correspondance est utilisée (cas rare, documenté).
            geocache = Geocache.query.filter_by(gc_code=gc_code).first()
            if not geocache:
                report['unknown_caches'].append(gc_code)
                continue

            existing_contents = {
                note.content
                for note in geocache.notes
            }

            notes_data = entry.get('notes') or []
            for index, note_data in enumerate(notes_data):
                if not isinstance(note_data, dict):
                    report['errors'].append(f'{gc_code} : note #{index + 1} invalide (pas un objet)')
                    continue
                content = (note_data.get('content') or '').strip()
                if not content:
                    report['errors'].append(f'{gc_code} : note #{index + 1} sans contenu')
                    continue
                note_type = note_data.get('note_type') or 'user'
                if note_type not in _ALLOWED_NOTE_TYPES:
                    report['errors'].append(f'{gc_code} : note_type {note_type!r} invalide, note ignorée')
                    continue
                if content in existing_contents:
                    report['skipped_duplicates'] += 1
                    continue

                note = Note(
                    content=content,
                    note_type=note_type,
                    source=note_data.get('source') or 'user',
                    source_plugin=note_data.get('source_plugin'),
                )
                created_at = _parse_import_datetime(note_data.get('created_at'))
                if created_at:
                    note.created_at = created_at
                updated_at = _parse_import_datetime(note_data.get('updated_at'))
                if updated_at:
                    note.updated_at = updated_at
                db.session.add(note)
                db.session.flush()

                assoc = GeocacheNote(geocache_id=geocache.id, note_id=note.id)
                if note_data.get('pinned'):
                    assoc.pinned_at = datetime.now(timezone.utc).replace(tzinfo=None)
                db.session.add(assoc)
                existing_contents.add(content)
                report['imported_notes'] += 1

            personal_note = entry.get('gc_personal_note')
            if personal_note and isinstance(personal_note, str):
                if geocache.gc_personal_note:
                    report['personal_notes_skipped'] += 1
                else:
                    geocache.gc_personal_note = personal_note
                    report['personal_notes_imported'] += 1

            touched_geocaches[geocache.id] = geocache

        db.session.commit()

        for geocache in touched_geocaches.values():
            try:
                ArchiveService.sync_from_geocache(geocache)
            except Exception as sync_error:  # pragma: no cover
                logger.warning("Archive sync failed after import for %s: %s", geocache.gc_code, sync_error)

        return jsonify(report)
    except Exception as e:  # pragma: no cover
        db.session.rollback()
        logger.error("Error importing notes: %s", e)
        raise


@bp.get("/api/notes/export")
def export_all_notes():
    """Export JSON global : toutes les caches ayant des notes ou une note GC.com.

    Les caches sans rien à exporter sont exclues — elles n'ont aucun contenu à
    restaurer et encombreraient le fichier.
    """
    try:
        rows = (
            db.session.query(Note, GeocacheNote, Geocache)
            .join(GeocacheNote, GeocacheNote.note_id == Note.id)
            .join(Geocache, Geocache.id == GeocacheNote.geocache_id)
            .order_by(Geocache.gc_code, GeocacheNote.pinned_at.desc().nullslast(), Note.created_at.desc())
            .all()
        )

        by_geocache: dict[int, dict] = {}
        for note, assoc, geocache in rows:
            group = by_geocache.setdefault(geocache.id, {'geocache': geocache, 'rows': []})
            group['rows'].append((note, assoc))

        # Caches sans note GeoApp mais avec une note perso GC : du contenu à
        # sauvegarder quand même.
        personal_only = (
            Geocache.query
            .filter(Geocache.gc_personal_note.isnot(None), Geocache.gc_personal_note != '')
            .all()
        )
        for geocache in personal_only:
            if geocache.id not in by_geocache:
                by_geocache[geocache.id] = {'geocache': geocache, 'rows': []}

        entries = [
            _export_entry(group['geocache'], group['rows'])
            for group in sorted(by_geocache.values(), key=lambda g: (g['geocache'].gc_code or ''))
        ]

        date_suffix = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        return _export_response(_export_payload(entries), f'carnet-global-{date_suffix}.json')
    except Exception as e:  # pragma: no cover
        logger.error("Error exporting all notes: %s", e)
        raise


@bp.post("/api/geocaches/<int:geocache_id>/notes/sync-from-geocaching")
def sync_notes_from_geocaching(geocache_id: int):
    try:
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({"error": "Geocache not found"}), 404

        if not geocache.gc_code:
            return jsonify({"error": "Geocache has no GC code"}), 400

        # Cache TTL : si on a deja synchronise recemment (moins de 5 min) et que
        # l'appelant ne force pas le refresh, on retourne la valeur en cache sans
        # refaire un fetch HTTP vers GC.com. Evite les fetchs repetes lors des
        # ouvertures successives du widget.
        force = request.args.get("force", "false").lower() in ("1", "true", "yes")
        cache_ttl_seconds = 300  # 5 minutes
        synced_at = geocache.gc_personal_note_synced_at
        if synced_at is not None and synced_at.tzinfo is None:
            # SQLite ne stocke pas le fuseau : la date relue est naive alors
            # qu'elle a été écrite en UTC. Sans cette normalisation, la
            # soustraction avec datetime.now(timezone.utc) lève TypeError.
            synced_at = synced_at.replace(tzinfo=timezone.utc)
        if (
            not force
            and synced_at
            and (datetime.now(timezone.utc) - synced_at).total_seconds() < cache_ttl_seconds
        ):
            return jsonify(
                {
                    "geocache_id": geocache.id,
                    "gc_code": geocache.gc_code,
                    "gc_personal_note": geocache.gc_personal_note,
                    "gc_personal_note_synced_at": isoformat_utc(geocache.gc_personal_note_synced_at),
                    "cached": True,
                }
            )

        client = GeocachingPersonalNotesClient()
        try:
            note_text = client.get_personal_note(geocache.gc_code)
        except PersonalNoteFetchError as e:
            # Une lecture impossible ne doit jamais effacer le cache local : la
            # note stockée est la seule copie fiable tant que GC.com n'a pas
            # répondu. On signale l'échec au lieu de réussir en silence.
            logger.warning("Personal note fetch failed for %s: %s", geocache.gc_code, e)
            return jsonify({"error": f"Impossible de récupérer la note sur Geocaching.com : {e}"}), 502

        geocache.gc_personal_note = note_text
        geocache.gc_personal_note_synced_at = datetime.now(timezone.utc)
        db.session.commit()

        # L'archive contient une copie de personal_note : sans resynchronisation
        # elle resterait à la valeur d'avant l'import.
        ArchiveService.sync_from_geocache(geocache)

        return jsonify(
            {
                "geocache_id": geocache.id,
                "gc_code": geocache.gc_code,
                "gc_personal_note": geocache.gc_personal_note,
                "gc_personal_note_synced_at": isoformat_utc(geocache.gc_personal_note_synced_at),
            }
        )
    except Exception as e:  # pragma: no cover
        logger.error("Error syncing personal note from Geocaching.com for geocache %s: %s", geocache_id, e)
        db.session.rollback()
        raise


@bp.post("/api/notes/<int:note_id>/sync-to-geocaching")
def sync_note_to_geocaching(note_id: int):
    try:
        note = db.session.get(Note, note_id)
        if not note:
            return jsonify({"error": "Note not found"}), 404

        if note.source != "user":
            return jsonify({"error": "Only user notes can be synced to Geocaching.com"}), 400

        geocache_id = request.args.get("geocacheId", type=int)
        if geocache_id is None:
            link = GeocacheNote.query.filter_by(note_id=note_id).first()
            if not link:
                return jsonify({"error": "No geocache associated with this note"}), 400
            geocache_id = link.geocache_id

        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({"error": "Geocache not found"}), 404

        if not geocache.gc_code:
            return jsonify({"error": "Geocache has no GC code"}), 400

        # Permettre au frontend de fournir un contenu final (remplacer/ajouter) pour la note GC.com
        data = request.get_json(silent=True) or {}
        override_content = data.get("content") if isinstance(data, dict) else None
        if isinstance(override_content, str) and override_content.strip():
            payload_content = override_content
        else:
            payload_content = note.content or ""

        error_response, status = _push_content_to_geocaching(geocache, payload_content)
        if error_response is not None:
            return error_response, status

        return jsonify(
            {
                "geocache_id": geocache.id,
                "gc_code": geocache.gc_code,
                "gc_personal_note": geocache.gc_personal_note,
                "gc_personal_note_last_pushed_at": isoformat_utc(geocache.gc_personal_note_last_pushed_at),
            }
        )
    except Exception as e:  # pragma: no cover
        logger.error("Error syncing note %s to Geocaching.com: %s", note_id, e)
        db.session.rollback()
        raise


@bp.post("/api/geocaches/<int:geocache_id>/notes/sync-to-geocaching")
def sync_personal_note_to_geocaching(geocache_id: int):
    """Pousse un contenu arbitraire vers la note personnelle GC.com d'une géocache.

    Contrairement a /api/notes/<note_id>/sync-to-geocaching, cet endpoint ne depend
    pas d'une note applicative : il permet d'editer directement la note GC.com (y
    compris de la vider, en envoyant un contenu vide).
    """
    try:
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({"error": "Geocache not found"}), 404

        if not geocache.gc_code:
            return jsonify({"error": "Geocache has no GC code"}), 400

        data = request.get_json(silent=True) or {}
        # On accepte explicitement une chaine vide (pour vider la note GC.com),
        # mais on tombe sur le contenu actuel si le champ est absent.
        if isinstance(data, dict) and "content" in data:
            payload_content = data.get("content") or ""
        else:
            payload_content = geocache.gc_personal_note or ""

        error_response, status = _push_content_to_geocaching(geocache, payload_content)
        if error_response is not None:
            return error_response, status

        return jsonify(
            {
                "geocache_id": geocache.id,
                "gc_code": geocache.gc_code,
                "gc_personal_note": geocache.gc_personal_note,
                "gc_personal_note_last_pushed_at": isoformat_utc(geocache.gc_personal_note_last_pushed_at),
            }
        )
    except Exception as e:  # pragma: no cover
        logger.error("Error syncing personal note for geocache %s to Geocaching.com: %s", geocache_id, e)
        db.session.rollback()
        raise
@bp.get("/api/geocaches/<int:geocache_id>/notes/history")
def get_notes_history(geocache_id: int):
    """Liste les versions restaurables : anciennes versions de la note GC.com
    et snapshots des notes du carnet (modifiees ou supprimees)."""
    try:
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({"error": "Geocache not found"}), 404

        gc_revisions = (
            GeocachePersonalNoteRevision.query
            .filter_by(geocache_id=geocache_id)
            .order_by(GeocachePersonalNoteRevision.created_at.desc())
            .all()
        )
        note_revisions = (
            NoteRevision.query
            .filter_by(geocache_id=geocache_id)
            .order_by(NoteRevision.created_at.desc())
            .all()
        )

        # Une seule requete pour savoir quelles notes existent encore : la
        # restauration met a jour une note vivante, ou en recree une.
        note_ids = {rev.note_id for rev in note_revisions}
        existing_ids = {
            row.id for row in Note.query.filter(Note.id.in_(note_ids)).all()
        } if note_ids else set()

        items = [rev.to_dict() for rev in gc_revisions]
        items.extend(rev.to_dict(note_exists=rev.note_id in existing_ids) for rev in note_revisions)
        items.sort(key=lambda item: item.get('created_at') or '', reverse=True)

        return jsonify({"geocache_id": geocache.id, "items": items})
    except Exception as e:  # pragma: no cover
        logger.error("Error fetching notes history for geocache %s: %s", geocache_id, e)
        raise


@bp.post("/api/notes/revisions/<int:revision_id>/restore")
def restore_note_revision(revision_id: int):
    """Restaure un snapshot de note du carnet.

    Si la note existe encore, son contenu est remplace par celui du snapshot
    (le contenu actuel est a son tour archive par le meme mecanisme — la
    restauration est elle-meme reversible). Si la note a ete supprimee, elle
    est recreee avec son contenu, type et source d'origine, liee a la geocache
    du snapshot.
    """
    try:
        revision = db.session.get(NoteRevision, revision_id)
        if not revision:
            return jsonify({"error": "Revision not found"}), 404

        note = db.session.get(Note, revision.note_id) if revision.note_id else None
        if note is not None:
            if note.source != "user":
                return jsonify({"error": "Only user notes can be edited"}), 400
            if note.content != revision.content:
                first_link = GeocacheNote.query.filter_by(note_id=note.id).first()
                _snapshot_note_revision(note, 'edit', first_link.geocache_id if first_link else None)
            note.content = revision.content
            db.session.commit()
            linked_ids = [link.geocache_id for link in GeocacheNote.query.filter_by(note_id=note.id).all()]
            restored = "updated"
        else:
            if not revision.geocache_id:
                return jsonify({"error": "No geocache associated with this revision"}), 400
            geocache = db.session.get(Geocache, revision.geocache_id)
            if not geocache:
                return jsonify({"error": "Geocache not found"}), 404
            note = Note(
                content=revision.content,
                note_type=revision.note_type,
                source=revision.source,
                source_plugin=revision.source_plugin,
            )
            db.session.add(note)
            db.session.flush()
            db.session.add(GeocacheNote(geocache_id=geocache.id, note_id=note.id))
            db.session.commit()
            linked_ids = [geocache.id]
            restored = "recreated"

        if linked_ids:
            linked_geocaches = (
                Geocache.query
                .options(selectinload(Geocache.notes), selectinload(Geocache.waypoints))
                .filter(Geocache.id.in_(linked_ids))
                .all()
            )
            for gc in linked_geocaches:
                ArchiveService.sync_from_geocache(gc)

        return jsonify({"note": note.to_dict(), "restored": restored})
    except Exception as e:  # pragma: no cover
        logger.error("Error restoring note revision %s: %s", revision_id, e)
        db.session.rollback()
        raise


@bp.post("/api/geocaches/<int:geocache_id>/gc-note-history/<int:revision_id>/restore")
def restore_gc_note_revision(geocache_id: int, revision_id: int):
    """Renvoie une version archivee vers GC.com.

    Passe par le meme chemin qu'un envoi classique : la version actuellement
    en ligne est archivee a son tour, donc la restauration est reversible.
    """
    try:
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({"error": "Geocache not found"}), 404
        if not geocache.gc_code:
            return jsonify({"error": "Geocache has no GC code"}), 400

        revision = db.session.get(GeocachePersonalNoteRevision, revision_id)
        if not revision or revision.geocache_id != geocache_id:
            return jsonify({"error": "Revision not found"}), 404

        error_response, status = _push_content_to_geocaching(geocache, revision.content)
        if error_response is not None:
            return error_response, status

        return jsonify(
            {
                "geocache_id": geocache.id,
                "gc_code": geocache.gc_code,
                "gc_personal_note": geocache.gc_personal_note,
                "gc_personal_note_last_pushed_at": isoformat_utc(geocache.gc_personal_note_last_pushed_at),
            }
        )
    except Exception as e:  # pragma: no cover
        logger.error("Error restoring GC note revision %s for geocache %s: %s", revision_id, geocache_id, e)
        db.session.rollback()
        raise
