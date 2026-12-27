"""
Blueprint pour les amis Geocaching.com.

Routes API :
- GET  /api/friends                 → liste des amis (cache mémoire, ?force=true pour rafraîchir)
- GET  /api/friends/activity        → flux d'activité stocké localement (filtres + pagination)
- GET  /api/friends/activity/map    → mêmes filtres, agrégés en points pour la carte
- POST /api/friends/activity/sync   → récupère le flux distant et l'accumule en base
- POST /api/friends/finds/sync-zone → déduit les trouvailles d'un ami sur une zone
- POST /api/friends/finds/sync-zone-stream → analyse tous les amis en streaming NDJSON
- POST /api/friends/finds/sync-friend → trouvailles d'un ami depuis son profil (sans zone)
- GET  /api/friends/finds/zone/<id> → « qui a trouvé quoi » pour une zone
- GET  /api/friends/finds/zone/<id>/scans → état des analyses par ami (vérifié le…, obsolète…)
- GET  /api/friends/finds/map       → toutes les trouvailles cartographiables
- POST /api/friends/finds/import    → importe les caches manquantes dans la zone « Amis »
- GET  /api/friends/finds/geocache/<id> → amis ayant trouvé une géocache
- GET  /api/friends/finds/suggestions → caches trouvées par ≥N amis mais pas par moi
- GET  /api/friends/stats             → statistiques croisées par ami (trouvailles, activité, commun)
- GET  /api/friends/<username>/summary → fiche synthétique d'un ami (trouvailles, commun, activité, couverture)
- GET  /api/friends/freshness          → état de fraîcheur de toutes les sources (timestamps + compteurs)
- GET  /api/friends/notifications      → nouvelles trouvailles d'amis depuis la dernière visite
- POST /api/friends/notifications/seen → marque les notifications comme lues
- GET  /api/friends/events            → events (log types 9/10) du flux d'activité
"""
from __future__ import annotations

import json
import logging

from flask import Blueprint, Response, jsonify, request, stream_with_context

from ..blueprints.geocaches import (
    _bulk_import_summary,
    _import_item_label,
    _import_stats,
    _new_import_counts,
)
from ..database import db
from ..services import zone_scope
from ..geocaches.importer import GeocacheImporter
from ..geocaches.models import Geocache
from ..models import FriendFind
from ..services import friend_activity_store
from ..services.geocaching_auth import get_auth_service
from ..services.geocaching_friend_activity import (
    ACTIVITY_TYPE_FRIENDS,
    LOG_TYPE_LABELS,
    FriendActivityError,
)
from ..services.friend_activity_store import query_events
from ..services.geocaching_friend_finds import (
    FRIENDS_ZONE_NAME,
    FilterIgnoredError,
    FriendFindsError,
    RateLimitedError,
    ZoneBox,
    get_friend_finds_client,
    get_or_create_friends_zone,
    count_codes_to_import,
    list_codes_to_import,
    mark_notifications_seen,
    query_friend_summary,
    query_freshness,
    query_friend_stats,
    query_notifications,
    query_suggestions,
    record_coverage,
    record_scan,
    get_zone_scans,
    filter_friends_to_scan,
    store_finds,
    zone_boxes_from_coordinates,
    LOGBOOK_COST_PER_CACHE,
    should_use_logbook,
    iter_finds_via_logbook,
)
from ..services.geocaching_friends import (
    GeocachingFriendsError,
    NotAuthenticatedError,
    get_friends_client,
)

logger = logging.getLogger(__name__)

bp = Blueprint("friends", __name__, url_prefix="/api/friends")


@bp.get("")
def list_friends():
    """
    Retourne la liste des amis du compte Geocaching.com connecté.

    Query params:
        force: 'true' pour ignorer le cache mémoire (15 min par défaut)
    """
    force = request.args.get("force", "false").lower() in ("true", "1", "yes")

    if not get_auth_service().is_logged_in():
        return jsonify({
            "success": False,
            "error": "not_authenticated",
            "error_message": "Vous devez être connecté à Geocaching.com pour voir vos amis.",
        }), 401

    try:
        result = get_friends_client().get_friends(force_refresh=force)
    except NotAuthenticatedError as exc:
        return jsonify({
            "success": False,
            "error": "not_authenticated",
            "error_message": str(exc),
        }), 401
    except GeocachingFriendsError as exc:
        logger.error("Failed to fetch friends list: %s", exc)
        return jsonify({
            "success": False,
            "error": "fetch_failed",
            "error_message": str(exc),
        }), 502
    except Exception as exc:  # pragma: no cover - garde-fou
        logger.exception("Unexpected error while fetching friends list")
        return jsonify({
            "success": False,
            "error": "internal_error",
            "error_message": str(exc),
        }), 500

    return jsonify({"success": True, **result.to_dict()})


@bp.get("/activity")
def list_activity():
    """
    Retourne le flux d'activité des amis **stocké localement**.

    Aucune requête vers geocaching.com : la collecte se fait via /activity/sync.

    Query params:
        limit  : nombre d'entrées (défaut 50, max 200)
        offset : décalage pour la pagination
        author : filtre sur le pseudo exact d'un ami
        log_types : ids de types de log séparés par des virgules (ex. "2,3")
        include_self : 'true' pour inclure mes propres logs (le flux « communauté »
                       de geocaching.com les mélange avec ceux des amis)
    """
    try:
        limit = int(request.args.get("limit", 50))
        offset = int(request.args.get("offset", 0))
    except ValueError:
        return jsonify({"success": False, "error": "invalid_params",
                        "error_message": "limit et offset doivent être des entiers."}), 400

    raw_types = (request.args.get("log_types") or "").strip()
    try:
        log_type_ids = [int(part) for part in raw_types.split(",") if part.strip()]
    except ValueError:
        return jsonify({"success": False, "error": "invalid_params",
                        "error_message": "log_types doit être une liste d'entiers séparés par des virgules."}), 400

    include_self = request.args.get("include_self", "false").lower() in ("true", "1", "yes")

    rows, total = friend_activity_store.query_activities(
        limit=limit,
        offset=offset,
        author=(request.args.get("author") or "").strip() or None,
        log_type_ids=log_type_ids,
        include_self=include_self,
    )

    return jsonify({
        "success": True,
        "activities": [row.to_dict() for row in rows],
        "count": len(rows),
        "total": total,
        "offset": offset,
        "limit": limit,
        "authors": friend_activity_store.list_authors(include_self=include_self),
        "log_type_labels": {str(key): value for key, value in LOG_TYPE_LABELS.items()},
        "last_sync_at": friend_activity_store.get_last_sync_at(),
        # Trouvailles regroupées par geocaching.com sans être détaillées : elles
        # n'existent nulle part dans la réponse distante (voir §13.2 de la doc).
        "condensed_hidden": friend_activity_store.count_hidden_condensed(
            author=(request.args.get("author") or "").strip() or None,
            log_type_ids=log_type_ids,
            include_self=include_self,
        ),
    })


