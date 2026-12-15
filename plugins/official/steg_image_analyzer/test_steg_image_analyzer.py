"""Plugin steg_image_analyzer : choix des images, chargement des octets, format de sortie."""

from __future__ import annotations

import io
import zipfile

import pytest
from PIL import Image, PngImagePlugin

from plugins.testing import load_plugin_class

StegImageAnalyzerPlugin = load_plugin_class(__file__)

COORDS = 'N 48° 51.123 E 002° 17.456'


def _png(text: str | None = None) -> bytes:
    info = PngImagePlugin.PngInfo()
    if text:
        info.add_text('Comment', text)
    buf = io.BytesIO()
    Image.new('RGB', (30, 20), (40, 120, 200)).save(buf, 'PNG', pnginfo=info)
    return buf.getvalue()


def _jpeg_with_zip() -> bytes:
    buf = io.BytesIO()
    Image.new('RGB', (30, 20), (200, 120, 40)).save(buf, 'JPEG')
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w') as zf:
        zf.writestr('final.txt', COORDS)
    return buf.getvalue() + archive.getvalue()


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv('TESTING', '1')
    from gc_backend import create_app
    from gc_backend.database import db
    import gc_backend.blueprints.geocache_images as images_bp

    monkeypatch.setattr(images_bp, 'get_images_root_dir', lambda: tmp_path)
    application = create_app()
    application.config['TESTING'] = True
    application.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def downloads(monkeypatch):
    """Faux réseau : URL → octets. Toute URL absente échoue."""
    served: dict[str, bytes] = {}
    requested: list[str] = []

    def fake_download(url):
        requested.append(url)
        return served.get(url)

    import gc_backend.steganography.loader as loader

    monkeypatch.setattr(loader, '_download', fake_download)
    return served, requested


@pytest.fixture
def geocache(app, tmp_path):
    from gc_backend.database import db
    from gc_backend.geocaches.models import Geocache, GeocacheImage
    from gc_backend.models import Zone

    zone = Zone(name='Z', description='')
    db.session.add(zone)
    db.session.flush()
    cache = Geocache(gc_code='GCSTEG', name='Steg', zone_id=zone.id)
    db.session.add(cache)
    db.session.flush()

    (tmp_path / 'stored.png').write_bytes(_png(COORDS))
    stored = GeocacheImage(geocache_id=cache.id, source_url='https://example.org/stored.png',
                           stored=True, stored_path='stored.png')
    gc_hosted = GeocacheImage(geocache_id=cache.id, source_url='https://img.geocaching.com/cache/large/abc.png')
    db.session.add_all([stored, gc_hosted])
    db.session.flush()
    (tmp_path / 'derived.png').write_bytes(_png())
    derived = GeocacheImage(geocache_id=cache.id, source_url='https://example.org/stored.png',
                            parent_image_id=stored.id, derivation_type='copy', stored=True, stored_path='derived.png')
    db.session.add(derived)
    db.session.commit()
    return {'id': cache.id, 'stored': stored.id, 'gc_hosted': gc_hosted.id, 'derived': derived.id}


def test_no_input_returns_empty_ok():
    result = StegImageAnalyzerPlugin().execute({'mode': 'rapide'})
    assert result['status'] == 'ok'
    assert result['images_analyzed'] == 0


def test_stored_image_by_id(geocache, downloads):
    result = StegImageAnalyzerPlugin().execute({'images': [{'id': geocache['stored'], 'url': '/api/geocache-images/1/content'}]})
    assert result['status'] == 'ok'
    image = result['images'][0]
    assert image['origin'] == 'stored'
    assert image['format'] == 'PNG'
    assert result['results'][0]['confidence'] == 0.95
    assert result['results'][0]['coordinates']['decimal_latitude'] is not None
    assert result['primary_coordinates'] is not None
    assert downloads[1] == []  # rien à télécharger : image hors geocaching.com, stockée


