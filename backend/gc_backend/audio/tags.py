"""Balises de métadonnées audio : ID3v1, ID3v2 (2.2 à 2.4), APEv2, Lyrics3, commentaires Vorbis.

Lecture écrite d'après les spécifications publiques (id3.org, wiki.hydrogenaud.io
pour APEv2, xiph.org pour Vorbis), sans bibliothèque : ``mutagen``, la plus
connue, est sous GPL.

Chaque texte est rendu comme un ``AudioTag`` ; les valeurs techniques (dates,
encodeur, numéros de piste) sont marquées ``technical`` : on les liste sans les
signaler. Les pochettes, fichiers joints (GEOB) et données privées (PRIV)
deviennent des ``AudioObject``.
"""

from __future__ import annotations

import base64
import binascii
import re
import struct
import zlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from gc_backend.steganography.file_structure import Segment

from .model import AudioObject, AudioTag

# ---------------------------------------------------------------------------
# Résultat d'une lecture de balise
# ---------------------------------------------------------------------------


@dataclass
class TagBlock:
    """Une balise lue : sa place dans le fichier et ce qu'elle contient."""

    name: str
    offset: int
    length: int
    tags: List[AudioTag] = field(default_factory=list)
    objects: List[AudioObject] = field(default_factory=list)
    unknown: List[Segment] = field(default_factory=list)
    padding: List[Segment] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    @property
    def end(self) -> int:
        return self.offset + self.length


# ---------------------------------------------------------------------------
# Noms des champs
# ---------------------------------------------------------------------------

ID3_LABELS: Dict[str, str] = {
    'TIT1': 'Groupe de contenu', 'TIT2': 'Titre', 'TIT3': 'Sous-titre', 'TALB': 'Album',
    'TPE1': 'Artiste', 'TPE2': "Artiste de l'album", 'TPE3': "Chef d'orchestre", 'TPE4': 'Remixé par',
    'TCOM': 'Compositeur', 'TEXT': 'Parolier', 'TCON': 'Genre', 'TCOP': 'Copyright', 'TPUB': 'Éditeur',
    'TENC': 'Encodé par', 'TSSE': "Réglages de l'encodeur", 'TLAN': 'Langue', 'TOAL': "Album d'origine",
    'TOPE': "Artiste d'origine", 'TOFN': "Nom de fichier d'origine", 'TOLY': "Parolier d'origine",
    'TOWN': 'Propriétaire', 'TRSN': 'Radio', 'TRSO': 'Propriétaire de la radio', 'TSST': 'Sous-titre du disque',
    'TMOO': 'Ambiance', 'TPRO': 'Production', 'TDES': 'Description du podcast', 'TKWD': 'Mots-clés du podcast',
    'TCAT': 'Catégorie du podcast', 'TGID': 'Identifiant du podcast', 'GRP1': 'Groupement',
    'TLEN': 'Durée (ms)', 'TBPM': 'Tempo', 'TDLY': 'Délai de lecture', 'TFLT': 'Type de fichier', 'TKEY': 'Tonalité',
    'TMED': 'Support', 'TSIZ': 'Taille', 'TDRC': 'Date', 'TYER': 'Année', 'TDAT': 'Date (JJMM)', 'TIME': 'Heure',
    'TDOR': "Date d'origine", 'TORY': "Année d'origine", 'TRDA': "Dates d'enregistrement", 'TDEN': "Date d'encodage",
    'TDTG': 'Date de balisage', 'TDRL': 'Date de sortie', 'TRCK': 'Piste', 'TPOS': 'Disque', 'TSRC': 'Code ISRC',
    'TSOA': "Tri de l'album", 'TSOP': "Tri de l'artiste", 'TSOT': 'Tri du titre', 'TSO2': "Tri de l'artiste de l'album",
    'TSOC': 'Tri du compositeur', 'TCMP': 'Compilation', 'TIPL': 'Intervenants', 'TMCL': 'Musiciens', 'IPLS': 'Intervenants',
    'TXXX': 'Texte personnalisé', 'COMM': 'Commentaire', 'USLT': 'Paroles', 'SYLT': 'Paroles synchronisées',
    'USER': "Conditions d'utilisation", 'WXXX': 'Lien personnalisé', 'WCOM': 'Lien commercial', 'WCOP': 'Lien du copyright',
    'WOAF': 'Lien du fichier', 'WOAR': "Lien de l'artiste", 'WOAS': 'Lien de la source', 'WORS': 'Lien de la radio',
    'WPAY': 'Lien de paiement', 'WPUB': "Lien de l'éditeur", 'WFED': 'Flux du podcast',
    'CHAP': 'Chapitre', 'CTOC': 'Table des chapitres',
}

# Trames ID3 posées par les logiciels : listées mais jamais signalées.
ID3_TECHNICAL = {
    'TLEN', 'TBPM', 'TDLY', 'TFLT', 'TKEY', 'TMED', 'TSIZ', 'TDRC', 'TYER', 'TDAT', 'TIME', 'TDOR', 'TORY',
    'TRDA', 'TDEN', 'TDTG', 'TDRL', 'TRCK', 'TPOS', 'TSRC', 'TSSE', 'TENC', 'TCON', 'TLAN', 'TSOA', 'TSOP',
    'TSOT', 'TSO2', 'TSOC', 'TCMP', 'TFLT', 'TGID',
}
# Trames faites pour un texte libre.
ID3_FREE_TEXT = {'COMM', 'USLT', 'SYLT', 'TXXX', 'USER', 'TDES', 'TIT3', 'TPRO'}

