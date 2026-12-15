"""Routes de la stéganographie : extraction (lot 1), atelier (lot 2)."""

from __future__ import annotations

import io
import zipfile

import pytest

from gc_backend import create_app
from gc_backend.database import db
from gc_backend.geocaches.models import Geocache, GeocacheImage
from gc_backend.models import Zone

from gc_backend.steganography.cache import rendered_pngs, workshop_images

from tests.steganography_corpus import HIDDEN_CASES, case_png_text_in_blue_0


@pytest.fixture
def client(tmp_path, monkeypatch):
    import gc_backend.blueprints.geocache_images as images_bp
    import gc_backend.geocaches.image_storage as image_storage

    monkeypatch.setattr(images_bp, 'get_images_root_dir', lambda: tmp_path)
    monkeypatch.setattr(image_storage, 'get_images_root_dir', lambda: tmp_path)
    workshop_images.clear()
    rendered_pngs.clear()
    app = create_app()
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    with app.app_context():
        db.create_all()
        yield app.test_client(), tmp_path
        db.session.remove()
        db.drop_all()


def _add_image(root, raw: bytes, name: str, title: str | None = None) -> int:
    (root / name).write_bytes(raw)
    zone = Zone.query.filter_by(name='Z').first()
    if zone is None:
        zone = Zone(name='Z', description='')
        db.session.add(zone)
        db.session.flush()
    cache = Geocache(gc_code=f'GC{name.upper()[:6]}', name='Steg', zone_id=zone.id)
    db.session.add(cache)
    db.session.flush()
    image = GeocacheImage(geocache_id=cache.id, source_url=f'https://example.org/{name}', stored=True,
                          stored_path=name, title=title)
    db.session.add(image)
    db.session.commit()
    return image.id


@pytest.fixture
def stored_image(client):
    _, root = client
    raw, expected = HIDDEN_CASES['jpeg_zip']()
    return _add_image(root, raw, 'img.jpg'), expected['offset']


@pytest.fixture
def hidden_plane_image(client):
    _, root = client
    raw, mask = case_png_text_in_blue_0()
    return _add_image(root, raw, 'plane.png', title='Mystère'), mask


def test_carve_returns_hidden_zip(client, stored_image):
    http, _ = client
    image_id, offset = stored_image
    res = http.get(f'/api/geocache-images/{image_id}/steg/carve?offset={offset}')
    assert res.status_code == 200
    assert f'octet-{offset}.zip' in res.headers['Content-Disposition']
    with zipfile.ZipFile(io.BytesIO(res.data)) as zf:
        assert zf.namelist() == ['indice.txt']


def test_carve_with_length(client, stored_image):
    http, _ = client
    image_id, _ = stored_image
    res = http.get(f'/api/geocache-images/{image_id}/steg/carve?offset=0&length=3')
    assert res.data == b'\xff\xd8\xff'


@pytest.mark.parametrize('query', ['', 'offset=-1', 'offset=abc', 'offset=0&length=0', 'offset=99999999'])
def test_carve_rejects_bad_parameters(client, stored_image, query):
    http, _ = client
    image_id, _ = stored_image
    assert http.get(f'/api/geocache-images/{image_id}/steg/carve?{query}').status_code == 400


def test_carve_unknown_image(client):
    http, _ = client
    assert http.get('/api/geocache-images/999/steg/carve?offset=0').status_code == 404


# ---------------------------------------------------------------------------
# Atelier (lot 2)
# ---------------------------------------------------------------------------

def test_info_lists_views(client, hidden_plane_image):
    http, _ = client
    image_id, _ = hidden_plane_image
    res = http.get(f'/api/geocache-images/{image_id}/steg/info')
    assert res.status_code == 200
    body = res.get_json()
    assert body['format'] == 'PNG'
    assert [c['id'] for c in body['channels']] == ['R', 'G', 'B']
    assert body['views'][0]['params'] == {'t': 'original'}
    assert {'t': 'bitplane', 'c': 'B', 'bit': 0} in [v['params'] for v in body['views']]


def test_render_bitplane_and_etag(client, hidden_plane_image):
    from PIL import Image

    http, _ = client
    image_id, mask = hidden_plane_image
    url = f'/api/geocache-images/{image_id}/steg/render?t=bitplane&c=B&bit=0'
    res = http.get(url)
    assert res.status_code == 200
    assert res.mimetype == 'image/png'
    plane = Image.open(io.BytesIO(res.data)).convert('L')
    assert plane.tobytes() == mask.point(lambda v: 255 if v else 0).tobytes()
    etag = res.headers['ETag']
    again = http.get(url, headers={'If-None-Match': etag})
    assert again.status_code == 304
    other = http.get(f'/api/geocache-images/{image_id}/steg/render?t=bitplane&c=B&bit=1')
    assert other.headers['ETag'] != etag


