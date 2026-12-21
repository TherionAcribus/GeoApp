"""Analyse d'un fichier audio : ce qu'on peut cacher dans le fichier lui-même.

- données ajoutées après la fin du son, avant la première trame ou entre deux trames ;
- fichiers glissés dans le flux ou dans les métadonnées (signatures) ;
- textes libres des balises (ID3, APE, Lyrics3, RIFF INFO, Vorbis, iTunes…) ;
- pochettes, analysées comme des images (stéganographie, QR codes) ;
- fichiers joints (GEOB), données privées, blocs inconnus, remplissage non vide ;
- bits d'en-tête des trames MP3 qui changent d'une trame à l'autre ;
- texte en clair glissé au milieu des échantillons.

Le son lui-même (spectrogramme, Morse, DTMF, bits faibles) relève d'autres lots.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

from gc_backend.steganography.relevance import COORDINATES_RELEVANCE, detect_coordinates, text_relevance
from gc_backend.steganography.results import NOTABLE_RELEVANCE, Finding
from gc_backend.steganography.signatures import decode_text, hex_preview, identify, label_for, preview_of, scan

from .model import AudioObject, AudioStructure, AudioTag
from .structure import FORMAT_LABELS, parse_structure

EMBEDDED_FILE_RELEVANCE = 85
TRAILING_TEXT_RANGE = (70, 85)
TRAILING_BINARY_RELEVANCE = 60
GAP_TEXT_RANGE = (70, 85)
GAP_BINARY_RELEVANCE = 60
SMALL_GAP_RELEVANCE = 45
FREE_TEXT_RANGE = (50, 80)
OTHER_TEXT_RANGE = (30, 55)
UNKNOWN_BLOCK_RANGE = (60, 80)
PADDING_TEXT_RANGE = (65, 85)
PADDING_BINARY_RELEVANCE = 60
HEADER_BITS_TEXT_RANGE = (70, 90)
HEADER_BITS_RELEVANCE = 55
STRINGS_RANGE = (30, 75)
STRINGS_MIN_RELEVANCE = 50
PICTURE_QR_RELEVANCE = 90
STRUCTURE_ERROR_RELEVANCE = 40

# Moins de 8 octets entre deux trames : souvent un fichier abîmé ou mal coupé, pas un message.
SMALL_GAP_BYTES = 8
MAX_STRING_HITS = 200
MAX_PICTURES = 6

LOSSY_FORMATS = {'MP3', 'AAC', 'OGG', 'MP4'}

# GEOB écrits par des logiciels de DJ ou de catalogage.
_BENIGN_GEOB = re.compile(r'^(serato|cddb|traktor|musicmatch|rekordbox|mixed in key|virtualdj)', re.IGNORECASE)

# Germes de texte : 12 caractères ASCII imprimables d'affilée (rares dans des échantillons :
# environ un tous les 150 Ko de bruit), étendus ensuite aux caractères UTF-8 accentués.
_ASCII_SEED = re.compile(rb'[\x20-\x7e\t\r\n]{12,}')
MIN_STRING_CHARS = 20
# Chaînes d'encodeur répétées dans les trames MP3 (LAME remplit ses trames de « UUUU »).
_ENCODER_NOISE = re.compile(r'LAME\d|Lavc\d|Lavf\d|UUUUUU|Xing', re.IGNORECASE)


@dataclass
class AudioAnalysis:
    format: Optional[str]
    format_label: Optional[str]
    codec: Optional[str]
    sample_rate: Optional[int]
    channels: Optional[int]
    bits_per_sample: Optional[int]
    duration: Optional[float]
    bitrate: Optional[int]
    encoder: Optional[str]
    byte_size: int
    logical_end: int
    trailing_length: int
    tags: List[AudioTag] = field(default_factory=list)
    pictures: List[Dict[str, Any]] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    @property
    def best_relevance(self) -> int:
        return max((f.relevance for f in self.findings), default=0)

    @property
    def notable_findings(self) -> List[Finding]:
        return [f for f in self.findings if f.relevance >= NOTABLE_RELEVANCE]

    def to_dict(self) -> Dict[str, Any]:
        return {
            'format': self.format,
            'format_label': self.format_label,
            'codec': self.codec,
            'sample_rate': self.sample_rate,
            'channels': self.channels,
            'bits_per_sample': self.bits_per_sample,
            'duration': round(self.duration, 3) if self.duration else self.duration,
            'bitrate': self.bitrate,
            'encoder': self.encoder,
            'byte_size': self.byte_size,
            'logical_end': self.logical_end,
            'trailing_length': self.trailing_length,
            'best_relevance': self.best_relevance,
            'tags': [t.to_dict() for t in self.tags],
            'pictures': list(self.pictures),
            'findings': [f.to_dict() for f in self.findings],
            'warnings': list(self.warnings),
            'notes': list(self.notes),
        }


def analyze_audio_bytes(raw: bytes, *, analyze_pictures: bool = True) -> AudioAnalysis:
    st = parse_structure(raw)
    result = AudioAnalysis(
        format=st.format,
        format_label=FORMAT_LABELS.get(st.format or ''),
        codec=st.codec,
        sample_rate=st.sample_rate,
        channels=st.channels,
        bits_per_sample=st.bits_per_sample,
        duration=st.duration,
        bitrate=st.bitrate,
        encoder=st.encoder,
        byte_size=len(raw),
        logical_end=st.logical_end,
        trailing_length=st.trailing_length,
        tags=list(st.tags),
    )
    result.notes.extend(st.notes)
    if st.format is None:
        not_audio = _not_audio_warning(raw)
        if not_audio:
            result.warnings.append(not_audio)
            return result
        result.warnings.append(
            "Format audio non reconnu : seules les balises et la recherche de fichiers cachés ont pu être faites."
        )
    elif st.format in LOSSY_FORMATS:
        result.notes.append(
            f"{FORMAT_LABELS[st.format]} : compression avec perte, un message glissé dans les bits faibles "
            "des échantillons n'y aurait pas survécu."
        )

    findings = result.findings
    findings.extend(_structure_errors(st))
    findings.extend(_trailing_findings(raw, st, result.notes))
    findings.extend(_gap_findings(raw, st))
    findings.extend(_embedded_findings(raw, st))
    findings.extend(_tag_findings(st.tags))
    findings.extend(_object_findings(st.objects, result, analyze_pictures))
    findings.extend(_block_findings(raw, st))
    findings.extend(_header_bit_findings(st, result.notes))
    findings.extend(_string_findings(raw, st))
    findings.sort(key=lambda f: (-f.relevance, f.offset if f.offset is not None else -1))
    return result


# ---------------------------------------------------------------------------
# Fichier qui n'est pas un son
# ---------------------------------------------------------------------------


def _not_audio_warning(raw: bytes) -> Optional[str]:
    if raw.startswith(b'MThd'):
        return "C'est un fichier MIDI : une partition (notes, instruments), pas un enregistrement. Rien n'a été analysé."
    if raw.startswith(b'\x30\x26\xb2\x75\x8e\x66\xcf\x11'):
        return None  # WMA / ASF : balises non lues, mais la recherche de fichiers cachés reste utile
    kind = identify(raw)
    if kind and kind not in ('mp3', 'wav', 'ogg', 'flac'):
        return f"Le fichier est {label_for(kind).lower()}, pas un son : lien mort ou page d'avertissement ? Rien n'a été analysé."
    if kind is None and decode_text(raw[:2048], min_ratio=0.95) is not None:
        return "Le fichier est du texte, pas un son : lien mort ou page d'avertissement ? Rien n'a été analysé."
    return None


# ---------------------------------------------------------------------------
# Structure, données ajoutées, octets entre les trames
# ---------------------------------------------------------------------------


def _structure_errors(st: AudioStructure) -> List[Finding]:
    if not st.errors:
        return []
    return [Finding(
        kind='structure_error',
        title='Structure du fichier anormale',
        relevance=STRUCTURE_ERROR_RELEVANCE,
        detail="Le fichier ne suit pas exactement la norme de son format.",
        preview='\n'.join(dict.fromkeys(st.errors[:8])),
    )]


def _data_finding(data: bytes, offset: int, *, kind: str, what: str, detail: str,
                  text_range: Tuple[int, int], binary_relevance: int) -> Optional[Finding]:
    """Résultat pour un bloc d'octets : fichier reconnu, texte, ou données opaques."""
    from gc_backend.steganography.analysis import _file_finding

    file_type = identify(data)
    if file_type:
        return _file_finding(data, file_type, offset=offset,
                             title=f'{label_for(file_type)} {what}', detail=detail)
    text = decode_text(data, min_ratio=0.85)
    if text is not None:
        relevance, coords = text_relevance(text, *text_range)
        return Finding(kind=kind, title=f'Texte {what}', relevance=relevance, detail=detail,
                       preview=preview_of(data), offset=offset, length=len(data), coordinates=coords)
    return Finding(kind=kind, title=f'Données {what}', relevance=binary_relevance,
                   detail=detail + ' Contenu non reconnu (peut-être chiffré ou compressé).',
                   preview=hex_preview(data), offset=offset, length=len(data))


