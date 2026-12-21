"""Conteneurs audio à blocs : WAV (RIFF), AIFF, FLAC, Ogg, MP4 / M4A.

Chaque lecteur remplit un ``AudioStructure`` : propriétés du son, zones des
échantillons, textes et objets des métadonnées, blocs inconnus, remplissage
non vide et fin logique du flux.
"""

from __future__ import annotations

import struct
from typing import Dict, List, Optional, Tuple

from gc_backend.steganography.file_structure import Segment
from gc_backend.steganography.signatures import decode_text

from .model import AudioObject, AudioStructure, AudioTag
from .tags import TagBlock, parse_flac_picture, parse_id3v2, parse_vorbis_comment, xmp_tags

# ---------------------------------------------------------------------------
# Outils communs
# ---------------------------------------------------------------------------


def _absorb(st: AudioStructure, block: Optional[TagBlock]) -> None:
    if block is None:
        return
    from .structure import absorb_tag_block

    absorb_tag_block(st, block)


def _text(data: bytes) -> str:
    """Texte d'un champ terminé par des zéros (UTF-8, sinon Latin-1)."""
    data = data.rstrip(b'\x00')
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        text = data.decode('latin-1')
    return text.replace('\x00', ' ').strip()


def _is_padding(name: str) -> bool:
    return name.strip().upper() in ('JUNK', 'PAD', 'FLLR', 'FILLER', 'FREE', 'SKIP')


def _add_padding_if_filled(st: AudioStructure, raw: bytes, name: str, offset: int, length: int,
                           data_offset: int, data_length: int, container: str) -> None:
    data = raw[data_offset:data_offset + data_length]
    if data.strip(b'\x00 '):
        st.filled_padding.append(Segment(name, offset, length, data_offset, data_length,
                                         info={'container': container}))


def _tag(st: AudioStructure, source: str, key: str, label: str, text: str, offset: int, length: int,
         *, technical: bool = False, free: bool = False) -> None:
    text = text.strip()
    if text:
        st.tags.append(AudioTag(source, key, label, text, offset, length, technical=technical, free_text=free))
        st.metadata_ranges.append((offset, offset + length))


# ---------------------------------------------------------------------------
# WAV (RIFF, RF64)
# ---------------------------------------------------------------------------

_RIFF_INFO_LABELS = {
    'INAM': 'Titre', 'IART': 'Artiste', 'ICMT': 'Commentaire', 'ICOP': 'Copyright', 'ICRD': 'Date',
    'IGNR': 'Genre', 'IKEY': 'Mots-clés', 'ISBJ': 'Sujet', 'ISFT': 'Logiciel', 'IENG': 'Ingénieur',
    'ITCH': 'Technicien', 'IPRD': 'Album', 'ISRC': 'Source', 'ITRK': 'Piste', 'IPRT': 'Piste',
    'ICMS': 'Commandé par', 'IMED': 'Support', 'ILNG': 'Langue', 'ISRF': 'Forme de la source',
    'IARL': 'Lieu d\'archivage', 'IDIT': 'Date de numérisation', 'ISMP': 'Repère SMPTE', 'IWRI': 'Auteur',
    'IDST': 'Distributeur', 'ISGN': 'Genre secondaire', 'IRTD': 'Note', 'ICNT': 'Pays', 'ILOC': 'Lieu',
    'ISTR': 'Interprète', 'IENC': 'Encodé par', 'IBPM': 'Tempo', 'TORG': 'Label', 'TURL': 'Lien',
    'TLEN': 'Durée', 'TVER': 'Version', 'IDPI': 'Points par pouce', 'ILGT': 'Luminosité',
    'ICRP': 'Rognage', 'IDIM': 'Dimensions', 'IPLT': 'Palette', 'ISHP': 'Netteté',
}
_RIFF_INFO_TECHNICAL = {
    'ISFT', 'ICRD', 'IDIT', 'ITRK', 'IPRT', 'IGNR', 'ILNG', 'IMED', 'ISMP', 'IDPI', 'ILGT', 'ICRP',
    'IDIM', 'IPLT', 'ISHP', 'IRTD', 'IBPM', 'TLEN', 'IENC',
}
_KNOWN_WAV_CHUNKS = {
    'fmt ', 'data', 'fact', 'LIST', 'cue ', 'smpl', 'inst', 'bext', 'iXML', 'id3 ', 'ID3 ', '_PMX', 'JUNK',
    'junk', 'PAD ', 'pad ', 'FLLR', 'fllr', 'DISP', 'plst', 'acid', 'strc', 'cart', 'umid', 'ResU', 'axml',
    'PEAK', 'minf', 'elm1', 'regn', 'LGWV', 'ds64', 'levl', 'mext', 'afsp', 'SyLp', 'ovwf', 'chna', 'dbmd',
    'link', 'wavl', 'slnt', 'MD5 ', 'CSET', 'cdif', 'Cr8r', 'PRMI', 'olym', 'SMED', 'RLND', 'tlst', 'ALBM',
    'Fake', 'labl', 'note', 'ltxt', 'file', 'aXML', 'iXML', 'qlty', 'mpeg', 'bxml', 'sxml', 'chrp',
    'APPL', 'CDif', 'DGDA', 'SNDM', 'guan', 'Xtra', 'xtra',
}
_WAV_CODECS = {
    1: 'PCM', 2: 'ADPCM Microsoft', 3: 'PCM flottant', 6: 'A-law', 7: 'µ-law', 0x11: 'ADPCM IMA',
    0x31: 'GSM 6.10', 0x50: 'MPEG', 0x55: 'MP3', 0xFFFE: 'PCM (extensible)',
}


