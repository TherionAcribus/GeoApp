"""D'où viennent les sons : fichier déposé, adresse, liens de la description d'une géocache.

geocaching.com n'héberge pas de fichiers audio : ils sont en lien dans la
description (Dropbox, Google Drive, sites personnels) ou intégrés depuis un site
d'écoute (YouTube, SoundCloud…), d'où on ne peut pas les télécharger simplement.
Les liens de partage Dropbox et Google Drive sont convertis en téléchargement direct.
"""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urljoin, urlsplit, urlunsplit

from loguru import logger

MAX_AUDIO_BYTES = 60 * 1024 * 1024
DOWNLOAD_TIMEOUT = 30

AUDIO_EXTENSIONS = (
    '.mp3', '.wav', '.wave', '.ogg', '.oga', '.opus', '.flac', '.m4a', '.m4b', '.aac', '.aif', '.aiff',
    '.aifc', '.wma', '.mp2', '.amr', '.mid', '.midi',
)
# Sites d'écoute : le son n'y est pas téléchargeable par un lien direct.
STREAM_HOSTS = {
    'soundcloud.com': 'SoundCloud', 'youtube.com': 'YouTube', 'youtu.be': 'YouTube',
    'youtube-nocookie.com': 'YouTube', 'vocaroo.com': 'Vocaroo', 'voca.ro': 'Vocaroo', 'clyp.it': 'Clyp',
    'mixcloud.com': 'Mixcloud', 'spotify.com': 'Spotify', 'deezer.com': 'Deezer', 'bandcamp.com': 'Bandcamp',
    'vimeo.com': 'Vimeo', 'dailymotion.com': 'Dailymotion', 'audiomack.com': 'Audiomack',
    'speakpipe.com': 'SpeakPipe', 'sndup.net': 'Sndup',
}

_EMBEDDED_URL_RE = re.compile(
    r'https?://[^\s"\'<>()]+?\.(?:' + '|'.join(ext[1:] for ext in AUDIO_EXTENSIONS) + r')(?:\?[^\s"\'<>()]*)?(?=[\s"\'<>()&]|$)',
    re.IGNORECASE,
)
_DATA_URL_RE = re.compile(r'^data:[\w.+/-]*;base64,(.*)$', re.IGNORECASE | re.DOTALL)


class AudioSourceError(Exception):
    """Le son n'a pas pu être obtenu (message en français, montrable tel quel)."""


@dataclass
class AudioLink:
    url: str
    """Adresse telle qu'écrite dans la description (rendue absolue)."""
    download_url: Optional[str]
    """Adresse de téléchargement direct, ou ``None`` pour un site d'écoute."""
    label: str
    """Texte du lien ou nom du fichier."""
    kind: str
    """``file`` (fichier audio), ``share`` (partage Drive à vérifier) ou ``stream`` (site d'écoute)."""
    host: str = ''

    def to_dict(self) -> dict:
        return {'url': self.url, 'download_url': self.download_url, 'label': self.label,
                'kind': self.kind, 'host': self.host}


# ---------------------------------------------------------------------------
# Fichier déposé
# ---------------------------------------------------------------------------


