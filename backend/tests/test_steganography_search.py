"""Analyse automatique (lot 5) : combinaisons LSB, plans de bits, signature, couleurs."""

from __future__ import annotations

import pytest

from gc_backend.steganography import analyze_image_bytes
from gc_backend.steganography import search
from gc_backend.steganography.lsb import LsbParams
from gc_backend.steganography.transforms import WorkshopImage

from tests import steganography_corpus as corpus
from tests.steganography_corpus import CLEAN_CASES, CLEAN_COLOR_CASES, LSB_CASES, png_bytes, stylesuxx_image

# Combinaisons couvertes par chaque mode (spec § 8.2). Le décalage de départ n'est pas
# cherché automatiquement : il reste réservé à l'extraction manuelle.
RAPID_CASES = ['rgb_bit0_coords', 'u32be_header', 'zip_in_lsb', 'palette_index']
DEEP_CASES = RAPID_CASES + ['bit1_gc6adwa', 'bgr_columns', 'reversed_lsb_first']


def _top_kinds(raw: bytes, mode: str, n: int = 2):
    return [f for f in analyze_image_bytes(raw, mode=mode).findings[:n]]


# ---------------------------------------------------------------------------
# Acceptation : chaque message sort premier ou deuxième, aucune fausse alerte
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('mode,name', [('rapide', n) for n in RAPID_CASES] + [('approfondi', n) for n in DEEP_CASES])
def test_hidden_lsb_message_ranks_first_or_second(mode, name):
    params, build, expected = LSB_CASES[name]
    top = _top_kinds(build(), mode)
    if name == 'zip_in_lsb':
        assert any(f.file_type == 'zip' for f in top)
    else:
        assert any(f.kind == 'lsb_text' and expected.decode('utf-8') in f.preview for f in top), [f.title for f in top]


def test_rapid_mode_skips_exotic_combinations():
    _, build, _ = LSB_CASES['bit1_gc6adwa']
    assert not [f for f in analyze_image_bytes(build(), mode='rapide').findings if f.kind == 'lsb_text']


@pytest.mark.parametrize('mode', ['rapide', 'approfondi'])
@pytest.mark.parametrize('name', sorted(CLEAN_CASES) + [f'color:{n}' for n in sorted(CLEAN_COLOR_CASES)])
def test_clean_images_have_no_alert(mode, name):
    build = CLEAN_COLOR_CASES[name[6:]] if name.startswith('color:') else CLEAN_CASES[name]
    analysis = analyze_image_bytes(build(), mode=mode)
    assert [(f.relevance, f.title) for f in analysis.findings if f.relevance >= 40] == []


@pytest.mark.parametrize('case,kind', [
    ('case_png_text_in_blue_0', 'structured_plane'),
    ('case_png_pattern_in_red_1', 'structured_plane'),
    ('case_png16_message_in_bit0', 'structured_plane'),
    ('case_png_text_under_alpha', 'hidden_under_alpha'),
    ('case_near_white_text', 'color_anomaly'),
    ('case_gif_duplicate_white', 'color_anomaly'),
    ('case_one_level_zone', 'color_anomaly'),
])
def test_visual_hiding_is_pointed_out(case, kind):
    raw, _ = getattr(corpus, case)()
    findings = analyze_image_bytes(raw, mode='rapide').findings
    assert findings and findings[0].kind == kind and findings[0].relevance >= 55


def test_structured_plane_names_the_plane():
    raw, _ = corpus.case_png_text_in_blue_0()
    finding = analyze_image_bytes(raw).findings[0]
    assert finding.title == 'Dessin possible dans le plan bleu 0'
    assert finding.data['channel'] == 'B' and finding.data['bit'] == 0


def test_jpeg_pixels_are_not_searched():
    raw = corpus.jpeg_bytes(corpus._photo_like())
    analysis = analyze_image_bytes(raw, mode='approfondi')
    assert not [f for f in analysis.findings if f.kind in ('lsb_text', 'structured_plane', 'color_anomaly')]


