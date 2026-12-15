"""Routes de la stéganographie des images (spec : documentation/steganographie-spec.md).

- Lot 1 : ``carve``, extraction d'un fichier trouvé par l'analyse.
- Lot 2 : atelier — ``info``, ``render``, ``pixel``, ``derive``.
- Lot 3 : ``colors`` (inventaire des couleurs et de la palette) ; nouvelles vues de ``render``.
- Lot 4 : ``extract`` (extraction LSB paramétrable, préréglages).
- Lot 6 : ``compare`` (écarts entre deux images) ; vues ``xor``, ``diff``, ``overlay`` de ``render``.
"""

from __future__ import annotations

from flask import Blueprint, Response, jsonify, request
from loguru import logger

from ..database import db
from ..steganography.loader import ImageLoadError, load_gallery_image
from ..steganography.signatures import identify
from ..steganography.transforms import ViewError, encode_png, parse_view_params
from ..steganography.workshop import (
    color_report_for,
    comparison_stats_for,
    lsb_extract_for,
    open_workshop_image,
    render_etag,
    render_png,
    render_view,
    view_label_for,
)

bp = Blueprint('steganography', __name__)


def _workshop_error(exc: Exception):
    if isinstance(exc, ImageLoadError):
        return jsonify({'error': str(exc)}), 404
    if isinstance(exc, ViewError):
        return jsonify({'error': str(exc)}), 400
    logger.error('[steganography] erreur atelier : {}', exc)
    return jsonify({'error': f'Erreur de l\'atelier : {exc}'}), 500


@bp.get('/api/geocache-images/<int:image_id>/steg/info')
def workshop_info(image_id: int):
    """Format, canaux, suite des vues et avertissements d'une image."""
    try:
        frame = int(request.args.get('frame') or 0)
        workshop, version = open_workshop_image(image_id)
        info = workshop.info(frame)
    except ValueError as exc:
        if isinstance(exc, (ImageLoadError, ViewError)):
            return _workshop_error(exc)
        return jsonify({'error': 'Paramètre frame invalide'}), 400
    except Exception as exc:  # noqa: BLE001
        return _workshop_error(exc)
    return jsonify({'image_id': image_id, 'version': version, 'frame': frame, **info})


@bp.get('/api/geocache-images/<int:image_id>/steg/render')
def workshop_render(image_id: int):
    """PNG d'une vue : ``t`` (transformation), ``c`` (canal), ``bit``, ``frame``."""
    try:
        params = parse_view_params(request.args)
        etag = render_etag(image_id, params)
        if request.if_none_match.contains(etag):
            return Response(status=304, headers={'ETag': f'"{etag}"', 'Cache-Control': 'private, no-cache'})
        content, etag, mimetype = render_png(image_id, params)
    except Exception as exc:  # noqa: BLE001
        return _workshop_error(exc)
    return Response(content, mimetype=mimetype, headers={'ETag': f'"{etag}"', 'Cache-Control': 'private, no-cache'})


@bp.get('/api/geocache-images/<int:image_id>/steg/pixel')
def workshop_pixel(image_id: int):
    """Valeurs natives d'un pixel (indice de palette, composantes en binaire)."""
    try:
        x = int(request.args.get('x', ''))
        y = int(request.args.get('y', ''))
        frame = int(request.args.get('frame') or 0)
    except ValueError:
        return jsonify({'error': 'Paramètres x/y/frame invalides'}), 400
    try:
        workshop, _ = open_workshop_image(image_id)
        return jsonify(workshop.pixel(x, y, frame))
    except Exception as exc:  # noqa: BLE001
        return _workshop_error(exc)


@bp.get('/api/geocache-images/<int:image_id>/steg/colors')
def workshop_colors(image_id: int):
    """Inventaire des couleurs : liste, couleurs rares ou presque identiques, palette, histogrammes."""
    try:
        frame = int(request.args.get('frame') or 0)
    except ValueError:
        return jsonify({'error': 'Paramètre frame invalide'}), 400
    try:
        return jsonify(color_report_for(image_id, frame))
    except Exception as exc:  # noqa: BLE001
        return _workshop_error(exc)


@bp.get('/api/geocache-images/<int:image_id>/steg/compare')
def workshop_compare(image_id: int):
    """Écarts avec une autre image de la galerie (``other``), ou une autre frame (``other_frame``).

    Si les tailles diffèrent, ``same_size`` vaut ``false`` et ``error`` l'explique :
    la réponse décrit quand même l'autre image (nombre de frames…).
    """
    try:
        other = int(request.args.get('other', ''))
        frame = int(request.args.get('frame') or 0)
        other_frame = int(request.args.get('other_frame') or 0)
    except ValueError:
        return jsonify({'error': 'Paramètres other/frame/other_frame invalides'}), 400
    try:
        return jsonify(comparison_stats_for(image_id, other, frame, other_frame))
    except Exception as exc:  # noqa: BLE001
        return _workshop_error(exc)