def test_render_uses_cache(client, hidden_plane_image, monkeypatch):
    import gc_backend.steganography.workshop as workshop

    http, _ = client
    image_id, _ = hidden_plane_image
    calls = []
    original = workshop.load_gallery_image
    monkeypatch.setattr(workshop, 'load_gallery_image', lambda i: calls.append(i) or original(i))
    for bit in (7, 6, 5, 7):
        assert http.get(f'/api/geocache-images/{image_id}/steg/render?t=bitplane&c=R&bit={bit}').status_code == 200
    assert calls == [image_id]


@pytest.mark.parametrize('query', ['t=nope', 't=bitplane&c=A&bit=0', 't=bitplane&c=R&bit=9', 't=alpha_reveal'])
def test_render_rejects_bad_views(client, hidden_plane_image, query):
    http, _ = client
    image_id, _ = hidden_plane_image
    assert http.get(f'/api/geocache-images/{image_id}/steg/render?{query}').status_code == 400


def test_pixel(client, hidden_plane_image):
    http, _ = client
    image_id, _ = hidden_plane_image
    res = http.get(f'/api/geocache-images/{image_id}/steg/pixel?x=3&y=4')
    assert res.status_code == 200
    body = res.get_json()
    assert [v['channel'] for v in body['values']] == ['R', 'G', 'B']
    assert len(body['values'][0]['binary']) == 8
    assert http.get(f'/api/geocache-images/{image_id}/steg/pixel?x=9999&y=0').status_code == 400
    assert http.get(f'/api/geocache-images/{image_id}/steg/pixel?x=a&y=0').status_code == 400


def test_derive_creates_gallery_image(client, hidden_plane_image):
    from PIL import Image

    http, root = client
    image_id, mask = hidden_plane_image
    res = http.post(f'/api/geocache-images/{image_id}/steg/derive', json={'t': 'bitplane', 'c': 'B', 'bit': 0})
    assert res.status_code == 201
    body = res.get_json()
    assert body['parent_image_id'] == image_id
    assert body['derivation_type'] == 'steg'
    assert body['title'] == 'Mystère — Plan bleu 0 (bit de poids faible)'
    assert body['stored'] is True
    saved = Image.open(root / body['stored_path']).convert('L')
    assert saved.tobytes() == mask.point(lambda v: 255 if v else 0).tobytes()
    second = http.post(f'/api/geocache-images/{image_id}/steg/derive', json={'t': 'original'})
    assert second.get_json()['derivation_type'] == 'steg2'


def test_derive_rejects_bad_view(client, hidden_plane_image):
    http, _ = client
    image_id, _ = hidden_plane_image
    assert http.post(f'/api/geocache-images/{image_id}/steg/derive', json={'t': 'bitplane', 'c': 'Q', 'bit': 0}).status_code == 400


@pytest.mark.parametrize('path', ['info', 'render?t=original', 'pixel?x=0&y=0'])
def test_workshop_unknown_image(client, path):
    http, _ = client
    assert http.get(f'/api/geocache-images/999/steg/{path}').status_code == 404


def test_render_original_serves_file_itself(client, hidden_plane_image):
    http, root = client
    image_id, _ = hidden_plane_image
    res = http.get(f'/api/geocache-images/{image_id}/steg/render?t=original')
    assert res.status_code == 200
    assert res.mimetype == 'image/png'
    assert res.data == (root / 'plane.png').read_bytes()


# ---------------------------------------------------------------------------
# Couleurs (lot 3)
# ---------------------------------------------------------------------------

@pytest.fixture
def near_white_image(client):
    from tests.steganography_corpus import case_near_white_text

    _, root = client
    raw, mask = case_near_white_text()
    return _add_image(root, raw, 'white.png'), mask


def test_colors_route(client, near_white_image):
    http, _ = client
    image_id, _ = near_white_image
    res = http.get(f'/api/geocache-images/{image_id}/steg/colors')
    assert res.status_code == 200
    body = res.get_json()
    assert [c['hex'] for c in body['colors']] == ['#FFFFFF', '#FFFFFE']
    assert body['alerts']
    assert body['palette'] is None


def test_render_color_isolate_route(client, near_white_image):
    from PIL import Image

    http, _ = client
    image_id, mask = near_white_image
    res = http.get(f'/api/geocache-images/{image_id}/steg/render?t=color_isolate&color=FFFFFE&tol=0')
    assert res.status_code == 200
    assert Image.open(io.BytesIO(res.data)).convert('L').tobytes() == mask.point(lambda v: 255 if v else 0).tobytes()
    assert http.get(f'/api/geocache-images/{image_id}/steg/render?t=color_isolate&color=zz').status_code == 400
    derived = http.post(f'/api/geocache-images/{image_id}/steg/derive', json={'t': 'color_isolate', 'color': 'FFFFFE', 'tol': 0})
    assert derived.get_json()['title'].endswith('Couleur #FFFFFE ± 0')


# ---------------------------------------------------------------------------
# Extraction LSB (lot 4)
# ---------------------------------------------------------------------------

@pytest.fixture
def lsb_image(client):
    from tests.steganography_corpus import LSB_CASES

    _, root = client
    _, build, _ = LSB_CASES['rgb_bit0_coords']
    return _add_image(root, build(), 'lsb.png')


