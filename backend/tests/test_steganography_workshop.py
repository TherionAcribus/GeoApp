"""Atelier stégano : canaux, plans de bits, transparence, PNG 16 bits (lot 2)."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from gc_backend.steganography.png16 import decode_png16, encode_png16
from gc_backend.steganography.file_structure import parse_structure
from gc_backend.steganography.transforms import ViewError, ViewParams, WorkshopImage, parse_view_params

from tests.steganography_corpus import (
    CLEAN_CASES,
    _photo_like,
    case_gif_frame_index_bit0,
    case_palette_index_bit0,
    case_png16_message_in_bit0,
    case_png_pattern_in_red_1,
    case_png_text_in_blue_0,
    case_png_text_under_alpha,
    jpeg_bytes,
    png_bytes,
)


def _same_pixels(rendered: Image.Image, mask: Image.Image) -> bool:
    return rendered.convert('L').tobytes() == mask.point(lambda v: 255 if v else 0).tobytes()


# ---------------------------------------------------------------------------
# Corpus : chaque message caché ressort exactement
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('case,channel,bit', [
    (case_png_text_in_blue_0, 'B', 0),
    (case_png_pattern_in_red_1, 'R', 1),
    (case_png16_message_in_bit0, 'R', 0),
    (case_palette_index_bit0, 'I', 0),
])
def test_hidden_plane_is_revealed_exactly(case, channel, bit):
    raw, mask = case()
    rendered = WorkshopImage(raw).render(ViewParams('bitplane', channel, bit))
    assert rendered.mode == '1'
    assert _same_pixels(rendered, mask)


def test_gif_frame_keeps_its_own_palette_indices():
    raw, mask = case_gif_frame_index_bit0()
    workshop = WorkshopImage(raw)
    assert _same_pixels(workshop.render(ViewParams('bitplane', 'I', 0, frame=2)), mask)
    assert set(workshop.render(ViewParams('bitplane', 'I', 0, frame=0)).convert('L').tobytes()) == {0}


def test_other_planes_do_not_show_the_message():
    raw, mask = case_png_text_in_blue_0()
    rendered = WorkshopImage(raw).render(ViewParams('bitplane', 'B', 1))
    assert not _same_pixels(rendered, mask)


def test_text_under_alpha_is_revealed():
    raw, mask = case_png_text_under_alpha()
    workshop = WorkshopImage(raw)
    revealed = workshop.render(ViewParams('alpha_reveal'))
    assert revealed.mode == 'RGB'
    # Texte noir sur blanc : inverser donne le masque.
    assert revealed.convert('L').point(lambda v: 255 - v).tobytes() == mask.tobytes()
    assert any(v['params']['t'] == 'alpha_reveal' for v in workshop.views())


# ---------------------------------------------------------------------------
# Liste des vues
# ---------------------------------------------------------------------------

def test_rgb_views_follow_stegsolve_order():
    views = WorkshopImage(png_bytes(_photo_like())).views()
    labels = [v['label'] for v in views]
    assert labels[:3] == ['Original', 'Couleurs inversées', 'Plan rouge 7']
    assert 'Plan rouge 0 (bit de poids faible)' in labels
    assert labels.index('Plan rouge 0 (bit de poids faible)') < labels.index('Plan vert 7')
    assert labels[-5:] == ['Canal rouge', 'Canal vert', 'Canal bleu', 'Palette aléatoire', 'Égalisation']
    assert len(views) == 2 + 3 * 8 + 3 + 2
    assert len({v['id'] for v in views}) == len(views)


def test_png16_has_sixteen_planes_per_channel():
    raw, _ = case_png16_message_in_bit0()
    workshop = WorkshopImage(raw)
    info = workshop.info()
    assert [c['bits'] for c in info['channels']] == [16, 16, 16]
    assert sum(1 for v in info['views'] if v['params'].get('c') == 'R' and v['params']['t'] == 'bitplane') == 16
    assert not any('16 bits' in w for w in info['warnings'])


def test_palette_image_exposes_index_channel():
    raw, _ = case_palette_index_bit0()
    info = WorkshopImage(raw).info()
    assert [c['id'] for c in info['channels']] == ['R', 'G', 'B', 'I']


def test_grayscale_16bit_png():
    img = Image.new('I;16', (20, 10))
    img.putdata([1234 + i for i in range(200)])
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    workshop = WorkshopImage(buf.getvalue())
    assert workshop.frame(0).bits('L') == 16
    assert workshop.pixel(0, 0)['values'][0]['value'] == 1234


def test_jpeg_warns_about_low_bits():
    info = WorkshopImage(jpeg_bytes(_photo_like())).info()
    assert any('JPEG' in w for w in info['warnings'])


def test_animated_gif_frames():
    workshop = WorkshopImage(CLEAN_CASES['gif_animated']())
    assert workshop.frame_count == 3
    assert workshop.render(ViewParams('bitplane', 'I', 0, frame=2)).size == (40, 30)
    with pytest.raises(ViewError):
        workshop.frame(3)


# ---------------------------------------------------------------------------
# Inspection d'un pixel
# ---------------------------------------------------------------------------

def test_pixel_values_and_binary():
    img = Image.new('RGBA', (4, 4), (10, 200, 255, 0))
    workshop = WorkshopImage(png_bytes(img))
    pixel = workshop.pixel(1, 2)
    values = {v['channel']: v for v in pixel['values']}
    assert values['R']['binary'] == '00001010'
    assert values['A']['value'] == 0
    assert pixel['hex'] == '#0AC8FF'


def test_pixel_16bit_value():
    raw, _ = case_png16_message_in_bit0()
    pixel = WorkshopImage(raw).pixel(0, 0)
    assert len(pixel['values'][0]['binary']) == 16


def test_pixel_out_of_bounds():
    with pytest.raises(ViewError):
        WorkshopImage(png_bytes(_photo_like())).pixel(500, 0)


# ---------------------------------------------------------------------------
# Paramètres
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('args', [
    {'t': 'nope'},
    {'t': 'bitplane', 'c': 'R', 'bit': 'x'},
])
def test_parse_rejects_bad_params(args):
    with pytest.raises(ViewError):
        parse_view_params(args)


@pytest.mark.parametrize('params', [
    ViewParams('bitplane', 'A', 0),      # pas d'alpha
    ViewParams('bitplane', 'R', 8),      # 8 bits seulement
    ViewParams('bitplane', 'R', None),
    ViewParams('channel', 'Z'),
    ViewParams('alpha_reveal'),
])
def test_render_rejects_impossible_views(params):
    with pytest.raises(ViewError):
        WorkshopImage(png_bytes(_photo_like())).render(params)


# ---------------------------------------------------------------------------
# PNG 16 bits
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('filter_type', [0, 1, 2, 3, 4])
def test_png16_roundtrip_all_filters(filter_type):
    import random

    rng = random.Random(filter_type)
    w, h = 9, 7
    samples = {c: [rng.randrange(65536) for _ in range(w * h)] for c in 'RGBA'}
    raw = encode_png16(w, h, list('RGBA'), samples, filter_type)
    decoded = decode_png16(raw, parse_structure(raw))
    assert all(decoded.sample(c, x, y) == samples[c][y * w + x] for c in 'RGBA' for y in range(h) for x in range(w))
