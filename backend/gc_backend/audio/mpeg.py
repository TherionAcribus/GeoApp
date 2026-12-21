"""Parcours des trames MPEG audio (MP1/MP2/MP3) et AAC ADTS.

Un lecteur saute ce qui n'est pas une trame valide : on peut donc glisser des
octets avant la première trame, entre deux trames ou après la dernière sans
que le son change. Le parcours relève ces zones, ainsi que les bits « privé »,
« copyright » et « original » de chaque en-tête, qu'aucun encodeur ne fait
varier d'une trame à l'autre.

Tables d'après la norme ISO 11172-3 / 13818-3 (en-têtes) et 13818-7 (ADTS).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from .model import AudioStructure, HeaderBits
from .tags import id3v2_length, parse_id3v2

_BITRATES = {
    (1, 1): (0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448),
    (1, 2): (0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
    (1, 3): (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    (2, 1): (0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
    (2, 2): (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
    (2, 3): (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}
_SAMPLE_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}
_VERSION_NAMES = {3: 'MPEG-1', 2: 'MPEG-2', 0: 'MPEG-2.5'}
_ADTS_RATES = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350)

# Trames consécutives exigées pour reconnaître un flux (contre les fausses synchronisations).
CONFIRM_FRAMES = 3


@dataclass
class Frame:
    length: int
    samples: int
    sample_rate: int
    channels: int
    bitrate: int
    key: tuple
    """Ce qui ne change pas d'une trame à l'autre d'un même flux."""
    private: int = 0
    copyright: int = 0
    original: int = 0


