"""Routes de la stéganographie (lot 1 : extraction d'un fichier trouvé)."""

from __future__ import annotations

import io
import zipfile

import pytest

from gc_backend import create_app
from gc_backend.database import db
from gc_backend.geocaches.models import Geocache, GeocacheImage
from gc_backend.models import Zone

from tests.steganography_corpus import HIDDEN_CASES


@pytest.fixture
def client(tmp_path, monkeypatch):
    import gc_backend.blueprints.geocache_images as images_bp

    monkeypatch.setattr(images_bp, 'get_images_root_dir', lambda: tmp_path)
    app = create_app()
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    with app.app_context():
        db.create_all()
        yield app.test_client(), tmp_path
        db.session.remove()
        db.drop_all()


@pytest.fixture
def stored_image(client):
    _, root = client
    raw, expected = HIDDEN_CASES['jpeg_zip']()
    (root / 'img.jpg').write_bytes(raw)
    zone = Zone(name='Z', description='')
    db.session.add(zone)
    db.session.flush()
    cache = Geocache(gc_code='GCCARVE', name='Carve', zone_id=zone.id)
    db.session.add(cache)
    db.session.flush()
    image = GeocacheImage(geocache_id=cache.id, source_url='https://example.org/img.jpg', stored=True, stored_path='img.jpg')
    db.session.add(image)
    db.session.commit()
    return image.id, expected['offset']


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
