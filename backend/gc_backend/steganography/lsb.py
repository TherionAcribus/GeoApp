"""Extraction LSB paramétrable (spec § 7, lot 4).

Le flux de bits est lu pixel par pixel ; pour chaque pixel, canal par canal
(``channels``), et pour chaque canal les positions de ``bits`` dans l'ordre
``bit_order``. Une **source** est un couple (canal, position) : chaque source
est traduite d'un coup en caractères ``0``/``1`` par ``bytes.translate``, puis
les sources sont entrelacées par tranches — pas de boucle Python par pixel
(0,16 s pour 20 Mpx, spec § 2.1).

Préréglage « Steganography Online » (stylesuxx.github.io/steganography,
``script.js`` de la branche gh-pages, lu le 2026-12-15) : R, G, B, bit 0,
lignes ; chaque unité UTF-16 du texte est écrite **sur 8 bits au moins, sans
remplissage au-delà** (``charCodeAt(0).toString(2)`` complété à 8) ; aucun
terminateur, l'outil efface le bit 0 de toute l'image avant d'écrire. Le
décodeur du site lit 8 bits par 8 bits et perd tout caractère au-delà de 255 ;
``decode_variable_width`` retrouve les largeurs par programmation dynamique.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from .signatures import decode_text, identify, label_for
from .transforms import CHANNEL_ORDER, FrameBands

LENGTH_MODES = ('none', 'nul', 'u32be', 'u32le')
TEXT_MODES = ('auto', 'utf8', 'latin1', 'utf16be', 'utf16le', 'stylesuxx')
DEFAULT_MAX_BYTES = 1024 * 1024
MAX_DOWNLOAD_BYTES = 16 * 1024 * 1024
PREVIEW_BYTES = 4096

_BIT_TABLES = [bytes(48 + ((v >> bit) & 1) for v in range(256)) for bit in range(8)]


class LsbError(ValueError):
    """Paramètres d'extraction invalides (message montrable tel quel)."""


@dataclass(frozen=True)
class LsbParams:
    channels: str = 'RGB'
    """Canaux lus pour chaque pixel, dans l'ordre (R, G, B, A, L, I)."""
    bits: Tuple[int, ...] = (0,)
    """Positions de bit lues dans chaque composante."""
    bit_order: str = 'msb'
    """Ordre des positions dans une composante : ``msb`` (bit fort d'abord) ou ``lsb``."""
    scan: str = 'rows'
    """``rows`` (ligne par ligne) ou ``columns`` (colonne par colonne)."""
    x_reverse: bool = False
    y_reverse: bool = False
    byte_order: str = 'msb'
    """Assemblage des octets : premier bit lu = bit 7 (``msb``) ou bit 0 (``lsb``)."""
    offset: int = 0
    """Nombre de pixels sautés au début de la lecture."""
    length: str = 'nul'
    """``none``, ``nul`` (arrêt au premier octet nul), ``u32be``/``u32le`` (longueur en tête, en octets)."""
    text: str = 'auto'
    """Décodage du texte : ``auto``, ``utf8``, ``latin1``, ``utf16be``, ``utf16le``, ``stylesuxx``."""
    max_bytes: int = DEFAULT_MAX_BYTES
    frame: int = 0

    def describe(self) -> str:
        bits = ','.join(str(b) for b in self.bits)
        parts = [f'{self.channels} bit {bits}' if len(self.bits) == 1 else f'{self.channels} bits {bits}']
        if len(self.bits) > 1 and self.bit_order == 'lsb':
            parts.append('bits faibles d\'abord')
        if self.scan == 'columns':
            parts.append('par colonnes')
        if self.x_reverse or self.y_reverse:
            parts.append('lecture inversée')
        if self.byte_order == 'lsb':
            parts.append('octets LSB d\'abord')
        if self.offset:
            parts.append(f'départ au pixel {self.offset}')
        return ', '.join(parts)


PRESETS: Dict[str, Dict[str, Any]] = {
    'standard': {'channels': 'RGB', 'bits': (0,), 'length': 'nul', 'text': 'auto',
                 'bit_order': 'msb', 'scan': 'rows', 'byte_order': 'msb', 'offset': 0},
    'stylesuxx': {'channels': 'RGB', 'bits': (0,), 'length': 'none', 'text': 'stylesuxx',
                  'bit_order': 'msb', 'scan': 'rows', 'byte_order': 'msb', 'offset': 0},
}
PRESET_LABELS = {
    'standard': 'Standard (RGB, bit 0, arrêt au premier octet nul)',
    'stylesuxx': 'Steganography Online (stylesuxx)',
}