def _trailing_findings(raw: bytes, st: AudioStructure, notes: List[str]) -> List[Finding]:
    rng = st.trailing_range
    if rng is None:
        return []
    start, end = rng
    data = raw[start:end]
    if not data.strip(b'\x00'):
        notes.append(f"{len(data)} octet(s) nul(s) après la fin du son : simple remplissage.")
        return []
    finding = _data_finding(
        data, start, kind='trailing_data', what='après la fin du son',
        detail=f"{len(data)} octets suivent la fin normale du fichier. Un lecteur les ignore ; on peut les extraire.",
        text_range=TRAILING_TEXT_RANGE, binary_relevance=TRAILING_BINARY_RELEVANCE,
    )
    return [finding] if finding else []


def _gap_findings(raw: bytes, st: AudioStructure) -> List[Finding]:
    zones: List[Tuple[int, int, str]] = []
    if st.leading is not None:
        zones.append((*st.leading, 'avant le début du son'))
    unit = 'pages Ogg' if st.format == 'OGG' else 'trames'
    zones.extend((a, b, f'entre deux {unit}') for a, b in st.gaps)
    findings: List[Finding] = []
    for start, end, where in zones:
        data = raw[start:end]
        if not data.strip(b'\x00\xff'):
            continue
        detail = f"{len(data)} octets à l'octet {start}, que les lecteurs sautent sans rien jouer."
        if len(data) < SMALL_GAP_BYTES:
            findings.append(Finding(kind='gap', title=f'Quelques octets {where}', relevance=SMALL_GAP_RELEVANCE,
                                    detail=detail + ' Souvent un fichier abîmé ou mal découpé.',
                                    preview=hex_preview(data), offset=start, length=len(data)))
            continue
        finding = _data_finding(data, start, kind='gap', what=where, detail=detail,
                                text_range=GAP_TEXT_RANGE, binary_relevance=GAP_BINARY_RELEVANCE)
        if finding:
            findings.append(finding)
    return findings