def parse_wav(raw: bytes, start: int, st: AudioStructure) -> None:
    kind = raw[start:start + 4]
    declared = struct.unpack('<I', raw[start + 4:start + 8])[0]
    riff_end = start + 8 + declared
    big_sizes: Dict[str, int] = {}
    if kind in (b'RF64', b'BW64') or declared == 0xFFFFFFFF:
        riff_end = len(raw)
    if riff_end > len(raw):
        st.errors.append('Le fichier WAV est plus court que la taille annoncée dans son en-tête.')
        riff_end = len(raw)
    st.segments.append(Segment('RIFF', start, 12, start, 12))
    byte_rate = 0
    data_len = 0
    pos = start + 12
    while pos + 8 <= riff_end:
        cid_raw = raw[pos:pos + 4]
        size = struct.unpack('<I', raw[pos + 4:pos + 8])[0]
        if not all(32 <= b < 127 for b in cid_raw):
            st.errors.append(f"Bloc RIFF illisible à l'octet {pos} : la suite du fichier est inconnue.")
            st.unknown_blocks.append(Segment('?', pos, riff_end - pos, pos, riff_end - pos,
                                             info={'container': 'WAV'}))
            break
        cid = cid_raw.decode('ascii')
        if size == 0xFFFFFFFF and cid in big_sizes:
            size = big_sizes[cid]
        data_offset = pos + 8
        end = data_offset + size
        if end > riff_end:
            if cid == 'data':
                st.notes.append('Bloc de données plus long que le fichier (enregistrement interrompu ?).')
            else:
                st.errors.append(f'Bloc « {cid} » tronqué à l\'octet {pos}.')
            end = riff_end
        length = min(end + ((end - data_offset) & 1), riff_end) - pos
        payload = raw[data_offset:end]
        seg = Segment(cid, pos, length, data_offset, end - data_offset, pixel_data=cid == 'data')
        st.segments.append(seg)
        if cid == 'fmt ' and len(payload) >= 16:
            tag, channels, rate, byte_rate, _align, bits = struct.unpack('<HHIIHH', payload[:16])
            if tag == 0xFFFE and len(payload) >= 26:
                tag = struct.unpack('<H', payload[24:26])[0] or tag
            st.codec = _WAV_CODECS.get(tag, f'format 0x{tag:04X}')
            st.channels, st.sample_rate, st.bits_per_sample = channels, rate, bits or None
        elif cid == 'ds64' and len(payload) >= 24:
            riff_size, data_size = struct.unpack('<QQ', payload[:16])
            big_sizes['data'] = data_size
            riff_end = min(len(raw), start + 8 + riff_size) if riff_size else riff_end
        elif cid == 'data':
            data_len = end - data_offset
            st.audio_ranges.append((data_offset, end))
        elif cid == 'LIST':
            _wav_list(raw, payload, data_offset, st)
        elif cid in ('id3 ', 'ID3 '):
            block = parse_id3v2(raw, data_offset)
            if block is None:
                st.errors.append('Bloc « id3 » illisible.')
            _absorb(st, block)
        elif cid == 'bext':
            _wav_bext(payload, pos, length, st)
        elif cid in ('iXML', 'axml', 'aXML', 'bxml', '_PMX'):
            text = payload.decode('utf-8', errors='replace')
            if cid == '_PMX':
                st.tags.extend(xmp_tags('WAV XMP', text, pos, length))
            else:
                _xml_texts(st, f'WAV {cid}', text, pos, length)
            st.metadata_ranges.append((pos, pos + length))
        elif cid == 'DISP' and len(payload) > 4:
            if struct.unpack('<I', payload[:4])[0] == 1:
                _tag(st, 'WAV DISP', 'DISP', 'Texte affiché', _text(payload[4:]), pos, length, free=True)
        elif cid == 'afsp':
            _tag(st, 'WAV afsp', 'afsp', 'Informations AFsp', _text(payload[4:]).replace('\x00', '\n'), pos, length)
        elif _is_padding(cid):
            _add_padding_if_filled(st, raw, cid, pos, length, data_offset, end - data_offset, 'WAV')
        elif cid not in _KNOWN_WAV_CHUNKS:
            st.unknown_blocks.append(Segment(cid, pos, length, data_offset, end - data_offset,
                                             info={'container': 'WAV'}))
        pos = end + ((end - data_offset) & 1)
        if end >= riff_end:
            break
    st.logical_end = riff_end
    if byte_rate and data_len:
        st.duration = data_len / byte_rate
        st.bitrate = round(byte_rate * 8 / 1000)