def mpeg_frame(raw: bytes, pos: int) -> Optional[Frame]:
    if pos + 4 > len(raw):
        return None
    b0, b1, b2, b3 = raw[pos], raw[pos + 1], raw[pos + 2], raw[pos + 3]
    if b0 != 0xFF or (b1 & 0xE0) != 0xE0:
        return None
    version = (b1 >> 3) & 3
    layer_bits = (b1 >> 1) & 3
    bitrate_index = b2 >> 4
    rate_index = (b2 >> 2) & 3
    if version == 1 or layer_bits == 0 or bitrate_index in (0, 15) or rate_index == 3 or (b3 & 3) == 2:
        return None
    layer = 4 - layer_bits
    family = 1 if version == 3 else 2
    bitrate = _BITRATES[(family, layer)][bitrate_index]
    sample_rate = _SAMPLE_RATES[version][rate_index]
    padding = (b2 >> 1) & 1
    if layer == 1:
        length = (12 * bitrate * 1000 // sample_rate + padding) * 4
        samples = 384
    elif layer == 2 or family == 1:
        length = 144 * bitrate * 1000 // sample_rate + padding
        samples = 1152
    else:
        length = 72 * bitrate * 1000 // sample_rate + padding
        samples = 576
    if length < 21:
        return None
    return Frame(
        length=length, samples=samples, sample_rate=sample_rate,
        channels=1 if (b3 >> 6) == 3 else 2, bitrate=bitrate,
        key=('mpeg', version, layer, rate_index),
        private=b2 & 1, copyright=(b3 >> 3) & 1, original=(b3 >> 2) & 1,
    )


def adts_frame(raw: bytes, pos: int) -> Optional[Frame]:
    if pos + 7 > len(raw):
        return None
    b = raw[pos:pos + 7]
    if b[0] != 0xFF or (b[1] & 0xF6) != 0xF0:
        return None
    rate_index = (b[2] >> 2) & 0xF
    if rate_index >= len(_ADTS_RATES):
        return None
    length = ((b[3] & 3) << 11) | (b[4] << 3) | (b[5] >> 5)
    header = 7 if b[1] & 1 else 9
    if length <= header:
        return None
    channels = ((b[2] & 1) << 2) | (b[3] >> 6)
    blocks = (b[6] & 3) + 1
    return Frame(
        length=length, samples=1024 * blocks, sample_rate=_ADTS_RATES[rate_index],
        channels=channels or 2, bitrate=0,
        key=('adts', b[1] & 8, b[2] >> 6, rate_index, channels),
        private=(b[2] >> 1) & 1, original=(b[3] >> 5) & 1,
    )


FrameParser = Callable[[bytes, int], Optional[Frame]]


def _confirmed(raw: bytes, pos: int, end: int, parse: FrameParser, key: Optional[tuple] = None) -> Optional[Frame]:
    """Trame à ``pos`` suivie d'autres trames du même flux (ou de la fin des données)."""
    first = parse(raw, pos)
    if first is None or (key is not None and first.key != key):
        return None
    p = pos
    count = 0
    while count < CONFIRM_FRAMES:
        frame = parse(raw, p)
        if frame is None or frame.key != first.key:
            return None
        p += frame.length
        count += 1
        if p == end:
            return first
        if p > end:
            # Dernière trame tronquée : il faut au moins une trame entière avant elle.
            return first if count >= 2 else None
    return first


def find_stream(raw: bytes, start: int, end: int, parse: FrameParser, key: Optional[tuple] = None) -> Optional[int]:
    """Première position ≥ ``start`` où commence un flux de trames confirmé."""
    pos = raw.find(b'\xff', start, end)
    while 0 <= pos < end:
        if _confirmed(raw, pos, end, parse, key) is not None:
            return pos
        pos = raw.find(b'\xff', pos + 1, end)
    return None


def detect(raw: bytes, start: int) -> Optional[str]:
    """``MP3`` ou ``AAC`` si un flux confirmé commence à ``start`` (à quelques octets près)."""
    window = min(len(raw), start + 4096)
    for parse, name in ((mpeg_frame, 'MP3'), (adts_frame, 'AAC')):
        pos = raw.find(b'\xff', start, window)
        while 0 <= pos < window:
            if _confirmed(raw, pos, len(raw), parse) is not None:
                return name
            pos = raw.find(b'\xff', pos + 1, window)
    return None


def parse_stream(raw: bytes, start: int, end: int, st: AudioStructure, fmt: str) -> None:
    parse = mpeg_frame if fmt == 'MP3' else adts_frame
    first = find_stream(raw, start, end, parse)
    if first is None:
        st.errors.append('Aucune trame audio valide trouvée.')
        st.logical_end = end
        return
    if first > start:
        st.leading = (start, first)
    key = parse(raw, first).key
    pos = first
    frames = 0
    samples = 0
    audio_bytes = 0
    rate = channels = 0
    bits: Tuple[List[int], List[int], List[int]] = ([], [], [])
    range_start = first
    last_end = first
    info_frame = _xing_frame(raw, first) if fmt == 'MP3' else None
    while pos < end:
        frame = parse(raw, pos)
        if frame is not None and frame.key == key:
            if pos + frame.length > end:
                st.notes.append('Dernière trame tronquée (fichier coupé) : normal pour un enregistrement découpé.')
                pos = last_end = end
                break
            if not (info_frame and pos == first):
                frames += 1
                samples += frame.samples
                audio_bytes += frame.length
                bits[0].append(frame.private)
                bits[1].append(frame.copyright)
                bits[2].append(frame.original)
            rate, channels = frame.sample_rate, frame.channels
            pos += frame.length
            last_end = pos
            continue
        tag_len = id3v2_length(raw, pos)
        if tag_len is not None:
            # Balise ID3v2 au milieu du flux : fichiers MP3 mis bout à bout.
            block = parse_id3v2(raw, pos)
            if block is not None:
                _absorb_tag(st, block)
            if pos > range_start:
                st.audio_ranges.append((range_start, pos))
            pos += tag_len
            last_end = range_start = pos
            continue
        nxt = find_stream(raw, pos + 1, end, parse, key)
        if nxt is None:
            break
        st.gaps.append((pos, nxt))
        if pos > range_start:
            st.audio_ranges.append((range_start, pos))
        pos = range_start = nxt
    if last_end > range_start:
        st.audio_ranges.append((range_start, last_end))
    st.logical_end = last_end

    st.sample_rate = rate or None
    st.channels = channels or None
    if fmt == 'MP3':
        _, version, layer, _ = key
        st.codec = f'{_VERSION_NAMES[version]} Layer {"I" * layer}'
    else:
        st.codec = 'AAC (ADTS)'
    if rate and samples:
        st.duration = samples / rate
        st.bitrate = round(audio_bytes * 8 / st.duration / 1000)
    if info_frame:
        st.encoder = info_frame
    for values, name, label in zip(bits, ('private', 'copyright', 'original'),
                                   ('bit privé', 'bit copyright', 'bit original')):
        if fmt == 'AAC' and name == 'copyright':
            continue
        st.header_bits.append(HeaderBits(name, label, values))
    st.notes.append(f'{frames} trames audio.')


def _absorb_tag(st: AudioStructure, block) -> None:
    from .structure import absorb_tag_block

    absorb_tag_block(st, block)


def _xing_frame(raw: bytes, pos: int) -> Optional[str]:
    """Encodeur noté dans la trame d'information Xing / Info / VBRI, ou ``None`` sans elle."""
    frame = mpeg_frame(raw, pos)
    if frame is None:
        return None
    body = raw[pos:pos + frame.length]
    for marker in (b'Xing', b'Info', b'VBRI'):
        idx = body.find(marker, 4, 64)
        if idx >= 0:
            lame = body.find(b'LAME', idx, idx + 160)
            if lame < 0:
                lame = body.find(b'Lavc', idx, idx + 160)
            if lame < 0:
                lame = body.find(b'Lavf', idx, idx + 160)
            if lame >= 0:
                text = body[lame:lame + 9].decode('latin-1', errors='replace')
                return ''.join(ch for ch in text if ch.isprintable()).strip() or marker.decode()
            return marker.decode()
    return None
