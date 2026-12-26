"""
Envoi automatique des coordonnées corrigées vers Geocaching.com.

Piloté par la préférence `geoApp.geocache.autoPushCorrectedCoordinates` :
- `off` (défaut) : rien d'automatique, l'envoi reste manuel ;
- `on-correction` : envoi dès que les coordonnées corrigées sont définies ou modifiées ;
- `on-solved` : envoi quand la cache est marquée résolue.

Un échec (réseau, session expirée) est mémorisé dans `pending_coordinate_push`
et retenté au prochain lancement ou à la prochaine ouverture de la cache —
jamais en silence : l'appelant est informé dans la réponse de l'endpoint.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from ..database import db
from ..geocaches.models import Geocache, PendingCoordinatePush
from ..utils.preferences import get_value_or_default
from .geocaching_auth import get_auth_service
from .geocaching_push_coordinates import GeocachingPushCoordinatesClient

logger = logging.getLogger(__name__)

AUTO_PUSH_PREF_KEY = 'geoApp.geocache.autoPushCorrectedCoordinates'

# Déclencheurs reconnus : 'correction' (coordonnées définies/modifiées),
# 'solved' (passage du statut à résolue).
_TRIGGERS_BY_MODE = {
    'on-correction': {'correction'},
    'on-solved': {'solved'},
}


def auto_push_mode() -> str:
    return get_value_or_default(AUTO_PUSH_PREF_KEY, 'off') or 'off'


def _push(geocache: Geocache) -> dict:
    """Tente l'envoi des coordonnées corrigées actuelles. Renvoie l'outcome."""
    if not geocache.gc_code:
        return {'attempted': False, 'reason': 'gc_code manquant'}
    if not geocache.is_corrected or geocache.latitude is None or geocache.longitude is None:
        return {'attempted': False, 'reason': 'pas de coordonnées corrigées'}

    auth_service = get_auth_service()
    if not auth_service.is_logged_in():
        return _record_failure(geocache, 'Non connecté à Geocaching.com')

    client = GeocachingPushCoordinatesClient()
    result = client.push_corrected_coordinates(
        gc_code=geocache.gc_code,
        latitude=geocache.latitude,
        longitude=geocache.longitude,
    )
    if result.get('ok'):
        clear_pending_push(geocache.id)
        return {'attempted': True, 'ok': True}

    error_msg = result.get('error') or result.get('body') or 'Erreur inconnue'
    return _record_failure(geocache, str(error_msg))


def _record_failure(geocache: Geocache, error: str) -> dict:
    """Mémorise l'échec pour retry ultérieur (upsert : une ligne par cache)."""
    pending = PendingCoordinatePush.query.filter_by(geocache_id=geocache.id).first()
    now = datetime.now(timezone.utc)
    if pending is None:
        pending = PendingCoordinatePush(geocache_id=geocache.id, gc_code=geocache.gc_code, attempts=0, created_at=now)
        db.session.add(pending)
    pending.gc_code = geocache.gc_code
    pending.latitude = geocache.latitude
    pending.longitude = geocache.longitude
    pending.coordinates_raw = geocache.coordinates_raw
    pending.last_error = error
    pending.attempts = (pending.attempts or 0) + 1
    pending.last_attempt_at = now
    db.session.commit()
    logger.warning("Push auto des coordonnées en échec pour %s, mémorisé pour retry: %s", geocache.gc_code, error)
    return {'attempted': True, 'ok': False, 'error': error, 'will_retry': True}


def clear_pending_push(geocache_id: int) -> None:
    pending = PendingCoordinatePush.query.filter_by(geocache_id=geocache_id).first()
    if pending is not None:
        db.session.delete(pending)
        db.session.commit()


def maybe_auto_push(geocache: Geocache, trigger: str) -> dict | None:
    """Envoie si la préférence couvre ce déclencheur. None sinon — l'appelant
    inclut le résultat dans sa réponse quand ce n'est pas None."""
    mode = auto_push_mode()
    if trigger not in _TRIGGERS_BY_MODE.get(mode, set()):
        return None
    outcome = _push(geocache)
    if outcome.get('attempted'):
        outcome['mode'] = mode
        outcome['trigger'] = trigger
    return outcome


def retry_pending_pushes(geocache_id: int | None = None) -> list[dict]:
    """Retente les envois en attente — tous, ou celui d'une seule cache.

    Les coordonnées retentées sont celles **actuelles** de la cache (pas le
    snapshot mémorisé) : si l'utilisateur a corrigé entre-temps, c'est la
    version à jour qui doit partir — et si la cache n'a plus de coordonnées
    corrigées (reset), la demande en attente est abandonnée.
    """
    query = PendingCoordinatePush.query
    if geocache_id is not None:
        query = query.filter_by(geocache_id=geocache_id)
    pendings = query.all()
    outcomes: list[dict] = []

    auth_service = get_auth_service()
    if not auth_service.is_logged_in():
        for pending in pendings:
            outcomes.append({'geocache_id': pending.geocache_id, 'gc_code': pending.gc_code, 'ok': False, 'error': 'Non connecté à Geocaching.com'})
        return outcomes

    for pending in pendings:
        geocache = db.session.get(Geocache, pending.geocache_id)
        if geocache is None or not geocache.is_corrected or geocache.latitude is None or geocache.longitude is None:
            # Plus rien à envoyer (cache supprimée ou coords réinitialisées) : la demande n'a plus de sens.
            db.session.delete(pending)
            db.session.commit()
            outcomes.append({'geocache_id': pending.geocache_id, 'gc_code': pending.gc_code, 'ok': True, 'dropped': True})
            continue

        client = GeocachingPushCoordinatesClient()
        result = client.push_corrected_coordinates(
            gc_code=geocache.gc_code,
            latitude=geocache.latitude,
            longitude=geocache.longitude,
        )
        if result.get('ok'):
            db.session.delete(pending)
            db.session.commit()
            outcomes.append({'geocache_id': geocache.id, 'gc_code': geocache.gc_code, 'ok': True})
        else:
            error_msg = result.get('error') or result.get('body') or 'Erreur inconnue'
            pending.last_error = str(error_msg)
            pending.attempts = (pending.attempts or 0) + 1
            pending.last_attempt_at = datetime.now(timezone.utc)
            db.session.commit()
            outcomes.append({'geocache_id': geocache.id, 'gc_code': geocache.gc_code, 'ok': False, 'error': str(error_msg)})
    return outcomes


def pending_push_for(geocache_id: int) -> dict | None:
    pending = PendingCoordinatePush.query.filter_by(geocache_id=geocache_id).first()
    return pending.to_dict() if pending else None