# Trames binaires connues, sans intérêt pour une énigme.
ID3_BENIGN_BINARY = {
    'MCDI', 'UFID', 'PCNT', 'POPM', 'SEEK', 'ASPI', 'RBUF', 'ETCO', 'MLLT', 'SYTC', 'EQUA', 'EQU2', 'RVAD',
    'RVA2', 'RVRB', 'POSS', 'SIGN', 'ENCR', 'GRID', 'LINK', 'AENC', 'COMR', 'OWNE', 'NCON', 'RGAD', 'XRVA',
    'PCST', 'MVIN', 'MVNM', 'XDOR', 'XSOP', 'TDOR',
}

# Descriptions de COMM / TXXX écrites par iTunes, MusicBrainz, ReplayGain…
_TECH_DESCRIPTIONS = re.compile(
    r'^(itun(norm|smpb|pgap|es_cddb.*|movi)|replaygain_.*|mp3gain_.*|r128_.*|musicbrainz.*|acoustid.*|'
    r'asin|barcode|catalognumber|script|releasecountry|releasestatus|releasetype|originalyear|'
    r'originaldate|artists|media|encoding params|encodingtime|encoder|encoded by|tool|'
    r'major_brand|minor_version|compatible_brands|handler_name|vendor_id|creation_time|'
    r'cddb disc id|discid|upc|isrc|language|totaltracks|totaldiscs|tracktotal|disctotal|'
    r'lyrics-language|source|bpm|initialkey|key|mood|rating.*|play.?count|itunes.*|'
    r'compilation|wm/.*|purchase.*|ufid|lame.*|software|discid|cddb.*|ripping tool|rip date|retail date)$',
    re.IGNORECASE,
)

# Propriétaires de trames PRIV laissées par les logiciels.
_BENIGN_PRIV_OWNERS = re.compile(
    r'^(wm/|averagelevel|peakvalue|www\.amazon\.|amazon|com\.apple\.|google/|zune|http://www\.cdtag\.com|'
    r'musicmatch|songbird|itunes|platform|tagger|mediamonkey|winamp|nero|xmp$|spotify|deezer)',
    re.IGNORECASE,
)

# Correspondance des trames ID3v2.2 (3 lettres) avec celles de la 2.3.
_ID3V22_MAP = {
    'TT1': 'TIT1', 'TT2': 'TIT2', 'TT3': 'TIT3', 'TP1': 'TPE1', 'TP2': 'TPE2', 'TP3': 'TPE3', 'TP4': 'TPE4',
    'TAL': 'TALB', 'TCM': 'TCOM', 'TXT': 'TEXT', 'TCO': 'TCON', 'TCR': 'TCOP', 'TPB': 'TPUB', 'TEN': 'TENC',
    'TSS': 'TSSE', 'TLA': 'TLAN', 'TOT': 'TOAL', 'TOA': 'TOPE', 'TOF': 'TOFN', 'TOL': 'TOLY', 'TLE': 'TLEN',
    'TBP': 'TBPM', 'TDY': 'TDLY', 'TFT': 'TFLT', 'TKE': 'TKEY', 'TMT': 'TMED', 'TSI': 'TSIZ', 'TYE': 'TYER',
    'TDA': 'TDAT', 'TIM': 'TIME', 'TOR': 'TORY', 'TRD': 'TRDA', 'TRK': 'TRCK', 'TPA': 'TPOS', 'TRC': 'TSRC',
    'TXX': 'TXXX', 'COM': 'COMM', 'ULT': 'USLT', 'SLT': 'SYLT', 'PIC': 'APIC', 'GEO': 'GEOB', 'WXX': 'WXXX',
    'WAF': 'WOAF', 'WAR': 'WOAR', 'WAS': 'WOAS', 'WCM': 'WCOM', 'WCP': 'WCOP', 'WPB': 'WPUB', 'UFI': 'UFID',
    'CNT': 'PCNT', 'POP': 'POPM', 'MCI': 'MCDI', 'ETC': 'ETCO', 'MLL': 'MLLT', 'STC': 'SYTC', 'RVA': 'RVAD',
    'EQU': 'EQUA', 'REV': 'RVRB', 'BUF': 'RBUF', 'CRA': 'AENC', 'CRM': 'ENCR', 'LNK': 'LINK', 'IPL': 'IPLS',
    'TCP': 'TCMP', 'TS2': 'TSO2', 'TSA': 'TSOA', 'TSC': 'TSOC', 'TSP': 'TSOP', 'TST': 'TSOT',
}

_FRAME_ID_RE = re.compile(rb'^[A-Z0-9]{3,4}$')

# ---------------------------------------------------------------------------
# Outils de lecture
# ---------------------------------------------------------------------------


