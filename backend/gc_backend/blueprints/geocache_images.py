"""Blueprint REST dédié à la gestion des images de géocaches (métadonnées + stockage local optionnel)."""

from __future__ import annotations

import io
import json
import logging
import uuid
from pathlib import Path
from typing import Any, Dict

from flask import Blueprint, Response, jsonify, request, send_file
from PIL import Image
from werkzeug.utils import secure_filename

from ..database import db
from ..geocaches.image_storage import (
    download_image,
    get_images_root_dir,
    remove_geocache_dir,
    write_image_file,
)
from ..geocaches.image_sync import ensure_images_v2_for_geocache
from ..geocaches.models import Geocache, GeocacheImage


bp = Blueprint('geocache_images', __name__)
logger = logging.getLogger(__name__)

_MAX_RENDERED_FILE_BYTES = 10 * 1024 * 1024
_MAX_EDITOR_STATE_BYTES = 1024 * 1024
_ALLOWED_RENDERED_MIME_TYPES = {
    'image/png',
    'image/jpeg',
    'image/jpg',
    'image/webp',
    'image/gif',
}


def _get_root_image(image: GeocacheImage) -> GeocacheImage:
    current = image
    visited = set()
    while current.parent_image_id:
        if current.id in visited:
            break
        visited.add(current.id)
        parent = db.session.get(GeocacheImage, current.parent_image_id)
        if not parent:
            break
        current = parent
    return current


def _next_derivation_type(source: GeocacheImage, parent_image_id: int, base: str) -> str:
    existing_types = (
        db.session.query(GeocacheImage.derivation_type)
        .filter_by(
            geocache_id=source.geocache_id,
            source_url=source.source_url,
            parent_image_id=parent_image_id,
        )
        .all()
    )
    used = {row[0] for row in existing_types if row and row[0]}
    if base not in used:
        return base

    max_suffix = 1
    for derivation_type in used:
        if not derivation_type.startswith(base):
            continue
        suffix = derivation_type[len(base):]
        if not suffix:
            max_suffix = max(max_suffix, 1)
            continue
        if suffix.isdigit():
            max_suffix = max(max_suffix, int(suffix))

    candidate = f"{base}{max_suffix + 1}"
    if len(candidate) > 20:
        return base
    return candidate


def _safe_resolve_stored_file(stored_path: str) -> Path:
    root = get_images_root_dir().resolve()
    full_path = (root / stored_path).resolve()
    if root not in full_path.parents and root != full_path:
        raise ValueError('Invalid stored path')
    return full_path


def _is_uploaded_source(source_url: str | None) -> bool:
    return (source_url or '').startswith('geoapp-upload://')


def _is_http_source(source_url: str | None) -> bool:
    return (source_url or '').lower().startswith(('http://', 'https://'))


def _can_download_source(image: GeocacheImage) -> bool:
    """Only original remote listing images can be downloaded/re-downloaded."""
    return not image.parent_image_id and _is_http_source(image.source_url)


def _can_delete_image(image: GeocacheImage) -> bool:
    """Uploaded roots and all derived images are user-managed and deletable."""
    root = _get_root_image(image)
    return bool(image.parent_image_id) or _is_uploaded_source(root.source_url)


def _parse_requested_image_ids() -> set[int] | None:
    payload = request.get_json(silent=True) if request.is_json else None
    if not isinstance(payload, dict) or 'image_ids' not in payload:
        return None

    raw_ids = payload.get('image_ids')
    if raw_ids is None:
        return None
    if not isinstance(raw_ids, list):
        raise ValueError('image_ids must be a list')

    ids: set[int] = set()
    for value in raw_ids:
        try:
            ids.add(int(value))
        except (TypeError, ValueError):
            raise ValueError('image_ids must contain integers') from None
    return ids


@bp.get('/api/geocaches/<int:geocache_id>/images')
def list_geocache_images(geocache_id: int):
    geocache = db.session.get(Geocache, geocache_id)
    if not geocache:
        return jsonify({'error': 'Geocache not found'}), 404

    ensure_images_v2_for_geocache(geocache)
    db.session.commit()

    images = GeocacheImage.query.filter_by(geocache_id=geocache_id).order_by(GeocacheImage.id.asc()).all()
    return jsonify([img.to_dict() for img in images])


