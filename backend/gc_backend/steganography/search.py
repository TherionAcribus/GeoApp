"""Analyse automatique des pixels (spec § 8, lot 5).

Trois recherches, du moins cher au plus cher :

1. **LSB** : toutes les combinaisons du mode sont lues sur 256 octets (quelques
   dizaines de microsecondes chacune), notées vite ; seules les 20 meilleures
   sont relues en entier (64 Ko) et notées pour de bon (coordonnées, langue).
2. **Plans de bits** : un plan faible plus « structuré » (pixels voisins
   identiques) que le plan au-dessus de lui cache souvent un dessin ou un QR.
   Les plans de bruit sont écartés en quelques millisecondes : le lecteur de
   codes (zxing-cpp, puis zbar ; zbar seul prenait 1,2 s sur un plan de bruit
   de 12 Mpx) ne lit que les plans structurés.
3. **Signature de Steganography Online** : bit 0 de R, G, B effacé sur toute
   l'image après les premiers bits.

Le moteur rend des ``SearchHit`` ; ``analysis.py`` les transforme en résultats.
"""

from __future__ import annotations

import itertools
import zlib
from dataclasses import dataclass, field, replace
from typing import Any, Dict, Iterable, List, Optional, Tuple

from PIL import Image, ImageChops

from .lsb import (
    LsbParams,
    bits_to_bytes,
    decode_variable_width,
    extract,
    extract_bits,
)
from .signatures import decode_text, identify
from .transforms import CHANNEL_NAMES, FrameBands

PREFIX_BYTES = 256
FULL_BYTES = 65_536
TOP_CANDIDATES = 20
MIN_TEXT_LENGTH = 8
MAX_LSB_HITS = 5

# Plans de bits (mesures du 2026-12-15, voir la doc technique).
STRUCTURED_RATIO = 0.75
"""Part de pixels identiques à leur voisin de droite au-delà de laquelle un plan est « structuré »
(bruit : ~0,5)."""
STRUCTURE_GAP = 0.15
MAX_ANOMALY_PLANE = 2
"""Les messages visuels se cachent dans les bits 0 à 2 ; au-dessus, l'image elle-même structure les plans."""
"""Un plan est anormal s'il est plus structuré que le plan juste au-dessus de lui d'au moins cet écart."""

MIN_COMMON_ASCII = 0.6
MIN_PLAUSIBLE = 0.85
MAX_RUN_RATIO = 0.25
MIN_LANGUAGE = 0.3
"""Score de langue (``score_text_fast``) d'un message en clair. Mesuré le 2026-12-15 : vrais
messages 0,84 à 1,0 (coordonnées 0,49), lectures parasites de l'analyse approfondie 0,00."""
CIPHER_MIN_LENGTH = 12
CIPHER_MIN_ALNUM = 0.85
SIMPLE_CHANNELS = frozenset({'RGB', 'R', 'G', 'B', 'BGR', 'RGBA', 'L', 'I'})
_COMMON_TEXT = frozenset(
    'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,;:!?\'"-()/+=*#@&%$\n\r\t°'
)
_ACCENTED = frozenset('àâäéèêëîïôöùûüÿçœæÀÂÄÉÈÊËÎÏÔÖÙÛÜŸÇŒÆñÑß')
_TYPOGRAPHY = frozenset('’‘“”«»–—…•€×')

QR_RELEVANCE = 90
PLANE_RELEVANCE = 60
SIGNATURE_RELEVANCE = 65


@dataclass
class SearchHit:
    kind: str
    """``lsb_text``, ``lsb_file``, ``qr_code``, ``structured_plane``, ``stylesuxx_signature``."""
    label: str
    """Où et comment : « RGB bit 0 », « plan bleu 0 »…"""
    text: Optional[str] = None
    data: bytes = b''
    file_type: Optional[str] = None
    params: Optional[Dict[str, Any]] = None
    """Paramètres LSB (pour rouvrir l'extraction dans l'atelier)."""
    extra: Dict[str, Any] = field(default_factory=dict)
    complexity: Tuple[int, ...] = ()