def _wav_list(raw: bytes, payload: bytes, data_offset: int, st: AudioStructure) -> None:
    list_type = payload[:4]
    p = 4
    while p + 8 <= len(payload):
        sid = payload[p:p + 4].decode('latin-1')
        size = struct.unpack('<I', payload[p + 4:p + 8])[0]
        value = payload[p + 8:p + 8 + size]
        offset = data_offset + p
        length = 8 + size
        if list_type == b'INFO':
            _tag(st, 'RIFF INFO', sid, _RIFF_INFO_LABELS.get(sid, sid), _text(value), offset, length,
                 technical=sid in _RIFF_INFO_TECHNICAL, free=sid in ('ICMT', 'ISBJ', 'IKEY'))
        elif list_type == b'adtl' and len(value) >= 4:
            cue = struct.unpack('<I', value[:4])[0]
            if sid in ('labl', 'note'):
                label = 'Repère' if sid == 'labl' else 'Note de repère'
                _tag(st, 'RIFF adtl', sid, f'{label} n° {cue}', _text(value[4:]), offset, length, free=True)
            elif sid == 'ltxt' and len(value) >= 20:
                _tag(st, 'RIFF adtl', sid, f'Texte de la région n° {cue}', _text(value[20:]), offset, length, free=True)
        p += 8 + size + (size & 1)


def _wav_bext(payload: bytes, pos: int, length: int, st: AudioStructure) -> None:
    fields = (('Description', 0, 256, False, True), ('Origine', 256, 32, True, False),
              ('Référence d\'origine', 288, 32, True, False))
    for label, off, size, technical, free in fields:
        _tag(st, 'WAV bext', 'bext', label, _text(payload[off:off + size]), pos, length, technical=technical, free=free)
    if len(payload) > 602:
        _tag(st, 'WAV bext', 'bext', 'Historique de codage', _text(payload[602:]), pos, length, technical=True)


def _xml_texts(st: AudioStructure, source: str, text: str, offset: int, length: int) -> None:
    import re

    for tag, value in re.findall(r'<([A-Za-z_][\w.-]*)>([^<>]{2,})</\1>', text):
        value = value.strip()
        free = tag.upper() in ('NOTE', 'DESCRIPTION', 'COMMENT', 'TAKE_NOTE', 'SCENE_NOTE')
        if value:
            # iXML et axml : surtout des réglages d'enregistreur ; seules les notes sont écrites à la main.
            _tag(st, source, tag, tag, value, offset, length, technical=not free, free=free)


# ---------------------------------------------------------------------------
# AIFF / AIFF-C
# ---------------------------------------------------------------------------

_KNOWN_AIFF_CHUNKS = {
    'FVER', 'COMM', 'SSND', 'MARK', 'INST', 'MIDI', 'AESD', 'APPL', 'COMT', 'NAME', 'AUTH', '(c) ', 'ANNO',
    'ID3 ', 'id3 ', 'CHAN', 'basc', 'trns', 'cate', 'FLLR', 'PAD ', 'JUNK', 'wave', 'FREE',
}


def _extended80(data: bytes) -> float:
    if len(data) < 10:
        return 0.0
    exponent = struct.unpack('>H', data[:2])[0]
    mantissa = struct.unpack('>Q', data[2:10])[0]
    sign = -1 if exponent & 0x8000 else 1
    exponent &= 0x7FFF
    if exponent == 0 and mantissa == 0:
        return 0.0
    return sign * mantissa * 2.0 ** (exponent - 16383 - 63)


def parse_aiff(raw: bytes, start: int, st: AudioStructure) -> None:
    declared = struct.unpack('>I', raw[start + 4:start + 8])[0]
    form_end = start + 8 + declared
    if form_end > len(raw):
        st.errors.append('Le fichier AIFF est plus court que la taille annoncée.')
        form_end = len(raw)
    st.segments.append(Segment('FORM', start, 12, start, 12))
    frames = 0
    pos = start + 12
    while pos + 8 <= form_end:
        cid_raw = raw[pos:pos + 4]
        size = struct.unpack('>I', raw[pos + 4:pos + 8])[0]
        if not all(32 <= b < 127 for b in cid_raw):
            st.errors.append(f"Bloc AIFF illisible à l'octet {pos}.")
            st.unknown_blocks.append(Segment('?', pos, form_end - pos, pos, form_end - pos, info={'container': 'AIFF'}))
            break
        cid = cid_raw.decode('ascii')
        data_offset = pos + 8
        end = min(data_offset + size, form_end)
        length = end - pos
        payload = raw[data_offset:end]
        st.segments.append(Segment(cid, pos, length, data_offset, end - data_offset, pixel_data=cid == 'SSND'))
        if cid == 'COMM' and len(payload) >= 18:
            channels, frames, bits = struct.unpack('>HIH', payload[:8])
            st.channels, st.bits_per_sample = channels, bits
            st.sample_rate = int(round(_extended80(payload[8:18]))) or None
            st.codec = 'PCM'
            if len(payload) >= 22:
                st.codec = payload[18:22].decode('latin-1', errors='replace').strip() or 'PCM'
        elif cid == 'SSND' and len(payload) >= 8:
            offset = struct.unpack('>I', payload[:4])[0]
            st.audio_ranges.append((data_offset + 8 + offset, end))
        elif cid in ('NAME', 'AUTH', '(c) ', 'ANNO'):
            label = {'NAME': 'Titre', 'AUTH': 'Auteur', '(c) ': 'Copyright', 'ANNO': 'Annotation'}[cid]
            _tag(st, 'AIFF', cid.strip(), label, _text(payload), pos, length, free=cid == 'ANNO')
        elif cid == 'COMT' and len(payload) >= 2:
            count = struct.unpack('>H', payload[:2])[0]
            p = 2
            for i in range(count):
                if p + 8 > len(payload):
                    break
                text_len = struct.unpack('>H', payload[p + 6:p + 8])[0]
                _tag(st, 'AIFF', 'COMT', f'Commentaire {i + 1}', _text(payload[p + 8:p + 8 + text_len]), pos, length, free=True)
                p += 8 + text_len + (text_len & 1)
        elif cid == 'MARK' and len(payload) >= 2:
            count = struct.unpack('>H', payload[:2])[0]
            p = 2
            for _ in range(count):
                if p + 7 > len(payload):
                    break
                marker_id = struct.unpack('>H', payload[p:p + 2])[0]
                name_len = payload[p + 6]
                name = _text(payload[p + 7:p + 7 + name_len])
                _tag(st, 'AIFF', 'MARK', f'Repère n° {marker_id}', name, pos, length, free=True)
                total = 1 + name_len
                p += 6 + total + (total & 1)
        elif cid in ('ID3 ', 'id3 '):
            _absorb(st, parse_id3v2(raw, data_offset))
        elif cid == 'APPL' and len(payload) >= 4:
            signature = payload[:4].decode('latin-1', errors='replace')
            if signature not in ('stoc', 'pdos', 'aplp', 'APPL'):
                st.unknown_blocks.append(Segment(f'APPL {signature}', pos, length, data_offset + 4, end - data_offset - 4,
                                                 info={'container': 'AIFF'}))
        elif _is_padding(cid):
            _add_padding_if_filled(st, raw, cid, pos, length, data_offset, end - data_offset, 'AIFF')
        elif cid not in _KNOWN_AIFF_CHUNKS:
            st.unknown_blocks.append(Segment(cid, pos, length, data_offset, end - data_offset, info={'container': 'AIFF'}))
        pos = end + ((end - data_offset) & 1)
    st.logical_end = form_end
    if frames and st.sample_rate:
        st.duration = frames / st.sample_rate
        if st.channels and st.bits_per_sample:
            st.bitrate = round(st.sample_rate * st.channels * st.bits_per_sample / 1000)