# ---------------------------------------------------------------------------
# QR code dans un plan (pas de générateur de QR dans le venv : lecture simulée)
# ---------------------------------------------------------------------------

def test_qr_is_read_only_in_structured_planes(monkeypatch):
    calls = []

    def fake_decode(plane):
        calls.append(plane.size)
        return [corpus.COORDS_TEXT]

    monkeypatch.setattr(search, '_decode_qr', fake_decode)
    raw, _ = corpus.case_png_text_in_blue_0()
    finding = analyze_image_bytes(raw).findings[0]
    assert finding.kind == 'qr_code'
    assert finding.relevance == 95 and finding.coordinates
    assert len(calls) == 1  # seul le plan anormal est passé au lecteur de QR

    calls.clear()
    analyze_image_bytes(png_bytes(corpus._photo_like()))
    assert calls == []  # plans de bruit : aucun appel coûteux


# ---------------------------------------------------------------------------
# Steganography Online
# ---------------------------------------------------------------------------

def test_stylesuxx_signature_and_variable_width_text():
    raw = stylesuxx_image('Le cœur du trésor : 5 € 🎉')
    finding = analyze_image_bytes(raw, mode='rapide').findings[0]
    assert finding.kind == 'lsb_text'
    assert finding.preview == 'Le cœur du trésor : 5 € 🎉'
    assert 'Steganography Online' in finding.title or 'Steganography Online' in finding.detail


def test_stylesuxx_signature_alone():
    """Message illisible (binaire) mais bit 0 effacé partout ailleurs : la signature suffit à alerter."""
    img = corpus._photo_like((120, 80)).convert('RGB')
    cleared = img.point(lambda v: v & 0xFE)
    stream = [1, 0, 1, 1, 0, 0, 1, 0] * 12
    raw = png_bytes(corpus.embed_lsb(cleared, b'', bit_stream=stream))
    kinds = [f.kind for f in analyze_image_bytes(raw).findings]
    assert 'stylesuxx_signature' in kinds


def test_stylesuxx_decoding_needs_the_signature():
    fb = WorkshopImage(png_bytes(corpus._photo_like())).frame(0)
    assert search.stylesuxx_signature(fb) is None
    assert not [h for h in search.search_lsb(fb, 'rapide', stylesuxx=False) if 'Steganography' in h.label]


# ---------------------------------------------------------------------------
# Rouages
# ---------------------------------------------------------------------------

def test_candidates_count_and_order():
    fb = WorkshopImage(png_bytes(corpus._photo_like())).frame(0)
    rapid = search.lsb_candidates(fb, 'rapide')
    deep = search.lsb_candidates(fb, 'approfondi')
    assert rapid[0] == LsbParams(channels='RGB', bits=(0,), length='none')
    assert len(rapid) < 50 < 1000 < len(deep)


@pytest.mark.parametrize('text,ok', [
    ('Le message est dans le bit 1', True),
    ('QZKXP VRFGT MLWQS PRTZX', True),
    ('÷ÿÿoúï_Sýÿ7', False),
    ('tETDTfwvvfDDDDDfffffdDDDDD', False),
    ('UfUfUfUfUfUfUfUf', False),
    ('abc', False),
])
def test_text_quality(text, ok):
    assert (search._text_quality(text) > 0) is ok


def test_exotic_combination_needs_language():
    exotic = LsbParams(channels='GB', bits=(5,), scan='columns', x_reverse=True)
    simple = LsbParams()
    assert not search._credible_text('QZKXP VRFGT MLWQS PRTZX', exotic)
    assert search._credible_text('QZKXP VRFGT MLWQS PRTZX', simple)
    assert search._credible_text('Le message est dans le bit 5', exotic)


def test_mirror_reading_is_dropped():
    hit = search.SearchHit('lsb_text', 'RGB bit 0', text='Rendez-vous au vieux moulin')
    assert search._mirrors('nilwom xueiv ua suov-zedneR', [hit])
    assert not search._mirrors('Autre message sans rapport', [hit])
