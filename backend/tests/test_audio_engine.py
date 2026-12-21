"""Moteur audio (gc_backend.audio) : formats, balises, données cachées, fausses alertes."""

from __future__ import annotations

import io
import math
import random
import struct
import zipfile
import zlib
from pathlib import Path

import pytest

from gc_backend.audio import analyze_audio_bytes, parse_structure
from gc_backend.audio.mpeg import mpeg_frame
from gc_backend.audio.tags import parse_id3v2, split_tail_tags

FIXTURES = Path(__file__).parent / 'fixtures' / 'audio'
COORDS = 'N 48° 51.123 E 002° 17.456'


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def kinds(analysis, minimum: int = 50):
    return [f.kind for f in analysis.findings if f.relevance >= minimum]


def zip_bytes(text: str = COORDS) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as archive:
        archive.writestr('final.txt', text)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Fabrication de fichiers
# ---------------------------------------------------------------------------


def synchsafe(n: int) -> bytes:
    return bytes([(n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F, n & 0x7F])


def id3_frame(fid: str, payload: bytes, major: int = 3, flags: int = 0) -> bytes:
    if major == 2:
        return fid.encode() + len(payload).to_bytes(3, 'big') + payload
    size = synchsafe(len(payload)) if major == 4 else struct.pack('>I', len(payload))
    return fid.encode() + size + struct.pack('>H', flags) + payload


def id3_tag(frames: bytes, major: int = 3, flags: int = 0, padding: bytes = b'\x00' * 16) -> bytes:
    body = frames + padding
    return b'ID3' + bytes([major, 0, flags]) + synchsafe(len(body)) + body


def text_frame(fid: str, text: str, major: int = 3) -> bytes:
    return id3_frame(fid, b'\x03' + text.encode('utf-8'), major)


def comm_frame(text: str, desc: str = '', major: int = 3) -> bytes:
    return id3_frame('COM' if major == 2 else 'COMM', b'\x00eng' + desc.encode('latin-1') + b'\x00' + text.encode('latin-1'), major)


def pcm_samples(seconds: float = 0.5, rate: int = 8000, amplitude: float = 0.6, noise: bool = False) -> bytes:
    rng = random.Random(7)
    out = bytearray()
    for i in range(int(seconds * rate)):
        value = rng.uniform(-1, 1) if noise else math.sin(2 * math.pi * 440 * i / rate)
        out += struct.pack('<h', int(value * amplitude * 32767))
    return bytes(out)


def wav(samples: bytes, *, rate: int = 8000, chunks: bytes = b'', after: bytes = b'') -> bytes:
    fmt = b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, rate, rate * 2, 2, 16)
    data = b'data' + struct.pack('<I', len(samples)) + samples + (b'\x00' if len(samples) & 1 else b'')
    body = b'WAVE' + fmt + chunks + data
    return b'RIFF' + struct.pack('<I', len(body)) + body + after


def riff_chunk(cid: bytes, payload: bytes) -> bytes:
    return cid + struct.pack('<I', len(payload)) + payload + (b'\x00' if len(payload) & 1 else b'')


def aiff(samples_be: bytes, *, rate: int = 8000, chunks: bytes = b'') -> bytes:
    # 8000 Hz en flottant étendu 80 bits.
    exponent = 16383 + 12
    mantissa = 8000 << (63 - 12)
    rate80 = struct.pack('>HQ', exponent, mantissa)
    frames = len(samples_be) // 2
    comm = b'COMM' + struct.pack('>IHIH', 18, 1, frames, 16) + rate80
    ssnd_payload = struct.pack('>II', 0, 0) + samples_be
    ssnd = b'SSND' + struct.pack('>I', len(ssnd_payload)) + ssnd_payload
    body = b'AIFF' + comm + chunks + ssnd
    return b'FORM' + struct.pack('>I', len(body)) + body


def mp3_frames(raw: bytes):
    """Positions des trames d'un MP3 (après sa balise ID3v2)."""
    st = parse_structure(raw)
    start, end = st.audio_ranges[0]
    pos = start
    positions = []
    while pos < end:
        frame = mpeg_frame(raw, pos)
        if frame is None:
            break
        positions.append(pos)
        pos += frame.length
    return positions