# ---------------------------------------------------------------------------
# FLAC
# ---------------------------------------------------------------------------

_FLAC_BLOCKS = {0: 'STREAMINFO', 1: 'PADDING', 2: 'APPLICATION', 3: 'SEEKTABLE', 4: 'VORBIS_COMMENT',
                5: 'CUESHEET', 6: 'PICTURE'}
# Identifiants d'application FLAC enregistrés (xiph.org) : données de logiciels connus.
_KNOWN_FLAC_APPS = {b'ATCH', b'BSOL', b'BUGS', b'Cues', b'Fica', b'Ftol', b'MOTB', b'MPSE', b'MuML', b'RIFF',
                    b'SFFL', b'SONY', b'SQEZ', b'TtWv', b'UITS', b'aiff', b'imag', b'peem', b'qfst', b'riff',
                    b'tune', b'xbat', b'xmcd'}


def _crc8(data: bytes) -> int:
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


_CRC16_TABLE: List[int] = []


def _crc16_table() -> List[int]:
    if not _CRC16_TABLE:
        for i in range(256):
            crc = i << 8
            for _ in range(8):
                crc = ((crc << 1) ^ 0x8005) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
            _CRC16_TABLE.append(crc)
    return _CRC16_TABLE


def _flac_frame_header_ok(raw: bytes, pos: int, sample_rate_code_ok) -> bool:
    """En-tête de trame FLAC valide à ``pos`` (CRC-8 compris)."""
    head = raw[pos:pos + 16]
    if len(head) < 6 or head[0] != 0xFF or head[1] not in (0xF8, 0xF9):
        return False
    block_code = head[2] >> 4
    rate_code = head[2] & 0x0F
    channel_code = head[3] >> 4
    size_code = (head[3] >> 1) & 7
    if block_code == 0 or rate_code == 15 or channel_code > 10 or size_code in (3, 7) or head[3] & 1:
        return False
    if not sample_rate_code_ok(rate_code):
        return False
    p = 4
    first = head[p]
    if first < 0x80:
        n = 0
    elif first >= 0xFE:
        n = 6 if first == 0xFE else -1
    else:
        n = 0
        mask = 0x40
        while first & mask and n < 6:
            n += 1
            mask >>= 1
        if n == 0:
            return False
    if n < 0 or p + 1 + n > len(head):
        return False
    for i in range(1, n + 1):
        if head[p + i] & 0xC0 != 0x80:
            return False
    p += 1 + n
    if block_code == 6:
        p += 1
    elif block_code == 7:
        p += 2
    if rate_code == 12:
        p += 1
    elif rate_code in (13, 14):
        p += 2
    if p >= len(head):
        return False
    return _crc8(head[:p]) == head[p]