# ---------------------------------------------------------------------------
# Fichiers cachés repérés par leur signature
# ---------------------------------------------------------------------------


def _in_ranges(offset: int, ranges) -> Optional[Tuple[int, int]]:
    for a, b in ranges:
        if a <= offset < b:
            return a, b
    return None


def _embedded_findings(raw: bytes, st: AudioStructure) -> List[Finding]:
    from gc_backend.steganography.analysis import _file_finding

    end = st.logical_end
    hits = scan(raw, 1, end, strong_only=True)
    hits += [h for h in scan(raw, 1, end) if not h.strong and _in_ranges(h.offset, st.audio_ranges) is None]
    trailing = st.trailing_range
    if trailing and trailing[1] - trailing[0] > 1:
        hits += scan(raw, trailing[0] + 1, trailing[1], strong_only=True)

    object_ranges = [(o.offset, o.offset + o.length) for o in st.objects]
    known_starts = {seg.offset for seg in st.segments}
    zone_starts = {a for a, _ in st.gaps} | ({st.leading[0]} if st.leading else set())
    own_types = {'WAV': {'wav'}, 'OGG': {'ogg'}, 'FLAC': {'flac'}, 'MP3': {'mp3'}, 'AAC': {'mp3'},
                 'MP4': {'mp4'}, 'AIFF': set()}.get(st.format or '', set())
    findings: List[Finding] = []
    seen = set()
    for hit in sorted(hits, key=lambda h: h.offset):
        if hit.offset in seen or hit.offset in known_starts or hit.offset in zone_starts:
            continue
        seen.add(hit.offset)
        if _in_ranges(hit.offset, object_ranges):
            continue  # pochette ou fichier joint : analysés à part
        if hit.file_type in own_types:
            continue
        meta = _in_ranges(hit.offset, st.metadata_ranges)
        if meta is not None and hit.file_type in ('xml', 'html'):
            continue  # déjà lu comme texte de métadonnées
        audio = _in_ranges(hit.offset, st.audio_ranges)
        if audio is not None and not _credible_in_samples(raw, hit.offset, hit.file_type):
            continue
        if audio is not None:
            where, stop = 'au milieu des données audio', audio[1]
        elif meta is not None:
            where, stop = 'dans les métadonnées', meta[1]
        elif trailing and trailing[0] <= hit.offset < trailing[1]:
            where, stop = 'dans les données ajoutées', trailing[1]
        else:
            where, stop = 'dans le fichier', end
        findings.append(_file_finding(
            raw[hit.offset:stop], hit.file_type, offset=hit.offset,
            title=f'{label_for(hit.file_type)} cachée {where}',
            detail=f"Signature trouvée à l'octet {hit.offset}.",
        ))
    return findings