@bp.patch('/api/geocache-images/<int:image_id>')
def patch_geocache_image(image_id: int):
    image = db.session.get(GeocacheImage, image_id)
    if not image:
        return jsonify({'error': 'Image not found'}), 404

    payload = request.get_json(silent=True) or {}

    allowed: Dict[str, Any] = {
        'title': str,
        'note': str,
        'tags': list,
        'detected_features': dict,
        'qr_payload': str,
        'ocr_text': str,
        'ocr_language': str,
        'image_type': str,
    }

    _VALID_IMAGE_TYPES = {'listing', 'owner', 'spoiler'}

    for key, expected in allowed.items():
        if key not in payload:
            continue
        value = payload.get(key)
        if value is None:
            setattr(image, key, None)
            continue
        if expected is list and not isinstance(value, list):
            return jsonify({'error': f'Invalid type for {key}'}), 400
        if expected is dict and not isinstance(value, dict):
            return jsonify({'error': f'Invalid type for {key}'}), 400
        if expected is str and not isinstance(value, str):
            return jsonify({'error': f'Invalid type for {key}'}), 400
        if key == 'image_type' and value not in _VALID_IMAGE_TYPES:
            return jsonify({'error': f'image_type must be one of: {", ".join(sorted(_VALID_IMAGE_TYPES))}'}), 400
        setattr(image, key, value)

    db.session.commit()
    return jsonify(image.to_dict())


@bp.get('/api/geocache-images/<int:image_id>/editor-state')
def get_geocache_image_editor_state(image_id: int):
    image = db.session.get(GeocacheImage, image_id)
    if not image:
        return jsonify({'error': 'Image not found'}), 404

    return jsonify({'editor_state_json': image.editor_state_json})


def _get_uploaded_rendered_file():
    uploaded = request.files.get('rendered_file')
    if not uploaded:
        return None, jsonify({'error': 'rendered_file is required'}), 400

    content = uploaded.read(_MAX_RENDERED_FILE_BYTES + 1)
    if not content:
        return None, jsonify({'error': 'rendered_file is empty'}), 400
    if len(content) > _MAX_RENDERED_FILE_BYTES:
        return None, jsonify({'error': 'rendered_file is too large'}), 413

    content_type = (uploaded.mimetype or request.form.get('mime_type') or '').split(';')[0].strip().lower()
    if content_type not in _ALLOWED_RENDERED_MIME_TYPES:
        return None, jsonify({'error': 'Unsupported mime type'}), 400

    is_png = content.startswith(b'\x89PNG\r\n\x1a\n')
    is_jpeg = content.startswith(b'\xff\xd8')
    is_webp = content.startswith(b'RIFF') and len(content) > 12 and content[8:12] == b'WEBP'
    if content_type == 'image/png' and not is_png:
        return None, jsonify({'error': 'Invalid PNG file'}), 400
    if content_type in {'image/jpeg', 'image/jpg'} and not is_jpeg:
        return None, jsonify({'error': 'Invalid JPEG file'}), 400
    if content_type == 'image/webp' and not is_webp:
        return None, jsonify({'error': 'Invalid WEBP file'}), 400

    return (content, content_type), None, None


def _get_uploaded_image_file():
    uploaded = request.files.get('image_file')
    if not uploaded:
        return None, jsonify({'error': 'image_file is required'}), 400

    content = uploaded.read(_MAX_RENDERED_FILE_BYTES + 1)
    if not content:
        return None, jsonify({'error': 'image_file is empty'}), 400
    if len(content) > _MAX_RENDERED_FILE_BYTES:
        return None, jsonify({'error': 'image_file is too large'}), 413

    content_type = (uploaded.mimetype or request.form.get('mime_type') or '').split(';')[0].strip().lower()
    if content_type not in _ALLOWED_RENDERED_MIME_TYPES:
        return None, jsonify({'error': 'Unsupported mime type'}), 400

    is_png = content.startswith(b'\x89PNG\r\n\x1a\n')
    is_jpeg = content.startswith(b'\xff\xd8')
    is_webp = content.startswith(b'RIFF') and len(content) > 12 and content[8:12] == b'WEBP'
    is_gif = content.startswith(b'GIF87a') or content.startswith(b'GIF89a')
    if content_type == 'image/png' and not is_png:
        return None, jsonify({'error': 'Invalid PNG file'}), 400
    if content_type in {'image/jpeg', 'image/jpg'} and not is_jpeg:
        return None, jsonify({'error': 'Invalid JPEG file'}), 400
    if content_type == 'image/webp' and not is_webp:
        return None, jsonify({'error': 'Invalid WEBP file'}), 400
    if content_type == 'image/gif' and not is_gif:
        return None, jsonify({'error': 'Invalid GIF file'}), 400

    filename = secure_filename(uploaded.filename or '')
    return (content, content_type, filename), None, None


