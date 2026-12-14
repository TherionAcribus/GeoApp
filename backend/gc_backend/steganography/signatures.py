"""Reconnaissance de fichiers par signature (« magic bytes »).

Deux usages :
- ``identify`` : que contient ce bloc d'octets (données de fin de fichier,
  flux extrait) ?
- ``scan`` : où se cachent des fichiers dans l'image ?

Dans les pixels compressés, seules les signatures **fortes** (au moins
6 octets, ou vérifiées par leur en-tête) sont retenues : une signature de
3 octets apparaît par hasard environ une fois tous les 16 Mo de données
aléatoires, et bien plus souvent dans des données compressées non uniformes.
"""

from __future__ import annotations

import io
import re
import struct
import zipfile
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional


@dataclass(frozen=True)
class Signature:
    file_type: str
    label: str
    magic: bytes
    strong: bool
    validate: Optional[Callable[[bytes, int], bool]] = None
    magic_offset: int = 0
    """Position de la signature dans le fichier (``ftyp`` est à +4, ``ustar`` à +257)."""


def _zip_ok(raw: bytes, pos: int) -> bool:
    head = raw[pos:pos + 30]
    if len(head) < 30:
        return False
    version, _flags, method = struct.unpack('<HHH', head[4:10])
    name_len, extra_len = struct.unpack('<HH', head[26:30])
    if version > 63 or method not in (0, 1, 6, 8, 9, 12, 14, 93, 95, 98, 99) or not 0 < name_len < 512 or extra_len > 4096:
        return False
    name = raw[pos + 30:pos + 30 + name_len]
    return len(name) == name_len and all(32 <= b < 127 or b >= 0x80 for b in name)


def _gzip_ok(raw: bytes, pos: int) -> bool:
    head = raw[pos:pos + 10]
    return len(head) == 10 and head[3] < 0x20 and head[9] in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 255)


def _jpeg_ok(raw: bytes, pos: int) -> bool:
    head = raw[pos:pos + 12]
    if len(head) < 12 or head[3] not in (0xE0, 0xE1, 0xDB, 0xEE, 0xE2, 0xC0, 0xC4, 0xFE):
        return False
    seg_len = struct.unpack('>H', head[4:6])[0]
    return 2 <= seg_len <= 0xFFFF


def _bmp_ok(raw: bytes, pos: int) -> bool:
    head = raw[pos:pos + 30]
    if len(head) < 30:
        return False
    size, _r, offset, dib = struct.unpack('<IIII', head[2:18])
    return 26 <= offset <= size and dib in (12, 40, 52, 56, 64, 108, 124) and size <= len(raw) - pos + 16


def _riff_ok(kind: bytes) -> Callable[[bytes, int], bool]:
    def check(raw: bytes, pos: int) -> bool:
        return raw[pos + 8:pos + 12] == kind
    return check


def _mp3_ok(raw: bytes, pos: int) -> bool:
    head = raw[pos:pos + 10]
    return len(head) == 10 and head[3] in (2, 3, 4) and all(b < 0x80 for b in head[6:10])


def _ftyp_ok(raw: bytes, pos: int) -> bool:
    brand = raw[pos + 8:pos + 12]
    return len(brand) == 4 and all(48 <= b < 123 or b == 32 for b in brand)


SIGNATURES: List[Signature] = [
    Signature('zip', 'Archive ZIP', b'PK\x03\x04', True, _zip_ok),
    Signature('rar', 'Archive RAR', b'Rar!\x1a\x07', True),
    Signature('7z', 'Archive 7-Zip', b"7z\xbc\xaf\x27\x1c", True),
    Signature('gzip', 'Archive gzip', b'\x1f\x8b\x08', False, _gzip_ok),
    Signature('bzip2', 'Archive bzip2', b'BZh', False, lambda r, p: r[p + 3:p + 4].isdigit() and r[p + 4:p + 10] == b'1AY&SY'),
    Signature('pdf', 'Document PDF', b'%PDF-', True),
    Signature('png', 'Image PNG', b'\x89PNG\r\n\x1a\n', True),
    Signature('jpeg', 'Image JPEG', b'\xff\xd8\xff', True, _jpeg_ok),
    Signature('gif', 'Image GIF', b'GIF89a', True),
    Signature('gif', 'Image GIF', b'GIF87a', True),
    Signature('bmp', 'Image BMP', b'BM', False, _bmp_ok),
    Signature('webp', 'Image WebP', b'RIFF', False, _riff_ok(b'WEBP')),
    Signature('wav', 'Son WAV', b'RIFF', False, _riff_ok(b'WAVE')),
    Signature('avi', 'Vidéo AVI', b'RIFF', False, _riff_ok(b'AVI ')),
    Signature('mp3', 'Son MP3 (balise ID3)', b'ID3', False, _mp3_ok),
    Signature('ogg', 'Son ou vidéo Ogg', b'OggS\x00', True),
    Signature('flac', 'Son FLAC', b'fLaC\x00', True),
    Signature('mp4', 'Vidéo MP4 / MOV', b'ftyp', False, _ftyp_ok, magic_offset=4),
    Signature('sqlite', 'Base SQLite', b'SQLite format 3\x00', True),
    Signature('tar', 'Archive TAR', b'ustar', False, lambda r, p: r[p + 257:p + 262] == b'ustar', magic_offset=257),
    Signature('elf', 'Exécutable ELF', b'\x7fELF', True, lambda r, p: r[p + 4:p + 5] in (b'\x01', b'\x02')),
    Signature('xml', 'Document XML', b'<?xml', True),
    Signature('html', 'Page HTML', b'<!DOCTYPE html', True),
    Signature('html', 'Page HTML', b'<html', True),
]