def synchsafe(data: bytes) -> int:
    value = 0
    for b in data:
        value = (value << 7) | (b & 0x7F)
    return value


def _unsync(data: bytes) -> bytes:
    return data.replace(b'\xff\x00', b'\xff')


def _terminator(encoding: int) -> bytes:
    return b'\x00\x00' if encoding in (1, 2) else b'\x00'


def _split_terminated(encoding: int, data: bytes) -> Tuple[bytes, bytes]:
    """Sépare la première chaîne terminée par un zéro (deux zéros alignés en UTF-16)."""
    term = _terminator(encoding)
    if len(term) == 1:
        idx = data.find(term)
        return (data, b'') if idx < 0 else (data[:idx], data[idx + 1:])
    idx = 0
    while True:
        idx = data.find(term, idx)
        if idx < 0:
            return data, b''
        if idx % 2 == 0:
            return data[:idx], data[idx + 2:]
        idx += 1


def _decode(encoding: int, data: bytes) -> str:
    try:
        if encoding == 0:
            text = data.decode('latin-1')
        elif encoding == 1:
            text = data.decode('utf-16') if data[:2] in (b'\xff\xfe', b'\xfe\xff') else data.decode('utf-16-le')
        elif encoding == 2:
            text = data.decode('utf-16-be')
        else:
            text = data.decode('utf-8')
    except UnicodeDecodeError:
        text = data.decode('latin-1')
    return text.lstrip('﻿').rstrip('\x00')


_BOMS = (b'\xff\xfe', b'\xfe\xff')


def _decode_values(encoding: int, data: bytes) -> List[str]:
    """Valeurs d'une trame texte (la 2.4 sépare les valeurs multiples par un zéro)."""
    bom = data[:2] if encoding == 1 and data[:2] in _BOMS else b''
    values: List[str] = []
    rest = data
    while rest:
        head, rest = _split_terminated(encoding, rest)
        if bom and head[:2] not in _BOMS:
            head = bom + head  # les valeurs suivantes reprennent l'ordre d'octets du premier BOM
        text = _decode(encoding, head)
        if text.strip():
            values.append(text)
    return values


def _clean(text: str) -> str:
    return text.replace('\x00', ' ').strip()


# Dates, horodatages et identifiants : jamais un texte écrit à la main.
_TECH_VALUE_RE = re.compile(
    r'^\s*(\d{4}([-:/.]\d{2}([-:/.]\d{2}([ t][\d:.+-]*z?)?)?)?|[0-9a-f]{8}-[0-9a-f-]{20,}|[0-9a-f ]{24,})\s*$',
    re.IGNORECASE,
)


def is_technical_value(text: str) -> bool:
    return not text.strip() or bool(_TECH_VALUE_RE.match(text))


def _picture_type(code: int) -> str:
    names = {
        0: 'image', 1: 'icône', 2: 'icône', 3: 'pochette avant', 4: 'pochette arrière', 5: 'livret',
        6: 'support', 7: 'artiste principal', 8: 'artiste', 9: "chef d'orchestre", 10: 'groupe',
        11: 'compositeur', 12: 'parolier', 13: "lieu d'enregistrement", 14: 'enregistrement',
        15: 'concert', 16: 'capture vidéo', 17: 'image amusante', 18: 'illustration', 19: "logo de l'artiste",
        20: "logo de l'éditeur",
    }
    return names.get(code, f'image (type {code})')


# ---------------------------------------------------------------------------
# ID3v2
# ---------------------------------------------------------------------------


def id3v2_length(raw: bytes, pos: int) -> Optional[int]:
    """Taille totale d'une balise ID3v2 commençant à ``pos``, ou ``None``."""
    head = raw[pos:pos + 10]
    if len(head) < 10 or head[:3] != b'ID3' or head[3] not in (2, 3, 4) or head[4] == 0xFF:
        return None
    if any(b & 0x80 for b in head[6:10]):
        return None
    total = 10 + synchsafe(head[6:10])
    if head[3] == 4 and head[5] & 0x10:
        total += 10
    if pos + total > len(raw):
        return None
    return total


def parse_id3v2(raw: bytes, pos: int) -> Optional[TagBlock]:
    total = id3v2_length(raw, pos)
    if total is None:
        return None
    major = raw[pos + 3]
    flags = raw[pos + 5]
    size = synchsafe(raw[pos + 6:pos + 10])
    block = TagBlock(f'ID3v2.{major}', pos, total)
    body = raw[pos + 10:pos + 10 + size]
    whole_unsync = major < 4 and bool(flags & 0x80)
    if whole_unsync:
        body = _unsync(body)
    p = 0
    if flags & 0x40 and major >= 3 and len(body) >= 6:
        ext = struct.unpack('>I', body[:4])[0] if major == 3 else synchsafe(body[:4])
        p = ext + 4 if major == 3 else ext
    base = pos + 10

    def file_offset(local: int) -> int:
        return pos if whole_unsync else base + local

    _walk_id3_frames(body, p, len(body), major, block, file_offset)
    return block