def test_geocaching_image_uses_largest_version(geocache, downloads):
    served, requested = downloads
    jpeg = io.BytesIO()
    Image.new('RGB', (30, 20)).save(jpeg, 'JPEG')
    served['https://img.geocaching.com/cache/abc.png'] = jpeg.getvalue()
    result = StegImageAnalyzerPlugin().execute({'images': [{'id': geocache['gc_hosted']}]})
    image = result['images'][0]
    assert requested == ['https://img.geocaching.com/cache/abc.png']
    assert image['origin'] == 'original'
    assert image['format'] == 'JPEG'
    assert any('convertie' in w for w in image['warnings'])
    assert 'recompressée' in result['summary']


def test_geocache_id_analyzes_root_images_only(geocache, downloads):
    served, _ = downloads
    served['https://img.geocaching.com/cache/abc.png'] = _jpeg_with_zip()
    result = StegImageAnalyzerPlugin().execute({'geocache_id': str(geocache['id'])})
    ids = [img['image_id'] for img in result['images']]
    assert geocache['derived'] not in ids
    assert set(ids) == {geocache['stored'], geocache['gc_hosted']}
    kinds = {r['metadata']['kind'] for r in result['results']}
    assert {'embedded_file', 'metadata_text'} <= kinds


def test_derived_image_is_read_from_disk(geocache, downloads):
    result = StegImageAnalyzerPlugin().execute({'images': [{'id': geocache['derived']}]})
    assert result['images'][0]['origin'] == 'stored'
    assert downloads[1] == []


def test_url_only_remote(app, downloads):
    served, _ = downloads
    served['https://example.org/x.jpg'] = _jpeg_with_zip()
    result = StegImageAnalyzerPlugin().execute({'images': ['https://example.org/x.jpg']})
    assert result['status'] == 'ok'
    assert result['results'][0]['metadata']['file_type'] == 'zip'


def test_unreadable_image_is_an_error(app, downloads):
    result = StegImageAnalyzerPlugin().execute({'images': [{'id': 999}]})
    assert result['status'] == 'error'
    assert 'introuvable' in result['summary']


def test_unknown_geocache_is_an_error(app):
    result = StegImageAnalyzerPlugin().execute({'geocache_id': 'GCNOPE'})
    assert result['status'] == 'error'


def test_custom_mode_extracts_lsb(app, downloads):
    from tests.steganography_corpus import LSB_CASES

    served, _ = downloads
    _, build, _ = LSB_CASES['rgb_bit0_coords']
    served['https://example.org/lsb.png'] = build()
    result = StegImageAnalyzerPlugin().execute({
        'images': ['https://example.org/lsb.png'], 'mode': 'personnalise',
        'preset': 'custom', 'channels': 'RGB', 'bits': '0', 'scan': 'rows', 'byte_order': 'msb',
        'length': 'nul', 'text_encoding': 'auto', 'text': 'description de la cache',
    })
    assert result['status'] == 'ok'
    assert result['results'][0]['metadata']['kind'] == 'lsb_text'
    assert result['primary_coordinates'] is not None


def test_custom_mode_rejects_bad_params(app):
    result = StegImageAnalyzerPlugin().execute({'images': ['https://example.org/x.png'], 'mode': 'personnalise', 'channels': 'XYZ'})
    assert result['status'] == 'error'
    assert 'LSB' in result['summary']


def test_deep_mode_falls_back_to_rapid_for_a_whole_geocache(geocache, downloads):
    served, _ = downloads
    served['https://img.geocaching.com/cache/abc.png'] = _jpeg_with_zip()
    result = StegImageAnalyzerPlugin().execute({'geocache_id': str(geocache['id']), 'mode': 'approfondi'})
    assert result['analysis_mode'] == 'rapide'
    assert 'mode Rapide' in result['summary']
    assert all(img.get('analysis_mode') == 'rapide' for img in result['images'] if 'error' not in img)


def test_deep_mode_for_one_image(geocache, downloads):
    result = StegImageAnalyzerPlugin().execute({'images': [{'id': geocache['stored']}], 'mode': 'approfondi'})
    assert result['analysis_mode'] == 'approfondi'
    assert result['images'][0]['analysis_mode'] == 'approfondi'