@bp.get("/activity/map")
def activity_map():
    """
    Points cartographiables du flux d'activité **stocké localement**.

    Sœur de /activity, taillée pour la carte : pas de pagination (une carte
    tronquée serait trompeuse), pas de `note` ni d'`action_url`, et un point par
    cache plutôt qu'un par log.

    Query params:
        author, log_types, include_self : identiques à /activity
        days  : fenêtre glissante sur la date du log
        limit : garde-fou (défaut 2000, plafonné à 5000)
    """
    try:
        limit = int(request.args.get("limit", 2000))
        raw_days = (request.args.get("days") or "").strip()
        days = int(raw_days) if raw_days else None
    except ValueError:
        return jsonify({"success": False, "error": "invalid_params",
                        "error_message": "days et limit doivent être des entiers."}), 400

    if days is not None and days < 0:
        return jsonify({"success": False, "error": "invalid_params",
                        "error_message": "days doit être positif."}), 400

    raw_types = (request.args.get("log_types") or "").strip()
    try:
        log_type_ids = [int(part) for part in raw_types.split(",") if part.strip()]
    except ValueError:
        return jsonify({"success": False, "error": "invalid_params",
                        "error_message": "log_types doit être une liste d'entiers séparés par des virgules."}), 400

    include_self = request.args.get("include_self", "false").lower() in ("true", "1", "yes")

    result = friend_activity_store.query_map_points(
        author=(request.args.get("author") or "").strip() or None,
        log_type_ids=log_type_ids,
        include_self=include_self,
        days=days,
        limit=limit,
    )

    return jsonify({
        "success": True,
        **result,
        "log_type_labels": {str(key): value for key, value in LOG_TYPE_LABELS.items()},
    })


@bp.post("/activity/sync")
def sync_activity():
    """
    Récupère le flux distant et l'accumule en base (déduplication sur le code du log).

    Body JSON optionnel : { "days": 7 }
    """
    data = request.get_json(silent=True) or {}
    try:
        days = int(data.get("days", 7))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "invalid_params",
                        "error_message": "days doit être un entier."}), 400

    if not get_auth_service().is_logged_in():
        return jsonify({
            "success": False,
            "error": "not_authenticated",
            "error_message": "Vous devez être connecté à Geocaching.com pour synchroniser l'activité.",
        }), 401

    try:
        report = friend_activity_store.sync(
            since_days=days,
            activity_type=ACTIVITY_TYPE_FRIENDS,
        )
    except NotAuthenticatedError as exc:
        return jsonify({"success": False, "error": "not_authenticated", "error_message": str(exc)}), 401
    except FriendActivityError as exc:
        logger.error("Failed to sync friend activity: %s", exc)
        return jsonify({"success": False, "error": "fetch_failed", "error_message": str(exc)}), 502
    except Exception as exc:  # pragma: no cover - garde-fou
        logger.exception("Unexpected error while syncing friend activity")
        raise

    return jsonify({"success": True, **report.to_dict()})


def _zone_box(zone_id: int):
    """Boîte englobante des géocaches d'une zone, ou None si aucune coordonnée."""
    rows = (
        db.session.query(Geocache.latitude, Geocache.longitude)
        .filter(zone_scope.in_scope(zone_id))
        .filter(Geocache.latitude.isnot(None), Geocache.longitude.isnot(None))
        .all()
    )
    return ZoneBox.from_coordinates(rows)


def _zone_boxes_for_codes(zone_id: int, codes: set[str] | None = None) -> list[ZoneBox]:
    """
    Boîtes englobantes d'une zone, optionnellement filtrées sur un sous-ensemble
    de codes GC. Si ``codes`` est None, équivalent à ``_zone_boxes``.
    """
    query = (
        db.session.query(Geocache.gc_code, Geocache.latitude, Geocache.longitude)
        .filter(zone_scope.in_scope(zone_id))
        .filter(Geocache.latitude.isnot(None), Geocache.longitude.isnot(None))
    )
    if codes is not None:
        query = query.filter(Geocache.gc_code.in_(codes))
    rows = query.all()
    return zone_boxes_from_coordinates([(r.latitude, r.longitude) for r in rows])


def _zone_boxes(zone_id: int) -> list[ZoneBox]:
    """
    Boîtes englobantes d'une zone, découpées par clustering géographique.

    Pour une zone compacte, retourne une seule boîte (équivalent à
    ``_zone_box``). Pour une zone dispersée, retourne plusieurs boîtes plus
    petites, chacune balayant moins de caches côté geocaching.com.

    Retourne une liste vide si la zone n'a aucune géocache géolocalisée.
    """
    rows = (
        db.session.query(Geocache.latitude, Geocache.longitude)
        .filter(zone_scope.in_scope(zone_id))
        .filter(Geocache.latitude.isnot(None), Geocache.longitude.isnot(None))
        .all()
    )
    return zone_boxes_from_coordinates(rows)


@bp.post("/finds/sync-zone")
def sync_zone_finds():
    """
    Déduit les trouvailles d'un ami sur une zone (complément du filtre `nfb`).

    Body JSON : { "zone_id": 1, "friend": "pseudo" }

    Un seul ami par appel : la référence de zone est mise en cache côté service,
    donc appeler cette route ami par ami coûte à peine plus cher qu'une passe
    globale, tout en donnant une progression réelle à l'interface.
    """
    data = request.get_json(silent=True) or {}
    zone_id = data.get("zone_id")
    friend = (data.get("friend") or "").strip()

    if not isinstance(zone_id, int) or not friend:
        return jsonify({"success": False, "error": "invalid_params",
                        "error_message": "zone_id (entier) et friend (pseudo) sont requis."}), 400

    if not get_auth_service().is_logged_in():
        return jsonify({
            "success": False,
            "error": "not_authenticated",
            "error_message": "Vous devez être connecté à Geocaching.com pour cette recherche.",
        }), 401

    box = _zone_box(zone_id)
    if box is None:
        return jsonify({"success": False, "error": "empty_zone",
                        "error_message": "Cette zone ne contient aucune géocache géolocalisée."}), 400

    try:
        result = get_friend_finds_client().find_codes_found_by(friend, box)
        baseline, _ = get_friend_finds_client().get_zone_baseline(box)
        created, known = store_finds(
            friend,
            result.found_codes,
            replace_scope=baseline,
            summaries=result.summaries,
        )
        # Couverture par cache (voir sync-zone-stream) : uniquement si le
        # scan est complet — un scan tronqué ne prouve rien sur ce qu'il n'a
        # pas vu.
        if not result.truncated:
            record_coverage(friend, result.baseline_codes)
    except NotAuthenticatedError as exc:
        return jsonify({"success": False, "error": "not_authenticated", "error_message": str(exc)}), 401
    except RateLimitedError as exc:
        # 429 : l'appelant doit lever le pied, pas réessayer en boucle.
        logger.warning("Friend finds rate limited: %s", exc)
        return jsonify({"success": False, "error": "rate_limited", "error_message": str(exc)}), 429
    except FriendFindsError as exc:
        logger.error("Failed to compute friend finds: %s", exc)
        return jsonify({"success": False, "error": "fetch_failed", "error_message": str(exc)}), 502
    except Exception as exc:  # pragma: no cover - garde-fou
        logger.exception("Unexpected error while computing friend finds")
        db.session.rollback()
        raise

    # La boîte englobante déborde largement la zone quand ses caches sont
    # dispersées : on distingue ce qui a été balayé de ce qui concerne vraiment
    # la zone, sinon les chiffres retournés sont incompréhensibles.
    zone_codes = {
        code for (code,) in db.session.query(Geocache.gc_code)
        .filter(zone_scope.in_scope(zone_id)).all()
    }
    zone_matches = len(zone_codes & result.found_codes)

    # Mémorise le scan pour permettre un re-scan incrémental et l'affichage « vérifié le… ».
    record_scan(
        friend_username=friend,
        zone_id=zone_id,
        box=box,
        found_count=len(result.found_codes),
        baseline_total=result.zone_codes_count,
        zone_matches=zone_matches,
        truncated=result.truncated,
    )

    return jsonify({
        "success": True,
        "friend": friend,
        "zone_id": zone_id,
        "searched_caches": result.zone_codes_count,
        "zone_caches": len(zone_codes),
        "found": len(result.found_codes),
        "zone_matches": zone_matches,
        "created": created,
        "known": known,
        "truncated": result.truncated,
    })


