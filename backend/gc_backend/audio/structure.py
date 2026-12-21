"""Lecture de la structure d'un fichier audio : aiguillage par format.

Ordre de lecture :
1. balises ID3v2 en tête (permises devant un MP3, un AAC et, par certains logiciels, un FLAC) ;
2. reconnaissance du format ;
3. pour les formats à taille déclarée (WAV, AIFF, MP4) : lecture du conteneur,
   puis balises collées après lui ; pour les flux (MP3, AAC, FLAC, Ogg) :
   balises de fin d'abord, pour borner le parcours des trames.

Ce qui reste entre la fin logique et les balises de fin est une donnée ajoutée.
"""

from __future__ import annotations

from typing import Optional

from gc_backend.steganography.file_structure import Segment

from . import containers, mpeg
from .model import AudioStructure
from .tags import TagBlock, id3v2_length, parse_id3v1, parse_id3v2, split_tail_tags

FORMAT_LABELS = {
    'WAV': 'WAV', 'AIFF': 'AIFF', 'MP3': 'MP3', 'AAC': 'AAC', 'FLAC': 'FLAC', 'OGG': 'Ogg', 'MP4': 'MP4 / M4A',
}


def detect_format(raw: bytes, start: int = 0) -> Optional[str]:
    head = raw[start:start + 12]
    if head[:4] in (b'RIFF', b'RF64', b'BW64') and head[8:12] == b'WAVE':
        return 'WAV'
    if head[:4] == b'FORM' and head[8:12] in (b'AIFF', b'AIFC'):
        return 'AIFF'
    if head[:4] == b'fLaC':
        return 'FLAC'
    if head[:4] == b'OggS':
        return 'OGG'
    if head[4:8] == b'ftyp':
        return 'MP4'
    return mpeg.detect(raw, start)


def absorb_tag_block(st: AudioStructure, block: TagBlock) -> None:
    st.tags.extend(block.tags)
    st.objects.extend(block.objects)
    st.unknown_blocks.extend(block.unknown)
    st.filled_padding.extend(block.padding)
    st.errors.extend(block.errors)
    if block.length:
        st.metadata_ranges.append((block.offset, block.end))
        st.segments.append(Segment(block.name, block.offset, block.length, block.offset, block.length))


def parse_structure(raw: bytes) -> AudioStructure:
    size = len(raw)
    st = AudioStructure(format=None, size=size, logical_end=size, tail_start=size)
    pos = 0
    while True:
        tag_len = id3v2_length(raw, pos)
        if tag_len is None:
            break
        block = parse_id3v2(raw, pos)
        if block is None:
            break
        absorb_tag_block(st, block)
        pos += tag_len
    # Quelques octets nuls entre la balise de tête et le son (remplissage de certains logiciels).
    content_start = pos
    while pos and content_start < size and raw[content_start] == 0 and content_start - pos < 4096:
        content_start += 1
    fmt = detect_format(raw, content_start) if content_start < size else None
    st.format = fmt

    if fmt in ('WAV', 'AIFF', 'MP4'):
        if content_start > pos:
            st.leading = (pos, content_start)
        {'WAV': containers.parse_wav, 'AIFF': containers.parse_aiff, 'MP4': containers.parse_mp4}[fmt](raw, content_start, st)
        _tail(raw, st, st.logical_end)
        _leading_tags_in_trailer(raw, st)
    elif fmt in ('MP3', 'AAC', 'FLAC', 'OGG'):
        tail_start = _tail(raw, st, content_start)
        if fmt in ('MP3', 'AAC'):
            mpeg.parse_stream(raw, pos, tail_start, st, fmt)
        elif fmt == 'FLAC':
            if content_start > pos:
                st.leading = (pos, content_start)
            containers.parse_flac(raw, content_start, tail_start, st)
        else:
            if content_start > pos:
                st.leading = (pos, content_start)
            containers.parse_ogg(raw, content_start, tail_start, st)
        _leading_tags_in_trailer(raw, st)
    else:
        # Format inconnu : impossible de dire où finit le son, donc rien n'est « ajouté ».
        _tail(raw, st, pos)
        st.logical_end = st.tail_start
    if st.leading is not None:
        a, b = st.leading
        if not raw[a:b].strip(b'\x00'):
            st.leading = None
    return st


def _tail(raw: bytes, st: AudioStructure, floor: int) -> int:
    tail_start, blocks = split_tail_tags(raw, floor, len(raw))
    for block in blocks:
        absorb_tag_block(st, block)
    st.tail_start = tail_start
    return tail_start


def _leading_tags_in_trailer(raw: bytes, st: AudioStructure) -> None:
    """Balises collées juste après le flux mais suivies d'autre chose.

    Cas courant : ``copy /b son.mp3 + secret.zip``. L'ID3v1 n'est plus à la fin
    du fichier ; on le lit quand même comme une balise, et seule l'archive reste
    une donnée ajoutée.
    """
    pos = st.logical_end
    while pos < st.tail_start:
        tag_len = id3v2_length(raw, pos)
        if tag_len is not None and pos + tag_len <= st.tail_start:
            block = parse_id3v2(raw, pos)
        elif raw[pos:pos + 3] == b'TAG' and raw[pos:pos + 4] != b'TAG+' and pos + 128 <= st.tail_start:
            block = parse_id3v1(raw, pos)
        else:
            break
        if block is None:
            break
        absorb_tag_block(st, block)
        pos = block.end
        st.logical_end = pos