@bp.post('/api/geocache-images/<int:source_image_id>/edits')
def create_geocache_image_edit(source_image_id: int):
    source = db.session.get(GeocacheImage, source_image_id)
    if not source:
        return jsonify({'error': 'Image not found'}), 404

    root = _get_root_image(source)

    existing = GeocacheImage.query.filter_by(parent_image_id=root.id, derivation_type='edited').first()
    if existing is not None:
        return jsonify({'error': 'Edited image already exists', 'existing_image_id': existing.id}), 409

    upload, error_response, status_code = _get_uploaded_rendered_file()
    if error_response is not None:
        return error_response, status_code

    editor_state_json = request.form.get('editor_state_json')
    if editor_state_json is not None:
        if len(editor_state_json.encode('utf-8')) > _MAX_EDITOR_STATE_BYTES:
            return jsonify({'error': 'editor_state_json is too large'}), 413
        try:
            json.loads(editor_state_json)
        except json.JSONDecodeError:
            return jsonify({'error': 'editor_state_json must be valid JSON'}), 400
    title = request.form.get('title')

    content, content_type = upload

    derived = GeocacheImage(
        geocache_id=root.geocache_id,
        source_url=root.source_url,
        parent_image_id=root.id,
        derivation_type='edited',
        title=title,
        editor_state_json=editor_state_json,
        stored=False,
    )

    try:
        db.session.add(derived)
        db.session.flush()

        stored_path, mime_type, byte_size, sha256 = write_image_file(
            geocache_id=derived.geocache_id,
            image_id=derived.id,
            content=content,
            content_type=content_type,
            source_url=root.source_url,
        )

        derived.stored = True
        derived.stored_path = stored_path
        derived.mime_type = mime_type
        derived.byte_size = byte_size
        derived.sha256 = sha256

        db.session.commit()
        return jsonify(derived.to_dict())
    except Exception as exc:
        logger.error('Failed to create edit for image %s: %s', source_image_id, exc, exc_info=True)
        db.session.rollback()
        return jsonify({'error': 'Failed to create edited image'}), 500


@bp.post('/api/geocaches/<int:geocache_id>/images/upload')
def upload_geocache_image(geocache_id: int):
    geocache = db.session.get(Geocache, geocache_id)
    if not geocache:
        return jsonify({'error': 'Geocache not found'}), 404

    upload, error_response, status_code = _get_uploaded_image_file()
    if error_response is not None:
        return error_response, status_code

    title = request.form.get('title')
    note = request.form.get('note')

    content, content_type, filename = upload
    filename_part = filename or 'upload'
    pending_source_url = f'geoapp-upload://{geocache_id}/pending/{uuid.uuid4().hex}/{filename_part}'

    image = GeocacheImage(
        geocache_id=geocache_id,
        source_url=pending_source_url,
        derivation_type='manual',
        title=title,
        note=note,
        stored=False,
    )

    try:
        db.session.add(image)
        db.session.flush()

        image.source_url = f'geoapp-upload://{geocache_id}/{image.id}/{filename_part}'

        stored_path, mime_type, byte_size, sha256 = write_image_file(
            geocache_id=image.geocache_id,
            image_id=image.id,
            content=content,
            content_type=content_type,
            source_url=image.source_url,
        )

        image.stored = True
        image.stored_path = stored_path
        image.mime_type = mime_type
        image.byte_size = byte_size
        image.sha256 = sha256

        db.session.commit()
        return jsonify(image.to_dict())
    except Exception as exc:
        logger.error('Failed to upload image for geocache %s: %s', geocache_id, exc, exc_info=True)
        db.session.rollback()
        return jsonify({'error': 'Failed to upload image'}), 500


@bp.post('/api/geocache-images/<int:source_image_id>/snippets/new')
def create_geocache_image_snippet_new(source_image_id: int):
    source = db.session.get(GeocacheImage, source_image_id)
    if not source:
        return jsonify({'error': 'Image not found'}), 404

    derivation_type = _next_derivation_type(source, source.id, 'snippet')

    upload, error_response, status_code = _get_uploaded_rendered_file()
    if error_response is not None:
        return error_response, status_code

    title = request.form.get('title')

    crop_rect_json = request.form.get('crop_rect_json')
    crop_rect = None
    if crop_rect_json is not None:
        if len(crop_rect_json.encode('utf-8')) > 16 * 1024:
            return jsonify({'error': 'crop_rect_json is too large'}), 413
        try:
            crop_rect = json.loads(crop_rect_json)
        except json.JSONDecodeError:
            return jsonify({'error': 'crop_rect_json must be valid JSON'}), 400
        if crop_rect is not None and not isinstance(crop_rect, dict):
            return jsonify({'error': 'crop_rect_json must be an object'}), 400

    content, content_type = upload

    derived = GeocacheImage(
        geocache_id=source.geocache_id,
        source_url=source.source_url,
        parent_image_id=source.id,
        derivation_type=derivation_type,
        title=title,
        crop_rect=crop_rect,
        stored=False,
    )

    try:
        db.session.add(derived)
        db.session.flush()

        stored_path, mime_type, byte_size, sha256 = write_image_file(
            geocache_id=derived.geocache_id,
            image_id=derived.id,
            content=content,
            content_type=content_type,
            source_url=source.source_url,
        )

        derived.stored = True
        derived.stored_path = stored_path
        derived.mime_type = mime_type
        derived.byte_size = byte_size
        derived.sha256 = sha256

        db.session.commit()
        return jsonify(derived.to_dict())
    except Exception as exc:
        logger.error('Failed to create snippet (new) for image %s: %s', source_image_id, exc, exc_info=True)
        db.session.rollback()
        return jsonify({'error': 'Failed to create snippet image'}), 500