def _walk_id3_frames(body: bytes, p: int, end: int, major: int, block: TagBlock, file_offset) -> None:
    header_len = 6 if major == 2 else 10
    source = block.name
    while p + header_len <= end:
        if body[p] == 0:
            rest = body[p:end]
            if rest.strip(b'\x00'):
                block.padding.append(Segment(
                    'ID3 padding', file_offset(p), end - p, file_offset(p), end - p,
                    info={'container': source},
                ))
            return
        fid_raw = body[p:p + (3 if major == 2 else 4)]
        if not _FRAME_ID_RE.match(fid_raw):
            block.errors.append(f'Trame ID3 illisible à l\'octet {file_offset(p)} : la suite de la balise est ignorée.')
            block.padding.append(Segment(
                'ID3 data', file_offset(p), end - p, file_offset(p), end - p,
                info={'container': source},
            ))
            return
        if major == 2:
            fsize = int.from_bytes(body[p + 3:p + 6], 'big')
            fflags = 0
        else:
            size_bytes = body[p + 4:p + 8]
            plain = struct.unpack('>I', size_bytes)[0]
            fsize = synchsafe(size_bytes) if major == 4 else plain
            if major == 4 and fsize != plain and not _plausible_frame(body, p + 10 + fsize, end) \
                    and _plausible_frame(body, p + 10 + plain, end):
                fsize = plain  # iTunes écrit des tailles 2.4 non « synchsafe »
            fflags = struct.unpack('>H', body[p + 8:p + 10])[0]
        data_start = p + header_len
        if data_start + fsize > end:
            block.errors.append(f'Trame {fid_raw.decode("latin-1")} tronquée à l\'octet {file_offset(p)}.')
            return
        data = body[data_start:data_start + fsize]
        fid = fid_raw.decode('latin-1')
        if major == 2:
            fid = _ID3V22_MAP.get(fid, fid)
        data, readable = _frame_payload(data, fflags, major)
        offset = file_offset(p)
        length = header_len + fsize
        if readable:
            _decode_frame(fid, data, major, offset, length, block)
        else:
            block.objects.append(AudioObject('binary', source, fid, data, offset, length,
                                             description='trame chiffrée'))
        p = data_start + fsize


def _plausible_frame(body: bytes, p: int, end: int) -> bool:
    if p == end or (p < end and body[p] == 0):
        return True
    return p + 4 <= end and bool(_FRAME_ID_RE.match(body[p:p + 4]))


def _frame_payload(data: bytes, fflags: int, major: int) -> Tuple[bytes, bool]:
    """Retire les octets ajoutés par les drapeaux de trame ; ``False`` si la trame est chiffrée."""
    if major == 4:
        if fflags & 0x0040:
            data = data[1:]
        if fflags & 0x0004:
            return data, False
        if fflags & 0x0001:
            data = data[4:]
        if fflags & 0x0002:
            data = _unsync(data)
        if fflags & 0x0008:
            try:
                data = zlib.decompress(data)
            except zlib.error:
                return data, False
    elif major == 3:
        compressed = bool(fflags & 0x0080)
        if compressed:
            data = data[4:]
        if fflags & 0x0040:
            return data, False
        if fflags & 0x0020:
            data = data[1:]
        if compressed:
            try:
                data = zlib.decompress(data)
            except zlib.error:
                return data, False
    return data, True


def _add_text(block: TagBlock, fid: str, label: str, text: str, offset: int, length: int,
              *, technical: Optional[bool] = None, free: Optional[bool] = None) -> None:
    text = _clean(text)
    if not text:
        return
    is_tech = (fid in ID3_TECHNICAL) if technical is None else technical
    if not is_tech and is_technical_value(text):
        is_tech = True
    block.tags.append(AudioTag(
        block.name, fid, label, text, offset, length,
        technical=is_tech, free_text=(fid in ID3_FREE_TEXT) if free is None else free,
    ))


