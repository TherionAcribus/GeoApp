"""Extraction LSB et préréglages (lot 4)."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from gc_backend.steganography import analyze_image_bytes
from gc_backend.steganography.lsb import (
    LsbError,
    bits_to_bytes,
    decode_variable_width,
    encode_variable_width,
    extract,
    hex_dump,
    parse_lsb_params,
    summarize,
)
from gc_backend.steganography.transforms import WorkshopImage

from tests.steganography_corpus import COORDS_TEXT, LSB_CASES, _photo_like, png_bytes, stylesuxx_image

REAL_DIR = Path(__file__).parent / 'fixtures' / 'steganography' / 'real'
REAL_CASES = json.loads((REAL_DIR / 'expected.json').read_text(encoding='utf-8'))['cases']


def _extract(raw: bytes, **params):
    return extract(WorkshopImage(raw).frame(0), parse_lsb_params(params))


# ---------------------------------------------------------------------------
# Corpus : chaque message ressort exactement avec ses paramètres
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('name', sorted(LSB_CASES))
def test_lsb_case_read_back(name):
    params, build, expected = LSB_CASES[name]
    result = _extract(build(), **params)
    if name == 'zip_in_lsb':
        assert result.file_type == 'zip'
        return
    assert result.data == expected
    assert result.text == expected.decode('utf-8')


def test_wrong_bit_gives_noise():
    params, build, expected = LSB_CASES['bit1_gc6adwa']
    result = _extract(build(), **{**params, 'bits': (0,)})
    assert expected not in result.data


def test_standard_preset_finds_coordinates():
    _, build, _ = LSB_CASES['rgb_bit0_coords']
    summary = summarize(_extract(build(), preset='standard'))
    assert summary['text'] == COORDS_TEXT
    assert summary['coordinates']['decimal_latitude'] is not None
    assert summary['stop'] == 'nul'


def test_length_header_out_of_range_warns():
    raw = png_bytes(_photo_like())
    result = _extract(raw, channels='RGB', bits='0', length='u32be')
    assert result.warnings and 'Longueur annoncée invalide' in result.warnings[0]


# ---------------------------------------------------------------------------
# Steganography Online : fichiers réels et largeur variable
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('case', REAL_CASES, ids=[c['file'] for c in REAL_CASES])
def test_real_stylesuxx_files(case):
    raw = (REAL_DIR / case['file']).read_bytes()
    result = _extract(raw, preset='stylesuxx')
    assert result.text == case['text']


def test_naive_reading_breaks_the_emoji_but_preset_does_not():
    raw = (REAL_DIR / 'stylesuxx-emoji.png').read_bytes()
    assert _extract(raw, preset='standard').text != 'Bravo 🎉 FTF !'
    assert _extract(raw, preset='stylesuxx').text == 'Bravo 🎉 FTF !'


@pytest.mark.parametrize('text', [
    'cœur battant à 3 €',
    'L’énigme… n’est pas résolue « vraiment » – essayez !',
    'N 48° — E 2° 🎉🗺️',
    'Prix : 12 € — 5 € de réduction',
    'Rendez-vous au “vieux moulin”, 3 × 4 = 12',
    'Œuvre d’art • point',
    'x²+y²=r²',
    'A=3, B=7 : N 48° 5(A+B).123',
    'Mot de passe : #Hibou@2026!',
    'Les sœurs et leurs vœux',
    'Total : 1 234,56 € (≈ 1 300 $)',
    'GC12345 → N 48 51.123',
])
def test_variable_width_round_trip(text):
    decoded, _ = decode_variable_width(encode_variable_width(text) + b'0' * 64)
    assert decoded == text


def test_variable_width_in_image():
    text = 'Le cœur du trésor : 5 € 🎉'
    assert _extract(stylesuxx_image(text), preset='stylesuxx').text == text


def test_variable_width_known_limits():
    """Limites documentées : écritures non latines et suites improbables de caractères larges."""
    for text in ('Ελλάδα ok', '中文测试'):
        decoded, _ = decode_variable_width(encode_variable_width(text) + b'0' * 64)
        assert decoded != text


# ---------------------------------------------------------------------------
# Paramètres
# ---------------------------------------------------------------------------

def test_preset_overrides_form_defaults():
    params = parse_lsb_params({'preset': 'stylesuxx', 'length': 'nul', 'text': 'auto', 'channels': 'BGR'})
    assert (params.channels, params.length, params.text) == ('RGB', 'none', 'stylesuxx')


@pytest.mark.parametrize('args', [
    {'channels': 'RXB'},
    {'bits': '0,16'},
    {'bits': 'a'},
    {'scan': 'diagonal'},
    {'length': 'u64'},
    {'preset': 'inconnu'},
    {'offset': '-1'},
])
def test_invalid_params(args):
    with pytest.raises(LsbError):
        parse_lsb_params(args)


def test_missing_channel_or_bit_is_an_error():
    raw = png_bytes(_photo_like())
    with pytest.raises(LsbError):
        _extract(raw, channels='A')
    with pytest.raises(LsbError):
        _extract(raw, bits='9')


def test_bits_to_bytes_orders():
    assert bits_to_bytes(b'0100000101000010') == b'AB'
    assert bits_to_bytes(b'1000001001000010', 'lsb') == b'AB'


def test_bit_order_on_random_payload():
    rng = random.Random(9)
    payload = bytes(rng.randrange(256) for _ in range(300))
    from tests.steganography_corpus import embed_lsb

    for byte_order in ('msb', 'lsb'):
        raw = png_bytes(embed_lsb(_photo_like(), payload, channels='GB', bits=(0, 2), byte_order=byte_order))
        result = _extract(raw, channels='GB', bits='0,2', byte_order=byte_order, length='none')
        assert result.data[:300] == payload


def test_hex_dump():
    dump = hex_dump(b'Bonjour\x00\x01')
    assert dump.startswith('00000000  42 6f 6e 6a 6f 75 72 00 01')
    assert dump.endswith('|Bonjour..|')


# ---------------------------------------------------------------------------
# Analyse du plugin en mode personnalisé
# ---------------------------------------------------------------------------

def test_custom_mode_reports_lsb_text_with_coordinates():
    params, build, _ = LSB_CASES['rgb_bit0_coords']
    analysis = analyze_image_bytes(build(), mode='personnalise', lsb_params=parse_lsb_params(params))
    finding = analysis.findings[0]
    assert finding.kind == 'lsb_text'
    assert finding.relevance == 95
    assert finding.coordinates


def test_custom_mode_reports_zip_in_lsb():
    params, build, _ = LSB_CASES['zip_in_lsb']
    analysis = analyze_image_bytes(build(), mode='personnalise', lsb_params=parse_lsb_params(params))
    zip_findings = [f for f in analysis.findings if f.file_type == 'zip']
    assert zip_findings and zip_findings[0].coordinates


def test_custom_mode_on_clean_image_adds_only_a_note():
    raw = png_bytes(_photo_like())
    analysis = analyze_image_bytes(raw, mode='personnalise', lsb_params=parse_lsb_params({'preset': 'standard'}))
    assert not [f for f in analysis.findings if f.kind == 'lsb_text' and f.relevance >= 50]


def test_rapid_mode_finds_lsb_by_itself():
    """Le mode rapide n'a pas besoin des paramètres : il essaie les combinaisons courantes (lot 5)."""
    _, build, _ = LSB_CASES['rgb_bit0_coords']
    analysis = analyze_image_bytes(build(), mode='rapide')
    assert analysis.findings[0].kind == 'lsb_text' and analysis.findings[0].coordinates