@bp.post('/api/geocache-images/<int:source_image_id>/edits/new')
def create_geocache_image_edit_new(source_image_id: int):
    source = db.session.get(GeocacheImage, source_image_id)
    if not source:
        return jsonify({'error': 'Image not found'}), 404

    root = _get_root_image(source)
    derivation_type = _next_derivation_type(root, root.id, 'edited')

    upload, error_response, status_code = _get_uploaded_rendered_file()
    if error_response is not None:
        return error_response, status_code

    editor_state_json = request.form.get('editor_state_json')
    if editor_state_json is not None:
        if len(editor_state_json.encode('utf-8')) > _MAX_EDITOR_STATE_BYTES:
            return jsonify({'error': 'editor_state_json is too large'}), 413
        try:
            json.loads(editor_state_json)
        except json.JSONDecodeError:
            return jsonify({'error': 'editor_state_json must be valid JSON'}), 400
    title = request.form.get('title')

    content, content_type = upload

    derived = GeocacheImage(
        geocache_id=root.geocache_id,
        source_url=root.source_url,
        parent_image_id=root.id,
        derivation_type=derivation_type,
        title=title,
        editor_state_json=editor_state_json,
        stored=False,
    )

    try:
        db.session.add(derived)
        db.session.flush()

        stored_path, mime_type, byte_size, sha256 = write_image_file(
            geocache_id=derived.geocache_id,
            image_id=derived.id,
            content=content,
            content_type=content_type,
            source_url=root.source_url,
        )

        derived.stored = True
        derived.stored_path = stored_path
        derived.mime_type = mime_type
        derived.byte_size = byte_size
        derived.sha256 = sha256

        db.session.commit()
        return jsonify(derived.to_dict())
    except Exception as exc:
        logger.error('Failed to create edit (new) for image %s: %s', source_image_id, exc, exc_info=True)
        db.session.rollback()
        return jsonify({'error': 'Failed to create edited image'}), 500


@bp.put('/api/geocache-images/<int:image_id>/edits')
def update_geocache_image_edit(image_id: int):
    image = db.session.get(GeocacheImage, image_id)
    if not image:
        return jsonify({'error': 'Image not found'}), 404

    if not image.parent_image_id:
        return jsonify({'error': 'Only derived images can be overwritten'}), 400

    if not image.derivation_type or not image.derivation_type.startswith('edited'):
        return jsonify({'error': 'Only edited derived images can be overwritten'}), 400

    upload, error_response, status_code = _get_uploaded_rendered_file()
    if error_response is not None:
        return error_response, status_code

    editor_state_json = request.form.get('editor_state_json')
    if editor_state_json is not None:
        if len(editor_state_json.encode('utf-8')) > _MAX_EDITOR_STATE_BYTES:
            return jsonify({'error': 'editor_state_json is too large'}), 413
        try:
            json.loads(editor_state_json)
        except json.JSONDecodeError:
            return jsonify({'error': 'editor_state_json must be valid JSON'}), 400
    title = request.form.get('title')

    content, content_type = upload

    try:
        stored_path, mime_type, byte_size, sha256 = write_image_file(
            geocache_id=image.geocache_id,
            image_id=image.id,
            content=content,
            content_type=content_type,
            source_url=image.source_url,
        )

        image.stored = True
        image.stored_path = stored_path
        image.mime_type = mime_type
        image.byte_size = byte_size
        image.sha256 = sha256
        if title is not None:
            image.title = title
        if editor_state_json is not None:
            image.editor_state_json = editor_state_json

        db.session.commit()
        return jsonify(image.to_dict())
    except Exception as exc:
        logger.error('Failed to update edited image %s: %s', image_id, exc, exc_info=True)
        db.session.rollback()
        return jsonify({'error': 'Failed to update edited image'}), 500