# Signatures assez longues pour ne pas surgir au hasard dans des échantillons :
# en PCM 16 bits, « FF D8 FF » (JPEG) revient tous les quelques milliers d'octets.
_SHORT_MAGIC_TYPES = {'jpeg', 'gzip', 'bzip2', 'bmp', 'mp3', 'wav', 'webp', 'avi', 'mp4', 'tar', 'elf'}


def _credible_in_samples(raw: bytes, offset: int, file_type: str) -> bool:
    if file_type == 'jpeg':
        return raw[offset + 6:offset + 10] in (b'JFIF', b'Exif')
    return file_type not in _SHORT_MAGIC_TYPES


# ---------------------------------------------------------------------------
# Textes des balises
# ---------------------------------------------------------------------------


def _normalize(text: str) -> str:
    return re.sub(r'\s+', ' ', text).strip().lower()


def _tag_findings(tags: List[AudioTag]) -> List[Finding]:
    groups: Dict[str, List[AudioTag]] = {}
    for tag in tags:
        groups.setdefault(_normalize(tag.text), []).append(tag)
    findings: List[Finding] = []
    for text_key, group in groups.items():
        if not text_key:
            continue
        first = group[0]
        text = first.text
        everywhere = ', '.join(dict.fromkeys(f'{t.source} · {t.label}' for t in group))
        if all(t.technical for t in group):
            coords = detect_coordinates(text)
            if coords is None:
                continue
            relevance = COORDINATES_RELEVANCE
        else:
            free = any(t.free_text for t in group if not t.technical)
            relevance, coords = text_relevance(text, *(FREE_TEXT_RANGE if free else OTHER_TEXT_RANGE))
        hidden = any(t.key.endswith('+') for t in group)
        detail = "Texte écrit dans les métadonnées du fichier, que la plupart des lecteurs n'affichent pas en entier."
        if hidden:
            detail = "Octets placés après le zéro qui termine le champ ID3v1 : aucun logiciel ne les affiche."
            relevance = max(relevance, 70)
        findings.append(Finding(
            kind='metadata_text',
            title=f'Texte dans les métadonnées ({everywhere})',
            relevance=relevance,
            detail=detail,
            preview=text[:2000] + ('…' if len(text) > 2000 else ''),
            offset=first.offset,
            length=first.length,
            coordinates=coords,
            data={'source': first.source, 'key': first.key, 'label': first.label,
                  'also_in': [f'{t.source} · {t.label}' for t in group[1:]]},
        ))
    return findings


# ---------------------------------------------------------------------------
# Pochettes, fichiers joints, données privées
# ---------------------------------------------------------------------------


