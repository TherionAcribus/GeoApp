"""Découpage de la structure d'un fichier image et repérage de sa fin logique.

On lit le fichier comme le ferait un décodeur strict : blocs PNG jusqu'à IEND,
segments JPEG jusqu'à EOI, blocs GIF jusqu'au trailer, taille déclarée pour BMP
et WebP. Tout ce qui suit la fin logique est une donnée ajoutée.

Chaque segment indique s'il porte les pixels compressés (``pixel_data``) : la
recherche de signatures y est plus stricte, pour éviter les faux positifs.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'

# Blocs PNG décrits par la norme (et ses extensions courantes : APNG, eXIf).
STANDARD_PNG_CHUNKS = {
    b'IHDR', b'PLTE', b'IDAT', b'IEND',
    b'tRNS', b'cHRM', b'gAMA', b'iCCP', b'sBIT', b'sRGB', b'cICP', b'mDCv', b'cLLi',
    b'tEXt', b'zTXt', b'iTXt',
    b'bKGD', b'hIST', b'pHYs', b'sPLT', b'eXIf', b'tIME',
    b'acTL', b'fcTL', b'fdAT',
    b'oFFs', b'pCAL', b'sCAL', b'sTER', b'gIFg', b'gIFx', b'gIFt', b'dSIG', b'fRAc',
}
# Blocs privés courants laissés par des logiciels (pas des indices).
KNOWN_PRIVATE_PNG_CHUNKS = {
    b'iDOT',   # macOS (décodage parallèle)
    b'vpAg',   # ImageMagick (taille du canevas virtuel)
    b'prVW',   # Fireworks
    b'mkBF', b'mkTS', b'mkBS', b'mkBT',  # Fireworks
    b'caNv',   # ImageMagick
    b'orNT',   # ImageMagick (orientation)
    b'npTc',   # Android (images 9-patch)
    b'CgBI',   # PNG optimisé d'Apple (iOS)
    b'meTa',   # Paint.NET
    b'IDOT',
}

# Marqueurs JPEG sans champ de longueur.
_JPEG_STANDALONE = {0x01, 0xD8, 0xD9} | set(range(0xD0, 0xD8))
_JPEG_MARKER_NAMES = {
    0xC0: 'SOF0', 0xC1: 'SOF1', 0xC2: 'SOF2', 0xC3: 'SOF3', 0xC4: 'DHT', 0xC5: 'SOF5',
    0xC6: 'SOF6', 0xC7: 'SOF7', 0xC9: 'SOF9', 0xCA: 'SOF10', 0xCB: 'SOF11', 0xCC: 'DAC',
    0xCD: 'SOF13', 0xCE: 'SOF14', 0xCF: 'SOF15', 0xD8: 'SOI', 0xD9: 'EOI', 0xDA: 'SOS',
    0xDB: 'DQT', 0xDC: 'DNL', 0xDD: 'DRI', 0xDE: 'DHP', 0xDF: 'EXP', 0xFE: 'COM',
}


@dataclass
class Segment:
    """Un élément de la structure : bloc PNG, segment JPEG, bloc GIF…"""

    name: str
    offset: int
    """Début de l'élément (en-tête compris)."""
    length: int
    """Taille totale de l'élément (en-tête compris)."""
    data_offset: int
    data_length: int
    pixel_data: bool = False
    info: Dict[str, Any] = field(default_factory=dict)

    @property
    def end(self) -> int:
        return self.offset + self.length


@dataclass
class FileStructure:
    format: Optional[str]
    """``PNG``, ``JPEG``, ``GIF``, ``BMP``, ``WEBP`` ou ``None`` (inconnu)."""
    size: int
    logical_end: int
    """Fin du fichier telle que la voit un décodeur. Égale à ``size`` s'il n'y a rien après."""
    segments: List[Segment] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    """Anomalies de structure (bloc tronqué, CRC faux…)."""

    @property
    def trailing_length(self) -> int:
        return max(0, self.size - self.logical_end)

    def segment_at(self, offset: int) -> Optional[Segment]:
        for seg in self.segments:
            if seg.offset <= offset < seg.end:
                return seg
        return None


def detect_format(raw: bytes) -> Optional[str]:
    if raw.startswith(PNG_SIGNATURE):
        return 'PNG'
    if raw.startswith(b'\xff\xd8\xff'):
        return 'JPEG'
    if raw[:6] in (b'GIF87a', b'GIF89a'):
        return 'GIF'
    if raw.startswith(b'BM') and len(raw) >= 26:
        return 'BMP'
    if raw.startswith(b'RIFF') and raw[8:12] == b'WEBP':
        return 'WEBP'
    return None


def parse_structure(raw: bytes) -> FileStructure:
    fmt = detect_format(raw)
    parser = {
        'PNG': _parse_png,
        'JPEG': _parse_jpeg,
        'GIF': _parse_gif,
        'BMP': _parse_bmp,
        'WEBP': _parse_webp,
    }.get(fmt or '')
    structure = FileStructure(format=fmt, size=len(raw), logical_end=len(raw))
    if parser is not None:
        parser(raw, structure)
    return structure