# ---------------------------------------------------------------------------
# Formats lus sur des fichiers produits par ffmpeg
# ---------------------------------------------------------------------------


@pytest.mark.parametrize('name, fmt, codec, rate, channels', [
    ('tagged_id3v23.mp3', 'MP3', 'MPEG-2 Layer III', 22050, 1),
    ('tagged_id3v24.mp3', 'MP3', 'MPEG-2 Layer III', 22050, 1),
    ('plain.mp3', 'MP3', 'MPEG-2 Layer III', 22050, 1),
    ('tagged.flac', 'FLAC', 'FLAC', 22050, 1),
    ('tagged.ogg', 'OGG', 'Vorbis', 22050, 1),
    ('tagged.opus', 'OGG', 'Opus', 48000, 1),
    ('tagged.m4a', 'MP4', 'AAC', 22050, 1),
    ('plain.aac', 'AAC', 'AAC (ADTS)', 22050, 1),
])
def test_formats_from_ffmpeg(name, fmt, codec, rate, channels):
    raw = fixture(name)
    st = parse_structure(raw)
    assert (st.format, st.codec, st.sample_rate, st.channels) == (fmt, codec, rate, channels)
    assert st.duration == pytest.approx(1.0, abs=0.08)
    assert st.trailing_range is None
    assert st.errors == []


@pytest.mark.parametrize('name, source', [
    ('tagged_id3v23.mp3', 'ID3v2.3'),
    ('tagged_id3v24.mp3', 'ID3v2.4'),
    ('tagged.flac', 'FLAC Vorbis'),
    ('tagged.ogg', 'Ogg Vorbis'),
    ('tagged.opus', 'Opus'),
    ('tagged.m4a', 'MP4'),
])
def test_tags_with_coordinates_are_found(name, source):
    analysis = analyze_audio_bytes(fixture(name))
    titles = {t.text for t in analysis.tags if t.source == source}
    assert 'Mystere' in titles
    best = analysis.findings[0]
    assert best.kind == 'metadata_text'
    assert best.coordinates and best.coordinates['decimal_latitude'] == pytest.approx(48.85205, abs=1e-4)
    assert source in best.title


def test_clean_files_raise_no_anomaly():
    for name in ('plain.mp3', 'plain.aac', 'tagged.flac', 'tagged.ogg', 'tagged.opus', 'tagged.m4a', 'tagged_id3v23.mp3'):
        analysis = analyze_audio_bytes(fixture(name))
        anomalies = [f for f in analysis.findings if f.kind != 'metadata_text' and f.relevance >= 40]
        assert anomalies == [], (name, [(f.kind, f.title) for f in anomalies])


def test_cover_is_described_and_analyzed():
    analysis = analyze_audio_bytes(fixture('tagged_id3v23.mp3'))
    assert len(analysis.pictures) == 1
    picture = analysis.pictures[0]
    assert (picture['format'], picture['width'], picture['height']) == ('PNG', 64, 64)
    assert 'best_relevance' in picture
    # « Cover (front) » est une description écrite d'office : pas un indice.
    assert not any('pochette' in f.title.lower() for f in analysis.findings)


def test_id3v1_and_id3v2_duplicates_are_merged():
    analysis = analyze_audio_bytes(fixture('tagged_id3v23.mp3'))
    titles = [f for f in analysis.findings if f.preview == 'Mystere']
    assert len(titles) == 1
    assert 'ID3v1' in titles[0].title and 'ID3v2.3' in titles[0].title


def test_encoder_settings_are_technical():
    st = parse_structure(fixture('tagged_id3v24.mp3'))
    tsse = [t for t in st.tags if t.key == 'TSSE']
    assert tsse and all(t.technical for t in tsse)


# ---------------------------------------------------------------------------
# ID3v2 : versions et drapeaux
# ---------------------------------------------------------------------------