def _decode_frame(fid: str, data: bytes, major: int, offset: int, length: int, block: TagBlock) -> None:
    if not data:
        return
    label = ID3_LABELS.get(fid, fid)
    if fid == 'TXXX':
        enc = data[0]
        desc, value = _split_terminated(enc, data[1:])
        desc_text = _clean(_decode(enc, desc))
        tech = bool(_TECH_DESCRIPTIONS.match(desc_text))
        for text in _decode_values(enc, value):
            _add_text(block, fid, f'Texte « {desc_text} »' if desc_text else label, text, offset, length,
                      technical=tech, free=not tech)
        return
    if fid.startswith('T') and fid not in ('TIPL', 'TMCL'):
        enc = data[0]
        values = _decode_values(enc, data[1:])
        if fid == 'TCON':
            values = [v for v in values if not re.fullmatch(r'\(?\d{1,3}\)?|RX|CR', v.strip())]
        for text in values:
            _add_text(block, fid, label, text, offset, length)
        return
    if fid in ('TIPL', 'TMCL', 'IPLS'):
        enc = data[0]
        values = _decode_values(enc, data[1:])
        pairs = [f'{values[i]} : {values[i + 1]}' for i in range(0, len(values) - 1, 2)]
        _add_text(block, fid, label, ' ; '.join(pairs) or ' '.join(values), offset, length)
        return
    if fid in ('COMM', 'USLT'):
        if len(data) < 4:
            return
        enc = data[0]
        desc, text = _split_terminated(enc, data[4:])
        desc_text = _clean(_decode(enc, desc))
        tech = bool(_TECH_DESCRIPTIONS.match(desc_text))
        shown = label + (f' « {desc_text} »' if desc_text and not tech else '')
        _add_text(block, fid, shown, _decode(enc, text), offset, length, technical=tech, free=True)
        if desc_text and not tech and len(desc_text) > 3:
            _add_text(block, fid, f'{label} (description)', desc_text, offset, length, technical=False, free=True)
        return
    if fid == 'SYLT':
        if len(data) < 6:
            return
        enc = data[0]
        _desc, rest = _split_terminated(enc, data[6:])
        pieces: List[str] = []
        while rest:
            piece, rest = _split_terminated(enc, rest)
            rest = rest[4:]
            pieces.append(_decode(enc, piece))
        _add_text(block, fid, label, ''.join(pieces), offset, length, free=True)
        return
    if fid == 'USER':
        if len(data) > 4:
            _add_text(block, fid, label, _decode(data[0], data[4:]), offset, length, free=True)
        return
    if fid == 'WXXX':
        enc = data[0]
        desc, url = _split_terminated(enc, data[1:])
        desc_text = _clean(_decode(enc, desc))
        _add_text(block, fid, label + (f' « {desc_text} »' if desc_text else ''), _decode(0, url), offset, length,
                  technical=False)
        return
    if fid.startswith('W'):
        _add_text(block, fid, label, _decode(0, data), offset, length, technical=False)
        return
    if fid == 'APIC':
        _decode_apic(data, major, offset, length, block)
        return
    if fid == 'GEOB':
        enc = data[0]
        mime, rest = _split_terminated(0, data[1:])
        filename, rest = _split_terminated(enc, rest)
        desc, payload = _split_terminated(enc, rest)
        block.objects.append(AudioObject(
            'file', block.name, fid, payload, offset, length,
            description=_clean(_decode(enc, desc)), mime=_clean(_decode(0, mime)),
            filename=_clean(_decode(enc, filename)),
        ))
        return
    if fid == 'PRIV':
        owner, payload = _split_terminated(0, data)
        owner_text = _clean(_decode(0, owner))
        if owner_text.upper() == 'XMP':
            _add_xmp(block, 'PRIV XMP', payload.decode('utf-8', errors='replace'), offset, length)
            return
        benign = bool(_BENIGN_PRIV_OWNERS.match(owner_text)) or (
            len(payload) <= 64 and bool(re.match(r'^[\w.-]+(@[\w.-]+|\.(com|org|net|fr))', owner_text))
        )
        block.objects.append(AudioObject('private', block.name, fid, payload, offset, length,
                                         description=owner_text, benign=benign))
        return
    if fid in ('CHAP', 'CTOC'):
        _decode_chapter(fid, data, major, offset, block)
        return
    if fid in ID3_BENIGN_BINARY:
        return
    block.unknown.append(Segment(fid, offset, length, offset + (6 if major == 2 else 10), len(data),
                                 info={'container': block.name, 'payload': data}))


# Descriptions de pochette écrites d'office par les logiciels.
_DEFAULT_PICTURE_DESCRIPTIONS = {
    'album cover', 'cover', 'cover (front)', 'cover (back)', 'front cover', 'back cover', 'front', 'back',
    'cover art', 'cover art (front)', 'folder', 'thumbnail', 'image', 'picture', 'artwork', 'albumart',
}


def _decode_apic(data: bytes, major: int, offset: int, length: int, block: TagBlock) -> None:
    enc = data[0]
    if major == 2:
        image_format = data[1:4].decode('latin-1', errors='replace').upper()
        mime = {'JPG': 'image/jpeg', 'PNG': 'image/png', 'GIF': 'image/gif', 'BMP': 'image/bmp'}.get(image_format, image_format)
        pic_type = data[4] if len(data) > 4 else 0
        desc, payload = _split_terminated(enc, data[5:])
    else:
        mime_raw, rest = _split_terminated(0, data[1:])
        mime = _clean(_decode(0, mime_raw))
        pic_type = rest[0] if rest else 0
        desc, payload = _split_terminated(enc, rest[1:])
    desc_text = _clean(_decode(enc, desc))
    block.objects.append(AudioObject(
        'picture', block.name, 'APIC', payload, offset, length,
        description=_picture_type(pic_type) + (f' « {desc_text} »' if desc_text else ''), mime=mime,
    ))
    if desc_text and len(desc_text) > 3 and desc_text.lower() not in _DEFAULT_PICTURE_DESCRIPTIONS:
        _add_text(block, 'APIC', 'Description de la pochette', desc_text, offset, length, technical=False, free=True)


def _decode_chapter(fid: str, data: bytes, major: int, offset: int, block: TagBlock) -> None:
    element_id, rest = _split_terminated(0, data)
    if fid == 'CHAP':
        sub = rest[16:]
    else:
        if len(rest) < 2:
            return
        count = rest[1]
        rest = rest[2:]
        for _ in range(count):
            _child, rest = _split_terminated(0, rest)
        sub = rest
    chapter = TagBlock(block.name, offset, 0)
    _walk_id3_frames(sub, 0, len(sub), major, chapter, lambda _local: offset)
    name = _clean(element_id.decode('latin-1', errors='replace'))
    for tag in chapter.tags:
        tag.label = f'{ID3_LABELS[fid]} {name} · {tag.label}'
        block.tags.append(tag)
    block.objects.extend(chapter.objects)
    block.unknown.extend(chapter.unknown)