@bp.post('/api/geocache-images/<int:image_id>/duplicate')
def duplicate_geocache_image(image_id: int):
    source = db.session.get(GeocacheImage, image_id)
    if not source:
        return jsonify({'error': 'Image not found'}), 404

    if not source.stored or not source.stored_path:
        return jsonify({'error': 'Image must be stored before it can be duplicated'}), 400

    derivation_type = _next_derivation_type(source, source.id, 'copy')
    duplicated = GeocacheImage(
        geocache_id=source.geocache_id,
        source_url=source.source_url,
        parent_image_id=source.id,
        derivation_type=derivation_type,
        crop_rect=source.crop_rect,
        editor_state_json=source.editor_state_json,
        title=(f"{source.title} copy" if source.title else None),
        note=source.note,
        tags=source.tags,
        detected_features=source.detected_features,
        qr_payload=source.qr_payload,
        ocr_text=source.ocr_text,
        ocr_language=source.ocr_language,
        stored=False,
    )

    try:
        db.session.add(duplicated)
        db.session.flush()

        if source.stored and source.stored_path:
            try:
                file_path = _safe_resolve_stored_file(source.stored_path)
                content = file_path.read_bytes()
                content_type = (source.mime_type or 'image/png').split(';')[0].strip().lower()
                stored_path, mime_type, byte_size, sha256 = write_image_file(
                    geocache_id=duplicated.geocache_id,
                    image_id=duplicated.id,
                    content=content,
                    content_type=content_type,
                    source_url=source.source_url,
                )
                duplicated.stored = True
                duplicated.stored_path = stored_path
                duplicated.mime_type = mime_type
                duplicated.byte_size = byte_size
                duplicated.sha256 = sha256
            except Exception as exc:
                logger.warning('Failed to duplicate stored file for image %s: %s', image_id, exc)

        db.session.commit()
        return jsonify(duplicated.to_dict())
    except Exception as exc:
        logger.error('Failed to duplicate image %s: %s', image_id, exc, exc_info=True)
        db.session.rollback()
        return jsonify({'error': 'Failed to duplicate image'}), 500


@bp.post('/api/geocache-images/<int:image_id>/store')
def store_geocache_image(image_id: int):
    image = db.session.get(GeocacheImage, image_id)
    if not image:
        return jsonify({'error': 'Image not found'}), 404

    if image.stored and image.stored_path:
        return jsonify(image.to_dict())

    if not _can_download_source(image):
        return jsonify({'error': 'Only remote original images can be stored'}), 400

    try:
        content, content_type, status_code = download_image(image.source_url)
        if status_code >= 400:
            return jsonify({'error': f'Failed to download image (HTTP {status_code})'}), 502

        stored_path, mime_type, byte_size, sha256 = write_image_file(
            geocache_id=image.geocache_id,
            image_id=image.id,
            content=content,
            content_type=content_type,
            source_url=image.source_url,
        )

        image.stored = True
        image.stored_path = stored_path
        image.mime_type = mime_type
        image.byte_size = byte_size
        image.sha256 = sha256

        db.session.commit()
        return jsonify(image.to_dict())
    except ValueError as exc:
        db.session.rollback()
        return jsonify({'error': str(exc)}), 400
    except Exception as exc:
        logger.error('Failed to store image %s: %s', image_id, exc, exc_info=True)
        db.session.rollback()
        return jsonify({'error': 'Failed to store image'}), 500


@bp.post('/api/geocache-images/<int:image_id>/unstore')
def unstore_geocache_image(image_id: int):
    image = db.session.get(GeocacheImage, image_id)
    if not image:
        return jsonify({'error': 'Image not found'}), 404

    if not _can_download_source(image):
        return jsonify({'error': 'Only remote original images can remove local storage'}), 400

    if not image.stored and not image.stored_path:
        return jsonify(image.to_dict())

    try:
        if image.stored_path:
            full_path = _safe_resolve_stored_file(image.stored_path)
            if full_path.exists() and full_path.is_file():
                full_path.unlink()

        image.stored = False
        image.stored_path = None
        image.mime_type = None
        image.byte_size = None
        image.sha256 = None

        db.session.commit()
        return jsonify(image.to_dict())
    except Exception as exc:
        logger.error('Failed to unstore image %s: %s', image_id, exc, exc_info=True)
        db.session.rollback()
        return jsonify({'error': 'Failed to unstore image'}), 500