def test_id3v22_frames_are_mapped():
    tag = id3_tag(id3_frame('TT2', b'\x00Titre 2.2', 2) + comm_frame('note 2.2', major=2), major=2)
    block = parse_id3v2(tag, 0)
    labels = {(t.key, t.text) for t in block.tags}
    assert ('TIT2', 'Titre 2.2') in labels
    assert ('COMM', 'note 2.2') in labels


def test_id3v24_compressed_frame_with_length_indicator():
    payload = b'\x03' + 'Texte compressé'.encode('utf-8')
    packed = zlib.compress(payload)
    frame = id3_frame('TIT2', synchsafe(len(payload)) + packed, 4, flags=0x0008 | 0x0001)
    block = parse_id3v2(id3_tag(frame, major=4), 0)
    assert [t.text for t in block.tags] == ['Texte compressé']


def test_id3v23_whole_tag_unsynchronisation():
    frame = id3_frame('TIT2', b'\x00A\xff\x00B')  # \xff\x00 = \xff désynchronisé
    block = parse_id3v2(id3_tag(frame, flags=0x80), 0)
    assert block.tags[0].text == 'A\xffB'


def test_itunes_non_synchsafe_v24_sizes():
    long_text = 'x' * 200  # 201 octets : en « synchsafe » la taille serait lue 329
    frame = b'TIT2' + struct.pack('>I', 201) + b'\x00\x00' + b'\x03' + long_text.encode()
    block = parse_id3v2(id3_tag(frame + text_frame('TPE1', 'Artiste', 4), major=4), 0)
    assert [t.text for t in block.tags] == [long_text, 'Artiste']


def test_utf16_multi_values_and_txxx():
    values = b'\x01' + '﻿un'.encode('utf-16-le') + b'\x00\x00' + 'deux'.encode('utf-16-le')
    txxx = id3_frame('TXXX', b'\x00Indice\x00' + COORDS.encode('latin-1'), 4)
    block = parse_id3v2(id3_tag(id3_frame('TPE1', values, 4) + txxx, major=4), 0)
    texts = [t.text for t in block.tags]
    assert 'un' in texts and 'deux' in texts
    txxx_tag = next(t for t in block.tags if t.key == 'TXXX')
    assert txxx_tag.label == 'Texte « Indice »' and not txxx_tag.technical


def test_itunes_comments_are_technical():
    block = parse_id3v2(id3_tag(comm_frame(' 00000A2B 00000C3D', desc='iTunNORM')), 0)
    assert block.tags[0].technical


def test_geob_file_and_unknown_priv_are_reported():
    archive = zip_bytes()
    geob = id3_frame('GEOB', b'\x00application/zip\x00final.zip\x00Indice\x00' + archive)
    priv = id3_frame('PRIV', b'mon.logiciel.maison\x00' + b'cache secrete ici')
    benign = id3_frame('PRIV', b'WM/MediaClassPrimaryID\x00' + b'\x01' * 16)
    mp3 = id3_tag(geob + priv + benign) + fixture('plain.mp3')
    analysis = analyze_audio_bytes(mp3)
    top = analysis.findings[0]
    assert top.kind == 'embedded_file' and top.coordinates
    assert 'GEOB' in top.title and top.data['filename'] == 'final.zip'
    privs = [f for f in analysis.findings if 'Données privées' in f.title]
    assert len(privs) == 1 and 'mon.logiciel.maison' in privs[0].title


def test_text_hidden_in_id3_padding():
    tag = id3_tag(text_frame('TIT2', 'Titre'), padding=b'\x00' * 8 + b'Message dans le remplissage' + b'\x00' * 8)
    analysis = analyze_audio_bytes(tag + fixture('plain.mp3'))
    padding = [f for f in analysis.findings if f.kind == 'filled_padding']
    assert padding and padding[0].preview == 'Message dans le remplissage'


def test_chapter_titles_are_read():
    sub = text_frame('TIT2', 'Chapitre secret')
    chap = id3_frame('CHAP', b'ch1\x00' + b'\x00' * 16 + sub)
    block = parse_id3v2(id3_tag(chap), 0)
    assert block.tags[0].text == 'Chapitre secret'
    assert block.tags[0].label.startswith('Chapitre ch1')


