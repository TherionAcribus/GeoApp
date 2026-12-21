"""Plugin steg_audio_analyzer : choix des sons, chargement, format de sortie."""

from __future__ import annotations

import base64
import io
import zipfile
from pathlib import Path

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

StegAudioAnalyzerPlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)

FIXTURES = Path(__file__).resolve().parents[3] / 'backend' / 'tests' / 'fixtures' / 'audio'
COORDS = 'N 48° 51.123 E 002° 17.456'


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def with_zip(raw: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as archive:
        archive.writestr('final.txt', COORDS)
    return raw + buf.getvalue()


@pytest.fixture
def network(monkeypatch):
    """Faux réseau : URL de téléchargement → octets."""
    served: dict[str, bytes] = {}
    requested: list[str] = []

    def fake_download(url, timeout_sec=20, max_bytes=0):
        requested.append(url)
        if url not in served:
            raise ConnectionError('hors ligne')
        return served[url], 'application/octet-stream', 200

    import gc_backend.geocaches.image_storage as storage

    monkeypatch.setattr(storage, 'download_image', fake_download)
    return served, requested


def test_manifest_matches_the_plugin_schema():
    import json

    import jsonschema

    root = Path(__file__).resolve().parents[3]
    schema = json.loads((root / 'backend' / 'gc_backend' / 'plugins' / 'schemas' / 'plugin.schema.json').read_text(encoding='utf-8'))
    manifest = json.loads((Path(__file__).parent / 'plugin.json').read_text(encoding='utf-8'))
    jsonschema.validate(manifest, schema)  # description limitée à 500 caractères, entre autres


def test_no_input_is_an_error():
    result = StegAudioAnalyzerPlugin().execute({})
    assert result['status'] == 'error'
    assert 'Indiquez' in result['summary']


def test_uploaded_file():
    raw = with_zip(fixture('plain.mp3'))
    result = StegAudioAnalyzerPlugin().execute({
        'audio_file': base64.b64encode(raw).decode(),
        'audio_filename': 'indice.mp3',
    })
    assert result['status'] == 'ok'
    assert result['files_analyzed'] == 1
    top = result['results'][0]
    assert top['metadata']['kind'] == 'embedded_file'
    assert top['confidence'] == 0.95
    assert top['coordinates']['decimal_latitude'] is not None
    assert result['primary_coordinates'] is not None
    assert result['summary'].startswith('Stégano audio : 1 indice(s)')
    inventory = result['results'][-1]
    assert inventory['metadata']['kind'] == 'inventory'
    assert inventory['text_output'].startswith('Fiche du fichier : MP3 (MPEG-2 Layer III) · 1,1 s · 32 kbit/s · 22,05 kHz mono')


def test_clean_file_summary():
    result = StegAudioAnalyzerPlugin().execute({'audio_file': base64.b64encode(fixture('tagged.flac')).decode()})
    assert result['status'] == 'ok'
    # Les coordonnées de la description FLAC comptent comme un indice.
    assert '1 indice(s)' in result['summary']
    texts = [r['text_output'] for r in result['results']]
    assert any('Mystere' in t for t in texts)
    assert 'balises : ' in result['results'][-1]['text_output']


def test_nothing_hidden_summary():
    result = StegAudioAnalyzerPlugin().execute({'audio_file': base64.b64encode(fixture('plain.aac')).decode()})
    assert result['summary'] == 'Stégano audio : rien de caché dans le fichier (AAC (ADTS) · 1,1 s · 34 kbit/s · 22,05 kHz mono · 4 Ko)'


def test_invalid_upload():
    result = StegAudioAnalyzerPlugin().execute({'audio_file': '§§ pas du base64'})
    assert result['status'] == 'error'


def test_url_with_dropbox_share_link(network):
    served, requested = network
    served['https://www.dropbox.com/s/abc/indice.ogg?dl=1'] = fixture('tagged.ogg')
    result = StegAudioAnalyzerPlugin().execute({'audio_url': 'https://www.dropbox.com/s/abc/indice.ogg?dl=0'})
    assert requested == ['https://www.dropbox.com/s/abc/indice.ogg?dl=1']
    assert result['status'] == 'ok'
    assert result['audio_files'][0]['format'] == 'OGG'


def test_download_failure_is_reported(network):
    result = StegAudioAnalyzerPlugin().execute({'audio_url': 'https://exemple.fr/perdu.mp3'})
    assert result['status'] == 'error'
    assert 'perdu.mp3' in result['summary'] and 'Téléchargement impossible' in result['summary']


def test_description_links_and_streams(network):
    served, requested = network
    served['https://exemple.fr/a.mp3'] = with_zip(fixture('plain.mp3'))
    html = ('<a href="https://exemple.fr/a.mp3">Indice</a> '
            '<a href="https://exemple.fr/b.wav">mort</a> '
            '<iframe src="https://www.youtube.com/embed/dQw4w9WgXcQ"></iframe>')
    result = StegAudioAnalyzerPlugin().execute({'text': html})
    assert requested == ['https://exemple.fr/a.mp3', 'https://exemple.fr/b.wav']
    assert result['status'] == 'ok'
    assert result['files_analyzed'] == 1
    assert [link['kind'] for link in result['links']] == ['file', 'file', 'stream']
    assert '1 fichier(s) illisible(s)' in result['summary']
    assert "1 son(s) sur un site d'écoute" in result['summary']
    assert result['results'][-1]['metadata']['kind'] == 'stream_link'


def test_description_without_audio():
    result = StegAudioAnalyzerPlugin().execute({'text': '<p>Rien à écouter.</p>'})
    assert result['status'] == 'ok'
    assert result['summary'] == 'Aucun lien vers un fichier audio dans la description.'


def test_only_streaming_links():
    result = StegAudioAnalyzerPlugin().execute({'text': '<a href="https://soundcloud.com/a/b">son</a>'})
    assert result['status'] == 'ok'
    assert 'à récupérer à la main' in result['summary']
    assert result['results'][0]['metadata']['host'] == 'SoundCloud'


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv('TESTING', '1')
    from gc_backend import create_app
    from gc_backend.database import db

    application = create_app()
    application.config['TESTING'] = True
    application.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


def test_geocache_description(app, network):
    from gc_backend.database import db
    from gc_backend.geocaches.models import Geocache
    from gc_backend.models import Zone

    zone = Zone(name='Z', description='')
    db.session.add(zone)
    db.session.flush()
    cache = Geocache(gc_code='GCAUDIO', name='Son', zone_id=zone.id,
                     description_html='<a href="https://exemple.fr/original.mp3">x</a>',
                     description_override_html='<a href="https://exemple.fr/corrige.mp3">x</a>')
    db.session.add(cache)
    db.session.commit()
    served, requested = network
    served['https://exemple.fr/corrige.mp3'] = fixture('tagged_id3v24.mp3')
    result = StegAudioAnalyzerPlugin().execute({'geocache_id': 'GCAUDIO'})
    assert requested == ['https://exemple.fr/corrige.mp3']
    assert result['status'] == 'ok'
    assert result['primary_coordinates'] is not None
    missing = StegAudioAnalyzerPlugin().execute({'geocache_id': 'GCINCONNU'})
    assert missing['status'] == 'error' and 'introuvable' in missing['summary']


@pytest.mark.parametrize('entry, expected', [
    ({'format_label': 'WAV', 'format': 'WAV', 'codec': 'PCM', 'duration': 192.4, 'bitrate': 1411,
      'sample_rate': 44100, 'channels': 2, 'bits_per_sample': 16, 'byte_size': 34_000_000},
     'WAV (PCM) · 3 min 12 s · 1411 kbit/s · 44,1 kHz 16 bits stéréo · 32,4 Mo'),
    ({'format_label': None, 'byte_size': 2048}, 'format inconnu · 2 Ko'),
])
def test_describe_audio(entry, expected):
    assert MODULE.describe_audio(entry) == expected