def parse_flac(raw: bytes, start: int, end: int, st: AudioStructure) -> None:
    st.codec = 'FLAC'
    st.segments.append(Segment('fLaC', start, 4, start, 4))
    pos = start + 4
    total_samples = 0
    max_frame = 0
    stream_rate_code: Optional[int] = None
    while pos + 4 <= end:
        header = raw[pos]
        last = bool(header & 0x80)
        btype = header & 0x7F
        size = int.from_bytes(raw[pos + 1:pos + 4], 'big')
        data_offset = pos + 4
        block_end = data_offset + size
        if block_end > end or btype == 127:
            st.errors.append(f"Bloc de métadonnées FLAC invalide à l'octet {pos}.")
            st.logical_end = end
            return
        payload = raw[data_offset:block_end]
        name = _FLAC_BLOCKS.get(btype, f'bloc {btype}')
        st.segments.append(Segment(name, pos, 4 + size, data_offset, size))
        if btype == 0 and len(payload) >= 18:
            max_frame = int.from_bytes(payload[7:10], 'big')
            packed = int.from_bytes(payload[10:18], 'big')
            st.sample_rate = packed >> 44
            st.channels = ((packed >> 41) & 7) + 1
            st.bits_per_sample = ((packed >> 36) & 0x1F) + 1
            total_samples = packed & 0xFFFFFFFFF
            stream_rate_code = st.sample_rate
        elif btype == 1:
            _add_padding_if_filled(st, raw, 'PADDING', pos, 4 + size, data_offset, size, 'FLAC')
        elif btype == 2 and len(payload) >= 4:
            app = payload[:4]
            if app not in _KNOWN_FLAC_APPS:
                st.unknown_blocks.append(Segment(f'APPLICATION {app.decode("latin-1")}', pos, 4 + size,
                                                 data_offset + 4, size - 4, info={'container': 'FLAC'}))
        elif btype == 4:
            _absorb(st, parse_vorbis_comment(payload, 'FLAC Vorbis', pos, 4 + size))
        elif btype == 6:
            obj = parse_flac_picture(payload, 'FLAC', pos, 4 + size)
            if obj is not None:
                st.objects.append(obj)
        elif btype > 6:
            st.unknown_blocks.append(Segment(name, pos, 4 + size, data_offset, size, info={'container': 'FLAC'}))
        pos = block_end
        if last:
            break
    audio_start = pos
    if st.sample_rate and total_samples:
        st.duration = total_samples / st.sample_rate
        st.bitrate = round((end - audio_start) * 8 / st.duration / 1000)
    st.logical_end = _flac_stream_end(raw, audio_start, end, max_frame, stream_rate_code, st)
    st.audio_ranges.append((audio_start, st.logical_end))


_FLAC_RATE_CODES = {1: 88200, 2: 176400, 3: 192000, 4: 8000, 5: 16000, 6: 22050, 7: 24000, 8: 32000,
                    9: 44100, 10: 48000, 11: 96000}


def _flac_stream_end(raw: bytes, audio_start: int, end: int, max_frame: int, sample_rate: Optional[int],
                     st: AudioStructure) -> int:
    """Fin de la dernière trame FLAC, trouvée par son CRC-16.

    Les trames FLAC n'annoncent pas leur longueur : on prend le dernier en-tête
    valide, puis la première position où le CRC-16 calculé depuis cet en-tête
    correspond aux deux octets suivants.
    """
    def rate_ok(code: int) -> bool:
        return code == 0 or code >= 12 or sample_rate is None or _FLAC_RATE_CODES.get(code) == sample_rate

    if end <= audio_start:
        return audio_start
    pos = end - 2
    header = None
    limit = max(audio_start, end - 64 * 1024 * 1024)
    while pos >= limit:
        pos = raw.rfind(b'\xff', limit, pos + 1)
        if pos < 0:
            break
        if _flac_frame_header_ok(raw, pos, rate_ok):
            header = pos
            break
        pos -= 1
    if header is None:
        st.notes.append('Fin du flux FLAC non vérifiée (aucune trame reconnue).')
        return end
    table = _crc16_table()
    crc = 0
    max_len = max_frame * 2 if max_frame else 1024 * 1024
    stop = min(end - 2, header + max_len)
    matches: List[int] = []
    for p in range(header, stop + 1):
        if p >= header + 6 and (crc >> 8) == raw[p] and (crc & 0xFF) == raw[p + 1]:
            matches.append(p + 2)
            if p + 2 == end:
                return end
        crc = ((crc << 8) & 0xFFFF) ^ table[(crc >> 8) ^ raw[p]]
    if not matches:
        st.notes.append('Fin du flux FLAC non vérifiée (CRC de la dernière trame introuvable).')
        return end
    from gc_backend.steganography.signatures import identify

    for candidate in matches:
        rest = raw[candidate:end]
        if identify(rest) or decode_text(rest, min_ratio=0.85) is not None:
            return candidate
    return matches[0]


# ---------------------------------------------------------------------------
# Ogg (Vorbis, Opus, FLAC, Speex)
# ---------------------------------------------------------------------------


def _ogg_page(raw: bytes, pos: int, end: int) -> Optional[Tuple[int, int, int, int, List[int], int]]:
    """(type, granule, numéro de flux, début des données, tailles des segments, fin de page)."""
    if pos + 27 > end or raw[pos:pos + 4] != b'OggS' or raw[pos + 4] != 0:
        return None
    header_type = raw[pos + 5]
    granule = struct.unpack('<q', raw[pos + 6:pos + 14])[0]
    serial = struct.unpack('<I', raw[pos + 14:pos + 18])[0]
    nseg = raw[pos + 26]
    if pos + 27 + nseg > end:
        return None
    lacing = list(raw[pos + 27:pos + 27 + nseg])
    data_start = pos + 27 + nseg
    page_end = data_start + sum(lacing)
    if page_end > end:
        return None
    return header_type, granule, serial, data_start, lacing, page_end