# ---------------------------------------------------------------------------
# Balises de fin : ID3v1, APEv2, Lyrics3
# ---------------------------------------------------------------------------


def id3v1(title: str = 'Titre', comment: bytes = b'') -> bytes:
    return (b'TAG' + title.encode().ljust(30, b'\x00') + b'Artiste'.ljust(30, b'\x00') + b'Album'.ljust(30, b'\x00')
            + b'2024' + comment.ljust(30, b'\x00') + b'\x0c')


def ape_tag(items: dict) -> bytes:
    body = b''.join(struct.pack('<II', len(v), 0) + k.encode() + b'\x00' + v.encode() for k, v in items.items())
    size = len(body) + 32
    header = b'APETAGEX' + struct.pack('<IIII', 2000, size, len(items), 0xA0000000) + b'\x00' * 8
    footer = b'APETAGEX' + struct.pack('<IIII', 2000, size, len(items), 0x80000000) + b'\x00' * 8
    return header + body + footer


def lyrics3v2(fields: dict) -> bytes:
    body = b'IND00002' + b'11' + b''.join(
        k.encode() + f'{len(v.encode("latin-1")):05d}'.encode() + v.encode('latin-1') for k, v in fields.items())
    content = b'LYRICSBEGIN' + body
    return content + f'{len(content):06d}'.encode() + b'LYRICS200'


def test_tail_tags_are_all_read():
    raw = fixture('plain.mp3') + ape_tag({'Comment': 'Note APE'}) + lyrics3v2({'LYR': 'Paroles cachées'}) + id3v1()
    start, blocks = split_tail_tags(raw, 0, len(raw))
    assert [b.name for b in blocks] == ['APEv2', 'Lyrics3 v2', 'ID3v1']
    assert start == len(fixture('plain.mp3'))
    analysis = analyze_audio_bytes(raw)
    texts = {f.preview for f in analysis.findings if f.kind == 'metadata_text'}
    assert {'Note APE', 'Paroles cachées', 'Titre'} <= texts
    assert analysis.trailing_length == 0


def test_bytes_after_id3v1_terminator():
    raw = fixture('plain.mp3') + id3v1(comment=b'vu\x00cache derriere')
    analysis = analyze_audio_bytes(raw)
    hidden = [f for f in analysis.findings if f.data.get('key') == 'comment+']
    assert hidden and hidden[0].preview == 'cache derriere' and hidden[0].relevance >= 70


# ---------------------------------------------------------------------------
# Données ajoutées, octets entre les trames, bits d'en-tête
# ---------------------------------------------------------------------------


@pytest.mark.parametrize('name', ['plain.mp3', 'tagged_id3v23.mp3', 'tagged.flac', 'tagged.ogg', 'tagged.m4a', 'plain.aac'])
def test_zip_appended_after_the_sound(name):
    analysis = analyze_audio_bytes(fixture(name) + zip_bytes())
    archives = [f for f in analysis.findings if f.file_type == 'zip']
    assert len(archives) == 1
    assert archives[0].kind == 'embedded_file' and archives[0].relevance == 95
    assert archives[0].coordinates is not None
    assert 'après la fin du son' in archives[0].title
    assert not any(f.kind == 'structure_error' for f in analysis.findings)


def test_id3v1_before_appended_zip_is_still_a_tag():
    # « copy /b son.mp3 + secret.zip » : l'ID3v1 n'est plus en dernier.
    raw = fixture('tagged_id3v23.mp3') + zip_bytes()
    st = parse_structure(raw)
    assert any(t.source == 'ID3v1' for t in st.tags)
    assert raw[st.logical_end:st.logical_end + 4] == b'PK\x03\x04'


def test_text_appended_after_the_sound():
    analysis = analyze_audio_bytes(fixture('plain.aac') + f'Message : {COORDS}'.encode())
    top = analysis.findings[0]
    assert top.kind == 'trailing_data' and top.coordinates