def _object_findings(objects: List[AudioObject], result: AudioAnalysis, analyze_pictures: bool) -> List[Finding]:
    from gc_backend.steganography.analysis import _file_finding

    findings: List[Finding] = []
    pictures = [o for o in objects if o.kind == 'picture' and o.data]
    for index, obj in enumerate(pictures):
        summary = _picture_summary(obj)
        if analyze_pictures and index < MAX_PICTURES:
            findings.extend(_picture_findings(obj, summary, index + 1, len(pictures)))
        result.pictures.append(summary)
    if len(pictures) > MAX_PICTURES and analyze_pictures:
        result.notes.append(f'{len(pictures)} images jointes : seules les {MAX_PICTURES} premières ont été analysées.')
    for obj in objects:
        if obj.kind == 'picture' or obj.benign:
            continue
        if obj.kind == 'file':
            if _BENIGN_GEOB.match(obj.description) or not obj.data:
                continue
            file_type = identify(obj.data) or 'binary'
            name = obj.filename or obj.description or obj.key
            detail = (f"Fichier « {name} » ({len(obj.data)} octets"
                      + (f', type {obj.mime}' if obj.mime else '') + ") rangé dans la balise ; un lecteur l'ignore.")
            if file_type != 'binary':
                finding = _file_finding(obj.data, file_type, offset=obj.offset,
                                        title=f'{label_for(file_type)} jointe au fichier ({obj.source} {obj.key})',
                                        detail=detail)
            else:
                text = decode_text(obj.data, min_ratio=0.85)
                relevance, coords = (text_relevance(text, EMBEDDED_FILE_RELEVANCE - 10, EMBEDDED_FILE_RELEVANCE + 5)
                                     if text else (EMBEDDED_FILE_RELEVANCE - 10, None))
                finding = Finding(kind='embedded_file', title=f'Fichier joint « {name} » ({obj.source} {obj.key})',
                                  relevance=relevance, detail=detail,
                                  preview=preview_of(obj.data), offset=obj.offset, length=obj.length,
                                  coordinates=coords)
            finding.data.update({'filename': obj.filename, 'mime': obj.mime, 'description': obj.description})
            findings.append(finding)
        elif obj.kind in ('private', 'binary'):
            what = (f'Données privées « {obj.description} »' if obj.kind == 'private'
                    else f'Trame {obj.key} illisible ({obj.description})' if obj.description else f'Trame {obj.key}')
            findings.append(_payload_finding(obj.data, obj.offset, obj.length, f'{what} ({obj.source})',
                                             "Contenu binaire rangé dans la balise par un logiciel inconnu.",
                                             UNKNOWN_BLOCK_RANGE, data={'key': obj.key}))
    return findings


def _picture_summary(obj: AudioObject) -> Dict[str, Any]:
    summary: Dict[str, Any] = {
        'source': obj.source, 'description': obj.description, 'mime': obj.mime, 'size': len(obj.data),
        'offset': obj.offset, 'width': None, 'height': None, 'format': None,
    }
    try:
        import io

        from PIL import Image

        with Image.open(io.BytesIO(obj.data)) as image:
            summary.update(width=image.width, height=image.height, format=image.format)
    except Exception:  # noqa: BLE001 - image abîmée : on la décrit quand même
        pass
    return summary


def _picture_findings(obj: AudioObject, summary: Dict[str, Any], index: int, total: int) -> List[Finding]:
    from gc_backend.steganography import analyze_image_bytes

    label = 'Pochette' if total == 1 else f'Image jointe {index}'
    findings: List[Finding] = []
    try:
        analysis = analyze_image_bytes(obj.data, mode='rapide')
    except Exception as exc:  # noqa: BLE001 - une image illisible ne bloque pas l'analyse du son
        logger.info('[audio] pochette illisible : {}', exc)
        return findings
    summary['best_relevance'] = analysis.best_relevance
    for finding in analysis.findings:
        if finding.relevance < NOTABLE_RELEVANCE:
            continue
        finding.title = f'{label} : {finding.title[0].lower()}{finding.title[1:]}'
        finding.detail = (finding.detail + ' ' if finding.detail else '') + \
            f"(image rangée dans la balise {obj.source}, à l'octet {obj.offset})"
        finding.offset = None
        finding.data['picture'] = index
        findings.append(finding)
    try:
        from gc_backend.services.barcode_reader import read_barcodes_from_bytes

        codes = read_barcodes_from_bytes(obj.data, effort='fast')
    except Exception:  # noqa: BLE001 - lecteur absent ou image illisible
        codes = []
    for code in codes:
        relevance, coords = text_relevance(code.text, PICTURE_QR_RELEVANCE, PICTURE_QR_RELEVANCE)
        findings.append(Finding(
            kind='qr_code', title=f'{label} : {code.format} lisible',
            relevance=max(relevance, PICTURE_QR_RELEVANCE),
            detail=f"Code lu sur l'image rangée dans la balise {obj.source}.",
            preview=code.text, coordinates=coords, data={'picture': index, 'format': code.format},
        ))
    return findings