# ---------------------------------------------------------------------------
# PNG
# ---------------------------------------------------------------------------

def _parse_png(raw: bytes, st: FileStructure) -> None:
    st.segments.append(Segment('signature', 0, 8, 0, 8))
    pos = 8
    size = len(raw)
    while pos + 8 <= size:
        length = struct.unpack('>I', raw[pos:pos + 4])[0]
        ctype = raw[pos + 4:pos + 8]
        end = pos + 12 + length
        if length > 0x7FFFFFFF or end > size:
            st.errors.append(f'Bloc {_chunk_name(ctype)} tronqué à l\'octet {pos}.')
            st.logical_end = size
            return
        data = raw[pos + 8:pos + 8 + length]
        crc = struct.unpack('>I', raw[pos + 8 + length:end])[0]
        crc_ok = (zlib.crc32(ctype + data) & 0xFFFFFFFF) == crc
        name = _chunk_name(ctype)
        info: Dict[str, Any] = {'crc_ok': crc_ok}
        if not crc_ok:
            st.errors.append(f'CRC incorrect pour le bloc {name} à l\'octet {pos}.')
        if ctype == b'IHDR' and length >= 13:
            width, height, depth, color_type, _c, _f, interlace = struct.unpack('>IIBBBBB', data[:13])
            info.update(width=width, height=height, bit_depth=depth, color_type=color_type, interlace=interlace)
        st.segments.append(Segment(
            name, pos, end - pos, pos + 8, length,
            pixel_data=ctype in (b'IDAT', b'fdAT'),
            info=info,
        ))
        pos = end
        if ctype == b'IEND':
            st.logical_end = pos
            return
    st.errors.append('Bloc IEND absent : le fichier PNG est incomplet.')
    st.logical_end = size


def _chunk_name(ctype: bytes) -> str:
    return ctype.decode('latin-1')


def png_chunk_is_standard(name: str) -> bool:
    ctype = name.encode('latin-1', errors='replace')
    return ctype in STANDARD_PNG_CHUNKS or ctype in KNOWN_PRIVATE_PNG_CHUNKS or name == 'signature'


# ---------------------------------------------------------------------------
# JPEG
# ---------------------------------------------------------------------------

def _parse_jpeg(raw: bytes, st: FileStructure) -> None:
    size = len(raw)
    st.segments.append(Segment('SOI', 0, 2, 2, 0))
    pos = 2
    while pos < size:
        # Octets de remplissage 0xFF autorisés entre segments.
        if raw[pos] != 0xFF:
            st.errors.append(f'Marqueur JPEG attendu à l\'octet {pos}.')
            st.logical_end = size
            return
        while pos < size and raw[pos] == 0xFF:
            pos += 1
        if pos >= size:
            break
        marker = raw[pos]
        start = pos - 1
        pos += 1
        if marker == 0xD9:
            st.segments.append(Segment('EOI', start, 2, pos, 0))
            st.logical_end = pos
            return
        if marker in _JPEG_STANDALONE:
            st.segments.append(Segment(_jpeg_marker_name(marker), start, pos - start, pos, 0))
            continue
        if pos + 2 > size:
            break
        seg_len = struct.unpack('>H', raw[pos:pos + 2])[0]
        if seg_len < 2 or pos + seg_len > size:
            st.errors.append(f'Segment {_jpeg_marker_name(marker)} tronqué à l\'octet {start}.')
            st.logical_end = size
            return
        data_offset = pos + 2
        data_length = seg_len - 2
        info: Dict[str, Any] = {}
        if 0xE0 <= marker <= 0xEF:
            info['identifier'] = _app_identifier(raw[data_offset:data_offset + min(data_length, 40)])
        st.segments.append(Segment(
            _jpeg_marker_name(marker), start, 2 + seg_len, data_offset, data_length, info=info,
        ))
        pos += seg_len
        if marker == 0xDA:
            # Données compressées : 0xFF n'y apparaît que suivi de 0x00 ou d'un RSTn.
            scan_start = pos
            while True:
                idx = raw.find(b'\xff', pos)
                if idx < 0 or idx + 1 >= size:
                    st.errors.append('Fin d\'image (EOI) absente : le fichier JPEG est incomplet.')
                    st.segments.append(Segment('scan', scan_start, size - scan_start, scan_start, size - scan_start, pixel_data=True))
                    st.logical_end = size
                    return
                nxt = raw[idx + 1]
                if nxt == 0x00 or 0xD0 <= nxt <= 0xD7 or nxt == 0xFF:
                    pos = idx + 1 if nxt == 0xFF else idx + 2
                    continue
                st.segments.append(Segment('scan', scan_start, idx - scan_start, scan_start, idx - scan_start, pixel_data=True))
                pos = idx
                break
    st.errors.append('Fin d\'image (EOI) absente : le fichier JPEG est incomplet.')
    st.logical_end = size