def test_text_between_two_mp3_frames():
    raw = fixture('plain.mp3')
    cut = mp3_frames(raw)[10]
    hidden = raw[:cut] + f'Coordonnées : {COORDS}'.encode() + raw[cut:]
    analysis = analyze_audio_bytes(hidden)
    top = analysis.findings[0]
    assert top.kind == 'gap' and top.offset == cut and top.coordinates
    assert 'entre deux trames' in top.title


def test_text_between_two_ogg_pages():
    raw = fixture('tagged.ogg')
    cut = raw.find(b'OggS', raw.find(b'OggS', raw.find(b'OggS', 1) + 1) + 1)
    hidden = raw[:cut] + b'Texte glisse entre deux pages du flux' + raw[cut:]
    analysis = analyze_audio_bytes(hidden)
    gap = [f for f in analysis.findings if f.kind == 'gap']
    assert gap and 'pages Ogg' in gap[0].title


def test_message_in_mp3_private_bits():
    raw = bytearray(fixture('plain.mp3'))
    bits = [int(b) for ch in b'GC42' for b in format(ch, '08b')]
    for pos, bit in zip(mp3_frames(bytes(raw)), bits):
        raw[pos + 2] = (raw[pos + 2] & 0xFE) | bit
    analysis = analyze_audio_bytes(bytes(raw))
    found = [f for f in analysis.findings if f.kind == 'header_bits']
    assert found and found[0].preview == 'GC42'
    assert 'bit privé' in found[0].title