def _add_xmp(block: TagBlock, source: str, packet: str, offset: int, length: int) -> None:
    from gc_backend.steganography.metadata import _xmp_values

    for prop, value in _xmp_values(packet):
        block.tags.append(AudioTag(source, prop, f'XMP {prop}', value, offset, length, free_text=True))


def xmp_tags(source: str, packet: str, offset: int, length: int) -> List[AudioTag]:
    block = TagBlock(source, offset, length)
    _add_xmp(block, source, packet, offset, length)
    return block.tags


# ---------------------------------------------------------------------------
# ID3v1 (et l'extension « TAG+ »)
# ---------------------------------------------------------------------------


def parse_id3v1(raw: bytes, pos: int) -> TagBlock:
    tag = raw[pos:pos + 128]
    block = TagBlock('ID3v1', pos, 128)
    fields = [
        ('title', 'Titre', tag[3:33], False),
        ('artist', 'Artiste', tag[33:63], False),
        ('album', 'Album', tag[63:93], False),
        ('year', 'Année', tag[93:97], True),
    ]
    comment = tag[97:127]
    if comment[28] == 0 and comment[29] != 0:
        block.tags.append(AudioTag('ID3v1', 'track', 'Piste', str(comment[29]), pos, 128, technical=True))
        comment = comment[:28]
    fields.append(('comment', 'Commentaire', comment, False))
    for key, label, value, technical in fields:
        _id3v1_field(block, key, label, value, pos, technical)
    return block


def _id3v1_field(block: TagBlock, key: str, label: str, value: bytes, pos: int, technical: bool) -> None:
    head, _sep, after = value.partition(b'\x00')
    text = _clean(head.decode('latin-1'))
    if text:
        block.tags.append(AudioTag('ID3v1', key, label, text, pos, 128, technical=technical,
                                   free_text=key == 'comment'))
    hidden = after.strip(b'\x00 ')
    if len(hidden) >= 2:
        # Des octets après le zéro final : invisibles dans tous les logiciels.
        block.tags.append(AudioTag(
            'ID3v1', f'{key}+', f'{label} (après le zéro de fin)', _clean(hidden.decode('latin-1')), pos, 128,
            free_text=True,
        ))


def parse_id3v1_extended(raw: bytes, pos: int) -> TagBlock:
    tag = raw[pos:pos + 227]
    block = TagBlock('ID3v1 étendu (TAG+)', pos, 227)
    for key, label, value in (('title', 'Titre', tag[4:64]), ('artist', 'Artiste', tag[64:124]),
                              ('album', 'Album', tag[124:184]), ('genre', 'Genre', tag[185:215])):
        text = _clean(value.split(b'\x00', 1)[0].decode('latin-1'))
        if text:
            block.tags.append(AudioTag(block.name, key, label, text, pos, 227, technical=key == 'genre'))
    return block


# ---------------------------------------------------------------------------
# APEv2
# ---------------------------------------------------------------------------

_APE_TECHNICAL = re.compile(
    r'^(replaygain_.*|mp3gain_.*|r128_.*|year|track|disc|genre|tool name|tool version|ean/upc|isbn|isrc|'
    r'media|index|related|file|label code|musicbrainz.*|acoustid.*|encoder|encodedby|bpm|language|'
    r'catalog|lc|record date|record location)$',
    re.IGNORECASE,
)
_APE_FREE = re.compile(r'^(comment|lyrics|abstract|notes?|description|unsyncedlyrics)$', re.IGNORECASE)


def parse_apev2_footer(raw: bytes, end: int, floor: int) -> Optional[TagBlock]:
    """Balise APEv2 dont le pied de 32 octets finit à ``end`` (sans descendre sous ``floor``)."""
    foot = raw[end - 32:end] if end - 32 >= floor else b''
    if len(foot) < 32 or foot[:8] != b'APETAGEX':
        return None
    _version, tag_size, count, flags = struct.unpack('<IIII', foot[8:24])
    items_start = end - tag_size
    start = items_start - (32 if flags & 0x80000000 else 0)
    if tag_size < 32 or start < floor:
        return None
    block = TagBlock('APEv2', start, end - start)
    p = items_start
    items_end = end - 32
    for _ in range(count):
        if p + 8 > items_end:
            break
        value_len, item_flags = struct.unpack('<II', raw[p:p + 8])
        key_end = raw.find(b'\x00', p + 8, items_end)
        if key_end < 0 or key_end + 1 + value_len > items_end:
            block.errors.append(f"Élément APE illisible à l'octet {p}.")
            break
        key = raw[p + 8:key_end].decode('ascii', errors='replace')
        value = raw[key_end + 1:key_end + 1 + value_len]
        item_len = key_end + 1 + value_len - p
        kind = (item_flags >> 1) & 3
        if kind == 1:
            if key.lower().startswith('cover art'):
                name, _sep, payload = value.partition(b'\x00')
                block.objects.append(AudioObject('picture', 'APEv2', key, payload, p, item_len,
                                                 description=key, filename=name.decode('utf-8', errors='replace')))
            else:
                block.objects.append(AudioObject('file', 'APEv2', key, value, p, item_len, description=key))
        else:
            for text in value.decode('utf-8', errors='replace').split('\x00'):
                text = _clean(text)
                if text:
                    block.tags.append(AudioTag(
                        'APEv2', key, key, text, p, item_len,
                        technical=bool(_APE_TECHNICAL.match(key)) or is_technical_value(text),
                        free_text=bool(_APE_FREE.match(key)),
                    ))
        p += item_len
    return block