# ---------------------------------------------------------------------------
# Blocs inconnus et remplissage non vide
# ---------------------------------------------------------------------------


def _payload_finding(payload: bytes, offset: int, length: int, title: str, detail: str,
                     text_range: Tuple[int, int], *, binary_relevance: Optional[int] = None,
                     data: Optional[Dict[str, Any]] = None) -> Finding:
    text = decode_text(payload, min_ratio=0.85)
    coords = None
    relevance = binary_relevance if binary_relevance is not None else text_range[0]
    if text is not None:
        relevance, coords = text_relevance(text, *text_range)
    return Finding(kind='unknown_block', title=title, relevance=relevance, detail=detail,
                   preview=preview_of(payload), offset=offset, length=length, coordinates=coords,
                   data=dict(data or {}))


def _block_findings(raw: bytes, st: AudioStructure) -> List[Finding]:
    findings: List[Finding] = []
    for seg in st.unknown_blocks:
        payload = seg.info.get('payload')
        payload = bytes(payload) if isinstance(payload, (bytes, bytearray)) else raw[seg.data_offset:seg.data_offset + seg.data_length]
        container = seg.info.get('container', st.format or '')
        findings.append(_payload_finding(
            payload, seg.offset, seg.length, f'Bloc inconnu « {seg.name} » ({container})',
            "Bloc qu'aucun logiciel audio connu n'écrit ; les lecteurs l'ignorent.",
            UNKNOWN_BLOCK_RANGE, data={'block': seg.name, 'container': container},
        ))
    for seg in st.filled_padding:
        payload = seg.info.get('payload')
        payload = bytes(payload) if isinstance(payload, (bytes, bytearray)) else raw[seg.data_offset:seg.data_offset + seg.data_length]
        payload = payload.strip(b'\x00')
        container = seg.info.get('container', st.format or '')
        finding = _payload_finding(
            payload, seg.offset, seg.length, f'Remplissage non vide « {seg.name} » ({container})',
            "Zone de remplissage, normalement faite de zéros, qui contient autre chose.",
            PADDING_TEXT_RANGE, binary_relevance=PADDING_BINARY_RELEVANCE,
            data={'block': seg.name, 'container': container},
        )
        finding.kind = 'filled_padding'
        file_type = identify(payload)
        if file_type:
            finding.title = f'{label_for(file_type)} dans le remplissage « {seg.name} » ({container})'
            finding.relevance = max(finding.relevance, EMBEDDED_FILE_RELEVANCE)
            finding.file_type = file_type
        findings.append(finding)
    return findings


# ---------------------------------------------------------------------------
# Bits d'en-tête des trames
# ---------------------------------------------------------------------------


def _bits_to_bytes(bits: List[int], msb_first: bool = True) -> bytes:
    out = bytearray()
    for i in range(0, len(bits) - 7, 8):
        chunk = bits[i:i + 8] if msb_first else bits[i:i + 8][::-1]
        value = 0
        for bit in chunk:
            value = (value << 1) | bit
        out.append(value)
    return bytes(out)


def _header_bit_findings(st: AudioStructure, notes: List[str]) -> List[Finding]:
    findings: List[Finding] = []
    for hb in st.header_bits:
        bits = hb.bits
        if len(set(bits)) <= 1:
            continue
        changes = sum(1 for a, b in zip(bits, bits[1:]) if a != b)
        if changes <= 2:
            notes.append(f"Le {hb.label} change {changes} fois seulement : fichier fait de morceaux "
                         "encodés différemment, pas un message.")
            continue
        best: Optional[Tuple[str, str]] = None
        for msb, order in ((True, 'bit fort en premier'), (False, 'bit faible en premier')):
            for skip in range(8):
                text = decode_text(_bits_to_bytes(bits[skip:], msb).rstrip(b'\x00'), min_ratio=0.9)
                if text and len(text.strip()) >= 3:
                    label = order + (f', à partir de la trame {skip + 1}' if skip else '')
                    if best is None or len(text) > len(best[0]):
                        best = (text, label)
            if best:
                break
        ones = sum(bits)
        detail = (f"Le {hb.label} de l'en-tête vaut 1 dans {ones} trames sur {len(bits)} : aucun encodeur ne le "
                  "fait varier, c'est la place d'un message (un bit par trame).")
        if best:
            relevance, coords = text_relevance(best[0], *HEADER_BITS_TEXT_RANGE)
            findings.append(Finding(
                kind='header_bits', title=f'Message dans le {hb.label} des trames ({best[1]})',
                relevance=relevance, detail=detail, preview=best[0][:2000], coordinates=coords,
                data={'bit': hb.name, 'frames': len(bits), 'ones': ones},
            ))
        else:
            findings.append(Finding(
                kind='header_bits', title=f'Le {hb.label} change d\'une trame à l\'autre',
                relevance=HEADER_BITS_RELEVANCE,
                detail=detail + ' Les octets lus ne forment pas un texte.',
                preview=''.join(map(str, bits[:256])) + ('…' if len(bits) > 256 else ''),
                data={'bit': hb.name, 'frames': len(bits), 'ones': ones,
                      'hex': hex_preview(_bits_to_bytes(bits), limit=64)},
            ))
    return findings


