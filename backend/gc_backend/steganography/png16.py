"""Décodage des PNG à 16 bits par composante, sans perte des bits faibles.

Pillow ouvre un PNG RGB ou RGBA de 48/64 bits en mode 8 bits et jette l'octet
faible de chaque composante (spec § 2.3) : précisément les bits où l'on cache
un message. Ce module refait le décodage : concaténation des IDAT, ``zlib``,
puis annulation des filtres PNG, en Python pur.

Chaque composante est rendue sous forme de deux plans d'octets (fort et
faible), ce qui permet de traiter les plans de bits 0-7 (octet faible) et
8-15 (octet fort) avec les mêmes outils que les images 8 bits.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from typing import Dict, List, Tuple

from .file_structure import FileStructure

# Au-delà, le décodage Python pur devient trop lent pour l'atelier.
MAX_PNG16_PIXELS = 4_000_000

_CHANNELS_BY_COLOR_TYPE = {0: ['L'], 2: ['R', 'G', 'B'], 4: ['L', 'A'], 6: ['R', 'G', 'B', 'A']}


class Png16Error(ValueError):
    pass


@dataclass
class Png16Image:
    width: int
    height: int
    channels: List[str]
    planes: Dict[str, Tuple[bytes, bytes]]
    """Canal → (octets forts, octets faibles), un octet par pixel, ligne par ligne."""

    def sample(self, channel: str, x: int, y: int) -> int:
        hi, lo = self.planes[channel]
        i = y * self.width + x
        return (hi[i] << 8) | lo[i]


def is_png16(structure: FileStructure) -> bool:
    ihdr = _ihdr(structure)
    return bool(ihdr) and ihdr['bit_depth'] == 16 and ihdr['color_type'] in _CHANNELS_BY_COLOR_TYPE


def _ihdr(structure: FileStructure) -> dict:
    for seg in structure.segments:
        if seg.name == 'IHDR':
            return seg.info
    return {}


def decode_png16(raw: bytes, structure: FileStructure) -> Png16Image:
    ihdr = _ihdr(structure)
    if not ihdr or ihdr.get('bit_depth') != 16:
        raise Png16Error("Ce n'est pas un PNG à 16 bits par composante.")
    if ihdr.get('interlace'):
        raise Png16Error('PNG entrelacé (Adam7) : non pris en charge.')
    channels = _CHANNELS_BY_COLOR_TYPE.get(ihdr['color_type'])
    if channels is None:
        raise Png16Error('Type de couleur PNG non pris en charge.')
    width, height = ihdr['width'], ihdr['height']
    if width * height > MAX_PNG16_PIXELS:
        raise Png16Error(f'Image trop grande pour le décodage 16 bits ({width * height} pixels).')

    compressed = b''.join(
        raw[seg.data_offset:seg.data_offset + seg.data_length]
        for seg in structure.segments if seg.name == 'IDAT'
    )
    try:
        data = zlib.decompress(compressed)
    except zlib.error as exc:
        raise Png16Error(f'Données compressées invalides : {exc}') from exc

    bpp = 2 * len(channels)
    stride = width * bpp
    if len(data) < height * (stride + 1):
        raise Png16Error('Données de pixels tronquées.')

    pixels = bytearray(height * stride)
    prev = bytearray(stride)
    pos = 0
    for y in range(height):
        ftype = data[pos]
        line = bytearray(data[pos + 1:pos + 1 + stride])
        pos += stride + 1
        _unfilter(ftype, line, prev, bpp)
        pixels[y * stride:(y + 1) * stride] = line
        prev = line

    planes: Dict[str, Tuple[bytes, bytes]] = {}
    for index, channel in enumerate(channels):
        hi = bytes(pixels[2 * index::bpp])
        lo = bytes(pixels[2 * index + 1::bpp])
        planes[channel] = (hi, lo)
    return Png16Image(width, height, channels, planes)


def _unfilter(ftype: int, line: bytearray, prev: bytearray, bpp: int) -> None:
    n = len(line)
    if ftype == 0:
        return
    if ftype == 1:  # Sub
        for i in range(bpp, n):
            line[i] = (line[i] + line[i - bpp]) & 0xFF
    elif ftype == 2:  # Up
        line[:] = bytes((a + b) & 0xFF for a, b in zip(line, prev))
    elif ftype == 3:  # Average
        for i in range(bpp):
            line[i] = (line[i] + (prev[i] >> 1)) & 0xFF
        for i in range(bpp, n):
            line[i] = (line[i] + ((line[i - bpp] + prev[i]) >> 1)) & 0xFF
    elif ftype == 4:  # Paeth
        for i in range(bpp):
            line[i] = (line[i] + prev[i]) & 0xFF
        for i in range(bpp, n):
            a = line[i - bpp]
            b = prev[i]
            c = prev[i - bpp]
            p = a + b - c
            pa = abs(p - a)
            pb = abs(p - b)
            pc = abs(p - c)
            if pa <= pb and pa <= pc:
                pred = a
            elif pb <= pc:
                pred = b
            else:
                pred = c
            line[i] = (line[i] + pred) & 0xFF
    else:
        raise Png16Error(f'Filtre PNG inconnu ({ftype}).')


def encode_png16(width: int, height: int, channels: List[str], samples: Dict[str, List[int]], filter_type: int = 0) -> bytes:
    """Fabrique un PNG 16 bits (pour les tests et le corpus), avec le filtre PNG ``filter_type`` (0 à 4)."""
    color_type = {('L',): 0, ('R', 'G', 'B'): 2, ('L', 'A'): 4, ('R', 'G', 'B', 'A'): 6}[tuple(channels)]
    bpp = 2 * len(channels)
    rows = []
    prev = bytes(width * bpp)
    for y in range(height):
        line = bytearray()
        for x in range(width):
            for ch in channels:
                line += struct.pack('>H', samples[ch][y * width + x])
        filtered = bytearray(len(line))
        for i, value in enumerate(line):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if filter_type == 0:
                pred = 0
            elif filter_type == 1:
                pred = a
            elif filter_type == 2:
                pred = b
            elif filter_type == 3:
                pred = (a + b) >> 1
            else:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
            filtered[i] = (value - pred) & 0xFF
        rows.append(bytes([filter_type]) + bytes(filtered))
        prev = bytes(line)

    def chunk(ctype: bytes, payload: bytes) -> bytes:
        return struct.pack('>I', len(payload)) + ctype + payload + struct.pack('>I', zlib.crc32(ctype + payload) & 0xFFFFFFFF)

    return (
        b'\x89PNG\r\n\x1a\n'
        + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 16, color_type, 0, 0, 0))
        + chunk(b'IDAT', zlib.compress(b''.join(rows)))
        + chunk(b'IEND', b'')
    )
