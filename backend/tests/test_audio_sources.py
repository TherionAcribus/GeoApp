"""Sources des sons : liens d'une description, liens de partage, téléchargement."""

from __future__ import annotations

import pytest

from gc_backend.audio import sources
from gc_backend.audio.sources import AudioSourceError, classify_url, direct_download_url, download_audio, find_audio_links


@pytest.mark.parametrize('url, expected', [
    ('https://www.dropbox.com/s/abc123/indice.mp3?dl=0', 'https://www.dropbox.com/s/abc123/indice.mp3?dl=1'),
    ('https://www.dropbox.com/scl/fi/xyz/son.wav?rlkey=k1&dl=0', 'https://www.dropbox.com/scl/fi/xyz/son.wav?rlkey=k1&dl=1'),
    ('https://dropbox.com/s/abc/x.mp3', 'https://dropbox.com/s/abc/x.mp3?dl=1'),
    ('https://drive.google.com/file/d/1AbCdEfGhIjKlMnOp/view?usp=sharing',
     'https://drive.google.com/uc?export=download&id=1AbCdEfGhIjKlMnOp'),
    ('https://drive.google.com/open?id=1AbCdEfGhIjKlMnOp', 'https://drive.google.com/uc?export=download&id=1AbCdEfGhIjKlMnOp'),
    ('https://exemple.fr/sons/piste.mp3', 'https://exemple.fr/sons/piste.mp3'),
])
def test_direct_download_url(url, expected):
    assert direct_download_url(url) == expected


@pytest.mark.parametrize('url, kind, host', [
    ('https://exemple.fr/a/b/Indice%20final.MP3', 'file', 'exemple.fr'),
    ('https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'stream', 'YouTube'),
    ('https://youtu.be/dQw4w9WgXcQ', 'stream', 'YouTube'),
    ('https://soundcloud.com/artiste/morceau', 'stream', 'SoundCloud'),
    ('https://vocaroo.com/1abcDEF', 'stream', 'Vocaroo'),
    ('https://drive.google.com/file/d/1AbCdEfGhIjKlMnOp/view', 'share', 'Google Drive'),
])
def test_classify_url(url, kind, host):
    link = classify_url(url)
    assert (link.kind, link.host) == (kind, host)


@pytest.mark.parametrize('url', [
    'https://www.geocaching.com/geocache/GC12345',
    'https://www.youtube.com/channel/UCabc',
    'https://soundcloud.com/artiste',
    'https://exemple.fr/image.png',
    'mailto:owner@example.com',
])
def test_classify_url_ignores_other_links(url):
    assert classify_url(url) is None


def test_find_audio_links_in_description():
    html = '''
    <p>Écoutez <a href="https://www.dropbox.com/s/abc/indice.mp3?dl=0">ce fichier</a>.</p>
    <audio controls><source src="https://exemple.fr/son.ogg" type="audio/ogg"></audio>
    <iframe src="https://www.youtube.com/embed/dQw4w9WgXcQ"></iframe>
    <object data="player.swf"><param name="flashvars" value="file=http://vieux.site/morse.mp3&amp;autostart=0"></object>
    <a href="https://www.dropbox.com/s/abc/indice.mp3?dl=0">doublon</a>
    <a href="https://www.geocaching.com/play">jouer</a>
    Lien en clair : https://autre.fr/dtmf.wav
    <a href="/images/x.png">image</a>
    '''
    links = find_audio_links(html)
    assert [(l.kind, l.url) for l in links] == [
        ('file', 'https://www.dropbox.com/s/abc/indice.mp3?dl=0'),
        ('file', 'https://exemple.fr/son.ogg'),
        ('stream', 'https://www.youtube.com/embed/dQw4w9WgXcQ'),
        ('file', 'http://vieux.site/morse.mp3'),
        ('file', 'https://autre.fr/dtmf.wav'),
    ]
    assert links[0].label == 'ce fichier'
    assert links[0].download_url.endswith('dl=1')


def test_find_audio_links_empty():
    assert find_audio_links('') == []
    assert find_audio_links('<p>Aucun son ici.</p>') == []


@pytest.fixture
def fake_network(monkeypatch):
    calls = []
    responses = {}

    def fake_download(url, timeout_sec=20, max_bytes=0):
        calls.append(url)
        if url not in responses:
            raise ConnectionError('hors ligne')
        return responses[url]

    import gc_backend.geocaches.image_storage as storage

    monkeypatch.setattr(storage, 'download_image', fake_download)
    return responses, calls


def test_download_converts_share_links(fake_network):
    responses, calls = fake_network
    responses['https://www.dropbox.com/s/a/x.mp3?dl=1'] = (b'ID3\x03\x00\x00\x00\x00\x00\x00', 'audio/mpeg', 200)
    content, used = download_audio('https://www.dropbox.com/s/a/x.mp3?dl=0')
    assert content.startswith(b'ID3') and used.endswith('dl=1')


def test_download_rejects_web_pages(fake_network):
    responses, _calls = fake_network
    responses['https://drive.google.com/uc?export=download&id=1AbCdEfGhIjKlMnOp'] = (
        b'<!DOCTYPE html><html>Virus scan warning</html>', 'text/html', 200)
    with pytest.raises(AudioSourceError, match='Google Drive'):
        download_audio('https://drive.google.com/file/d/1AbCdEfGhIjKlMnOp/view')


def test_download_errors_are_readable(fake_network):
    responses, _calls = fake_network
    responses['https://exemple.fr/404.mp3'] = (b'introuvable', 'text/plain', 404)
    with pytest.raises(AudioSourceError, match='HTTP 404'):
        download_audio('https://exemple.fr/404.mp3')
    with pytest.raises(AudioSourceError, match='Téléchargement impossible'):
        download_audio('https://exemple.fr/hors-ligne.mp3')


def test_private_addresses_are_refused():
    with pytest.raises(AudioSourceError, match='refusée'):
        download_audio('http://127.0.0.1/son.mp3')


def test_uploaded_file_decoding():
    import base64

    assert sources.decode_uploaded_file(base64.b64encode(b'RIFF1234').decode()) == b'RIFF1234'
    assert sources.decode_uploaded_file('data:audio/wav;base64,' + base64.b64encode(b'abc').decode()) == b'abc'
    with pytest.raises(AudioSourceError):
        sources.decode_uploaded_file('pas du base64 !')
