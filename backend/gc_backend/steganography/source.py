"""Choix de la meilleure version d'une image distante et avertissements d'hébergement.

Constat du 2026-12-14 (spec § 2.5) : geocaching.com convertit en JPEG toute
image envoyée sur ses serveurs, y compris les ``.png`` et ``.gif`` (S3
``gs-geo-images`` compris), et sert en plus des versions réduites
(``/cache/large/``, suffixe S3 ``_l``). Retirer le segment de taille donne une
version plus grande, mais déjà recompressée : aucun LSB ni aucune palette n'y
a survécu. Seules les images hébergées ailleurs gardent leurs octets.
"""

from __future__ import annotations

import re
from typing import List, Optional
from urllib.parse import urlsplit, urlunsplit

GEOCACHING_HOSTS = {
    'img.geocaching.com',
    'imgcdn.geocaching.com',
}
GEOCACHING_S3_PREFIX = '/gs-geo-images/'

# /cache/large/X, /cache/log/display/X, /track/thumb/X… → segment de taille à retirer.
_SIZE_SEGMENT_RE = re.compile(r'^(/(?:cache|track)(?:/log)?)/(large|display|thumb|small|medium)/', re.IGNORECASE)
# S3 : <guid>_l.jpg, <guid>_sm.jpg… → <guid>.jpg
_S3_SIZE_SUFFIX_RE = re.compile(r'^(/gs-geo-images/[0-9a-f-]{36})_[a-z]{1,2}(\.[a-z0-9]+)$', re.IGNORECASE)

EXTENSION_FORMATS = {
    '.png': 'PNG',
    '.gif': 'GIF',
    '.bmp': 'BMP',
    '.webp': 'WEBP',
    '.jpg': 'JPEG',
    '.jpeg': 'JPEG',
    '.tif': 'TIFF',
    '.tiff': 'TIFF',
}


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or '').lower()
    except ValueError:
        return ''


def is_geocaching_hosted(url: Optional[str]) -> bool:
    """Image stockée par geocaching.com (donc convertie en JPEG à l'envoi)."""
    if not url:
        return False
    parts = urlsplit(url)
    host = (parts.hostname or '').lower()
    if host in GEOCACHING_HOSTS:
        return True
    return host == 's3.amazonaws.com' and parts.path.startswith(GEOCACHING_S3_PREFIX)


def best_original_url(url: Optional[str]) -> Optional[str]:
    """URL de la plus grande version d'une image geocaching.com, ou ``None``.

    Renvoie ``None`` quand l'URL est déjà la meilleure version connue (ou
    qu'elle n'est pas hébergée par geocaching.com).
    """
    if not url or not is_geocaching_hosted(url):
        return None
    parts = urlsplit(url)
    path = parts.path
    new_path = _SIZE_SEGMENT_RE.sub(r'\1/', path, count=1)
    if new_path == path:
        new_path = _S3_SIZE_SUFFIX_RE.sub(r'\1\2', path, count=1)
    if new_path == path:
        return None
    return urlunsplit((parts.scheme, parts.netloc, new_path, parts.query, parts.fragment))


def is_resized_variant(url: Optional[str]) -> bool:
    return best_original_url(url) is not None


def url_extension_format(url: Optional[str]) -> Optional[str]:
    """Format attendu d'après l'extension de l'URL (``PNG``, ``GIF``…)."""
    if not url:
        return None
    path = urlsplit(url).path.lower()
    for ext, fmt in EXTENSION_FORMATS.items():
        if path.endswith(ext):
            return fmt
    return None


def hosting_warnings(url: Optional[str], actual_format: Optional[str], *, used_original: bool = False) -> List[str]:
    """Avertissements sur la qualité de la source analysée.

    ``url`` est l'URL d'origine de l'image (celle de la galerie) et
    ``actual_format`` le format réellement lu dans les octets.
    """
    warnings: List[str] = []
    if not url:
        return warnings

    expected = url_extension_format(url)
    if expected and actual_format and expected != actual_format and not (expected == 'JPEG' and actual_format == 'MPO'):
        warnings.append(
            f"L'URL annonce un {expected} mais le fichier est un {actual_format} : "
            "l'image a été convertie par son hébergeur, ce que l'auteur y avait caché "
            "dans les pixels n'a pas survécu."
        )

    if is_geocaching_hosted(url):
        warnings.append(
            "Image hébergée par geocaching.com : le site la convertit en JPEG à l'envoi. "
            "Une stéganographie dans les bits faibles ou dans la palette n'a pas pu survivre ; "
            "seul un motif visible dans les bits forts reste possible."
        )
        if is_resized_variant(url) and not used_original:
            warnings.append(
                "La galerie pointe vers une version réduite ; la version la plus grande "
                "n'a pas pu être téléchargée."
            )
    return warnings