@bp.delete('/api/geocache-images/<int:image_id>')
def delete_geocache_image(image_id: int):
    image = db.session.get(GeocacheImage, image_id)
    if not image:
        return jsonify({'error': 'Image not found'}), 404

    if not _can_delete_image(image):
        return jsonify({'error': 'Only uploaded images and derived images can be deleted'}), 400

    visited: set[int] = set()
    stack = [image]
    images_to_delete: list[GeocacheImage] = []

    while stack:
        current = stack.pop()
        if current.id in visited:
            continue
        visited.add(current.id)
        images_to_delete.append(current)
        children = GeocacheImage.query.filter_by(parent_image_id=current.id).all()
        stack.extend(children)

    try:
        for current in reversed(images_to_delete):
            if current.stored_path:
                try:
                    full_path = _safe_resolve_stored_file(current.stored_path)
                    if full_path.exists() and full_path.is_file():
                        full_path.unlink()
                except Exception as exc:
                    logger.warning('Failed to delete stored file for image %s: %s', current.id, exc)
            db.session.delete(current)

        db.session.commit()
        return jsonify({'deleted': sorted(visited)}), 200
    except Exception as exc:
        logger.error('Failed to delete image %s: %s', image_id, exc, exc_info=True)
        db.session.rollback()
        return jsonify({'error': 'Failed to delete image'}), 500


@bp.post('/api/geocaches/<int:geocache_id>/images/store')
def store_all_geocache_images(geocache_id: int):
    geocache = db.session.get(Geocache, geocache_id)
    if not geocache:
        return jsonify({'error': 'Geocache not found'}), 404

    ensure_images_v2_for_geocache(geocache)
    db.session.commit()

    try:
        requested_ids = _parse_requested_image_ids()
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400

    images = GeocacheImage.query.filter_by(geocache_id=geocache_id).order_by(GeocacheImage.id.asc()).all()
    if requested_ids is not None:
        images = [img for img in images if img.id in requested_ids]

    stored_count = 0
    failed: list[dict] = []
    skipped: list[dict] = []

    for img in images:
        if img.stored and img.stored_path:
            continue
        if not _can_download_source(img):
            skipped.append({'id': img.id, 'reason': 'not_remote_original'})
            continue
        try:
            content, content_type, status_code = download_image(img.source_url)
            if status_code >= 400:
                failed.append({'id': img.id, 'status': status_code})
                continue

            stored_path, mime_type, byte_size, sha256 = write_image_file(
                geocache_id=img.geocache_id,
                image_id=img.id,
                content=content,
                content_type=content_type,
                source_url=img.source_url,
            )
            img.stored = True
            img.stored_path = stored_path
            img.mime_type = mime_type
            img.byte_size = byte_size
            img.sha256 = sha256
            stored_count += 1
        except Exception as exc:
            logger.warning('Failed storing image %s: %s', img.id, exc)
            failed.append({'id': img.id, 'error': str(exc)})

    db.session.commit()
    return jsonify({'stored': stored_count, 'failed': failed, 'skipped': skipped})


@bp.get('/api/geocache-images/<int:image_id>/content')
def get_geocache_image_content(image_id: int):
    image = db.session.get(GeocacheImage, image_id)
    if not image:
        return jsonify({'error': 'Image not found'}), 404

    if not image.stored or not image.stored_path:
        return jsonify({'error': 'Image not stored'}), 404

    try:
        full_path = _safe_resolve_stored_file(image.stored_path)
        if not full_path.exists():
            return jsonify({'error': 'Stored file missing'}), 404
        return send_file(full_path, mimetype=image.mime_type or None)
    except ValueError:
        return jsonify({'error': 'Invalid stored path'}), 400


@bp.get('/api/geocache-images/<int:image_id>/raw')
def get_geocache_image_raw(image_id: int):
    """Proxy endpoint that returns the raw image bytes.

    Serves stored images from disk (same as /content) and downloads remote
    original images server-side, avoiding CORS issues when the frontend needs
    to fetch image bytes (e.g. for cloud OCR).
    """
    image = db.session.get(GeocacheImage, image_id)
    if not image:
        return jsonify({'error': 'Image not found'}), 404

    # Stored image: serve from disk.
    if image.stored and image.stored_path:
        try:
            full_path = _safe_resolve_stored_file(image.stored_path)
            if not full_path.exists():
                return jsonify({'error': 'Stored file missing'}), 404
            return send_file(full_path, mimetype=image.mime_type or None)
        except ValueError:
            return jsonify({'error': 'Invalid stored path'}), 400

    # Remote original: download server-side (avoids browser CORS).
    if not _can_download_source(image):
        return jsonify({'error': 'Image has no downloadable source'}), 404

    try:
        content, content_type, status_code = download_image(image.source_url)
        if status_code >= 400:
            return jsonify({'error': f'Failed to download image (HTTP {status_code})'}), 502
        return Response(content, mimetype=(content_type or image.mime_type or 'application/octet-stream'))
    except Exception as exc:
        logger.warning('raw proxy failed for image %s: %s', image_id, exc)
        return jsonify({'error': f'Failed to download image: {exc}'}), 502