# ---------------------------------------------------------------------------
# Combinaisons LSB
# ---------------------------------------------------------------------------

def _complexity(p: LsbParams) -> Tuple[int, ...]:
    """Plus la combinaison est simple, plus elle passe devant (et gagne les doublons)."""
    return (
        0 if p.channels == 'RGB' else 1,
        0 if p.bits == (0,) else 1,
        len(p.bits),
        p.scan != 'rows',
        int(p.x_reverse) + int(p.y_reverse),
        p.byte_order != 'msb',
        p.bit_order != 'msb',
        len(p.channels),
        p.bits[0],
    )


def lsb_candidates(fb: FrameBands, mode: str) -> List[LsbParams]:
    colors = [c for c in ('R', 'G', 'B', 'A', 'L') if c in fb.bands]
    deep = mode == 'approfondi'
    if deep:
        channel_sets = [
            ''.join(perm)
            for size in range(1, len(colors) + 1)
            for perm in itertools.permutations(colors, size)
        ]
        bit_sets: List[Tuple[int, ...]] = [(b,) for b in range(8)] + [(0, 1), (0, 1, 2), (0, 1, 2, 3)]
        orientations = [(s, xr, yr) for s in ('rows', 'columns') for xr in (False, True) for yr in (False, True)]
    else:
        channel_sets = list(colors)
        for combo in ('RGB', 'BGR', 'RGBA', 'LA'):
            if all(c in fb.bands for c in combo) and combo not in channel_sets:
                channel_sets.append(combo)
        bit_sets = [(0,), (0, 1)]
        orientations = [('rows', False, False)]

    candidates: List[LsbParams] = []
    for channels, bits, (scan, xr, yr), byte_order in itertools.product(channel_sets, bit_sets, orientations, ('msb', 'lsb')):
        if any(b >= fb.bits(c) for c in channels for b in bits):
            continue
        for bit_order in (('msb', 'lsb') if deep and len(bits) > 1 else ('msb',)):
            candidates.append(LsbParams(channels=channels, bits=bits, bit_order=bit_order, scan=scan,
                                        x_reverse=xr, y_reverse=yr, byte_order=byte_order, length='none'))
    if fb.has_index:
        index_bits = [(b,) for b in range(8)] + [(0, 1)] if deep else [(0,)]
        index_orientations = orientations if deep else [('rows', False, False)]
        for bits, (scan, xr, yr), byte_order in itertools.product(index_bits, index_orientations, ('msb', 'lsb')):
            candidates.append(LsbParams(channels='I', bits=bits, scan=scan, x_reverse=xr, y_reverse=yr,
                                        byte_order=byte_order, length='none'))
    candidates.sort(key=_complexity)
    return candidates