@bp.post('/api/geocache-images/<int:image_id>/steg/extract')
def workshop_extract(image_id: int):
    """Extraction LSB (corps JSON : ``preset`` et paramètres du § 7 de la spec).

    ``download: true`` renvoie le flux complet en pièce jointe (16 Mo au plus) ;
    sinon un résumé : texte (4 Ko), vidage hexadécimal, type de fichier, coordonnées.
    """
    from ..steganography.lsb import MAX_DOWNLOAD_BYTES, LsbError, parse_lsb_params, summarize

    payload = request.get_json(silent=True) or {}
    download = bool(payload.get('download'))
    try:
        if download:
            payload = {**payload, 'max_bytes': MAX_DOWNLOAD_BYTES}
        params = parse_lsb_params(payload)
        result = lsb_extract_for(image_id, params)
    except LsbError as exc:
        return jsonify({'error': str(exc)}), 400
    except Exception as exc:  # noqa: BLE001
        return _workshop_error(exc)

    if download:
        extension = _EXTENSIONS.get(result.file_type or '', 'txt' if result.text else 'bin')
        content = result.text.encode('utf-8') if params.text == 'stylesuxx' and result.text else result.data
        return Response(content, mimetype='application/octet-stream', headers={
            'Content-Disposition': f'attachment; filename="image-{image_id}-lsb.{extension}"',
        })
    return jsonify(summarize(result))


@bp.post('/api/geocache-images/<int:image_id>/steg/derive')
def workshop_derive(image_id: int):
    """Enregistre la vue demandée comme image dérivée (corps JSON : mêmes paramètres que ``render``)."""
    from ..blueprints.geocache_images import _next_derivation_type
    from ..geocaches.image_storage import write_image_file
    from ..geocaches.models import GeocacheImage

    payload = request.get_json(silent=True) or {}
    try:
        params = parse_view_params(payload)
        workshop, _ = open_workshop_image(image_id)
        png = encode_png(render_view(image_id, params))
        label = view_label_for(image_id, params)
    except Exception as exc:  # noqa: BLE001
        return _workshop_error(exc)

    source = db.session.get(GeocacheImage, image_id)
    if workshop.frame_count > 1:
        label += f' — frame {params.frame + 1}'
    base_title = (source.title or '').strip() or f'Image #{source.id}'
    try:
        derived = GeocacheImage(
            geocache_id=source.geocache_id,
            source_url=source.source_url,
            parent_image_id=source.id,
            derivation_type=_next_derivation_type(source, source.id, 'steg'),
            image_type=source.image_type,
            title=f'{base_title} — {label}',
            note=f'Atelier stégano : {label}',
            stored=False,
        )
        db.session.add(derived)
        db.session.flush()
        stored_path, mime_type, byte_size, sha256 = write_image_file(
            geocache_id=derived.geocache_id,
            image_id=derived.id,
            content=png,
            content_type='image/png',
            source_url=source.source_url,
        )
        derived.stored = True
        derived.stored_path = stored_path
        derived.mime_type = mime_type
        derived.byte_size = byte_size
        derived.sha256 = sha256
        db.session.commit()
    except Exception as exc:  # noqa: BLE001
        db.session.rollback()
        logger.error('[steganography] dérivée impossible pour {} : {}', image_id, exc)
        return jsonify({'error': f'Image dérivée impossible : {exc}'}), 500
    return jsonify(derived.to_dict()), 201

_EXTENSIONS = {
    'zip': 'zip', 'rar': 'rar', '7z': '7z', 'gzip': 'gz', 'bzip2': 'bz2', 'pdf': 'pdf',
    'png': 'png', 'jpeg': 'jpg', 'gif': 'gif', 'bmp': 'bmp', 'webp': 'webp', 'wav': 'wav',
    'avi': 'avi', 'mp3': 'mp3', 'ogg': 'ogg', 'flac': 'flac', 'mp4': 'mp4', 'sqlite': 'sqlite',
    'tar': 'tar', 'elf': 'elf', 'xml': 'xml', 'html': 'html',
}


def _int_arg(name: str) -> int | None:
    raw = request.args.get(name)
    if raw in (None, ''):
        return None
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f'Paramètre {name} invalide')


@bp.get('/api/geocache-images/<int:image_id>/steg/carve')
def carve_image_bytes(image_id: int):
    """Renvoie ``length`` octets à partir de ``offset`` (jusqu'à la fin si ``length`` est absent).

    Les octets viennent de la même source que l'analyse (version la plus
    grande pour geocaching.com, sinon le fichier stocké).
    """
    try:
        offset = _int_arg('offset')
        length = _int_arg('length')
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    if offset is None or offset < 0 or (length is not None and length <= 0):
        return jsonify({'error': 'Paramètres offset/length invalides'}), 400

    try:
        loaded = load_gallery_image(image_id)
    except ImageLoadError as exc:
        return jsonify({'error': str(exc)}), 404

    raw = loaded.raw
    if offset >= len(raw):
        return jsonify({'error': 'offset au-delà de la fin du fichier'}), 400
    end = len(raw) if length is None else min(len(raw), offset + length)
    data = raw[offset:end]
    file_type = identify(data)
    extension = _EXTENSIONS.get(file_type or '', 'bin')
    filename = f'image-{image_id}-octet-{offset}.{extension}'
    return Response(
        data,
        mimetype='application/octet-stream',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )
