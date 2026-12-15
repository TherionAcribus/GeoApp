"""Ouverture d'une image de la galerie dans l'atelier, avec cache.

La version d'une image est lue en base (chemin stocké, empreinte, URL) sans
rien télécharger : tant qu'elle ne change pas, l'image déjà découpée est
réutilisée, et les rendus PNG aussi.
"""

from __future__ import annotations

import hashlib
from typing import Tuple

from .cache import rendered_pngs, workshop_images
from .loader import ImageLoadError, load_gallery_image
from .transforms import ViewParams, WorkshopImage, encode_png


def image_version(image_id: int) -> str:
    from gc_backend.database import db
    from gc_backend.geocaches.models import GeocacheImage

    image = db.session.get(GeocacheImage, image_id)
    if image is None:
        raise ImageLoadError(f'Image {image_id} introuvable.')
    parts = (image.sha256 or '', image.stored_path or '', image.source_url or '')
    return hashlib.sha1('|'.join(parts).encode('utf-8')).hexdigest()[:16]


def open_workshop_image(image_id: int) -> Tuple[WorkshopImage, str]:
    """L'image découpée pour l'atelier et sa version (pour les clés de cache et l'ETag)."""
    version = image_version(image_id)
    key = (image_id, version)
    cached = workshop_images.get(key)
    if cached is not None:
        return cached, version
    loaded = load_gallery_image(image_id)
    workshop = WorkshopImage(loaded.raw, source_url=loaded.source_url, used_original=loaded.used_original)
    workshop_images.put(key, workshop)
    return workshop, version


# Formats que le navigateur affiche fidèlement tels quels (image fixe).
_BROWSER_FORMATS = {'JPEG': 'image/jpeg', 'PNG': 'image/png', 'GIF': 'image/gif', 'WEBP': 'image/webp', 'BMP': 'image/bmp'}


def render_png(image_id: int, params: ViewParams) -> Tuple[bytes, str, str]:
    """Image de la vue demandée, son ETag et son type MIME.

    La vue « Original » d'une image fixe renvoie le fichier lui-même : le
    réencoder en PNG coûterait jusqu'à plusieurs dizaines de Mo sur une photo.
    """
    workshop, version = open_workshop_image(image_id)
    key = (image_id, version, params.key())
    etag = hashlib.sha1(repr(key).encode('utf-8')).hexdigest()
    mimetype = _BROWSER_FORMATS.get(workshop.ctx.format or '')
    if params.t == 'original' and workshop.frame_count == 1 and mimetype:
        return workshop.ctx.raw, etag, mimetype
    png = rendered_pngs.get(key)
    if png is None:
        png = encode_png(workshop.render(params))
        rendered_pngs.put(key, png)
    return png, etag, 'image/png'


def color_report_for(image_id: int, frame: int = 0) -> dict:
    """Inventaire des couleurs d'une frame (calculé une fois par image ouverte)."""
    from .colors import color_report

    workshop, _ = open_workshop_image(image_id)
    report = workshop.color_reports.get(frame)
    if report is None:
        report = color_report(workshop.frame(frame), lossy=workshop.ctx.format == 'JPEG')
        workshop.color_reports[frame] = report
    return report


def render_etag(image_id: int, params: ViewParams) -> str:
    """ETag d'une vue sans la calculer (réponse 304 rapide)."""
    key = (image_id, image_version(image_id), params.key())
    return hashlib.sha1(repr(key).encode('utf-8')).hexdigest()


def lsb_extract_for(image_id: int, params):
    """Extraction LSB sur une image ouverte dans l'atelier (``params`` : ``LsbParams``)."""
    from .lsb import extract

    workshop, _ = open_workshop_image(image_id)
    return extract(workshop.frame(params.frame), params)