def _text_quality(text: str) -> float:
    """Note de 0 à 1 d'un texte lu dans les bits faibles ; 0 s'il ressemble à du bruit ou à un motif."""
    text = text.strip('\x00')
    if len(text) < MIN_TEXT_LENGTH:
        return 0.0
    printable = sum(1 for ch in text if ch.isprintable() or ch in '\r\n\t') / len(text)
    if printable < 0.95:
        return 0.0
    distinct = len(set(text))
    most_common = max(text.count(ch) for ch in set(text))
    if distinct < 5 or most_common > 0.5 * len(text):
        return 0.0
    # Répétitions immédiates (« DDDDDfffff ») : motif des bits forts, pas un message (texte réel : ~3 %).
    if sum(1 for i in range(1, len(text)) if text[i] == text[i - 1]) > MAX_RUN_RATIO * len(text):
        return 0.0
    # Motif périodique (dégradé, aplat tramé) : « UUUfUUUf… ».
    for period in range(1, 9):
        if all(text[i] == text[i % period] for i in range(len(text))):
            return 0.0
    if len(text) >= 48:
        encoded = text.encode('utf-8', errors='replace')
        if len(zlib.compress(encoded)) < 0.3 * len(encoded):
            return 0.0
    # Majorité de caractères ASCII courants : le bruit Latin-1 (« ÷ÿÿoúï_Sýÿ7 ») est imprimable
    # mais n'en contient presque pas ; un texte français garde ses accents en complément.
    common = sum(1 for ch in text if ch in _COMMON_TEXT) / len(text)
    plausible = sum(1 for ch in text if ch in _COMMON_TEXT or ch in _ACCENTED or ch in _TYPOGRAPHY) / len(text)
    if common < MIN_COMMON_ASCII or plausible < MIN_PLAUSIBLE:
        return 0.0
    letters = sum(1 for ch in text if ch.isalnum() or ch == ' ') / len(text)
    return min(1.0, len(text) / 24) * (0.5 + 0.5 * letters)