def _generate_logbook_scan(
    zone_id: int,
    gc_codes: list[str],
    to_scan: list[str],
    skipped: int,
    signature_box: ZoneBox,
    total_to_scan: int,
    total_friends: int,
    all_friends: list[str] | None = None,
):
    """
    Générateur NDJSON pour le scan via logbook (sf=true).

    Itère sur les **caches** de la zone (pas sur les amis). Pour chaque cache,
    récupère les logs d'amis via ``sf=true`` et enregistre les « Found ».

    La progression du scan est streamée en temps réel via des événements
    ``{ "phase": "cache", "done": i, "total": N, "gc_code": "GC…" }``, puis les
    événements ``progress`` par ami couvrent la phase de persistance. À la fin,
    on enregistre un ``FriendZoneScan`` par ami couvert.
    """
    total_caches = len(gc_codes)

    # iter_finds_via_logbook émet un événement par cache traitée : la
    # progression est streamée en temps réel (phase 'cache'), ce qu'un simple
    # callback ne peut pas faire depuis l'intérieur d'un scan synchrone.
    try:
        scan_iter = iter_finds_via_logbook(zone_id, gc_codes)
        while True:
            try:
                event = next(scan_iter)
            except StopIteration as stop:
                result = stop.value
                break
            yield json.dumps({
                'phase': 'cache',
                'done': event['done'],
                'total': event['total'],
                'gc_code': event['gc_code'],
            }) + '\n'
        scanned_caches = result['scanned']
        rate_limited = result['rate_limited']
        friend_finds = result['friend_finds']
        errors = result['errors']
        covered_caches = result['covered']
    except Exception as exc:  # pragma: no cover - garde-fou
        logger.exception("Unexpected error during logbook scan")
        yield json.dumps({
            'phase': 'error',
            'message': f"Erreur inattendue : {exc}",
        }) + '\n'
        return

    # Couverture partielle : un 429 en cours de route ou des caches en échec
    # signifient que le résultat ne vaut pas comme vérification complète.
    partial = rate_limited or len(errors) > 0

    # Le filtre sf=true est appliqué côté serveur : le logbook vérifie **tous
    # les amis du compte** d'un coup — pas seulement ceux qu'on s'apprêtait à
    # scanner. La couverture par cache est donc écrite pour tous, mais
    # uniquement sur les caches dont la vérification a abouti : une cache en
    # échec (sf=true, userToken) ne prouve rien, ses absences doivent rester
    # des inconnues.
    coverage_friends = list(dict.fromkeys([*(all_friends or []), *to_scan, *friend_finds]))
    for friend in coverage_friends:
        record_coverage(friend, covered_caches)

    # Sans enregistrement, les amis couverts qui n'ont rien trouvé resteraient
    # « jamais analysés » et seraient re-scannés à chaque fois — et leurs
    # « non trouvées » affichées comme des inconnues.
    #
    # `replace_scope=covered_caches` : la vérification sf=true est autoritaire
    # sur chaque cache couverte, trouvaille ou non — une trouvaille cache_logs
    # du périmètre vérifié qui n'apparaît plus est périmée (log supprimé) et
    # perd sa preuve. Sans ça, seuls les scans zone_search purgeaient, et les
    # trouvailles apprises par logbook survivaient à tous les re-scans. Le
    # périmètre est celui des caches **vérifiées** (pas du scan entier) : une
    # cache en échec ne doit rien purger. L'appel a lieu même sans trouvaille
    # (``codes`` vide) : c'est justement lui qui purge.
    covered = list(dict.fromkeys([*to_scan, *friend_finds]))
    for index, friend in enumerate(covered, start=1):
        codes = friend_finds.get(friend, [])
        zone_matches = len(set(codes))
        created, known = store_finds(
            friend, codes, source='cache_logs', replace_scope=covered_caches
        )

        record_scan(
            friend_username=friend,
            zone_id=zone_id,
            box=signature_box,
            found_count=len(codes),
            baseline_total=total_caches,
            zone_matches=zone_matches,
            truncated=partial,
        )

        yield json.dumps({
            'phase': 'progress',
            'done': index,
            'total': len(covered),
            'friend': friend,
            'found': len(codes),
            'zone_matches': zone_matches,
            'created': created,
            'known': known,
            'truncated': partial,
            'source': 'cache_logs',
        }) + '\n'

    # Amis vérifiés par sf=true mais hors scan (sautés comme frais, ou hors
    # sélection) : la couverture écrite plus haut affirme que ces caches sont
    # vérifiées pour eux aussi — leurs trouvailles cache_logs périmées du
    # périmètre doivent donc subir la même purge, sinon couverture et
    # trouvailles se contrediraient.
    covered_set = set(covered)
    for friend in coverage_friends:
        if friend in covered_set:
            continue
        store_finds(
            friend, friend_finds.get(friend, []),
            source='cache_logs', replace_scope=covered_caches,
        )

    # Bilan final.
    finds_rows = (
        db.session.query(Geocache.gc_code, FriendFind.friend_username)
        .join(FriendFind, FriendFind.gc_code == Geocache.gc_code)
        .filter(zone_scope.in_scope(zone_id))
        .all()
    )
    with_friends = len({row[0] for row in finds_rows})

    yield json.dumps({
        'phase': 'done',
        'scanned': len(covered),
        'skipped': skipped,
        'with_friends': with_friends,
        'rate_limited': rate_limited,
        'strategy': 'logbook',
        'caches_scanned': scanned_caches,
        'cache_errors': len(errors),
    }) + '\n'