@bp.post('/api/geocaches/<int:geocache_id>/images/cleanup')
def cleanup_geocache_images(geocache_id: int):
    """Endpoint utilitaire (optionnel) pour supprimer les fichiers stockés d'une géocache."""
    try:
        remove_geocache_dir(geocache_id)
        return jsonify({'message': 'ok'}), 200
    except Exception as exc:
        logger.error('Cleanup failed for geocache %s: %s', geocache_id, exc, exc_info=True)
        return jsonify({'error': 'cleanup_failed'}), 500


@bp.post('/api/geocache-images/<int:image_id>/split-gif')
def split_animated_gif(image_id: int):
    """Découpe un GIF animé en frames et crée des images dérivées."""
    source = db.session.get(GeocacheImage, image_id)
    if not source:
        return jsonify({'error': 'Image not found'}), 404

    # Vérifier que c'est bien un GIF (par mime_type ou par extension)
    mime_type = (source.mime_type or '').lower()
    is_gif_by_mime = mime_type == 'image/gif'
    is_gif_by_url = (source.source_url or '').lower().endswith('.gif')
    if not is_gif_by_mime and not is_gif_by_url:
        return jsonify({'error': 'Image is not a GIF'}), 400

    try:
        gif_content: bytes

        # Si l'image est stockée localement, utiliser le fichier local
        if source.stored and source.stored_path:
            file_path = _safe_resolve_stored_file(source.stored_path)
            if file_path.exists():
                gif_content = file_path.read_bytes()
            else:
                # Fichier manquant, essayer de télécharger
                if not _can_download_source(source):
                    return jsonify({'error': 'Stored GIF file missing and cannot be re-downloaded'}), 404
                gif_content, _, status_code = download_image(source.source_url)
                if status_code >= 400:
                    return jsonify({'error': f'Failed to download GIF (HTTP {status_code})'}), 502
        elif _can_download_source(source):
            # Télécharger le GIF depuis l'URL source
            gif_content, _, status_code = download_image(source.source_url)
            if status_code >= 400:
                return jsonify({'error': f'Failed to download GIF (HTTP {status_code})'}), 502
        else:
            return jsonify({'error': 'GIF must be stored locally or be downloadable before splitting'}), 400

        # Ouvrir le GIF avec Pillow depuis les bytes
        with Image.open(io.BytesIO(gif_content)) as gif:
            # Vérifier que c'est bien un GIF
            if gif.format != 'GIF':
                return jsonify({'error': 'File is not a valid GIF'}), 400

            # Extraire les frames
            frames = []
            frame_count = 0

            try:
                while True:
                    # Copier le frame actuel
                    frame = gif.copy()
                    frames.append(frame)
                    frame_count += 1
                    gif.seek(gif.tell() + 1)
            except EOFError:
                # Fin du GIF atteinte
                pass

            if len(frames) <= 1:
                return jsonify({'error': 'GIF does not contain multiple frames', 'frames': len(frames)}), 400

            created_ids: list[int] = []

            # Créer une image dérivée pour chaque frame
            for idx, frame in enumerate(frames):
                # Convertir en RGB si nécessaire (pour les GIFs avec transparence)
                if frame.mode in ('RGBA', 'LA', 'P'):
                    # Convertir en RGB pour le stockage
                    background = Image.new('RGB', frame.size, (255, 255, 255))
                    if frame.mode == 'P':
                        frame = frame.convert('RGBA')
                    if frame.mode in ('RGBA', 'LA'):
                        background.paste(frame, mask=frame.split()[-1] if frame.mode in ('RGBA', 'LA') else None)
                        frame = background
                    else:
                        frame = frame.convert('RGB')

                # Sauvegarder le frame en PNG
                buffer = io.BytesIO()
                frame.save(buffer, format='PNG')
                frame_bytes = buffer.getvalue()
                buffer.close()

                # Créer l'entrée en base de données
                derivation_type = _next_derivation_type(source, source.id, f'gif_frame_{idx+1:03d}')
                derived = GeocacheImage(
                    geocache_id=source.geocache_id,
                    source_url=source.source_url,
                    parent_image_id=source.id,
                    derivation_type=derivation_type,
                    title=f"{source.title or 'GIF'} - Frame {idx + 1}/{len(frames)}" if source.title else f"Frame {idx + 1}/{len(frames)}",
                    note=f"Frame {idx + 1} of {len(frames)} extracted from animated GIF",
                    stored=False,
                )

                db.session.add(derived)
                db.session.flush()

                # Sauvegarder le fichier
                stored_path, mime_type_out, byte_size, sha256 = write_image_file(
                    geocache_id=derived.geocache_id,
                    image_id=derived.id,
                    content=frame_bytes,
                    content_type='image/png',
                    source_url=source.source_url,
                )

                derived.stored = True
                derived.stored_path = stored_path
                derived.mime_type = mime_type_out
                derived.byte_size = byte_size
                derived.sha256 = sha256

                created_ids.append(derived.id)

            db.session.commit()

            return jsonify({
                'frames': len(frames),
                'created_ids': created_ids,
                'source_image_id': source.id,
            }), 201

    except ValueError as exc:
        db.session.rollback()
        return jsonify({'error': str(exc)}), 400
    except Exception as exc:
        logger.error('Failed to split GIF %s: %s', image_id, exc, exc_info=True)
        db.session.rollback()
        raise