def _quick_interpretations(raw: bytes, bits: bytes, params: LsbParams, capacity_bytes: int,
                           stylesuxx: bool = False) -> List[Tuple[float, Dict[str, Any]]]:
    """Lectures possibles d'un début de flux, avec leur note rapide."""
    out: List[Tuple[float, Dict[str, Any]]] = []
    if identify(raw):
        out.append((1.0, {'length': 'none', 'text': 'auto'}))
    head = raw.split(b'\x00', 1)[0]
    text = decode_text(head, min_ratio=0.9) if head else None
    if text:
        out.append((_text_quality(text), {'length': 'nul', 'text': 'auto'}))
    for endian, mode in (('big', 'u32be'), ('little', 'u32le')):
        declared = int.from_bytes(raw[:4], endian)
        if MIN_TEXT_LENGTH <= declared <= capacity_bytes - 4:
            body = raw[4:4 + min(declared, PREFIX_BYTES - 4)]
            if identify(body):
                out.append((1.0, {'length': mode, 'text': 'auto'}))
            else:
                body_text = decode_text(body, min_ratio=0.95)
                if body_text and len(body_text) >= min(declared, MIN_TEXT_LENGTH):
                    out.append((_text_quality(body_text), {'length': mode, 'text': 'auto'}))
    for encoding, mode in (('utf-16-be', 'utf16be'), ('utf-16-le', 'utf16le')):
        if len(raw) >= 16 and (raw[0::2] if encoding == 'utf-16-be' else raw[1::2])[:8].count(0) >= 6:
            try:
                wide = raw[:len(raw) // 2 * 2].decode(encoding).split('\x00', 1)[0]
            except UnicodeDecodeError:
                continue
            out.append((_text_quality(wide), {'length': 'none', 'text': mode}))
    # Format Steganography Online : seulement si sa signature est là (bit 0 effacé partout
    # ailleurs) ; sur un flux aléatoire, le décodage à largeur variable fabrique toujours du « texte ».
    if stylesuxx and params.channels == 'RGB' and params.bits == (0,) and params.scan == 'rows' \
            and not (params.x_reverse or params.y_reverse) and params.byte_order == 'msb':
        styl, _ = decode_variable_width(bits)
        out.append((_text_quality(styl), {'length': 'none', 'text': 'stylesuxx'}))
    return [(score, interp) for score, interp in out if score > 0]


def search_lsb(fb: FrameBands, mode: str, stylesuxx: bool = False) -> List[SearchHit]:
    band_cache: Dict[Tuple[Any, ...], bytes] = {}
    scored: List[Tuple[float, Tuple[int, ...], LsbParams]] = []
    for params in lsb_candidates(fb, mode):
        bits, capacity_bits = extract_bits(fb, params, PREFIX_BYTES * 8, band_cache)
        raw = bits_to_bytes(bits, params.byte_order)
        for score, interp in _quick_interpretations(raw, bits, params, capacity_bits // 8, stylesuxx):
            scored.append((score, _complexity(params), replace(params, **interp)))
    scored.sort(key=lambda item: (-item[0], item[1]))

    hits: List[SearchHit] = []
    seen = set()
    for _, complexity, params in scored[:TOP_CANDIDATES]:
        result = extract(fb, replace(params, max_bytes=FULL_BYTES), band_cache)
        label = params.describe() + _interpretation_suffix(params)
        params_dict = _params_dict(params)
        if result.file_type:
            key = ('file', result.data[:64])
            if key not in seen:
                seen.add(key)
                hits.append(SearchHit('lsb_file', label, data=result.data, file_type=result.file_type,
                                      params=params_dict, complexity=complexity))
            continue
        text = (result.text or '').strip('\x00')
        if _text_quality(text) <= 0 or not _credible_text(text, params):
            continue
        if any(_same_text(text, h.text or '') for h in hits if h.kind == 'lsb_text') or _mirrors(text, hits):
            continue
        hits.append(SearchHit('lsb_text', label, text=text, params=params_dict, complexity=complexity))
    hits.sort(key=lambda h: h.complexity)
    return hits[:MAX_LSB_HITS]


def _is_simple(params: LsbParams) -> bool:
    """Combinaison qu'un poseur de cache utilise vraiment (outils courants)."""
    return (
        params.channels in SIMPLE_CHANNELS and params.bits in ((0,), (0, 1)) and params.scan == 'rows'
        and not (params.x_reverse or params.y_reverse)
    )


def _credible_text(text: str, params: LsbParams) -> bool:
    """Texte en clair (langue ou coordonnées), ou texte chiffré lu avec une combinaison simple.

    Les milliers de combinaisons de l'analyse approfondie font sortir par hasard de
    courtes suites imprimables ; seule une preuve de langue les distingue d'un message.
    """
    from .relevance import detect_coordinates, language_score

    if language_score(text) >= MIN_LANGUAGE or detect_coordinates(text):
        return True
    alnum = sum(1 for ch in text if ch.isalnum() or ch == ' ') / len(text)
    return _is_simple(params) and len(text) >= CIPHER_MIN_LENGTH and alnum >= CIPHER_MIN_ALNUM


def _mirrors(text: str, hits: List[SearchHit]) -> bool:
    """Texte qui est un résultat déjà trouvé lu à l'envers (lecture inversée, bits faibles d'abord)."""
    reversed_text = text[::-1]
    windows = [reversed_text[i:i + MIN_TEXT_LENGTH] for i in range(0, max(1, len(reversed_text) - MIN_TEXT_LENGTH + 1))]
    for hit in hits:
        haystack = hit.text or hit.data.decode('latin-1')
        if hit.file_type == 'zip':
            haystack += hit.data.decode('utf-8', errors='replace')
        if any(len(w) == MIN_TEXT_LENGTH and w in haystack for w in windows):
            return True
    return False


def _same_text(a: str, b: str) -> bool:
    """Même message : textes égaux, ou l'un prolonge l'autre (lecture sans fin nette)."""
    head = min(len(a), len(b))
    return head >= MIN_TEXT_LENGTH and a[:head] == b[:head]


def _interpretation_suffix(params: LsbParams) -> str:
    if params.text == 'stylesuxx':
        return ' — format Steganography Online'
    if params.length in ('u32be', 'u32le'):
        return ' — longueur en tête'
    if params.text in ('utf16be', 'utf16le'):
        return ' — texte UTF-16'
    return ''


def _params_dict(params: LsbParams) -> Dict[str, Any]:
    return {
        'channels': params.channels, 'bits': list(params.bits), 'bit_order': params.bit_order,
        'scan': params.scan, 'x_reverse': params.x_reverse, 'y_reverse': params.y_reverse,
        'byte_order': params.byte_order, 'offset': params.offset, 'length': params.length,
        'text': params.text, 'frame': params.frame,
    }


# ---------------------------------------------------------------------------
# Plans de bits structurés et QR codes
# ---------------------------------------------------------------------------

_BIT_FLAGS = [bytes((v >> bit) & 1 for v in range(256)) for bit in range(8)]


def channel_plane_stats(fb: FrameBands, channel: str, bits: Iterable[int]) -> Dict[int, Tuple[float, float]]:
    """Pour chaque plan : (part de pixels à 1, part de pixels identiques à leur voisin de droite).

    Un seul OU exclusif entre la bande et elle-même décalée d'un pixel donne les
    différences entre voisins pour tous les bits à la fois (entiers Python géants) ;
    chaque plan ne coûte ensuite qu'un ``translate`` et un comptage. Le passage
    d'une ligne à la suivante compte comme un voisinage : négligeable.
    """
    planes = fb.bands[channel]
    xors: Dict[int, Tuple[bytes, List[int]]] = {}
    out: Dict[int, Tuple[float, float]] = {}
    for bit in bits:
        plane_index, bit_in_byte = ((0, bit - 8) if bit >= 8 else (1, bit)) if len(planes) == 2 else (0, bit)
        if plane_index not in xors:
            data = planes[plane_index].tobytes()
            neighbours = (int.from_bytes(data[:-1], 'big') ^ int.from_bytes(data[1:], 'big')).to_bytes(len(data) - 1, 'big')
            xors[plane_index] = (neighbours, planes[plane_index].histogram())
        neighbours, histogram = xors[plane_index]
        total = sum(histogram)
        ones = sum(count for value, count in enumerate(histogram) if (value >> bit_in_byte) & 1) / total
        differing = neighbours.translate(_BIT_FLAGS[bit_in_byte]).count(1)
        out[bit] = (ones, 1 - differing / max(1, len(neighbours)))
    return out


def search_planes(fb: FrameBands, mode: str) -> List[SearchHit]:
    deep = mode == 'approfondi'
    hits: List[SearchHit] = []
    # Image à palette : la quantification des couleurs crée des plans réguliers, sans message.
    channels = [] if fb.has_index else [c for c in fb.channels if c != 'A' or deep]
    for channel in channels:
        # Les plans 0 à MAX_ANOMALY_PLANE, plus celui du dessus pour comparer.
        top = 8 if deep else MAX_ANOMALY_PLANE + 2
        stats = channel_plane_stats(fb, channel, range(min(top, fb.bits(channel))))
        for bit, (ones, same) in stats.items():
            if not 0.002 < ones < 0.998:
                continue  # plan constant : rien à y lire
            above = stats.get(bit + 1)
            anomalous = (
                bit <= MAX_ANOMALY_PLANE and above is not None and same >= STRUCTURED_RATIO
                and same - above[1] >= STRUCTURE_GAP
            )
            plane_label = f'plan {CHANNEL_NAMES[channel]} {bit}'
            qr_texts = _decode_qr(fb.plane(channel, bit)) if (anomalous or (deep and same >= STRUCTURED_RATIO)) else []
            for text in qr_texts:
                hits.append(SearchHit('qr_code', plane_label, text=text,
                                      extra={'channel': channel, 'bit': bit}))
            if anomalous and not qr_texts:
                hits.append(SearchHit('structured_plane', plane_label, extra={
                    'channel': channel, 'bit': bit, 'same': round(same, 2), 'same_above': round(above[1], 2),
                }))
    return hits


def _decode_qr(plane: Image.Image) -> List[str]:
    """Codes lisibles dans un plan de bits (QR, DataMatrix, Aztec, codes linéaires…), plan inversé ensuite."""
    try:
        from ..services.barcode_reader import available_engines, read_barcodes
    except Exception:  # noqa: BLE001 - lecteurs absents : pas de lecture de code
        return []
    if not available_engines():
        return []
    texts: List[str] = []
    for image in (plane.convert('L'), ImageChops.invert(plane.convert('L'))):
        for symbol in read_barcodes(image, effort='fast', max_frames=1):
            text = symbol.text.strip()
            if text and text not in texts:
                texts.append(text)
        if texts:
            break
    return texts


# ---------------------------------------------------------------------------
# Couleurs sous les pixels transparents
# ---------------------------------------------------------------------------

MIN_TRANSPARENT_PIXELS = 256
MIN_HIDDEN_SHARE = 0.01


def hidden_under_alpha(fb: FrameBands) -> Optional[Dict[str, Any]]:
    """Pixels totalement transparents qui portent un motif (au moins deux couleurs bien représentées).

    Un logiciel qui « efface » met d'ordinaire une couleur unique sous la transparence ;
    un texte écrit puis rendu transparent en laisse deux ou plus, en traits pleins.
    """
    if not fb.has_alpha() or fb.display.mode not in ('RGBA', 'LA'):
        return None
    alpha = fb.band('A')
    transparent = alpha.point([255] + [0] * 255)
    count = transparent.histogram()[255]
    if count < MIN_TRANSPARENT_PIXELS:
        return None
    rgb = fb.rgb()
    sentinel = (1, 2, 3)
    under = Image.composite(rgb, Image.new('RGB', rgb.size, sentinel), transparent)
    colors = under.getcolors(4096)
    if colors is None:
        return {'transparent_pixels': count, 'colors': None}
    shares = sorted((n for n, color in colors if tuple(color) != sentinel), reverse=True)
    if len(shares) < 2 or shares[1] < MIN_HIDDEN_SHARE * count:
        return None
    return {'transparent_pixels': count, 'colors': len(shares)}


# ---------------------------------------------------------------------------
# Signature de Steganography Online
# ---------------------------------------------------------------------------

_LSB_ONE = bytes(1 if v & 1 else 0 for v in range(256))


def stylesuxx_signature(fb: FrameBands) -> Optional[Dict[str, int]]:
    """Bit 0 de R, G, B nul sur toute l'image sauf au début (l'outil efface tout avant d'écrire)."""
    if not all(c in fb.bands for c in 'RGB') or fb.bits('R') != 8:
        return None
    total_bits = 3 * fb.display.width * fb.display.height
    ones = 0
    last = -1
    for offset, channel in enumerate('RGB'):
        flags = fb.band(channel).tobytes().translate(_LSB_ONE)
        ones += flags.count(1)
        position = flags.rfind(1)
        if position >= 0:
            last = max(last, position * 3 + offset)
    if ones < 8 or last < 0:
        return None
    if last + 1 > max(64, total_bits // 50):
        return None
    return {'message_bits': last + 1, 'total_bits': total_bits, 'ones': ones}


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------

def search_frame(fb: FrameBands, mode: str) -> List[SearchHit]:
    signature = stylesuxx_signature(fb)
    hits = search_lsb(fb, mode, stylesuxx=signature is not None)
    hits += search_planes(fb, mode)
    under_alpha = hidden_under_alpha(fb)
    if under_alpha:
        hits.append(SearchHit('hidden_under_alpha', 'pixels transparents', extra=under_alpha))
    if signature:
        matching = [
            h for h in hits
            if h.kind == 'lsb_text' and h.params and h.params['channels'] == 'RGB' and h.params['bits'] == [0]
            and h.params['scan'] == 'rows' and not (h.params['x_reverse'] or h.params['y_reverse'])
        ]
        if matching:
            matching[0].extra['stylesuxx_signature'] = signature
        else:
            hits.append(SearchHit('stylesuxx_signature', 'RGB bit 0', extra=signature))
    return hits


def frames_to_search(frame_count: int, mode: str) -> Iterable[int]:
    return range(min(frame_count, 8)) if mode == 'approfondi' else range(1)