def parse_ogg(raw: bytes, start: int, end: int, st: AudioStructure) -> None:
    pos = start
    streams: Dict[int, dict] = {}
    pages = 0
    audio_start: Optional[int] = None
    last_end = start

    def close_audio(at: int) -> None:
        nonlocal audio_start
        if audio_start is not None and at > audio_start:
            st.audio_ranges.append((audio_start, at))
        audio_start = None

    while pos < end:
        page = _ogg_page(raw, pos, end)
        if page is None:
            nxt = raw.find(b'OggS', pos + 1, end)
            while nxt >= 0 and _ogg_page(raw, nxt, end) is None:
                nxt = raw.find(b'OggS', nxt + 1, end)
            if nxt < 0:
                break
            st.gaps.append((pos, nxt))
            close_audio(pos)
            pos = nxt
            continue
        _header_type, granule, serial, data_start, lacing, page_end = page
        pages += 1
        stream = streams.setdefault(serial, {'packets': [], 'partial': b'', 'partial_offset': pos,
                                             'granule': 0, 'kind': None, 'headers_done': False})
        if granule > 0:
            stream['granule'] = granule
        if stream['headers_done']:
            if audio_start is None:
                audio_start = pos
        else:
            # Page d'en-têtes (identification, commentaires) : métadonnées, pas du son.
            close_audio(pos)
            st.metadata_ranges.append((pos, page_end))
            p = data_start
            for size in lacing:
                if not stream['partial']:
                    stream['partial_offset'] = pos
                stream['partial'] += raw[p:p + size]
                p += size
                if size < 255:
                    stream['packets'].append((stream['partial'], stream['partial_offset'], page_end - stream['partial_offset']))
                    stream['partial'] = b''
                    _ogg_header_packet(stream, st)
                    if stream['headers_done']:
                        break
        pos = last_end = page_end
    close_audio(last_end)
    st.logical_end = last_end
    kinds = [s['kind'] for s in streams.values() if s['kind']]
    st.codec = ' + '.join(dict.fromkeys(kinds)) or 'Ogg'
    for stream in streams.values():
        rate = stream.get('rate')
        if rate and stream['granule'] > 0:
            st.duration = max(st.duration or 0.0, (stream['granule'] - stream.get('preskip', 0)) / rate)
    if st.duration:
        st.bitrate = round((last_end - start) * 8 / st.duration / 1000)
    if 'Theora' in kinds:
        st.notes.append('Le fichier Ogg contient aussi une vidéo (Theora).')
    st.notes.append(f'{pages} pages Ogg, {len(streams)} flux.')


def _ogg_header_packet(stream: dict, st: AudioStructure) -> None:
    packet, offset, length = stream['packets'][-1]
    index = len(stream['packets'])
    if index == 1:
        if packet.startswith(b'\x01vorbis') and len(packet) >= 16:
            stream['kind'] = 'Vorbis'
            st.channels = packet[11]
            stream['rate'] = st.sample_rate = struct.unpack('<I', packet[12:16])[0]
        elif packet.startswith(b'OpusHead') and len(packet) >= 16:
            stream['kind'] = 'Opus'
            st.channels = packet[9]
            stream['preskip'] = struct.unpack('<H', packet[10:12])[0]
            stream['rate'] = 48000
            st.sample_rate = 48000  # Opus décode toujours à 48 kHz (l'en-tête note la fréquence d'origine)
        elif packet.startswith(b'\x7fFLAC') and len(packet) >= 13 + 18:
            stream['kind'] = 'FLAC'
            info = packet[13 + 4:13 + 4 + 18]
            packed = int.from_bytes(info[10:18], 'big')
            stream['rate'] = st.sample_rate = packed >> 44
            st.channels = ((packed >> 41) & 7) + 1
            st.bits_per_sample = ((packed >> 36) & 0x1F) + 1
        elif packet.startswith(b'Speex   ') and len(packet) >= 52:
            stream['kind'] = 'Speex'
            stream['rate'] = st.sample_rate = struct.unpack('<I', packet[36:40])[0]
            st.channels = struct.unpack('<I', packet[48:52])[0]
        elif packet.startswith(b'\x80theora'):
            stream['kind'] = 'Theora'
            stream['headers_done'] = True
        else:
            stream['kind'] = 'inconnu'
            stream['headers_done'] = True
        return
    kind = stream['kind']
    if kind == 'Vorbis' and packet.startswith(b'\x03vorbis'):
        _absorb(st, parse_vorbis_comment(packet[7:], 'Ogg Vorbis', offset, length, framing=True))
        stream['headers_done'] = True
    elif kind == 'Opus' and packet.startswith(b'OpusTags'):
        block = parse_vorbis_comment(packet[8:], 'Opus', offset, length)
        # OpusTags tolère des données binaires après les commentaires si le premier octet a le bit 0 à 1.
        block.padding = [seg for seg in block.padding if not (seg.info.get('payload', b'')[:1] and seg.info['payload'][0] & 1)]
        _absorb(st, block)
        stream['headers_done'] = True
    elif kind == 'FLAC':
        if packet and (packet[0] & 0x7F) == 4:
            _absorb(st, parse_vorbis_comment(packet[4:], 'Ogg FLAC', offset, length))
        elif packet and (packet[0] & 0x7F) == 6:
            obj = parse_flac_picture(packet[4:], 'Ogg FLAC', offset, length)
            if obj is not None:
                st.objects.append(obj)
        if not packet or packet[0] & 0x80 or index > 64:
            stream['headers_done'] = True
    elif kind == 'Speex':
        _absorb(st, parse_vorbis_comment(packet, 'Speex', offset, length))
        stream['headers_done'] = True
    elif index > 3:
        stream['headers_done'] = True