# ---------------------------------------------------------------------------
# Texte en clair au milieu des échantillons
# ---------------------------------------------------------------------------


def _is_text_byte(b: int) -> bool:
    return 0x20 <= b < 0x7F or b in (9, 10, 13)


def _utf8_len_at(raw: bytes, pos: int, hi: int) -> int:
    """Longueur d'un caractère UTF-8 accentué commençant à ``pos`` (0 sinon)."""
    lead = raw[pos]
    size = 2 if 0xC2 <= lead <= 0xDF else 3 if 0xE0 <= lead <= 0xEF else 0
    if not size or pos + size > hi:
        return 0
    return size if all(0x80 <= raw[pos + i] <= 0xBF for i in range(1, size)) else 0


def _expand_run(raw: bytes, start: int, end: int, lo: int, hi: int) -> Tuple[int, int]:
    while end < hi:
        if _is_text_byte(raw[end]):
            end += 1
            continue
        size = _utf8_len_at(raw, end, hi)
        if not size:
            break
        end += size
    while start > lo:
        if _is_text_byte(raw[start - 1]):
            start -= 1
            continue
        for size in (2, 3):
            if start - size >= lo and _utf8_len_at(raw, start - size, start) == size:
                start -= size
                break
        else:
            break
    return start, end


def _looks_like_message(text: str) -> bool:
    """Phrase ou coordonnées, pas une suite d'octets qui tombent par hasard sur des caractères."""
    stripped = text.strip()
    if len(stripped) < MIN_STRING_CHARS or len(set(stripped)) < 8 or _ENCODER_NOISE.search(stripped):
        return False
    if Counter(stripped).most_common(1)[0][1] > 0.4 * len(stripped):
        return False
    letters = sum(ch.isalpha() for ch in stripped)
    digits = sum(ch.isdigit() for ch in stripped)
    spaces = stripped.count(' ')
    other = len(stripped) - letters - digits - spaces
    non_ascii = sum(ord(ch) > 127 for ch in stripped)
    return (letters + digits >= 0.7 * len(stripped) and other <= 0.15 * len(stripped)
            and non_ascii <= 0.15 * len(stripped) and spaces >= max(1, len(stripped) // 15))


def _string_findings(raw: bytes, st: AudioStructure) -> List[Finding]:
    candidates: List[Tuple[int, str]] = []
    for lo, hi in st.audio_ranges:
        last_end = lo
        for match in _ASCII_SEED.finditer(raw, lo, hi):
            if match.start() < last_end:
                continue
            start, end = _expand_run(raw, match.start(), match.end(), last_end, hi)
            last_end = end
            text = raw[start:end].decode('utf-8', errors='replace')
            if _looks_like_message(text):
                candidates.append((start, text))
                if len(candidates) >= MAX_STRING_HITS:
                    break
    scored: List[Finding] = []
    for offset, text in candidates:
        relevance, coords = text_relevance(text, *STRINGS_RANGE)
        if relevance < STRINGS_MIN_RELEVANCE:
            continue
        scored.append(Finding(
            kind='audio_strings', title='Texte en clair au milieu des données audio',
            relevance=relevance,
            detail=f"{len(text)} caractères lisibles à l'octet {offset}, là où ne devraient se trouver que des échantillons.",
            preview=text.strip()[:2000], offset=offset, length=len(text), coordinates=coords,
        ))
    scored.sort(key=lambda f: -f.relevance)
    return scored[:5]
