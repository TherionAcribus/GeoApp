from __future__ import annotations

import logging
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request
from sqlalchemy.orm import selectinload

from ..database import db
from ..geocaches.models import Geocache, Note, GeocacheNote
from ..geocaches.archive_service import ArchiveService
from ..services.geocaching_personal_notes import (
    GC_PERSONAL_NOTE_MAX_CHARS,
    GeocachingPersonalNotesClient,
    PersonalNoteFetchError,
)
from ..utils.dates import isoformat_utc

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


@bp.get("/api/geocaches/<int:geocache_id>/notes")
def get_geocache_notes(geocache_id: int):
    try:
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({"error": "Geocache not found"}), 404

        query = Note.query.join(GeocacheNote).filter(GeocacheNote.geocache_id == geocache_id)
        notes = query.order_by(Note.created_at.desc()).all()

        return jsonify(
            {
                "geocache_id": geocache.id,
                "gc_code": geocache.gc_code,
                "name": geocache.name,
                "gc_personal_note": geocache.gc_personal_note,
                "gc_personal_note_synced_at": isoformat_utc(geocache.gc_personal_note_synced_at),
                "gc_personal_note_last_pushed_at": isoformat_utc(geocache.gc_personal_note_last_pushed_at),
                "notes": [note.to_dict() for note in notes],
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

        geocache.gc_personal_note = payload_content
        geocache.gc_personal_note_last_pushed_at = datetime.now(timezone.utc)
        db.session.commit()

        # Même raisonnement que pour l'import : l'archive doit refléter la
        # note qui vient d'être poussée vers GC.com.
        ArchiveService.sync_from_geocache(geocache)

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

        geocache.gc_personal_note = payload_content
        geocache.gc_personal_note_last_pushed_at = datetime.now(timezone.utc)
        db.session.commit()

        # Même raisonnement que pour l'import : l'archive doit refléter la
        # note qui vient d'être poussée vers GC.com.
        ArchiveService.sync_from_geocache(geocache)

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