# ---------------------------------------------------------------------------
# Lyrics3 (v1 et v2), placé juste avant l'ID3v1
# ---------------------------------------------------------------------------

_LYRICS3_LABELS = {
    'LYR': 'Paroles', 'INF': 'Informations', 'AUT': 'Auteur', 'EAL': 'Album', 'EAR': 'Artiste', 'ETT': 'Titre',
    'IND': 'Indicateurs', 'IMG': 'Liens vers des images',
}


def _utf8_or_latin1(data: bytes) -> str:
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return data.decode('latin-1')


def parse_lyrics3(raw: bytes, end: int, floor: int) -> Optional[TagBlock]:
    if end - 15 >= floor and raw[end - 9:end] == b'LYRICS200' and raw[end - 15:end - 9].isdigit():
        size = int(raw[end - 15:end - 9])
        start = end - 15 - size
        if start < floor or raw[start:start + 11] != b'LYRICSBEGIN':
            return None
        block = TagBlock('Lyrics3 v2', start, end - start)
        p = start + 11
        stop = end - 15
        while p + 8 <= stop:
            fid = raw[p:p + 3].decode('latin-1')
            length_text = raw[p + 3:p + 8]
            if not length_text.isdigit():
                block.errors.append(f"Champ Lyrics3 illisible à l'octet {p}.")
                break
            flen = int(length_text)
            value = raw[p + 8:p + 8 + flen]
            text = _clean(_utf8_or_latin1(value))
            if text:
                block.tags.append(AudioTag(
                    block.name, fid, _LYRICS3_LABELS.get(fid, fid), text, p, 8 + flen,
                    technical=fid in ('IND', 'IMG'), free_text=fid in ('LYR', 'INF'),
                ))
            p += 8 + flen
        return block
    if end - 9 >= floor and raw[end - 9:end] == b'LYRICSEND':
        window_start = max(floor, end - 9 - 5100 - 11)
        start = raw.rfind(b'LYRICSBEGIN', window_start, end - 9)
        if start < 0:
            return None
        block = TagBlock('Lyrics3 v1', start, end - start)
        text = _clean(_utf8_or_latin1(raw[start + 11:end - 9]))
        if text:
            block.tags.append(AudioTag(block.name, 'LYR', 'Paroles', text, start, end - start, free_text=True))
        return block
    return None


# ---------------------------------------------------------------------------
# Commentaires Vorbis (Ogg Vorbis, Opus, FLAC) et blocs image FLAC
# ---------------------------------------------------------------------------

VORBIS_LABELS = {
    'TITLE': 'Titre', 'ARTIST': 'Artiste', 'ALBUM': 'Album', 'ALBUMARTIST': "Artiste de l'album",
    'COMMENT': 'Commentaire', 'DESCRIPTION': 'Description', 'LYRICS': 'Paroles', 'UNSYNCEDLYRICS': 'Paroles',
    'COMPOSER': 'Compositeur', 'PERFORMER': 'Interprète', 'COPYRIGHT': 'Copyright', 'LICENSE': 'Licence',
    'ORGANIZATION': 'Organisation', 'LOCATION': 'Lieu', 'CONTACT': 'Contact', 'VERSION': 'Version',
    'GENRE': 'Genre', 'DATE': 'Date', 'TRACKNUMBER': 'Piste', 'ENCODER': 'Encodeur', 'ENCODED-BY': 'Encodé par',
    'LABEL': 'Label', 'GROUPING': 'Groupement', 'SUBTITLE': 'Sous-titre', 'WEBSITE': 'Site',
}
_VORBIS_TECHNICAL = re.compile(
    r'^(encoder|encoder_options|encoded-by|encodedby|encoding|date|year|originaldate|originalyear|'
    r'tracknumber|tracktotal|totaltracks|discnumber|disctotal|totaldiscs|replaygain_.*|r128_.*|'
    r'musicbrainz_.*|acoustid_.*|isrc|barcode|catalognumber|genre|bpm|language|media|script|'
    r'releasetype|releasestatus|releasecountry|asin|waveformatextensible_channel_mask|compilation|'
    r'itunes.*|rating.*|initialkey|key|mood|length|duration|source|sourcemedia|tool|creation_time|'
    r'handler_name|major_brand|minor_version|compatible_brands|discid|cddb|software|ripping tool|rip date|'
    r'retail date|encodersettings|totaltime)$',
    re.IGNORECASE,
)
_VORBIS_FREE = re.compile(r'^(comment|description|lyrics|unsyncedlyrics|notes?|subtitle|synopsis)$', re.IGNORECASE)


