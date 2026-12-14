"""Pertinence (0-100) des textes trouvés : coordonnées d'abord, puis langue naturelle.

Les imports du backend sont paresseux et tolérants : le moteur reste
utilisable (et testable) même si le scoring ou la détection ne se chargent pas.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

COORDINATES_RELEVANCE = 95


def detect_coordinates(text: str) -> Optional[Dict[str, Any]]:
    """Coordonnées trouvées dans ``text`` (format des autres plugins image), ou ``None``."""
    if not text or not text.strip():
        return None
    try:
        from gc_backend.services.coordinates_detection import detect_gps_coordinates

        detection = detect_gps_coordinates(text[:5000])
    except Exception:  # noqa: BLE001 - la détection ne doit jamais casser l'analyse
        return None
    if not detection or not detection.get('exist'):
        return None
    ddm_lat = detection.get('ddm_lat') or ''
    ddm_lon = detection.get('ddm_lon') or ''
    formatted = detection.get('ddm') or (f'{ddm_lat} {ddm_lon}'.strip())
    return {
        'latitude': ddm_lat,
        'longitude': ddm_lon,
        'formatted': formatted,
        'decimal_latitude': detection.get('decimal_latitude'),
        'decimal_longitude': detection.get('decimal_longitude'),
        'decimalLatitude': detection.get('decimal_latitude'),
        'decimalLongitude': detection.get('decimal_longitude'),
    }


def language_score(text: str) -> float:
    """Ressemblance à une langue naturelle, de 0 à 1 (``score_text_fast``)."""
    try:
        from gc_backend.plugins.scoring.scorer import score_text_fast

        return max(0.0, min(1.0, float(score_text_fast(text[:2000]))))
    except Exception:  # noqa: BLE001
        return 0.0


def text_relevance(text: str, floor: int, ceiling: int) -> Tuple[int, Optional[Dict[str, Any]]]:
    """Pertinence d'un texte trouvé : 95 avec des coordonnées, sinon entre ``floor`` et ``ceiling``."""
    coords = detect_coordinates(text)
    if coords:
        return COORDINATES_RELEVANCE, coords
    return round(floor + (ceiling - floor) * language_score(text)), None