@bp.post('/api/geocache-images/<int:image_id>/extract-frames')
def extract_gif_frames(image_id: int):
    """Extrait les frames d'un GIF animé et les retourne en base64 (sans créer d'images)."""
    import base64

    source = db.session.get(GeocacheImage, image_id)
    if not source:
        return jsonify({'error': 'Image not found'}), 404

    # Vérifier que c'est bien un GIF (par mime_type ou par extension)
    mime_type = (source.mime_type or '').lower()
    is_gif_by_mime = mime_type == 'image/gif'
    is_gif_by_url = (source.source_url or '').lower().endswith('.gif')
    if not is_gif_by_mime and not is_gif_by_url:
        return jsonify({'error': 'Image is not a GIF'}), 400

    try:
        gif_content: bytes

        # Si l'image est stockée localement, utiliser le fichier local
        if source.stored and source.stored_path:
            file_path = _safe_resolve_stored_file(source.stored_path)
            if file_path.exists():
                gif_content = file_path.read_bytes()
            else:
                # Fichier manquant, essayer de télécharger
                if not _can_download_source(source):
                    return jsonify({'error': 'Stored GIF file missing and cannot be re-downloaded'}), 404
                gif_content, _, status_code = download_image(source.source_url)
                if status_code >= 400:
                    return jsonify({'error': f'Failed to download GIF (HTTP {status_code})'}), 502
        elif _can_download_source(source):
            # Télécharger le GIF depuis l'URL source
            gif_content, _, status_code = download_image(source.source_url)
            if status_code >= 400:
                return jsonify({'error': f'Failed to download GIF (HTTP {status_code})'}), 502
        else:
            return jsonify({'error': 'GIF must be stored locally or be downloadable'}), 400

        # Ouvrir le GIF avec Pillow depuis les bytes
        with Image.open(io.BytesIO(gif_content)) as gif:
            # Vérifier que c'est bien un GIF
            if gif.format != 'GIF':
                return jsonify({'error': 'File is not a valid GIF'}), 400

            # Extraire les frames
            frames: list[str] = []

            try:
                while True:
                    # Copier le frame actuel
                    frame = gif.copy()

                    # Convertir en RGB si nécessaire
                    if frame.mode in ('RGBA', 'LA', 'P'):
                        background = Image.new('RGB', frame.size, (255, 255, 255))
                        if frame.mode == 'P':
                            frame = frame.convert('RGBA')
                        if frame.mode in ('RGBA', 'LA'):
                            background.paste(frame, mask=frame.split()[-1])
                            frame = background
                        else:
                            frame = frame.convert('RGB')

                    # Sauvegarder en PNG dans un buffer
                    buffer = io.BytesIO()
                    frame.save(buffer, format='PNG')
                    frame_bytes = buffer.getvalue()
                    buffer.close()

                    # Encoder en base64
                    frame_b64 = base64.b64encode(frame_bytes).decode('utf-8')
                    frames.append(f'data:image/png;base64,{frame_b64}')

                    gif.seek(gif.tell() + 1)
            except EOFError:
                # Fin du GIF atteinte
                pass

            if len(frames) == 0:
                return jsonify({'error': 'GIF does not contain any frames'}), 400

            return jsonify({
                'frames': frames,
                'count': len(frames),
                'source_image_id': source.id,
            }), 200

    except Exception as exc:
        logger.error('Failed to extract GIF frames %s: %s', image_id, exc, exc_info=True)
        raise