@bp.post("/finds/sync-zone-stream")
def sync_zone_finds_stream():
    """
    Analyse **tous les amis** d'une zone en une seule réponse en streaming.

    Réponse en **streaming NDJSON** (une ligne = un objet JSON), comme
    `/finds/import` : le frontend consomme ligne par ligne pour afficher une
    progression réelle, un ETA, et peut interrompre via ``AbortController``.

    Avantages par rapport à la boucle ami par ami côté frontend
    (``sync-zone``) :

    - la boucle est côté serveur : fermer le widget n'interrompt pas
      l'analyse (le navigateur annule la requête, mais le serveur peut
      détecter la déconnexion et s'arrêter proprement) ;
    - le ``Retry-After`` du 429 est respecté côté serveur (le client
      ``GeocachingFriendFindsClient`` retente avec backoff) au lieu
      d'abandonner au premier 429 ;
    - un seul ``fetch`` au lieu de N, moins de overhead ;

    Body JSON : { "zone_id": 1, "force_all": false, "friends": [...], "gc_codes": [...] }

    - ``friends`` (optionnel) : liste de pseudos à scanner (sous-ensemble).
    - ``gc_codes`` (optionnel) : liste de codes GC à analyser (sous-ensemble
      des caches de la zone). La boîte englobante est recalculée sur ce
      sous-ensemble. Le skip des scans frais est désactivé quand un
      sous-ensemble explicite (amis ou caches) est fourni.

    Lignes émises :

    - ``{ "phase": "start", "total": N, "skipped": M, "to_scan": K }``
    - ``{ "phase": "cache", "done": i, "total": N, "gc_code": "GC…" }``
      (stratégie logbook uniquement : progression par cache traitée)
    - ``{ "phase": "progress", "done": i, "total": K, "friend": "pseudo",
        "found": 5, "zone_matches": 3, "created": 2, "known": 3 }``
    - ``{ "phase": "rate_limited", "done": i, "total": K, "message": "…" }``
    - ``{ "phase": "error", "friend": "pseudo", "message": "…" }``
    - ``{ "phase": "done", "scanned": K, "skipped": M, "with_friends": N }``
    """
    data = request.get_json(silent=True) or {}
    zone_id = data.get("zone_id")
    force_all = bool(data.get("force_all", False))
    # Filtrer sur un sous-ensemble d'amis (optionnel). Si absent ou vide,
    # on scanne tous les amis. Les pseudos doivent être des chaînes non vides.
    selected_friends = data.get("friends")
    if selected_friends is not None:
        if not isinstance(selected_friends, list):
            return jsonify({"success": False, "error": "invalid_params",
                            "error_message": "friends doit être une liste de pseudos."}), 400
        selected_friends = [f for f in selected_friends if isinstance(f, str) and f.strip()]
        selected_set = {f.strip() for f in selected_friends}
    else:
        selected_set = None
    # Filtrer sur un sous-ensemble de caches (optionnel). Si absent, on scanne
    # toutes les caches de la zone. Les codes doivent être des chaînes non vides.
    selected_gc_codes = data.get("gc_codes")
    if selected_gc_codes is not None:
        if not isinstance(selected_gc_codes, list):
            return jsonify({"success": False, "error": "invalid_params",
                            "error_message": "gc_codes doit être une liste de codes GC."}), 400
        selected_gc_codes = [c for c in selected_gc_codes if isinstance(c, str) and c.strip()]
        selected_codes_set = {c.strip() for c in selected_gc_codes}
    else:
        selected_codes_set = None

    if not isinstance(zone_id, int):
        return jsonify({"success": False, "error": "invalid_params",
                        "error_message": "zone_id (entier) est requis."}), 400

    if not get_auth_service().is_logged_in():
        return jsonify({
            "success": False,
            "error": "not_authenticated",
            "error_message": "Vous devez être connecté à Geocaching.com pour cette recherche.",
        }), 401

    boxes = _zone_boxes_for_codes(zone_id, selected_codes_set)
    if not boxes:
        return jsonify({"success": False, "error": "empty_zone",
                        "error_message": "Cette zone ne contient aucune géocache géolocalisée."}), 400

    def generate():
        from ..services.geocaching_friends import get_friends_client
        from ..services.geocaching_friend_finds import filter_friends_to_scan

        try:
            # Liste d'amis depuis le cache mémoire (pas de réseau).
            friends_result = get_friends_client().get_friends()
            all_friends = [f.username for f in friends_result.friends]
            # Filtrer sur le sous-ensemble demandé (si présent).
            if selected_set is not None:
                all_friends = [f for f in all_friends if f in selected_set]
        except Exception as exc:
            yield json.dumps({
                'phase': 'error',
                'message': f"Impossible de récupérer la liste d'amis : {exc}",
            }) + '\n'
            return

        if not all_friends:
            yield json.dumps({
                'phase': 'done',
                'scanned': 0, 'skipped': 0, 'with_friends': 0,
                'message': "Aucun ami Geocaching.com à analyser.",
            }) + '\n'
            return

        # Codes de la zone à analyser (avant le skip : c'est le périmètre que
        # la couverture doit couvrir pour qu'un ami puisse être sauté).
        zone_gc_codes = [
            code for (code,) in db.session.query(Geocache.gc_code)
            .filter(zone_scope.in_scope(zone_id)).distinct().all()
        ]
        # Filtrer sur le sous-ensemble de caches sélectionnées (si présent).
        if selected_codes_set is not None:
            zone_gc_codes = [c for c in zone_gc_codes if c in selected_codes_set]
        nb_caches = len(zone_gc_codes)
        zone_codes = set(zone_gc_codes)

        # Population de fraîcheur : les caches géolocalisées du périmètre,
        # celles que les analyses peuvent effectivement vérifier (une cache
        # sans coordonnées n'entre dans aucune boîte de recherche ; l'exiger
        # interdirait tout skip).
        geo_codes_query = (
            db.session.query(Geocache.gc_code)
            .filter(zone_scope.in_scope(zone_id))
            .filter(Geocache.latitude.isnot(None), Geocache.longitude.isnot(None))
        )
        required_codes = {code for (code,) in geo_codes_query.all()}
        if selected_codes_set is not None:
            required_codes &= selected_codes_set

        # Scan incrémental : on saute les amis dont la couverture du périmètre
        # est complète et fraîche. La couverture est par cache — un scan de
        # périmètre couvre exactement ce périmètre — donc le skip vaut aussi
        # pour les analyses de sous-ensemble (sorties) : relancer une analyse
        # déjà fraîche ne re-télécharge rien. ``force_all`` reste la porte de
        # secours pour imposer un re-scan.
        signature_box = boxes[0]
        to_scan = all_friends
        skipped = 0
        if not force_all:
            to_scan, fresh = filter_friends_to_scan(all_friends, required_codes)
            skipped = len(fresh)

        total_to_scan = len(to_scan)

        if total_to_scan == 0:
            yield json.dumps({
                'phase': 'start',
                'total': len(all_friends),
                'skipped': skipped,
                'to_scan': 0,
                'clusters': len(boxes),
                'strategy': 'none',
            }) + '\n'
            yield json.dumps({
                'phase': 'done',
                'scanned': 0, 'skipped': skipped,
                'with_friends': 0,
                'message': f"Tous vos amis ont déjà été analysés récemment ({skipped}).",
            }) + '\n'
            return

        # --- Choix de la stratégie : logbook (sf=true) vs zone search ---
        # Le logbook est O(caches), la zone search est O(amis × pages).
        # On estime le coût des deux et on choisit le moins cher.

        # Estimer le nombre de caches balayées par la zone search (une sonde
        # par cluster). En cas d'erreur, on tombe sur la zone search (sûr).
        searched_total = 0
        try:
            finds_client = get_friend_finds_client()
            for box in boxes:
                searched_total += finds_client.estimate_box_size(box)
        except Exception:
            # Si la sonde échoue, on ne peut pas comparer : on garde la zone
            # search, qui a ses propres garde-fous (retry, fallback).
            searched_total = nb_caches

        use_logbook = should_use_logbook(nb_caches, total_to_scan, searched_total)

        yield json.dumps({
            'phase': 'start',
            'total': len(all_friends),
            'skipped': skipped,
            'to_scan': total_to_scan,
            'clusters': len(boxes),
            'strategy': 'logbook' if use_logbook else 'zone_search',
            'estimated_caches_balayed': searched_total,
        }) + '\n'

        if use_logbook:
            # --- Chemin logbook : scanner les caches une par une ---
            yield from _generate_logbook_scan(
                zone_id, zone_gc_codes, to_scan, skipped, signature_box,
                total_to_scan, len(all_friends), all_friends,
            )
            return

        # --- Chemin zone search : scanner les amis un par un ---
        client = get_friend_finds_client()
        scanned = 0
        rate_limited = False

        for index, friend in enumerate(to_scan):
            # Déconnexion : la clé `werkzeug.socket.disconnected` n'existe pas
            # (du code mort l'utilisait ici). En WSGI, la détection est
            # write-based : le serveur écrit chaque chunk au fil des yields, et
            # l'écriture sur une connexion fermée lève — le générateur est alors
            # clos (GeneratorExit). L'arrêt se fait donc au premier yield après
            # la déconnexion, soit à la fin de l'ami en cours : les événements
            # de progression par ami sont nos seuls points de détection, sans
            # granularité intra-ami.
            try:
                result = client.find_codes_found_by_multi(friend, boxes)
                # Le replace_scope est l'union des baselines de tous les
                # clusters — la vraie référence balayée, pas les seules
                # trouvailles (``summaries``) : construire le périmètre de
                # remplacement à partir des trouvailles revenait à ne jamais
                # rien retirer.
                created, known = store_finds(
                    friend,
                    result.found_codes,
                    replace_scope=result.baseline_codes,
                    summaries=result.summaries,
                )

                # Couverture par cache : toutes les caches de la référence ont
                # été vérifiées (trouvées ou non), y compris hors zone — la
                # boîte déborde, et cette vérification vaudra pour toute zone
                # ou périmètre qui chevauchera la boîte. Un scan tronqué ne
                # prouve rien sur les caches non vues : pas de couverture.
                if not result.truncated:
                    record_coverage(friend, result.baseline_codes)

                zone_matches = len(zone_codes & result.found_codes)

                record_scan(
                    friend_username=friend,
                    zone_id=zone_id,
                    box=signature_box,
                    found_count=len(result.found_codes),
                    baseline_total=result.zone_codes_count,
                    zone_matches=zone_matches,
                    truncated=result.truncated,
                )

                scanned += 1
                yield json.dumps({
                    'phase': 'progress',
                    'done': scanned,
                    'total': total_to_scan,
                    'friend': friend,
                    'found': len(result.found_codes),
                    'zone_matches': zone_matches,
                    'created': created,
                    'known': known,
                    'truncated': result.truncated,
                }) + '\n'

            except RateLimitedError as exc:
                rate_limited = True
                logger.warning("Friend finds rate limited during stream: %s", exc)
                yield json.dumps({
                    'phase': 'rate_limited',
                    'done': scanned,
                    'total': total_to_scan,
                    'message': (
                        f"Geocaching.com limite les recherches : analyse interrompue "
                        f"après {scanned} ami(s). Relancez dans quelques minutes pour continuer."
                    ),
                }) + '\n'
                break

            except NotAuthenticatedError as exc:
                yield json.dumps({
                    'phase': 'error',
                    'friend': friend,
                    'message': str(exc),
                }) + '\n'
                break

            except FriendFindsError as exc:
                logger.error("Failed to compute friend finds for %s: %s", friend, exc)
                yield json.dumps({
                    'phase': 'error',
                    'friend': friend,
                    'message': str(exc),
                }) + '\n'
                # On continue sur les autres amis : une erreur sur un ami
                # ne doit pas arrêter toute l'analyse.

            except Exception as exc:  # pragma: no cover - garde-fou
                logger.exception("Unexpected error scanning %s", friend)
                db.session.rollback()
                yield json.dumps({
                    'phase': 'error',
                    'friend': friend,
                    'message': f"Erreur inattendue : {exc}",
                }) + '\n'

        # Bilan final + rechargement des données locales.
        finds_rows = (
            db.session.query(Geocache.gc_code, FriendFind.friend_username)
            .join(FriendFind, FriendFind.gc_code == Geocache.gc_code)
            .filter(zone_scope.in_scope(zone_id))
            .all()
        )
        with_friends = len({row[0] for row in finds_rows})

        yield json.dumps({
            'phase': 'done',
            'scanned': scanned,
            'skipped': skipped,
            'with_friends': with_friends,
            'rate_limited': rate_limited,
        }) + '\n'

    return Response(
        stream_with_context(generate()),
        content_type='application/json',
    )