def test_private_bit_set_from_one_point_is_not_a_message():
    raw = bytearray(fixture('plain.mp3'))
    frames = mp3_frames(bytes(raw))
    for pos in frames[len(frames) // 2:]:
        raw[pos + 2] |= 1
    analysis = analyze_audio_bytes(bytes(raw))
    assert not any(f.kind == 'header_bits' for f in analysis.findings)
    assert any('change 1 fois' in n for n in analysis.notes)


# ---------------------------------------------------------------------------
# WAV et AIFF
# ---------------------------------------------------------------------------


def test_wav_info_bext_and_markers():
    info = riff_chunk(b'LIST', b'INFO' + riff_chunk(b'INAM', b'Titre WAV\x00') + riff_chunk(b'ICMT', COORDS.encode('latin-1') + b'\x00')
                      + riff_chunk(b'ISFT', b'Lavf62.19.101\x00'))
    adtl = riff_chunk(b'LIST', b'adtl' + riff_chunk(b'labl', struct.pack('<I', 1) + b'repere un\x00'))
    bext = riff_chunk(b'bext', b'Description du son'.ljust(256, b'\x00') + b'ZOOM H1'.ljust(32, b'\x00') + b'\x00' * 400)
    st = parse_structure(wav(pcm_samples(), chunks=info + adtl + bext))
    assert (st.format, st.codec, st.sample_rate, st.bits_per_sample) == ('WAV', 'PCM', 8000, 16)
    assert st.duration == pytest.approx(0.5)
    texts = {(t.source, t.label, t.text, t.technical) for t in st.tags}
    assert ('RIFF INFO', 'Titre', 'Titre WAV', False) in texts
    assert ('RIFF INFO', 'Logiciel', 'Lavf62.19.101', True) in texts
    assert ('RIFF adtl', 'Repère n° 1', 'repere un', False) in texts
    assert ('WAV bext', 'Description', 'Description du son', False) in texts
    assert ('WAV bext', 'Origine', 'ZOOM H1', True) in texts
    analysis = analyze_audio_bytes(wav(pcm_samples(), chunks=info))
    assert analysis.findings[0].coordinates is not None


def test_wav_unknown_chunk_filled_junk_and_trailer():
    chunks = riff_chunk(b'gcod', b'secret 1234!') + riff_chunk(b'JUNK', b'Cache ici !!' + b'\x00' * 4)
    raw = wav(pcm_samples(), chunks=chunks, after=b'Texte apres la fin du fichier son')
    found = {f.kind: f for f in analyze_audio_bytes(raw).findings}
    assert found['unknown_block'].preview == 'secret 1234!'
    assert found['filled_padding'].preview == 'Cache ici !!'
    assert found['trailing_data'].preview == 'Texte apres la fin du fichier son'


def test_wav_empty_junk_and_zero_padding_are_normal():
    raw = wav(pcm_samples(), chunks=riff_chunk(b'JUNK', b'\x00' * 28), after=b'\x00' * 10)
    analysis = analyze_audio_bytes(raw)
    assert kinds(analysis, 1) == []
    assert any('nul' in n for n in analysis.notes)


def test_text_in_pcm_samples():
    samples = bytearray(pcm_samples(seconds=1))
    message = f'Rendez-vous au point {COORDS}'.encode('utf-8')
    samples[4000:4000 + len(message)] = message
    found = [f for f in analyze_audio_bytes(wav(bytes(samples))).findings if f.kind == 'audio_strings']
    assert found and found[0].coordinates


@pytest.mark.parametrize('text, expected', [
    ('Rendez-vous au point N 48° 51.123 E 002° 17.456', True),
    ('Le code du cadenas est 4217 pour ouvrir', True),
    ('wS(L[Es(d{"Ƽc6?<1A\'&8', False),            # octets de trames MP3 réelles
    ("aè6:/'!_Ѩ~n*LAME3.100", False),               # signature LAME au milieu d'une trame
    ('ABCDEFGHIJKLMNOPQRSTUVWXYZ', False),          # pas d'espace : pas une phrase
])
def test_message_filter_for_text_in_samples(text, expected):
    from gc_backend.audio.analysis import _looks_like_message

    assert _looks_like_message(text) is expected


def test_noise_pcm_gives_no_false_signature():
    # 2 Mo de bruit 16 bits : des « FF D8 FF » (JPEG) et des suites imprimables y apparaissent au hasard.
    rng = random.Random(3)
    samples = bytes(rng.getrandbits(8) for _ in range(2_000_000))
    analysis = analyze_audio_bytes(wav(samples))
    assert kinds(analysis, 1) == []


def test_aiff_chunks():
    samples = b''.join(struct.pack('>h', int(1000 * math.sin(i / 3))) for i in range(4000))
    name = b'NAME' + struct.pack('>I', 6) + b'Titre!'
    anno = b'ANNO' + struct.pack('>I', len(COORDS.encode('latin-1'))) + COORDS.encode('latin-1')
    raw = aiff(samples, chunks=name + anno + b'\x00')
    st = parse_structure(raw)
    assert (st.format, st.sample_rate, st.channels, st.bits_per_sample) == ('AIFF', 8000, 1, 16)
    assert st.duration == pytest.approx(0.5)
    analysis = analyze_audio_bytes(raw)
    assert analysis.findings[0].coordinates and 'Annotation' in analysis.findings[0].title


# ---------------------------------------------------------------------------
# FLAC et fichiers qui ne sont pas des sons
# ---------------------------------------------------------------------------


def test_flac_padding_with_text():
    raw = fixture('tagged.flac')
    st = parse_structure(raw)
    padding = next(seg for seg in st.segments if seg.name == 'PADDING')
    filled = bytearray(raw)
    message = b'Le code est 4217'
    filled[padding.data_offset:padding.data_offset + len(message)] = message
    found = [f for f in analyze_audio_bytes(bytes(filled)).findings if f.kind == 'filled_padding']
    assert found and found[0].preview == 'Le code est 4217'


def test_flac_picture_block():
    analysis = analyze_audio_bytes(fixture('tagged.flac'))
    assert analysis.pictures and analysis.pictures[0]['format'] == 'PNG'


@pytest.mark.parametrize('raw, expected', [
    (b'<!DOCTYPE html><html><body>Lien mort</body></html>', 'page html'),
    (b'MThd\x00\x00\x00\x06\x00\x01\x00\x01\x00\x60MTrk', 'MIDI'),
    (b'Bonjour, ce fichier a disparu.' * 10, 'texte'),
])
def test_not_an_audio_file(raw, expected):
    analysis = analyze_audio_bytes(raw)
    assert analysis.format is None
    assert analysis.findings == []
    assert expected in analysis.warnings[0]