# ---------------------------------------------------------------------------
# MP4 / M4A (boîtes ISO BMFF)
# ---------------------------------------------------------------------------

_MP4_CONTAINERS = {b'moov', b'trak', b'mdia', b'minf', b'stbl', b'udta', b'edts', b'dinf', b'ilst', b'moof', b'traf'}
_KNOWN_TOP_BOXES = {b'ftyp', b'moov', b'mdat', b'free', b'skip', b'wide', b'uuid', b'meta', b'pdin', b'moof',
                    b'mfra', b'sidx', b'styp', b'prft', b'emsg', b'pnot', b'junk'}
_MP4_LABELS = {
    '©nam': 'Titre', '©ART': 'Artiste', '©alb': 'Album', '©cmt': 'Commentaire', '©lyr': 'Paroles',
    '©day': 'Date', '©gen': 'Genre', 'gnre': 'Genre', '©wrt': 'Compositeur', '©too': 'Encodeur', 'desc': 'Description',
    'ldes': 'Description longue', 'aART': "Artiste de l'album", '©grp': 'Groupement', 'cprt': 'Copyright',
    '©des': 'Description', 'trkn': 'Piste', 'disk': 'Disque', '©enc': 'Encodé par', '©inf': 'Informations',
    '©xyz': 'Position GPS', 'soal': "Tri de l'album", 'soar': "Tri de l'artiste", 'sonm': 'Tri du titre',
    '©st3': 'Sous-titre', 'catg': 'Catégorie', 'keyw': 'Mots-clés', 'purd': "Date d'achat",
}
_MP4_TECHNICAL = {'©day', '©gen', 'gnre', '©too', 'trkn', 'disk', '©enc', 'soal', 'soar', 'sonm', 'purd',
                  'tmpo', 'cpil', 'pgap', 'stik', 'rtng', 'cnID', 'atID', 'plID', 'geID', 'sfID', 'akID', 'hdvd'}
_MP4_FREE = {'©cmt', '©lyr', 'desc', 'ldes', '©des', '©inf', 'keyw'}


def _boxes(raw: bytes, start: int, end: int):
    pos = start
    while pos + 8 <= end:
        size = struct.unpack('>I', raw[pos:pos + 4])[0]
        btype = raw[pos + 4:pos + 8]
        header = 8
        if size == 1:
            if pos + 16 > end:
                return
            size = struct.unpack('>Q', raw[pos + 8:pos + 16])[0]
            header = 16
        elif size == 0:
            size = end - pos
        if size < header or pos + size > end:
            yield btype, pos, header, None
            return
        yield btype, pos, header, size
        pos += size


def parse_mp4(raw: bytes, start: int, st: AudioStructure) -> None:
    end = len(raw)
    last_end = start
    brand = raw[start + 8:start + 12].decode('latin-1', errors='replace').strip()
    for btype, pos, header, size in _boxes(raw, start, end):
        if not all(32 <= b < 127 or b == 0xA9 for b in btype):
            break  # plus une boîte : ce qui suit est une donnée ajoutée
        if size is None:
            if btype == b'mdat':
                st.notes.append('Boîte mdat plus longue que le fichier (fichier coupé ?).')
                st.audio_ranges.append((pos + header, end))
                last_end = end
            elif btype in _KNOWN_TOP_BOXES:
                st.errors.append(f"Boîte MP4 « {btype.decode('latin-1')} » tronquée à l'octet {pos}.")
            break
        name = btype.decode('latin-1', errors='replace')
        st.segments.append(Segment(name, pos, size, pos + header, size - header, pixel_data=btype == b'mdat'))
        if btype == b'mdat':
            st.audio_ranges.append((pos + header, pos + size))
        elif btype == b'moov':
            _mp4_walk(raw, pos + header, pos + size, st, path='moov')
        elif btype == b'meta':
            _mp4_walk(raw, pos + header + 4, pos + size, st, path='meta')
        elif btype in (b'free', b'skip', b'wide', b'junk'):
            _add_padding_if_filled(st, raw, name, pos, size, pos + header, size - header, 'MP4')
        elif btype == b'uuid':
            st.unknown_blocks.append(Segment('uuid', pos, size, pos + header + 16, size - header - 16,
                                             info={'container': 'MP4'}))
        elif btype not in _KNOWN_TOP_BOXES:
            st.unknown_blocks.append(Segment(name, pos, size, pos + header, size - header, info={'container': 'MP4'}))
        last_end = pos + size
    st.logical_end = last_end
    st.codec = st.codec or 'MP4'
    if brand:
        st.notes.append(f'Marque MP4 « {brand} ».')
    if st.duration:
        audio = sum(b - a for a, b in st.audio_ranges)
        st.bitrate = round(audio * 8 / st.duration / 1000) if audio else None


