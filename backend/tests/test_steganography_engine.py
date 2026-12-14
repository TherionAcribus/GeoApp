"""Moteur de stéganographie : structure du fichier, métadonnées, sources (lot 1)."""

from __future__ import annotations

import pytest

from gc_backend.steganography import analyze_image_bytes
from gc_backend.steganography.file_structure import parse_structure
from gc_backend.steganography.results import NOTABLE_RELEVANCE
from gc_backend.steganography.signatures import decode_text, identify, scan
from gc_backend.steganography.source import best_original_url, hosting_warnings, is_geocaching_hosted

from tests.steganography_corpus import CLEAN_CASES, HIDDEN_CASES, jpeg_bytes, png_bytes, _photo_like


# ---------------------------------------------------------------------------
# Corpus : chaque message caché est trouvé, aucune image propre ne sonne
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('name', sorted(HIDDEN_CASES))
def test_hidden_case_is_found(name):
    raw, expected = HIDDEN_CASES[name]()
    analysis = analyze_image_bytes(raw)
    matches = [f for f in analysis.findings if f.kind == expected['kind']]
    assert matches, f'{name} : aucun résultat {expected["kind"]} dans {[f.title for f in analysis.findings]}'
    best = matches[0]
    assert best.relevance >= NOTABLE_RELEVANCE
    if 'file_type' in expected:
        assert best.file_type == expected['file_type']
    if 'offset' in expected:
        assert best.offset == expected['offset']
    if expected.get('coords'):
        assert best.coordinates, f'{name} : coordonnées non détectées'
        assert best.relevance == 95
    if 'text' in expected:
        assert expected['text'] in best.preview
    if expected.get('encrypted'):
        assert best.data['zip']['encrypted'] is True
        assert 'mot de passe' in best.title


@pytest.mark.parametrize('name', sorted(CLEAN_CASES))
def test_clean_image_has_no_notable_finding(name):
    analysis = analyze_image_bytes(CLEAN_CASES[name]())
    notable = [(f.relevance, f.title, f.preview[:80]) for f in analysis.findings if f.relevance >= NOTABLE_RELEVANCE]
    assert notable == []


def test_mpo_trailer_is_explained_in_notes():
    analysis = analyze_image_bytes(CLEAN_CASES['jpeg_mpo_trailer']())
    assert analysis.trailing_length > 0
    assert any('MPO' in note for note in analysis.notes)


def test_zero_padding_is_a_note_not_a_finding():
    analysis = analyze_image_bytes(CLEAN_CASES['png_padding']())
    assert analysis.findings == []
    assert any('remplissage' in note for note in analysis.notes)


def test_zip_listing_reads_text_file():
    raw, _ = HIDDEN_CASES['jpeg_zip']()
    finding = analyze_image_bytes(raw).findings[0]
    info = finding.data['zip']
    assert info['entries'][0]['name'] == 'indice.txt'
    assert info['text_preview']['text'].startswith('N 48')


def test_findings_are_sorted_by_relevance():
    raw, _ = HIDDEN_CASES['png_text_coords']()
    raw += b'du texte en plus apres la fin'
    findings = analyze_image_bytes(raw).findings
    assert [f.relevance for f in findings] == sorted((f.relevance for f in findings), reverse=True)


def test_to_dict_is_json_serializable():
    import json

    raw, _ = HIDDEN_CASES['jpeg_zip']()
    json.dumps(analyze_image_bytes(raw).to_dict())


# ---------------------------------------------------------------------------
# Structure
# ---------------------------------------------------------------------------

def test_png_structure_logical_end():
    host = png_bytes(_photo_like())
    st = parse_structure(host + b'XYZ')
    assert st.format == 'PNG'
    assert st.logical_end == len(host)
    assert st.trailing_length == 3
    assert [s.name for s in st.segments][-1] == 'IEND'


def test_jpeg_structure_logical_end():
    host = jpeg_bytes(_photo_like())
    st = parse_structure(host + b'XYZ')
    assert st.format == 'JPEG'
    assert st.logical_end == len(host)
    assert any(s.name == 'scan' and s.pixel_data for s in st.segments)


def test_gif_structure_logical_end():
    raw = CLEAN_CASES['gif_animated']()
    st = parse_structure(raw + b'XYZ')
    assert st.format == 'GIF'
    assert st.logical_end == len(raw)
    assert sum(1 for s in st.segments if s.name == 'image') == 3


def test_truncated_png_is_reported():
    host = png_bytes(_photo_like())
    analysis = analyze_image_bytes(host[:-20])
    assert any(f.kind == 'structure_error' for f in analysis.findings)


def test_unknown_format_still_scanned():
    analysis = analyze_image_bytes(b'not an image at all ' * 10)
    assert analysis.format is None
    assert analysis.warnings


# ---------------------------------------------------------------------------
# Signatures et texte
# ---------------------------------------------------------------------------

def test_identify_common_signatures():
    assert identify(b'%PDF-1.4 ...') == 'pdf'
    assert identify(b'\x89PNG\r\n\x1a\n' + b'\x00' * 10) == 'png'
    assert identify(b'7z\xbc\xaf\x27\x1c' + b'\x00' * 10) == '7z'
    assert identify(b'RIFF\x24\x00\x00\x00WAVEfmt ') == 'wav'
    assert identify(b'hello') is None


def test_weak_signature_needs_validation():
    # « BZh » sans la suite attendue n'est pas une archive bzip2.
    assert identify(b'BZh9 not really') is None
    assert scan(b'xxBZh9 not really') == []


def test_decode_text_rejects_binary():
    assert decode_text(bytes(range(256))) is None
    assert decode_text('Été au bord du lac'.encode('utf-8')) == 'Été au bord du lac'


# ---------------------------------------------------------------------------
# Sources : versions geocaching.com
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('url,expected', [
    ('https://img.geocaching.com/cache/large/abc.jpg', 'https://img.geocaching.com/cache/abc.jpg'),
    ('https://img.geocaching.com/cache/log/display/abc.jpg', 'https://img.geocaching.com/cache/log/abc.jpg'),
    ('https://img.geocaching.com/track/large/abc.png', 'https://img.geocaching.com/track/abc.png'),
    ('http://imgcdn.geocaching.com/cache/large/abc.jpg?rnd=1', 'http://imgcdn.geocaching.com/cache/abc.jpg?rnd=1'),
    (
        'https://s3.amazonaws.com/gs-geo-images/dec41c37-9e63-460a-9727-25de82d90a83_l.jpg',
        'https://s3.amazonaws.com/gs-geo-images/dec41c37-9e63-460a-9727-25de82d90a83.jpg',
    ),
    ('https://img.geocaching.com/cache/abc.jpg', None),
    ('https://www.certitudes.org/images/large/abc.png', None),
])
def test_best_original_url(url, expected):
    assert best_original_url(url) == expected


def test_geocaching_hosting_warning():
    assert is_geocaching_hosted('https://s3.amazonaws.com/gs-geo-images/x.png')
    assert not is_geocaching_hosted('https://s3.amazonaws.com/other-bucket/x.png')
    warnings = hosting_warnings('https://img.geocaching.com/cache/x.png', 'JPEG')
    assert any('convertie' in w for w in warnings)
    assert any('geocaching.com' in w for w in warnings)
    assert hosting_warnings('https://example.org/x.png', 'PNG') == []
