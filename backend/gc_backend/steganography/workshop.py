"""Ouverture d'une image de la galerie dans l'atelier, avec cache.

La version d'une image est lue en base (chemin stocké, empreinte, URL) sans
rien télécharger : tant qu'elle ne change pas, l'image déjà découpée est
réutilisée, et les rendus PNG aussi.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, Optional, Tuple

from .cache import rendered_pngs, workshop_images
from .loader import ImageLoadError, load_gallery_image
from .transforms import ViewError, ViewParams, WorkshopImage, encode_png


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


def _render_key(image_id: int, version: str, params: ViewParams) -> Tuple[Any, ...]:
    """Clé de cache d'une vue : une comparaison dépend aussi de la version de l'autre image."""
    other_version = image_version(params.other) if params.is_comparison and params.other is not None else None
    return (image_id, version, params.key(), other_version)


def _other_frame(image_id: int, params: ViewParams):
    if not params.is_comparison or params.other is None:
        return None
    if params.other == image_id and params.other_frame == params.frame:
        raise ViewError("Choisissez une autre image, ou une autre frame de celle-ci.")
    other, _ = open_workshop_image(params.other)
    return other.composited(params.other_frame)


def render_view(image_id: int, params: ViewParams):
    """Vue calculée (image Pillow), comparaison comprise."""
    workshop, _ = open_workshop_image(image_id)
    return workshop.render(params, _other_frame(image_id, params))


def render_png(image_id: int, params: ViewParams) -> Tuple[bytes, str, str]:
    """Image de la vue demandée, son ETag et son type MIME.

    La vue « Original » d'une image fixe renvoie le fichier lui-même : le
    réencoder en PNG coûterait jusqu'à plusieurs dizaines de Mo sur une photo.
    """
    workshop, version = open_workshop_image(image_id)
    key = _render_key(image_id, version, params)
    etag = hashlib.sha1(repr(key).encode('utf-8')).hexdigest()
    mimetype = _BROWSER_FORMATS.get(workshop.ctx.format or '')
    if params.t == 'original' and workshop.frame_count == 1 and mimetype:
        return workshop.ctx.raw, etag, mimetype
    png = rendered_pngs.get(key)
    if png is None:
        png = encode_png(workshop.render(params, _other_frame(image_id, params)))
        rendered_pngs.put(key, png)
    return png, etag, 'image/png'


def view_label_for(image_id: int, params: ViewParams) -> str:
    """Intitulé d'une vue ; pour une comparaison, il nomme l'autre image."""
    workshop, _ = open_workshop_image(image_id)
    if not params.is_comparison:
        return workshop.view_label(params)
    from gc_backend.database import db
    from gc_backend.geocaches.models import GeocacheImage

    other = db.session.get(GeocacheImage, params.other)
    title = ((other.title if other is not None else None) or '').strip()
    if params.other == image_id:
        name = 'la frame'
    elif title:
        name = f'« {title} »'
    else:
        name = f"l'image #{params.other}"
    other_workshop, _ = open_workshop_image(params.other)
    if other_workshop.frame_count > 1:
        name += f' {params.other_frame + 1}' if params.other == image_id else f', frame {params.other_frame + 1}'
    if params.t == 'xor':
        return f'XOR avec {name}'
    if params.t == 'diff':
        gain = 'gain automatique' if params.gain is None else f'gain × {params.gain}'
        return f'Différence avec {name} ({gain})'
    opacity = 50 if params.opacity is None else params.opacity
    return f'Superposition de {name} ({opacity} %)'


def comparison_stats_for(image_id: int, other_id: int, frame: int = 0, other_frame: int = 0) -> Dict[str, Any]:
    """Écarts entre deux images (ou deux frames), et ce qu'il faut savoir de l'autre image."""
    from .compare import compare_stats, size_mismatch

    if other_id == image_id and other_frame == frame:
        raise ViewError("Choisissez une autre image, ou une autre frame de celle-ci.")
    workshop, _ = open_workshop_image(image_id)
    other, _ = open_workshop_image(other_id)
    a, b = workshop.composited(frame), other.composited(other_frame)
    described = {
        'id': other_id,
        'format': other.ctx.format,
        'width': b.size[0],
        'height': b.size[1],
        'frame_count': other.frame_count,
        'warnings': list(other.warnings),
    }
    mismatch = size_mismatch(a, b)
    if mismatch:
        return {'same_size': False, 'other': described, 'error': mismatch}
    stats = compare_stats(a, b)
    if 'JPEG' in (workshop.ctx.format, other.ctx.format) and not stats['identical']:
        stats['notes'].append(
            'Au moins une des deux images est un JPEG : la compression crée de petits écarts un peu partout.'
        )
    return {'same_size': True, 'other': described, **stats}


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
    key = _render_key(image_id, image_version(image_id), params)
    return hashlib.sha1(repr(key).encode('utf-8')).hexdigest()


def lsb_extract_for(image_id: int, params):
    """Extraction LSB sur une image ouverte dans l'atelier (``params`` : ``LsbParams``)."""
    from .lsb import extract

    workshop, _ = open_workshop_image(image_id)
    return extract(workshop.frame(params.frame), params)