_BY_TYPE: Dict[str, Signature] = {}
for _sig in SIGNATURES:
    _BY_TYPE.setdefault(_sig.file_type, _sig)


def label_for(file_type: str) -> str:
    sig = _BY_TYPE.get(file_type)
    return sig.label if sig else file_type


def identify(data: bytes) -> Optional[str]:
    """Type de fichier dont ``data`` commence par la signature, ou ``None``."""
    for sig in SIGNATURES:
        if sig.magic_offset:
            if data[sig.magic_offset:sig.magic_offset + len(sig.magic)] != sig.magic:
                continue
        elif not data.startswith(sig.magic):
            continue
        if sig.validate is None or sig.validate(data, 0):
            return sig.file_type
    return None


@dataclass
class SignatureHit:
    file_type: str
    offset: int
    """Début du fichier imbriqué (signature décalée de ``magic_offset`` déjà prise en compte)."""
    strong: bool


def scan(raw: bytes, start: int = 0, end: Optional[int] = None, *, strong_only: bool = False) -> List[SignatureHit]:
    """Toutes les signatures trouvées entre ``start`` et ``end``."""
    end = len(raw) if end is None else end
    hits: List[SignatureHit] = []
    for sig in SIGNATURES:
        if strong_only and not sig.strong:
            continue
        pos = raw.find(sig.magic, start + sig.magic_offset, end)
        while pos >= 0:
            file_pos = pos - sig.magic_offset
            if file_pos >= start and (sig.validate is None or sig.validate(raw, file_pos)):
                hits.append(SignatureHit(sig.file_type, file_pos, sig.strong))
            pos = raw.find(sig.magic, pos + 1, end)
    hits.sort(key=lambda h: h.offset)
    # Une même position n'est comptée qu'une fois (GIF87a/GIF89a, variantes RIFF…).
    unique: List[SignatureHit] = []
    seen = set()
    for hit in hits:
        if hit.offset not in seen:
            seen.add(hit.offset)
            unique.append(hit)
    return unique


# ---------------------------------------------------------------------------
# Aperçu du contenu d'une archive ZIP
# ---------------------------------------------------------------------------

_TEXT_EXTENSIONS = re.compile(r'\.(txt|md|csv|json|xml|html?|gpx|loc|kml|ini|log)$', re.IGNORECASE)


def describe_zip(data: bytes, max_entries: int = 20, max_preview: int = 4096) -> Optional[Dict[str, object]]:
    """Liste le contenu d'un ZIP et lit le premier fichier texte non chiffré.

    ``data`` commence au premier en-tête local ; des octets en trop après la
    fin de l'archive ne gênent pas ``zipfile``.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        infos = archive.infolist()
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError):
        return None
    entries = []
    encrypted = False
    preview: Optional[Dict[str, str]] = None
    for info in infos[:max_entries]:
        is_encrypted = bool(info.flag_bits & 0x1)
        encrypted = encrypted or is_encrypted
        entries.append({'name': info.filename, 'size': info.file_size, 'encrypted': is_encrypted})
        if preview is None and not is_encrypted and not info.is_dir() and info.file_size <= max_preview * 4:
            if _TEXT_EXTENSIONS.search(info.filename) or info.file_size <= 256:
                try:
                    content = archive.read(info)[:max_preview]
                except Exception:  # noqa: BLE001 - archive abîmée : on garde la liste
                    continue
                text = decode_text(content)
                if text is not None:
                    preview = {'name': info.filename, 'text': text}
    return {
        'entries': entries,
        'entry_count': len(infos),
        'encrypted': encrypted,
        'text_preview': preview,
    }


# ---------------------------------------------------------------------------
# Texte et aperçus
# ---------------------------------------------------------------------------

def printable_ratio(text: str) -> float:
    if not text:
        return 0.0
    good = sum(1 for ch in text if ch.isprintable() or ch in '\r\n\t')
    return good / len(text)


def decode_text(data: bytes, min_ratio: float = 0.9) -> Optional[str]:
    """Décode ``data`` en texte lisible (UTF-8, UTF-16 avec BOM, puis Latin-1), ou ``None``."""
    if not data:
        return None
    data = data.rstrip(b'\x00')
    if not data:
        return None
    candidates = []
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        candidates.append('utf-16')
    candidates += ['utf-8', 'latin-1']
    for encoding in candidates:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if encoding == 'latin-1' and sum(1 for b in data if b < 0x20 and b not in (9, 10, 13)) > 0:
            return None
        if printable_ratio(text) >= min_ratio:
            return text.lstrip('﻿')
    return None


def hex_preview(data: bytes, limit: int = 64) -> str:
    chunk = data[:limit]
    text = ' '.join(f'{b:02x}' for b in chunk)
    return text + (' …' if len(data) > limit else '')


def preview_of(data: bytes, text_limit: int = 2000) -> str:
    text = decode_text(data)
    if text is not None:
        text = text.strip()
        return text[:text_limit] + ('…' if len(text) > text_limit else '')
    return hex_preview(data)