def test_extract_route_summary(client, lsb_image):
    http, _ = client
    res = http.post(f'/api/geocache-images/{lsb_image}/steg/extract', json={'preset': 'standard'})
    assert res.status_code == 200
    body = res.get_json()
    assert body['text'].startswith('N 48')
    assert body['coordinates'] is not None
    assert body['params_label'] == 'RGB bit 0'
    assert body['hex_dump'].startswith('00000000  4e 20 34 38')
    assert body['capacity_bytes'] == 160 * 120 * 3 // 8


def test_extract_route_download(client, lsb_image):
    http, _ = client
    res = http.post(f'/api/geocache-images/{lsb_image}/steg/extract', json={'preset': 'standard', 'download': True})
    assert res.status_code == 200
    assert 'image-' in res.headers['Content-Disposition'] and res.headers['Content-Disposition'].endswith('.txt"')
    assert res.data.decode('utf-8').startswith('N 48')


@pytest.mark.parametrize('body', [{'channels': 'XYZ'}, {'channels': 'A'}, {'bits': '12'}])
def test_extract_route_rejects_bad_params(client, lsb_image, body):
    http, _ = client
    assert http.post(f'/api/geocache-images/{lsb_image}/steg/extract', json=body).status_code == 400


# ---------------------------------------------------------------------------
# Comparaison de deux images (lot 6)
# ---------------------------------------------------------------------------

@pytest.fixture
def compare_images(client):
    from tests.steganography_corpus import compare_pair_one_word

    _, root = client
    a_raw, b_raw, mask = compare_pair_one_word()
    return _add_image(root, a_raw, 'cmpa.png', title='Moulin'), _add_image(root, b_raw, 'cmpb.png', title='Moulin bis'), mask


def test_compare_route_stats(client, compare_images):
    http, _ = client
    a, b, mask = compare_images
    body = http.get(f'/api/geocache-images/{a}/steg/compare?other={b}').get_json()
    assert body['same_size'] is True
    assert body['differing_pixels'] == mask.histogram()[255]
    assert body['other']['id'] == b and body['other']['frame_count'] == 1
    assert body['bbox']['x0'] == mask.getbbox()[0]


def test_compare_route_size_mismatch(client, compare_images):
    from tests.steganography_corpus import _photo_like, png_bytes

    http, root = client
    a, _, _ = compare_images
    other = _add_image(root, png_bytes(_photo_like((50, 40))), 'small.png')
    body = http.get(f'/api/geocache-images/{a}/steg/compare?other={other}').get_json()
    assert body['same_size'] is False and 'Tailles différentes' in body['error']
    res = http.get(f'/api/geocache-images/{a}/steg/render?t=xor&other={other}')
    assert res.status_code == 400 and 'Tailles différentes' in res.get_json()['error']


def test_compare_route_refuses_same_frame(client, compare_images):
    http, _ = client
    a, _, _ = compare_images
    assert http.get(f'/api/geocache-images/{a}/steg/compare?other={a}').status_code == 400
    assert http.get(f'/api/geocache-images/{a}/steg/render?t=diff&other={a}').status_code == 400


def test_render_diff_route_and_etag_follows_other_image(client, compare_images):
    from PIL import Image

    http, root = client
    a, b, mask = compare_images
    res = http.get(f'/api/geocache-images/{a}/steg/render?t=diff&other={b}')
    assert res.status_code == 200 and res.mimetype == 'image/png'
    view = Image.open(io.BytesIO(res.data)).convert('L').point(lambda v: 255 if v else 0)
    assert view.tobytes() == mask.tobytes()
    etag = res.headers['ETag']
    # L'autre image change : l'ETag aussi.
    other = db.session.get(GeocacheImage, b)
    other.sha256 = 'autre-version'
    db.session.commit()
    again = http.get(f'/api/geocache-images/{a}/steg/render?t=diff&other={b}', headers={'If-None-Match': etag})
    assert again.status_code == 200 and again.headers['ETag'] != etag


def test_derive_comparison_names_the_other_image(client, compare_images):
    http, _ = client
    a, b, _ = compare_images
    res = http.post(f'/api/geocache-images/{a}/steg/derive', json={'t': 'diff', 'other': b})
    assert res.status_code == 201
    assert res.get_json()['title'] == 'Moulin — Différence avec « Moulin bis » (gain automatique)'


def test_compare_gif_frames_route(client):
    from tests.steganography_corpus import compare_gif_two_frames

    http, root = client
    raw, mask = compare_gif_two_frames()
    gif = _add_image(root, raw, 'frames.gif', title='Anim')
    body = http.get(f'/api/geocache-images/{gif}/steg/compare?other={gif}&other_frame=1').get_json()
    assert body['same_size'] and body['differing_pixels'] == mask.histogram()[255]
    derived = http.post(f'/api/geocache-images/{gif}/steg/derive', json={'t': 'xor', 'other': gif, 'other_frame': 1})
    assert derived.get_json()['title'] == 'Anim — XOR avec la frame 2 — frame 1'