def parse_lsb_params(args: Dict[str, Any]) -> LsbParams:
    """Paramètres depuis un dict (JSON d'une route ou entrées d'un plugin).

    Un ``preset`` (autre que ``custom``) impose ses valeurs : les champs d'un
    formulaire gardent leurs valeurs par défaut et ne doivent pas l'écraser.
    """
    base: Dict[str, Any] = {}
    preset = str(args.get('preset') or '').strip()
    if preset and preset != 'custom':
        if preset not in PRESETS:
            raise LsbError(f'Préréglage inconnu : {preset}')
        base.update(PRESETS[preset])

    def pick(name: str) -> Any:
        if name in base:
            return base[name]
        return args.get(name)

    channels = str(pick('channels') or 'RGB').upper().replace(' ', '').replace(',', '')
    if not channels or any(c not in CHANNEL_ORDER for c in channels):
        raise LsbError('Canaux invalides (lettres parmi R, G, B, A, L, I).')
    bits = _parse_bits(pick('bits'))

    def choice(name: str, allowed: Tuple[str, ...], default: str) -> str:
        value = str(pick(name) or default)
        if value not in allowed:
            raise LsbError(f'Valeur invalide pour {name} : {value}')
        return value

    def boolean(name: str) -> bool:
        value = pick(name)
        if isinstance(value, str):
            return value.strip().lower() in ('1', 'true', 'oui', 'yes', 'on')
        return bool(value)

    def integer(name: str, default: int, minimum: int, maximum: int) -> int:
        value = pick(name)
        try:
            number = default if value in (None, '') else int(value)
        except (TypeError, ValueError):
            raise LsbError(f'Valeur invalide pour {name}')
        if not minimum <= number <= maximum:
            raise LsbError(f'{name} hors limites ({minimum} à {maximum})')
        return number

    return LsbParams(
        channels=channels,
        bits=bits,
        bit_order=choice('bit_order', ('msb', 'lsb'), 'msb'),
        scan=choice('scan', ('rows', 'columns'), 'rows'),
        x_reverse=boolean('x_reverse'),
        y_reverse=boolean('y_reverse'),
        byte_order=choice('byte_order', ('msb', 'lsb'), 'msb'),
        offset=integer('offset', 0, 0, 200_000_000),
        length=choice('length', LENGTH_MODES, 'nul'),
        text=choice('text', TEXT_MODES, 'auto'),
        max_bytes=integer('max_bytes', DEFAULT_MAX_BYTES, 1, MAX_DOWNLOAD_BYTES),
        frame=integer('frame', 0, 0, 10_000),
    )


def _parse_bits(value: Any) -> Tuple[int, ...]:
    if value in (None, ''):
        return (0,)
    if isinstance(value, (list, tuple)):
        items = list(value)
    else:
        items = [part for part in str(value).replace(';', ',').replace(' ', ',').split(',') if part]
    try:
        bits = tuple(sorted({int(item) for item in items}))
    except (TypeError, ValueError):
        raise LsbError('Positions de bits invalides (ex. « 0 » ou « 0,1 »).')
    if not bits or any(not 0 <= b <= 15 for b in bits):
        raise LsbError('Positions de bits invalides (0 à 15).')
    return bits


# ---------------------------------------------------------------------------
# Flux de bits
# ---------------------------------------------------------------------------