def _jpeg_marker_name(marker: int) -> str:
    if 0xE0 <= marker <= 0xEF:
        return f'APP{marker - 0xE0}'
    if 0xD0 <= marker <= 0xD7:
        return f'RST{marker - 0xD0}'
    return _JPEG_MARKER_NAMES.get(marker, f'0xFF{marker:02X}')


def _app_identifier(head: bytes) -> str:
    """Identifiant en tête d'un segment APPn (``Exif``, ``JFIF``, URL XMP…)."""
    end = head.find(b'\x00')
    ident = head[:end] if end >= 0 else head[:16]
    try:
        text = ident.decode('ascii')
    except UnicodeDecodeError:
        return ''
    return text if text.isprintable() else ''


# ---------------------------------------------------------------------------
# GIF
# ---------------------------------------------------------------------------

def _gif_sub_blocks(raw: bytes, pos: int) -> tuple[int, bytes]:
    """Lit une suite de sous-blocs GIF ; renvoie (position après le terminateur, données)."""
    size = len(raw)
    parts: List[bytes] = []
    while pos < size:
        n = raw[pos]
        pos += 1
        if n == 0:
            return pos, b''.join(parts)
        if pos + n > size:
            raise ValueError('sous-bloc tronqué')
        parts.append(raw[pos:pos + n])
        pos += n
    raise ValueError('terminateur de sous-blocs absent')


def _parse_gif(raw: bytes, st: FileStructure) -> None:
    size = len(raw)
    if size < 13:
        st.errors.append('En-tête GIF tronqué.')
        return
    flags = raw[10]
    pos = 13
    st.segments.append(Segment('header', 0, 13, 0, 13))
    if flags & 0x80:
        gct = 3 * (1 << ((flags & 0x07) + 1))
        st.segments.append(Segment('global_palette', 13, gct, 13, gct))
        pos += gct
    try:
        while pos < size:
            block = raw[pos]
            start = pos
            if block == 0x3B:
                st.segments.append(Segment('trailer', pos, 1, pos, 0))
                st.logical_end = pos + 1
                return
            if block == 0x21:
                if pos + 2 > size:
                    raise ValueError('extension tronquée')
                label = raw[pos + 1]
                end, data = _gif_sub_blocks(raw, pos + 2)
                name = {0xF9: 'graphic_control', 0xFE: 'comment', 0x01: 'plain_text', 0xFF: 'application'}.get(label, f'extension_0x{label:02X}')
                info: Dict[str, Any] = {'label': label, 'payload': data}
                if label == 0xFF and len(data) >= 11:
                    info['application'] = data[:11].decode('latin-1')
                st.segments.append(Segment(name, start, end - start, pos + 2, end - pos - 2, info=info))
                pos = end
                continue
            if block == 0x2C:
                if pos + 10 > size:
                    raise ValueError('descripteur d\'image tronqué')
                lflags = raw[pos + 9]
                pos += 10
                if lflags & 0x80:
                    pos += 3 * (1 << ((lflags & 0x07) + 1))
                pos += 1  # taille minimale du code LZW
                end, _ = _gif_sub_blocks(raw, pos)
                st.segments.append(Segment('image', start, end - start, start, end - start, pixel_data=True))
                pos = end
                continue
            st.errors.append(f'Bloc GIF inconnu (0x{block:02X}) à l\'octet {pos}.')
            st.logical_end = size
            return
    except ValueError as exc:
        st.errors.append(f'Structure GIF invalide : {exc}.')
        st.logical_end = size
        return
    st.errors.append('Terminateur GIF absent : le fichier est incomplet.')
    st.logical_end = size


# ---------------------------------------------------------------------------
# BMP / WebP : taille déclarée dans l'en-tête
# ---------------------------------------------------------------------------

def _parse_bmp(raw: bytes, st: FileStructure) -> None:
    declared = struct.unpack('<I', raw[2:6])[0]
    pixel_offset = struct.unpack('<I', raw[10:14])[0]
    st.segments.append(Segment('header', 0, min(pixel_offset, len(raw)), 0, min(pixel_offset, len(raw))))
    if 0 < pixel_offset < len(raw):
        end = declared if pixel_offset < declared <= len(raw) else len(raw)
        st.segments.append(Segment('pixels', pixel_offset, end - pixel_offset, pixel_offset, end - pixel_offset, pixel_data=True))
    if pixel_offset < declared <= len(raw):
        st.logical_end = declared
    elif declared > len(raw):
        st.errors.append('Le fichier BMP est plus court que la taille déclarée.')


def _parse_webp(raw: bytes, st: FileStructure) -> None:
    declared = struct.unpack('<I', raw[4:8])[0] + 8
    declared += declared & 1  # bloc RIFF aligné sur 2 octets
    st.segments.append(Segment('RIFF', 0, min(declared, len(raw)), 12, max(0, min(declared, len(raw)) - 12), pixel_data=True))
    if declared <= len(raw):
        st.logical_end = declared
    else:
        st.errors.append('Le fichier WebP est plus court que la taille déclarée.')