def _mp4_walk(raw: bytes, start: int, end: int, st: AudioStructure, path: str) -> None:
    for btype, pos, header, size in _boxes(raw, start, end):
        if size is None:
            st.errors.append(f'Boîte MP4 tronquée dans {path}.')
            return
        body_start = pos + header
        body_end = pos + size
        name = btype.decode('latin-1', errors='replace')
        if btype == b'mvhd' and body_end - body_start >= 20:
            version = raw[body_start]
            if version == 1 and body_end - body_start >= 32:
                timescale, duration = struct.unpack('>IQ', raw[body_start + 20:body_start + 32])
            else:
                timescale, duration = struct.unpack('>II', raw[body_start + 12:body_start + 20])
            if timescale:
                st.duration = duration / timescale
        elif btype == b'stsd' and body_end - body_start >= 16:
            entry = body_start + 8
            fmt = raw[entry + 4:entry + 8]
            if fmt in (b'mp4a', b'alac', b'ac-3', b'ec-3', b'Opus', b'fLaC', b'samr', b'sawb', b'lpcm', b'sowt', b'twos'):
                st.codec = {b'mp4a': 'AAC', b'alac': 'ALAC', b'samr': 'AMR', b'sawb': 'AMR-WB'}.get(fmt, fmt.decode('latin-1'))
                if entry + 36 <= body_end:
                    st.channels = struct.unpack('>H', raw[entry + 24:entry + 26])[0] or st.channels
                    st.bits_per_sample = struct.unpack('>H', raw[entry + 26:entry + 28])[0] or None
                    st.sample_rate = struct.unpack('>I', raw[entry + 32:entry + 36])[0] >> 16 or st.sample_rate
            elif fmt[:2] == b'av' or fmt in (b'hvc1', b'hev1', b'mp4v'):
                st.notes.append('Le fichier contient aussi une piste vidéo.')
        elif btype == b'meta':
            _mp4_walk(raw, body_start + 4, body_end, st, path=f'{path}/meta')
        elif btype in _MP4_CONTAINERS:
            if btype == b'ilst':
                _mp4_ilst(raw, body_start, body_end, st)
            else:
                _mp4_walk(raw, body_start, body_end, st, path=f'{path}/{name}')
        elif path.endswith('udta') and btype[:1] == b'\xa9' and body_end - body_start > 4:
            # Texte QuickTime ancien : taille (2 octets), langue (2 octets), texte.
            text_len = struct.unpack('>H', raw[body_start:body_start + 2])[0]
            key = btype.decode('latin-1')
            _tag(st, 'QuickTime', key, _MP4_LABELS.get(key, key), _text(raw[body_start + 4:body_start + 4 + text_len]),
                 pos, size, technical=key in _MP4_TECHNICAL, free=key in _MP4_FREE)
        elif btype in (b'free', b'skip'):
            _add_padding_if_filled(st, raw, name, pos, size, body_start, body_end - body_start, 'MP4')
        elif btype == b'XMP_':
            st.tags.extend(xmp_tags('MP4 XMP', raw[body_start:body_end].decode('utf-8', errors='replace'), pos, size))


def _mp4_ilst(raw: bytes, start: int, end: int, st: AudioStructure) -> None:
    for btype, pos, header, size in _boxes(raw, start, end):
        if size is None:
            return
        key = btype.decode('latin-1')
        mean = name = ''
        for child, cpos, cheader, csize in _boxes(raw, pos + header, pos + size):
            if csize is None:
                break
            body = raw[cpos + cheader:cpos + csize]
            if child == b'mean':
                mean = body[4:].decode('utf-8', errors='replace')
            elif child == b'name':
                name = body[4:].decode('utf-8', errors='replace')
            elif child == b'data' and len(body) >= 8:
                data_type = struct.unpack('>I', body[:4])[0] & 0xFFFFFF
                value = body[8:]
                if key == 'covr' or data_type in (13, 14, 27):
                    mime = {13: 'image/jpeg', 14: 'image/png', 27: 'image/bmp'}.get(data_type, '')
                    st.objects.append(AudioObject('picture', 'MP4', key, value, pos, size, description='pochette', mime=mime))
                elif data_type in (1, 2, 4, 5):
                    encoding = 'utf-16-be' if data_type in (2, 5) else 'utf-8'
                    text = value.decode(encoding, errors='replace')
                    if key == '----':
                        label = name or 'Texte personnalisé'
                        from .tags import _TECH_DESCRIPTIONS

                        technical = bool(_TECH_DESCRIPTIONS.match(name)) or mean.startswith('com.apple.iTunes') and name.startswith('iTun')
                        _tag(st, 'MP4', f'----:{mean}:{name}', label, text, pos, size, technical=technical, free=not technical)
                    else:
                        _tag(st, 'MP4', key, _MP4_LABELS.get(key, key), text, pos, size,
                             technical=key in _MP4_TECHNICAL, free=key in _MP4_FREE)
                elif key not in _MP4_TECHNICAL and data_type == 0 and value.strip(b'\x00'):
                    text = decode_text(value, min_ratio=0.9)
                    if text:
                        _tag(st, 'MP4', key, _MP4_LABELS.get(key, key), text, pos, size)
