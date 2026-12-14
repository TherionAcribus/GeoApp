"""Routes de la stéganographie des images (spec : documentation/steganographie-spec.md).

Lot 1 : extraction d'un fichier trouvé par l'analyse (archive ajoutée après
la fin de l'image, fichier glissé dans un bloc…). Les routes de l'atelier
(``info``, ``render``, ``pixel``, ``derive``) arrivent au lot 2.
"""

from __future__ import annotations

from flask import Blueprint, Response, jsonify, request

from ..steganography.loader import ImageLoadError, load_gallery_image
from ..steganography.signatures import identify

bp = Blueprint('steganography', __name__)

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