def _oriented_prefix(band: Image.Image, params: LsbParams, n_pixels: int) -> bytes:
    """Les ``n_pixels`` premiers octets de la bande, dans l'ordre de lecture.

    On recadre sur les seules lignes (ou colonnes) utiles **avant** de retourner
    ou transposer : lire le début d'une image de 12 Mpx ne coûte presque rien,
    et la mémoire reste faible même pour des milliers d'essais.
    """
    width, height = band.size
    if params.scan == 'columns':
        cols = min(width, -(-n_pixels // height))
        x0 = width - cols if params.x_reverse else 0
        part = band.crop((x0, 0, x0 + cols, height))
    else:
        rows = min(height, -(-n_pixels // width))
        y0 = height - rows if params.y_reverse else 0
        part = band.crop((0, y0, width, y0 + rows))
    if params.x_reverse:
        part = part.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if params.y_reverse:
        part = part.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    if params.scan == 'columns':
        part = part.transpose(Image.Transpose.TRANSPOSE)
    return part.tobytes()[:n_pixels]


def bit_sources(fb: FrameBands, params: LsbParams) -> List[Tuple[str, int]]:
    """Liste (canal, position) dans l'ordre de lecture pour un pixel."""
    ordered_bits = sorted(params.bits, reverse=params.bit_order == 'msb')
    sources = []
    for channel in params.channels:
        if channel not in fb.bands:
            raise LsbError(f'Canal absent de cette image : {channel}')
        width = fb.bits(channel)
        for bit in ordered_bits:
            if bit >= width:
                raise LsbError(f'Le canal {channel} n\'a que {width} bits (positions 0 à {width - 1}).')
            sources.append((channel, bit))
    return sources


def extract_bits(fb: FrameBands, params: LsbParams, max_bits: int,
                 band_cache: Optional[Dict[Tuple[Any, ...], bytes]] = None) -> Tuple[bytes, int]:
    """Flux de bits (caractères ASCII ``0``/``1``) et capacité totale en bits.

    ``band_cache`` : débuts de bandes déjà orientés, partagés entre des milliers
    d'essais (analyse automatique).
    """
    sources = bit_sources(fb, params)
    per_pixel = len(sources)
    width, height = fb.display.size
    pixels = width * height
    capacity = max(0, pixels - params.offset) * per_pixel
    wanted_pixels = min(pixels - params.offset, -(-max_bits // per_pixel)) if params.offset < pixels else 0
    if wanted_pixels <= 0:
        return b'', capacity

    oriented: Dict[Tuple[str, int], bytes] = {}
    out = bytearray(wanted_pixels * per_pixel)
    for index, (channel, bit) in enumerate(sources):
        planes = fb.bands[channel]
        if len(planes) == 2:
            plane_index, bit_in_byte = (0, bit - 8) if bit >= 8 else (1, bit)
        else:
            plane_index, bit_in_byte = 0, bit
        key = (channel, plane_index)
        if key not in oriented:
            needed = params.offset + wanted_pixels
            cache_key = (channel, plane_index, params.scan, params.x_reverse, params.y_reverse)
            data = band_cache.get(cache_key) if band_cache is not None else None
            if data is None or len(data) < needed:
                data = _oriented_prefix(planes[plane_index], params, needed)
                if band_cache is not None:
                    band_cache[cache_key] = data
            oriented[key] = data[params.offset:needed]
        out[index::per_pixel] = oriented[key].translate(_BIT_TABLES[bit_in_byte])
    return bytes(out[:max_bits]), capacity


def bits_to_bytes(bits: bytes, byte_order: str = 'msb') -> bytes:
    usable = len(bits) // 8 * 8
    if not usable:
        return b''
    chunk = bits[:usable]
    if byte_order == 'msb':
        return int(chunk, 2).to_bytes(usable // 8, 'big')
    # Premier bit lu = bit 0 : on renverse tout, puis l'ordre des octets.
    return int(chunk[::-1], 2).to_bytes(usable // 8, 'big')[::-1]


# ---------------------------------------------------------------------------
# Extraction complète
# ---------------------------------------------------------------------------

@dataclass
class LsbExtraction:
    params: LsbParams
    data: bytes
    """Octets du message (après longueur en tête ou arrêt au nul)."""
    capacity_bytes: int
    bits_per_pixel: int
    stop: str
    """``nul``, ``length``, ``max`` (plafond atteint), ``end`` (fin de l'image), ``text`` (fin du texte stylesuxx)."""
    text: Optional[str] = None
    file_type: Optional[str] = None
    header_length: Optional[int] = None
    warnings: List[str] = field(default_factory=list)

    @property
    def file_label(self) -> Optional[str]:
        return label_for(self.file_type) if self.file_type else None


def extract(fb: FrameBands, params: LsbParams,
            band_cache: Optional[Dict[Tuple[Any, ...], bytes]] = None) -> LsbExtraction:
    header_bytes = 4 if params.length in ('u32be', 'u32le') else 0
    max_bits = (params.max_bytes + header_bytes) * 8
    bits, capacity_bits = extract_bits(fb, params, max_bits, band_cache)
    per_pixel = len(bit_sources(fb, params))
    capacity_bytes = capacity_bits // 8

    if params.text == 'stylesuxx':
        text, used_bits = decode_variable_width(bits)
        data = bits_to_bytes(bits[:(used_bits + 7) // 8 * 8], params.byte_order)
        return LsbExtraction(params, data, capacity_bytes, per_pixel, 'text', text=text, file_type=identify(data))

    raw = bits_to_bytes(bits, params.byte_order)
    warnings: List[str] = []
    header_length = None
    stop = 'max' if len(raw) >= params.max_bytes + header_bytes else 'end'
    if params.length == 'nul':
        cut = raw.find(b'\x00')
        if cut >= 0:
            raw, stop = raw[:cut], 'nul'
    elif header_bytes:
        if len(raw) < 4:
            raise LsbError('Image trop petite pour une longueur en tête.')
        header_length = int.from_bytes(raw[:4], 'big' if params.length == 'u32be' else 'little')
        if header_length > capacity_bytes - 4:
            warnings.append(
                f'Longueur annoncée invalide ({header_length} octets pour une capacité de {capacity_bytes - 4}) : '
                'ces paramètres ne sont probablement pas les bons.'
            )
            raw = raw[4:]
        elif header_length > params.max_bytes:
            warnings.append(f'Message de {header_length} octets tronqué à {params.max_bytes}.')
            raw = raw[4:4 + params.max_bytes]
        else:
            raw, stop = raw[4:4 + header_length], 'length'
    data = raw[:params.max_bytes]
    file_type = identify(data)
    text = None if file_type else decode_bytes(data, params.text)
    return LsbExtraction(params, data, capacity_bytes, per_pixel, stop, text=text, file_type=file_type,
                         header_length=header_length, warnings=warnings)


def decode_bytes(data: bytes, mode: str) -> Optional[str]:
    """Texte lisible des octets selon ``mode`` (``None`` si ce n'est manifestement pas du texte)."""
    if not data:
        return None
    if mode == 'auto':
        return decode_text(data, min_ratio=0.85)
    encoding = {'utf8': 'utf-8', 'latin1': 'latin-1', 'utf16be': 'utf-16-be', 'utf16le': 'utf-16-le'}[mode]
    return data.decode(encoding, errors='replace')


# ---------------------------------------------------------------------------
# Texte à largeur variable (Steganography Online)
# ---------------------------------------------------------------------------

MAX_VARIABLE_WIDTH_BITS = 131_072
WIDE_UNIT_PENALTY = 0.3
END_RUN = b'0' * 24
"""Au moins 24 bits nuls d'affilée : fin du message. Dans du texte, deux unités
consécutives ne totalisent jamais plus de 10 zéros (U+0100 = 100000000, suivi
d'une unité qui commence par deux zéros au plus)."""


# Caractères courants dans un texte de géocache en français ou en anglais.
_COMMON_ASCII = frozenset(
    'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,;:!?\'"-()/\n\r\t'
)
_COMMON_WIDE = frozenset('°«»œŒ’‘“”–—…•€×÷±²³½¼¾≈≠≤≥→←↑↓√∞')


def _unit_plausibility(value: int) -> float:
    """Vraisemblance d'une unité UTF-16 dans un texte (de -3 à 1).

    Calibrée pour le français et l'anglais typographiés (apostrophe ’, points
    de suspension, œ, €…). Les symboles rares et les écritures non latines sont
    jugés peu probables : sans cela, un caractère de 14 bits comme « € » se
    laisse découper en deux caractères rares mais « valides ».
    """
    char = chr(value)
    if char in _COMMON_ASCII:
        return 1.0
    if value < 32 or 0x7F <= value < 0xA0:
        return -3.0
    if value < 0x7F:
        # Symboles d'énigme (+ = * # @ & % $) plus probables que ` ^ ~ | \ { } [ ] < > _
        return 0.6 if char in '+=*#@&%$' else 0.2
    if char in _COMMON_WIDE or (0xC0 <= value <= 0xFF and char.isalpha()):
        return 0.9
    if value <= 0xFF:
        return 0.2
    if 0xD800 <= value <= 0xDFFF:
        return -3.0
    if 0xFE00 <= value <= 0xFE0F or value == 0x200D:
        return 0.9  # sélecteurs de variante et liant des emoji (🗺️, 👨‍👩‍👧)
    if 0x100 <= value <= 0x24F or 0x2000 <= value <= 0x206F or 0x20A0 <= value <= 0x20CF:
        return 0.2
    if 0x2190 <= value <= 0x25FF:
        return 0.2  # flèches, opérateurs mathématiques, formes
    if 0x370 <= value <= 0x4FF or 0x3000 <= value <= 0x9FFF or 0x2600 <= value <= 0x27BF:
        return 0.15
    return -1.0


def decode_variable_width(bits: bytes) -> Tuple[str, int]:
    """Décode un texte dont chaque unité UTF-16 occupe 8 à 16 bits, sans séparateur.

    Une unité de plus de 8 bits commence forcément par un 1 (pas de zéro de
    tête). Parmi toutes les façons de découper le flux, on garde celle qui
    maximise la vraisemblance du texte, pondérée par la largeur de chaque unité
    (un caractère de 16 bits compte comme deux de 8). Les paires de
    substitution (emoji…) forment une unité de 32 bits.

    Renvoie le texte et le nombre de bits consommés.
    """
    end = bits.find(END_RUN)
    n = min(len(bits), end + 8 if end >= 0 else len(bits), MAX_VARIABLE_WIDTH_BITS)
    neg_inf = float('-inf')
    best = [0.0] * (n + 1)
    choice: List[Optional[Tuple[int, int]]] = [None] * (n + 1)
    zero_byte = b'00000000'
    for p in range(n - 1, -1, -1):
        if p + 8 > n or bits[p:p + 8] == zero_byte:
            best[p] = 0.0  # fin du texte
            continue
        best_score = neg_inf
        best_choice: Optional[Tuple[int, int]] = None
        widths = (8,) if bits[p] == 48 else range(8, 17)
        for w in widths:
            if p + w > n:
                break
            value = int(bits[p:p + w], 2)
            if w > 8 and value < (1 << (w - 1)):
                continue
            if 0xD800 <= value <= 0xDBFF:
                if w != 16 or p + 32 > n or bits[p + 16] != 49:
                    continue
                low = int(bits[p + 16:p + 32], 2)
                if not 0xDC00 <= low <= 0xDFFF:
                    continue
                # Une paire de substitution valide (emoji…) est très improbable par hasard.
                score = 1.0 * 4 + best[p + 32]
                if score > best_score:
                    best_score, best_choice = score, (32, 0x10000 + ((value - 0xD800) << 10) + (low - 0xDC00))
                continue
            if 0xDC00 <= value <= 0xDFFF:
                continue
            # Un texte réel compte peu de caractères au-delà de 255 : un découpage
            # large doit être nettement plus vraisemblable pour l'emporter.
            plausibility = _unit_plausibility(value) - (WIDE_UNIT_PENALTY if w > 8 else 0.0)
            score = plausibility * w / 8 + best[p + w]
            if score > best_score:
                best_score, best_choice = score, (w, value)
        best[p] = best_score if best_choice else 0.0
        choice[p] = best_choice

    chars: List[str] = []
    p = 0
    while p < n and choice[p] is not None:
        width, code_point = choice[p]  # type: ignore[misc]
        chars.append(chr(code_point))
        p += width
    return ''.join(chars), p


def encode_variable_width(text: str) -> bytes:
    """Flux de bits tel que l'écrit Steganography Online (pour les tests)."""
    units = text.encode('utf-16-be')
    out = []
    for i in range(0, len(units), 2):
        code = int.from_bytes(units[i:i + 2], 'big')
        out.append(format(code, 'b').rjust(8, '0'))
    return ''.join(out).encode('ascii')


def with_preset(params: LsbParams, **changes: Any) -> LsbParams:
    return replace(params, **changes)


# ---------------------------------------------------------------------------
# Présentation (route de l'atelier, plugin)
# ---------------------------------------------------------------------------

def hex_dump(data: bytes, limit: int = 512) -> str:
    """Vidage hexadécimal classique : décalage, 16 octets, caractères imprimables."""
    lines = []
    for offset in range(0, min(len(data), limit), 16):
        chunk = data[offset:offset + 16]
        hex_part = ' '.join(f'{b:02x}' for b in chunk).ljust(47)
        text_part = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
        lines.append(f'{offset:08x}  {hex_part}  |{text_part}|')
    if len(data) > limit:
        lines.append(f'… {len(data) - limit} octets de plus')
    return '\n'.join(lines)


def summarize(result: LsbExtraction, *, text_limit: int = PREVIEW_BYTES) -> Dict[str, Any]:
    """Résumé sérialisable d'une extraction, avec coordonnées et indice « texte chiffré »."""
    from .relevance import detect_coordinates, language_score

    text = result.text
    coords = detect_coordinates(text) if text else None
    looks_encrypted = bool(
        text and not coords and len(text.strip()) >= 6
        and decode_text(text.encode('utf-8', errors='replace'), min_ratio=0.95) is not None
        and language_score(text) < 0.2
    )
    return {
        'params_label': result.params.describe(),
        'capacity_bytes': result.capacity_bytes,
        'bits_per_pixel': result.bits_per_pixel,
        'length': len(result.data),
        'stop': result.stop,
        'header_length': result.header_length,
        'file_type': result.file_type,
        'file_label': result.file_label,
        'text': text[:text_limit] if text else None,
        'text_truncated': bool(text and len(text) > text_limit),
        'hex_dump': hex_dump(result.data),
        'coordinates': coords,
        'looks_encrypted': looks_encrypted,
        'warnings': list(result.warnings),
    }