@bp.get("/finds/friend/<path:username>/estimate")
def estimate_friend_finds(username: str):
    """Nombre de trouvailles annoncées pour cet ami, en une requête."""
    if not get_auth_service().is_logged_in():
        return jsonify({"success": False, "error": "not_authenticated",
                        "error_message": "Vous devez être connecté à Geocaching.com."}), 401

    try:
        total = get_friend_finds_client().estimate_finds_count(username)
    except FilterIgnoredError as exc:
        return jsonify({"success": False, "error": "filter_ignored", "error_message": str(exc)}), 502
    except RateLimitedError as exc:
        return jsonify({"success": False, "error": "rate_limited", "error_message": str(exc)}), 429
    except FriendFindsError as exc:
        return jsonify({"success": False, "error": "fetch_failed", "error_message": str(exc)}), 502

    reachable = min(total, get_friend_finds_client().MAX_SKIP)
    pages = max(1, -(-reachable // get_friend_finds_client().PAGE_SIZE))

    return jsonify({
        "success": True,
        "friend": username,
        "total": total,
        # Le serveur refuse skip+take au-delà de ~10 000 : au-delà, seules les
        # trouvailles les plus récentes sont atteignables.
        "reachable": reachable,
        "seconds": round(pages * get_friend_finds_client().MIN_INTERVAL_SECONDS),
    })


@bp.post("/finds/sync-friend")
def sync_friend_finds():
    """
    Récupère les trouvailles d'un ami depuis son profil, sans borne géographique.

    C'est la réponse à la condensation du flux d'activité (§9.2) : le flux
    regroupe les trouvailles d'affilée sans les nommer, cette recherche les
    donne une par une, de la plus récente à la plus ancienne.

    Body JSON : { "friend": "pseudo", "max_results": 1000 }
    """
    data = request.get_json(silent=True) or {}
    friend = (data.get("friend") or "").strip()
    max_results = data.get("max_results")

    if not friend:
        return jsonify({"success": False, "error": "invalid_params",
                        "error_message": "friend (pseudo) est requis."}), 400
    if max_results is not None:
        try:
            max_results = int(max_results)
        except (TypeError, ValueError):
            return jsonify({"success": False, "error": "invalid_params",
                            "error_message": "max_results doit être un entier."}), 400

    if not get_auth_service().is_logged_in():
        return jsonify({
            "success": False,
            "error": "not_authenticated",
            "error_message": "Vous devez être connecté à Geocaching.com pour cette recherche.",
        }), 401

    try:
        summaries, total, truncated = get_friend_finds_client().search_finds_by(
            friend, max_results=max_results
        )
        # Pas de `replace_scope` : cette recherche n'est pas exhaustive (plafond
        # de pagination, caches archivées absentes). Elle n'a donc aucune
        # autorité pour supprimer une trouvaille connue par une autre source.
        created, known = store_finds(
            friend,
            [summary.gc_code for summary in summaries],
            source='profile_search',
            summaries={summary.gc_code: summary for summary in summaries},
        )
    except NotAuthenticatedError as exc:
        return jsonify({"success": False, "error": "not_authenticated", "error_message": str(exc)}), 401
    except FilterIgnoredError as exc:
        logger.error("Player filter ignored by geocaching.com: %s", exc)
        return jsonify({"success": False, "error": "filter_ignored", "error_message": str(exc)}), 502
    except RateLimitedError as exc:
        logger.warning("Friend finds rate limited: %s", exc)
        return jsonify({"success": False, "error": "rate_limited", "error_message": str(exc)}), 429
    except FriendFindsError as exc:
        logger.error("Failed to fetch friend finds: %s", exc)
        return jsonify({"success": False, "error": "fetch_failed", "error_message": str(exc)}), 502
    except Exception as exc:  # pragma: no cover - garde-fou
        logger.exception("Unexpected error while fetching friend finds")
        db.session.rollback()
        raise

    return jsonify({
        "success": True,
        "friend": friend,
        "announced": total,
        "fetched": len(summaries),
        "created": created,
        "known": known,
        "truncated": truncated,
    })


@bp.get("/finds/zone/<int:zone_id>/estimate")
def estimate_zone_finds(zone_id: int):
    """
    Coût prévisible d'une analyse : nombre de caches à balayer et durée estimée.

    Une seule requête vers geocaching.com par cluster, pour éviter de lancer à
    l'aveugle une analyse de vingt minutes sur une zone géographiquement
    dispersée. Le clustering découpe la zone en boîtes plus petites : le total
    balayé est la somme des caches de chaque boîte (sans double-compte des
    caches communes à plusieurs boîtes, mais l'estimation reste prudente).
    """
    if not get_auth_service().is_logged_in():
        return jsonify({"success": False, "error": "not_authenticated",
                        "error_message": "Vous devez être connecté à Geocaching.com."}), 401

    boxes = _zone_boxes(zone_id)
    if not boxes:
        return jsonify({"success": False, "error": "empty_zone",
                        "error_message": "Cette zone ne contient aucune géocache géolocalisée."}), 400

    client = get_friend_finds_client()
    total_searched = 0
    cluster_details: list[dict] = []

    try:
        for box in boxes:
            searched = client.estimate_box_size(box)
            total_searched += searched
            cluster_details.append({
                'box': box.box_param,
                'searched_caches': searched,
            })
    except RateLimitedError as exc:
        return jsonify({"success": False, "error": "rate_limited", "error_message": str(exc)}), 429
    except FriendFindsError as exc:
        return jsonify({"success": False, "error": "fetch_failed", "error_message": str(exc)}), 502

    zone_caches = zone_scope.count_geocaches(zone_id)
    pages = max(1, -(-total_searched // client.PAGE_SIZE))

    # Heuristique logbook vs zone search : on a besoin du nombre d'amis.
    try:
        from ..services.geocaching_friends import get_friends_client
        nb_friends = len(get_friends_client().get_friends().friends)
    except Exception:
        nb_friends = 0

    recommended_strategy = 'zone_search'
    if nb_friends > 0 and should_use_logbook(zone_caches, nb_friends, total_searched):
        recommended_strategy = 'logbook'

    # Durée prévisible pour **tous** les amis, selon la stratégie que le scan
    # choisira réellement : le zone_search se paie par ami, le logbook par
    # cache — multiplier le coût par ami dans les deux cas surestime
    # massivement les zones où le logbook gagne (qui sont justement celles où
    # cette estimation sert).
    if recommended_strategy == 'logbook':
        estimated_seconds = round(zone_caches * LOGBOOK_COST_PER_CACHE * client.MIN_INTERVAL_SECONDS)
    else:
        estimated_seconds = round(pages * client.MIN_INTERVAL_SECONDS * max(nb_friends, 1))

    return jsonify({
        "success": True,
        "zone_id": zone_id,
        "zone_caches": zone_caches,
        "searched_caches": total_searched,
        "clusters": len(boxes),
        "cluster_details": cluster_details,
        # Une pagination par ami, au débit auto-limité du client.
        "seconds_per_friend": round(pages * client.MIN_INTERVAL_SECONDS),
        "recommended_strategy": recommended_strategy,
        "nb_friends": nb_friends,
        "estimated_seconds": estimated_seconds,
    })


@bp.get("/finds/zone/<int:zone_id>")
def zone_finds(zone_id: int):
    """
    « Qui a trouvé quoi » sur une zone : { gc_code: [pseudos] }.

    Lecture purement locale, destinée à la colonne « Amis » du tableau.
    """
    rows = (
        db.session.query(Geocache.gc_code, FriendFind.friend_username)
        .join(FriendFind, FriendFind.gc_code == Geocache.gc_code)
        .filter(zone_scope.in_scope(zone_id))
        .distinct()
        .all()
    )

    finds: dict[str, list[str]] = {}
    for gc_code, username in rows:
        finds.setdefault(gc_code, []).append(username)
    for usernames in finds.values():
        usernames.sort(key=str.casefold)

    return jsonify({
        "success": True,
        "zone_id": zone_id,
        "finds": finds,
        "caches_with_friend_finds": len(finds),
    })


@bp.get("/finds/zone/<int:zone_id>/scans")
def zone_scans(zone_id: int):
    """
    État des analyses « qui a trouvé quoi » pour chaque ami sur cette zone.

    Lecture purement locale : croise la liste d'amis avec les scans
    enregistrés (``friend_zone_scan``) et la couverture par cache
    (``friend_scan_coverage``). Chaque entrée porte ``covered_codes`` : les
    caches de la zone dont l'absence de trouvaille a été vérifiée pour cet
    ami et dont la vérification est encore fraîche. C'est la seule
    information qui autorise un « non trouvée » dans la matrice — le reste
    (``scanned_at``, ``truncated``, compteurs) décrit le dernier scan, pas
    ce qu'il couvre.

    - **jamais analysé** : ami présent dans la liste mais absent des scans ;
    - **couverture complète** : toutes les caches géolocalisées de la zone
      sont dans ``covered_codes`` (``is_stale = false``) ;
    - **couverture partielle ou expirée** : ``is_stale = true``.

    Query params:
        fresh_only : 'true' pour ne retourner que les amis dont la couverture
                     de la zone est complète et fraîche. Défaut : false.
    """
    from ..services.geocaching_friend_finds import fresh_coverage_codes

    fresh_only = request.args.get("fresh_only", "false").lower() in ("true", "1", "yes")

    # La liste d'amis vient du cache mémoire (pas de réseau, même expiré) ;
    # si elle est vide (jamais récupérée), on retourne quand même les scans
    # connus. Appeler `get_friends()` ici ferait d'une lecture « locale » un
    # scraping surprise dès l'expiration du cache de 15 minutes.
    friends_list: list[str] = []
    try:
        if get_auth_service().is_logged_in():
            result = get_friends_client().get_cached_friends()
            friends_list = [f.username for f in result.friends]
    except Exception as exc:
        logger.debug("Friends list unavailable for zone scans: %s", exc)

    scans = get_zone_scans(zone_id)

    # Codes géolocalisés de la zone : la population que les analyses peuvent
    # couvrir. (Les caches sans coordonnées n'entrent dans aucune boîte de
    # recherche ; les compter condamnerait la zone à rester « partielle ».)
    zone_codes = {
        code for (code,) in db.session.query(Geocache.gc_code)
        .filter(zone_scope.in_scope(zone_id))
        .filter(Geocache.latitude.isnot(None), Geocache.longitude.isnot(None))
        .all()
    }

    scanned_only = sorted(set(scans) - set(friends_list), key=str.casefold)
    all_usernames = list(friends_list) + scanned_only
    coverage = fresh_coverage_codes(all_usernames, zone_codes)

    def build_entry(username: str, scan: dict | None, not_in_list: bool = False) -> dict:
        covered = sorted(coverage.get(username, set()))
        # Couverture complète = chaque cache géolocalisée de la zone est
        # fraîchement vérifiée. (Vacuité comprise : une zone sans cache
        # géolocalisée n'a rien à vérifier, et `scanned` distingue toujours
        # les amis jamais analysés.)
        complete = len(covered) >= len(zone_codes)
        entry = {
            "friend": username,
            "scanned": scan is not None,
            # « Obsolète » = la couverture de la zone est incomplète ou
            # expirée. La cause n'est plus distinguée ici (périmètre, âge) :
            # ce qui compte est ce qui manque, pas pourquoi.
            "is_stale": not complete,
            "covered_codes": covered,
            "covered_count": len(covered),
            "found_count": scan["found_count"] if scan else None,
            "zone_matches": scan["zone_matches"] if scan else None,
            "scanned_at": scan["scanned_at"] if scan else None,
            "truncated": scan["truncated"] if scan else None,
        }
        if not_in_list:
            entry["not_in_friends_list"] = True
        return entry

    entries = [build_entry(username, scans.get(username)) for username in friends_list]

    if fresh_only:
        entries = [e for e in entries if e["scanned"] and not e["is_stale"]]

    # Aussi les amis scannés mais plus dans la liste (compte supprimé, etc.)
    for username in scanned_only:
        entries.append(build_entry(username, scans[username], not_in_list=True))

    return jsonify({
        "success": True,
        "zone_id": zone_id,
        "scans": entries,
        "zone_codes_count": len(zone_codes),
        "scanned_count": sum(1 for e in entries if e["scanned"] and not e.get("not_in_friends_list")),
        "fresh_count": sum(1 for e in entries if e["scanned"] and not e["is_stale"]),
        "total_friends": len(friends_list),
    })


@bp.get("/finds/map")
def finds_map():
    """
    Trouvailles d'amis cartographiables, toutes zones confondues.

    Lecture **purement locale**, sans limite de date : contrairement au flux
    d'activité (§9), cette table remonte à la première trouvaille de l'ami.

    Les coordonnées viennent de deux endroits, dans cet ordre : celles relevées
    à la déduction (`friend_find.latitude`), sinon la géocache importée. Ce qui
    n'a ni l'une ni l'autre est compté dans `without_coordinates` : ce sont les
    caches qu'un import rendrait plaçables.

    Query params:
        friend : filtre sur le pseudo exact d'un ami
    """
    friend = (request.args.get("friend") or "").strip() or None

    query = db.session.query(FriendFind, Geocache).outerjoin(
        Geocache, Geocache.gc_code == FriendFind.gc_code
    )
    if friend:
        query = query.filter(FriendFind.friend_username == friend)

    points: dict[str, dict] = {}
    without_coordinates = 0

    for find, geocache in query.all():
        latitude = find.latitude if find.latitude is not None else (
            geocache.latitude if geocache else None
        )
        longitude = find.longitude if find.longitude is not None else (
            geocache.longitude if geocache else None
        )

        if latitude is None or longitude is None:
            without_coordinates += 1
            continue

        point = points.get(find.gc_code)
        if point is None:
            point = {
                'gc_code': find.gc_code,
                'name': (geocache.name if geocache else None) or find.cache_name,
                'cache_type': (geocache.type if geocache else None) or find.cache_type,
                'latitude': latitude,
                'longitude': longitude,
                'difficulty': geocache.difficulty if geocache else None,
                'terrain': geocache.terrain if geocache else None,
                'geocache_id': geocache.id if geocache else 0,
                'found': bool(geocache.found) if geocache else False,
                'friends': [],
            }
            points[find.gc_code] = point
        point['friends'].append({'username': find.friend_username, 'source': find.source})

    for point in points.values():
        point['friends'].sort(key=lambda friend_entry: friend_entry['username'].casefold())

    return jsonify({
        "success": True,
        "points": list(points.values()),
        "total": len(points),
        "without_coordinates": without_coordinates,
        # Ce que `/finds/import` téléchargerait : toutes les trouvailles
        # absentes de GeoApp, géolocalisées ou non — et **sans** le filtre
        # « friend » de la carte, puisque l'import ne le connaît pas. Compter
        # les seules sans coordonnées sous-estimait le volume réel au point
        # que la confirmation prévue au-delà de 500 caches ne se déclenchait
        # jamais.
        "importable": count_codes_to_import(),
    })


@bp.get("/finds/import-count")
def finds_import_count():
    """
    Nombre exact de caches que `/finds/import` téléchargerait.

    Lecture purement locale, requête COUNT unique : le compteur du bouton
    d'import se rafraîchit sans charger la carte des trouvailles entière.
    """
    return jsonify({"success": True, "count": count_codes_to_import()})


@bp.post("/finds/import")
def import_finds():
    """
    Importe dans la zone « Amis » les caches trouvées par vos amis mais absentes
    de GeoApp — celles que la déduction n'a pas su géolocaliser.

    Réponse en **streaming JSON** (une ligne = un objet), comme `import-around` :
    le frontend sait déjà consommer ce format, et l'opération peut durer
    plusieurs minutes (une requête par cache, au débit du scraper).
    """
    if not get_auth_service().is_logged_in():
        return jsonify({
            "success": False,
            "error": "not_authenticated",
            "error_message": "Vous devez être connecté à Geocaching.com pour importer des géocaches.",
        }), 401

    codes = list_codes_to_import()
    zone = get_or_create_friends_zone()
    zone_id = zone.id

    def generate():
        try:
            total = len(codes)
            if total == 0:
                yield json.dumps({
                    'progress': 100,
                    'message': 'Toutes les trouvailles de vos amis sont déjà dans GeoApp.',
                    'final_summary': True,
                    'stats': _import_stats(_new_import_counts(), 0),
                    'zone_id': zone_id,
                }) + '\n'
                return

            yield json.dumps({
                'message': f'{total} géocache(s) à importer dans « {FRIENDS_ZONE_NAME} »',
                'progress': 2,
            }) + '\n'

            importer = GeocacheImporter()
            counts = _new_import_counts()

            for index, code in enumerate(codes, start=1):
                try:
                    _, outcome = importer.import_by_code(zone_id, code, return_outcome=True)
                    counts[outcome] += 1
                    message = f'{_import_item_label(outcome)}: {code} ({index}/{total})'
                except Exception as exc:
                    counts['errors'] += 1
                    message = f'Erreur {code}: {exc}'

                yield json.dumps({
                    'message': message,
                    'progress': 2 + int(index / total * 98),
                    'imported': index,
                    'total': total,
                }) + '\n'

            yield json.dumps({
                'progress': 100,
                'message': _bulk_import_summary(counts),
                'final_summary': True,
                'stats': _import_stats(counts, total),
                'zone_id': zone_id,
            }) + '\n'

        except Exception as exc:  # pragma: no cover - garde-fou du streaming
            logger.error("Friend finds import failed: %s", exc, exc_info=True)
            yield json.dumps({'error': True, 'message': f'Erreur: {exc}'}) + '\n'

    return Response(stream_with_context(generate()), content_type='application/json')


@bp.get("/finds/geocache/<int:geocache_id>")
def geocache_finds(geocache_id: int):
    """
    Amis ayant trouvé cette géocache, avec de quoi les contacter.

    Le lien Message Center vient du GUID de profil de la liste d'amis ; si
    celle-ci n'est pas joignable (hors ligne), on retourne quand même les
    pseudos, sans lien.
    """
    geocache = db.session.get(Geocache, geocache_id)
    if not geocache:
        return jsonify({"success": False, "error": "not_found",
                        "error_message": "Géocache introuvable."}), 404

    usernames = [
        row.friend_username
        for row in FriendFind.query.filter_by(gc_code=geocache.gc_code)
        .order_by(FriendFind.friend_username)
        .all()
    ]

    profiles: dict[str, dict] = {}
    try:
        # Cache mémoire uniquement : cet enrichissement est un bonus de lecture
        # locale, il ne doit pas bloquer la fiche cache sur un scraping.
        for friend in get_friends_client().get_cached_friends().friends:
            profiles[friend.username] = {
                "profile_url": friend.profile_url,
                "avatar_url": friend.avatar_url,
                "message_url": (
                    f"https://www.geocaching.com/account/messagecenter?recipientId={friend.profile_guid}"
                    if friend.profile_guid else None
                ),
            }
    except Exception as exc:
        # L'enrichissement est un bonus : sans lui on affiche quand même les pseudos.
        logger.info("Friends list unavailable while enriching finds: %s", exc)

    return jsonify({
        "success": True,
        "geocache_id": geocache_id,
        "gc_code": geocache.gc_code,
        "friends": [
            {"username": username, **profiles.get(username, {})}
            for username in usernames
        ],
        "count": len(usernames),
    })


@bp.get("/finds/suggestions")
def finds_suggestions():
    """
    Caches trouvées par vos amis mais pas (encore) par vous.

    Croise ``friend_find`` et ``Geocache`` : regroupe les trouvailles d'amis par
    code GC, joint les caches importées pour les métadonnées, et exclut celles
    que vous avez déjà trouvées. Tri par popularité (nombre d'amis) décroissant.

    Query params:
        zone_id : restreint à une zone donnée (défaut : toutes zones)
        min_friends : nombre minimum d'amis (défaut : 1)
        limit : nombre maximum de suggestions (défaut : 50, max : 200)
        include_found : inclure les caches déjà trouvées (défaut : false)
    """
    zone_id = request.args.get("zone_id", type=int)
    min_friends = request.args.get("min_friends", default=1, type=int)
    limit = request.args.get("limit", default=50, type=int)
    include_found = request.args.get("include_found", "false").lower() in ("true", "1", "yes")

    suggestions = query_suggestions(
        zone_id=zone_id,
        min_friends=max(1, min(min_friends, 50)),
        limit=limit,
        include_found=include_found,
    )

    return jsonify({
        "success": True,
        "suggestions": suggestions,
        "count": len(suggestions),
    })


@bp.get("/stats")
def friend_stats():
    """
    Statistiques croisées sur les amis.

    Pour chaque ami : nombre de trouvailles connues (``friend_find``), nombre de
    logs dans le flux d'activité (``FriendActivity``), et nombre de caches en
    commun avec moi (caches que j'ai trouvées et que cet ami a aussi trouvées).

    Résumé global : nombre d'amis, total de trouvailles distinctes, total de
    caches en commun, ami le plus actif.
    """
    stats = query_friend_stats()
    return jsonify({"success": True, **stats})


@bp.get("/<username>/summary")
def friend_summary(username: str):
    """
    Fiche synthétique d'un ami : trouvailles connues, caches en commun avec
    moi, dernière activité du flux et couverture des analyses par zone.

    Lecture purement locale (aucun réseau). ``is_stale`` par zone reproduit
    la règle de ``/finds/zone/<id>/scans`` : couverture de la zone incomplète
    ou expirée, cache par cache.
    """
    from ..services.geocaching_friend_finds import fresh_coverage_codes

    summary = query_friend_summary(username)
    if summary is None:
        return jsonify({
            "success": True,
            "username": username,
            "finds_count": 0,
            "shared_with_me": 0,
            "activity_count": 0,
            "last_activity_at": None,
            "recent_activity": [],
            "zones": [],
        })

    zone_codes_cache: dict[int, set] = {}
    for zone in summary['zones']:
        zone_id = zone['zone_id']
        if zone_id not in zone_codes_cache:
            zone_codes_cache[zone_id] = {
                code for (code,) in db.session.query(Geocache.gc_code)
                .filter(zone_scope.in_scope(zone_id))
                .filter(Geocache.latitude.isnot(None), Geocache.longitude.isnot(None))
                .all()
            }
        zone_codes = zone_codes_cache[zone_id]
        covered = fresh_coverage_codes([username], zone_codes).get(username, set())
        zone['covered_count'] = len(covered)
        zone['zone_codes_count'] = len(zone_codes)
        zone['is_stale'] = len(covered) < len(zone_codes)

    return jsonify({"success": True, **summary})


@bp.get("/freshness")
def friend_freshness():
    """
    État de fraîcheur de toutes les sources de données « amis ».

    Retourne en une seule lecture (sans réseau) les timestamps et compteurs
    clés : dernière synchro du flux, dernière projection de trouvailles, nombre
    de logs stockés, nombre de trouvailles déduites, nombre d'amis, nombre de
    géocaches, etc. Avec des indicateurs ``is_stale`` pour repérer d'un coup
    d'œil si une synchro est nécessaire.
    """
    return jsonify({"success": True, **query_freshness()})


@bp.get("/notifications")
def friend_notifications():
    """
    Notifications de nouvelles trouvailles d'amis depuis la dernière visite.

    Query params : ``min_friends`` (défaut lu depuis les préférences, sinon 1),
    ``limit`` (défaut 50, max 200).

    Les notifications sont désactivées par défaut : le frontend ne consulte
    cette route que si ``geoApp.friends.notifications.enabled`` est vrai.
    """
    from ..utils.preferences import get_value_or_default

    default_min = int(get_value_or_default('geoApp.friends.notifications.minFriends', 1))
    min_friends = request.args.get('min_friends', default=default_min, type=int)
    min_friends = max(1, min(50, min_friends))
    limit = request.args.get('limit', 50, type=int)
    limit = max(1, min(200, limit))

    result = query_notifications(min_friends=min_friends, limit=limit)
    return jsonify({"success": True, **result})


@bp.post("/notifications/seen")
def friend_notifications_seen():
    """Marque toutes les notifications actuelles comme lues."""
    seen_at = mark_notifications_seen()
    return jsonify({"success": True, "last_seen_at": seen_at})


@bp.get("/events")
def friend_events():
    """
    Events (log types 9/10) du flux d'activité des amis.

    Les events sont agrégés par cache, avec la liste des amis qui y participent.
    Triés par date d'event : à venir d'abord (du plus proche au plus lointain),
    puis passés (du plus récent au plus ancien).

    Query params : ``upcoming`` (défaut true), ``past`` (défaut true),
    ``author`` (filtre par ami), ``include_self`` (défaut false),
    ``limit`` (défaut 100, max 200).
    """
    upcoming = request.args.get('upcoming', 'true').lower() not in ('false', '0', 'no')
    past = request.args.get('past', 'true').lower() not in ('false', '0', 'no')
    author = request.args.get('author') or None
    include_self = request.args.get('include_self', 'false').lower() in ('true', '1', 'yes')
    limit = request.args.get('limit', 100, type=int)
    limit = max(1, min(200, limit))

    result = query_events(
        upcoming=upcoming,
        past=past,
        author=author,
        include_self=include_self,
        limit=limit,
    )
    return jsonify({"success": True, **result})