def decode_uploaded_file(value: str) -> bytes:
    raw = value.strip()
    match = _DATA_URL_RE.match(raw)
    if match:
        raw = match.group(1)
    try:
        return base64.b64decode(re.sub(r'\s+', '', raw), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AudioSourceError('Fichier déposé illisible (base64 attendu).') from exc


# ---------------------------------------------------------------------------
# Liens de partage
# ---------------------------------------------------------------------------


def _host(url: str) -> str:
    try:
        host = (urlsplit(url).hostname or '').lower()
    except ValueError:
        return ''
    return host[4:] if host.startswith('www.') else host


def _stream_service(host: str) -> Optional[str]:
    for domain, name in STREAM_HOSTS.items():
        if host == domain or host.endswith('.' + domain):
            return name
    return None


def _has_audio_extension(url: str) -> bool:
    try:
        path = unquote(urlsplit(url).path).lower()
    except ValueError:
        return False
    return path.endswith(AUDIO_EXTENSIONS)


def direct_download_url(url: str) -> str:
    """Adresse de téléchargement direct pour un lien de partage Dropbox ou Google Drive."""
    parts = urlsplit(url)
    host = _host(url)
    if host in ('dropbox.com', 'dl.dropbox.com'):
        query = [kv for kv in parts.query.split('&') if kv and not kv.startswith(('dl=', 'raw='))]
        query.append('dl=1')
        return urlunsplit((parts.scheme or 'https', parts.netloc, parts.path, '&'.join(query), ''))
    if host == 'drive.google.com':
        file_id = None
        match = re.search(r'/file/d/([\w-]{10,})', parts.path)
        if match:
            file_id = match.group(1)
        else:
            file_id = (parse_qs(parts.query).get('id') or [None])[0]
        if file_id:
            return f'https://drive.google.com/uc?export=download&id={file_id}'
    return url


def classify_url(url: str, label: str = '') -> Optional[AudioLink]:
    url = url.strip()
    if not url.lower().startswith(('http://', 'https://')):
        return None
    host = _host(url)
    service = _stream_service(host)
    if service:
        if service == 'YouTube' and not re.search(r'(watch\?|youtu\.be/|/embed/|/shorts/|/live/)', url):
            return None  # chaîne, page d'accueil : pas un son précis
        if service == 'SoundCloud' and urlsplit(url).path.strip('/').count('/') < 1 and 'api.soundcloud.com' not in url:
            return None  # page d'un compte
        return AudioLink(url, None, label or service, 'stream', service)
    if host == 'drive.google.com' and ('/file/d/' in url or 'id=' in url):
        return AudioLink(url, direct_download_url(url), label or 'Google Drive', 'share', 'Google Drive')
    if _has_audio_extension(url):
        name = unquote(urlsplit(url).path.rsplit('/', 1)[-1])
        return AudioLink(url, direct_download_url(url), label or name, 'file', host)
    return None


# ---------------------------------------------------------------------------
# Liens d'une description HTML
# ---------------------------------------------------------------------------


def find_audio_links(html: str, base_url: str = 'https://www.geocaching.com/') -> List[AudioLink]:
    """Liens vers des sons dans le HTML d'une description, sans doublons, dans l'ordre."""
    if not html or not html.strip():
        return []
    candidates: List[Tuple[str, str]] = []
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, 'html.parser')
        for tag in soup.find_all(['a', 'audio', 'source', 'embed', 'iframe', 'object', 'param', 'video']):
            label = tag.get_text(' ', strip=True) if tag.name == 'a' else ''
            for attr in ('href', 'src', 'data', 'value', 'data-src'):
                value = tag.get(attr)
                if isinstance(value, str) and value.strip():
                    candidates.append((value.strip(), label))
    except Exception as exc:  # noqa: BLE001 - HTML abîmé : on se rabat sur le texte brut
        logger.info('[audio] analyse HTML impossible : {}', exc)
    # Adresses en clair, ou cachées dans les paramètres d'un ancien lecteur Flash (« player.swf?file=… »).
    candidates.extend((m.group(0), '') for m in _EMBEDDED_URL_RE.finditer(unquote(html)))

    links: List[AudioLink] = []
    seen = set()
    for raw_url, label in candidates:
        if not raw_url.lower().startswith(('http://', 'https://')):
            inner = _EMBEDDED_URL_RE.search(unquote(raw_url))
            raw_url = inner.group(0) if inner else urljoin(base_url, raw_url)
        url = raw_url
        link = classify_url(url, label[:120])
        if link is None:
            for match in _EMBEDDED_URL_RE.finditer(unquote(url)):
                inner = match.group(0)
                if inner != url:
                    link = classify_url(inner, label[:120])
                    break
        if link is None:
            continue
        key = link.download_url or link.url
        if key in seen:
            continue
        seen.add(key)
        links.append(link)
    return links


# ---------------------------------------------------------------------------
# Téléchargement
# ---------------------------------------------------------------------------


def download_audio(url: str) -> Tuple[bytes, str]:
    """Télécharge un son ; renvoie ses octets et l'adresse réellement utilisée."""
    from gc_backend.geocaches.image_storage import download_image

    target = direct_download_url(url)
    try:
        content, content_type, status = download_image(target, timeout_sec=DOWNLOAD_TIMEOUT, max_bytes=MAX_AUDIO_BYTES)
    except ValueError as exc:
        message = str(exc)
        if 'too large' in message:
            raise AudioSourceError(f'Fichier trop volumineux (plus de {MAX_AUDIO_BYTES // (1024 * 1024)} Mo).') from exc
        raise AudioSourceError(f'Adresse refusée : {message}') from exc
    except Exception as exc:  # noqa: BLE001 - réseau, certificat, délai
        raise AudioSourceError(f'Téléchargement impossible : {exc}') from exc
    if status >= 400:
        raise AudioSourceError(f'Le serveur a répondu HTTP {status}.')
    if not content:
        raise AudioSourceError('Le serveur a renvoyé un fichier vide.')
    from .structure import detect_format

    head = content[:512].lstrip().lower()
    looks_html = head.startswith((b'<!doctype html', b'<html'))
    looks_audio = content.startswith(b'ID3') or detect_format(content) is not None
    if looks_html or ('text/html' in (content_type or '').lower() and not looks_audio):
        host = _host(target)
        hint = ''
        if host == 'drive.google.com':
            hint = ' Google Drive demande une confirmation (fichier volumineux ou non partagé) : téléchargez-le à la main.'
        raise AudioSourceError("Le lien renvoie une page web, pas un fichier audio." + hint)
    return content, target
