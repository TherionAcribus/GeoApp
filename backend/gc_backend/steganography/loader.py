"""Choix des octets à analyser pour une image de la galerie (base et réseau).

Ordre de préférence :
1. pour une image geocaching.com servie en version réduite, la version la plus
   grande (spec § 2.5) ;
2. le fichier stocké localement (octets identiques à ceux téléchargés) ;
3. l'URL d'origine.

Une image dérivée ou ajoutée à la main n'existe que sur le disque.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from loguru import logger

from .source import best_original_url

_LOCAL_IMAGE_RE = re.compile(r'/api/geocache-images/(\d+)/(?:content|raw)\b')


class ImageLoadError(Exception):
    """L'image n'a pas pu être lue (message en français, montrable tel quel)."""


@dataclass
class LoadedImage:
    raw: bytes
    image_id: Optional[int]
    source_url: Optional[str]
    """URL d'origine de l'image (celle de la galerie)."""
    origin: str
    """``original`` (version la plus grande), ``stored`` (fichier local) ou ``remote`` (URL d'origine)."""

    @property
    def used_original(self) -> bool:
        return self.origin == 'original'


def local_image_id(url: Optional[str]) -> Optional[int]:
    match = _LOCAL_IMAGE_RE.search(url or '')
    return int(match.group(1)) if match else None


def normalize_remote_url(url: str) -> str:
    url = (url or '').strip()
    if url.startswith('//'):
        return 'https:' + url
    if url.startswith('/'):
        return 'https://www.geocaching.com' + url
    return url


def _download(url: str) -> Optional[bytes]:
    from gc_backend.geocaches.image_storage import download_image

    try:
        content, _content_type, status = download_image(url)
    except Exception as exc:  # noqa: BLE001 - URL refusée, réseau, taille…
        logger.info('[steganography] téléchargement impossible {} : {}', url, exc)
        return None
    if status >= 400 or not content:
        logger.info('[steganography] HTTP {} pour {}', status, url)
        return None
    return content


def _try_original(source_url: Optional[str]) -> Optional[bytes]:
    better = best_original_url(source_url)
    return _download(better) if better else None


def load_gallery_image(image_id: int) -> LoadedImage:
    from gc_backend.blueprints.geocache_images import _safe_resolve_stored_file
    from gc_backend.database import db
    from gc_backend.geocaches.models import GeocacheImage

    image = db.session.get(GeocacheImage, image_id)
    if image is None:
        raise ImageLoadError(f'Image {image_id} introuvable.')
    source_url = image.source_url
    is_local_only = bool(image.parent_image_id) or (source_url or '').startswith('geoapp-upload://')

    if not is_local_only:
        raw = _try_original(source_url)
        if raw:
            return LoadedImage(raw, image.id, source_url, 'original')

    if image.stored and image.stored_path:
        try:
            path = _safe_resolve_stored_file(image.stored_path)
            if path.exists():
                return LoadedImage(path.read_bytes(), image.id, source_url, 'stored')
        except ValueError:
            pass

    if is_local_only:
        raise ImageLoadError("Le fichier local de cette image est introuvable.")

    raw = _download(normalize_remote_url(source_url))
    if not raw:
        raise ImageLoadError("L'image n'a pas pu être téléchargée.")
    return LoadedImage(raw, image.id, source_url, 'remote')


def load_image(*, image_id: Optional[int] = None, url: Optional[str] = None) -> LoadedImage:
    """Charge une image par son identifiant de galerie ou par une URL."""
    if image_id is None:
        image_id = local_image_id(url)
    if image_id is not None:
        return load_gallery_image(image_id)
    if not url:
        raise ImageLoadError('Aucune image indiquée.')
    remote = normalize_remote_url(url)
    raw = _try_original(remote)
    if raw:
        return LoadedImage(raw, None, remote, 'original')
    raw = _download(remote)
    if not raw:
        raise ImageLoadError("L'image n'a pas pu être téléchargée.")
    return LoadedImage(raw, None, remote, 'remote')