def parse_vorbis_comment(data: bytes, source: str, offset: int, length: int, *, framing: bool = False) -> TagBlock:
    """Commentaires « CLÉ=valeur » ; ``framing`` : un bit de fin suit (Vorbis)."""
    block = TagBlock(source, offset, length)
    try:
        vendor_len = struct.unpack('<I', data[:4])[0]
        vendor = data[4:4 + vendor_len].decode('utf-8', errors='replace')
        p = 4 + vendor_len
        count = struct.unpack('<I', data[p:p + 4])[0]
        p += 4
    except struct.error:
        block.errors.append(f'Commentaires {source} illisibles.')
        return block
    if vendor.strip():
        block.tags.append(AudioTag(source, 'vendor', 'Encodeur', vendor.strip(), offset, length, technical=True))
    for _ in range(min(count, 10000)):
        if p + 4 > len(data):
            block.errors.append(f'Commentaires {source} tronqués.')
            break
        item_len = struct.unpack('<I', data[p:p + 4])[0]
        item = data[p + 4:p + 4 + item_len]
        p += 4 + item_len
        key_raw, sep, value_raw = item.partition(b'=')
        if not sep:
            continue
        key = key_raw.decode('ascii', errors='replace').upper()
        if key in ('METADATA_BLOCK_PICTURE', 'COVERART'):
            try:
                picture = base64.b64decode(value_raw, validate=False)
            except (binascii.Error, ValueError):
                continue
            if key == 'METADATA_BLOCK_PICTURE':
                obj = parse_flac_picture(picture, source, offset, length)
                if obj is not None:
                    block.objects.append(obj)
            else:
                block.objects.append(AudioObject('picture', source, key, picture, offset, length, description='pochette'))
            continue
        if key == 'COVERARTMIME':
            continue
        text = _clean(value_raw.decode('utf-8', errors='replace'))
        if not text:
            continue
        block.tags.append(AudioTag(
            source, key, VORBIS_LABELS.get(key, key.capitalize()), text, offset, length,
            technical=bool(_VORBIS_TECHNICAL.match(key)) or is_technical_value(text),
            free_text=bool(_VORBIS_FREE.match(key)),
        ))
    if p < len(data) - (1 if framing else 0) and data[p + (1 if framing else 0):].strip(b'\x00'):
        extra_start = p + (1 if framing else 0)
        block.padding.append(Segment(f'{source} (après les commentaires)', offset, length, offset, length,
                                     info={'container': source, 'payload': data[extra_start:]}))
    return block


def parse_flac_picture(data: bytes, source: str, offset: int, length: int) -> Optional[AudioObject]:
    try:
        pic_type, mime_len = struct.unpack('>II', data[:8])
        mime = data[8:8 + mime_len].decode('ascii', errors='replace')
        p = 8 + mime_len
        desc_len = struct.unpack('>I', data[p:p + 4])[0]
        desc = data[p + 4:p + 4 + desc_len].decode('utf-8', errors='replace')
        p += 4 + desc_len + 16
        data_len = struct.unpack('>I', data[p:p + 4])[0]
        payload = data[p + 4:p + 4 + data_len]
    except struct.error:
        return None
    return AudioObject('picture', source, 'PICTURE', payload, offset, length,
                       description=_picture_type(pic_type) + (f' « {_clean(desc)} »' if _clean(desc) else ''),
                       mime=mime)


# ---------------------------------------------------------------------------
# Balises de fin de fichier
# ---------------------------------------------------------------------------


def split_tail_tags(raw: bytes, floor: int, end: int) -> Tuple[int, List[TagBlock]]:
    """Lit les balises collées à la fin du fichier (ID3v1, TAG+, Lyrics3, APEv2, pied ID3v2.4).

    Renvoie le début de ces balises (``end`` s'il n'y en a pas) et les balises lues.
    """
    blocks: List[TagBlock] = []
    for _ in range(8):
        if end - 128 >= floor and raw[end - 128:end - 125] == b'TAG' and raw[end - 128:end - 124] != b'TAG+':
            blocks.append(parse_id3v1(raw, end - 128))
            end -= 128
            if end - 227 >= floor and raw[end - 227:end - 223] == b'TAG+':
                blocks.append(parse_id3v1_extended(raw, end - 227))
                end -= 227
            continue
        lyrics = parse_lyrics3(raw, end, floor)
        if lyrics is not None:
            blocks.append(lyrics)
            end = lyrics.offset
            continue
        ape = parse_apev2_footer(raw, end, floor)
        if ape is not None:
            blocks.append(ape)
            end = ape.offset
            continue
        if end - 10 >= floor and raw[end - 10:end - 7] == b'3DI':
            size = synchsafe(raw[end - 4:end])
            start = end - 20 - size
            if start >= floor:
                tag = parse_id3v2(raw, start)
                if tag is not None and tag.end == end:
                    blocks.append(tag)
                    end = start
                    continue
        break
    blocks.reverse()
    return end, blocks
