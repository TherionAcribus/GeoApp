"""Comparaison de deux images ou de deux frames (lot 6)."""

from __future__ import annotations

import pytest
from PIL import Image

from gc_backend.steganography.compare import amplified_difference, compare_stats, render_comparison, xor_images
from gc_backend.steganography.transforms import ViewError, WorkshopImage, parse_view_params

from tests.steganography_corpus import _photo_like, compare_gif_two_frames, compare_pair_one_word, png_bytes


def _pair():
    a_raw, b_raw, mask = compare_pair_one_word()
    return WorkshopImage(a_raw).composited(0), WorkshopImage(b_raw).composited(0), mask


def _white(img: Image.Image) -> Image.Image:
    """Pixels non noirs en blanc (masque comparable au mot caché)."""
    return img.convert('L').point(lambda v: 255 if v else 0)


def test_stats_locate_the_hidden_word():
    a, b, mask = _pair()
    stats = compare_stats(a, b)
    assert not stats['identical']
    assert stats['differing_pixels'] == mask.histogram()[255]
    bbox = stats['bbox']
    assert (bbox['x0'], bbox['y0'], bbox['x1'], bbox['y1']) == mask.getbbox()
    assert stats['max_delta'] == 1
    assert stats['alpha_only_pixels'] == 0
    assert any('invisibles' in note for note in stats['notes'])


def test_auto_gain_difference_shows_the_word_exactly():
    a, b, mask = _pair()
    view = render_comparison(a, b, parse_view_params({'t': 'diff', 'other': 2}))
    assert _white(view).tobytes() == mask.tobytes()
    assert view.getextrema()[0] == (0, 255)


def test_fixed_gain_and_raw_xor():
    a, b, mask = _pair()
    assert amplified_difference(a.convert('RGB'), b.convert('RGB'), 4).getextrema()[0] == (0, 4)
    xored = xor_images(a.convert('RGB'), b.convert('RGB'))
    assert _white(xored).tobytes() == mask.tobytes()


def test_overlay_extremes_give_each_image():
    a, b, _ = _pair()
    first = render_comparison(a, b, parse_view_params({'t': 'overlay', 'other': 2, 'opacity': 0}))
    second = render_comparison(a, b, parse_view_params({'t': 'overlay', 'other': 2, 'opacity': 100}))
    assert first.tobytes() == a.convert('RGB').tobytes()
    assert second.tobytes() == b.convert('RGB').tobytes()


def test_identical_images():
    img = WorkshopImage(png_bytes(_photo_like())).composited(0)
    stats = compare_stats(img, img.copy())
    assert stats['identical'] and stats['bbox'] is None
    assert render_comparison(img, img, parse_view_params({'t': 'diff', 'other': 2})).getbbox() is None


def test_alpha_only_difference_is_reported():
    base = _photo_like().convert('RGBA')
    other = base.copy()
    other.putpixel((5, 5), base.getpixel((5, 5))[:3] + (0,))
    stats = compare_stats(base, other)
    assert stats['differing_pixels'] == 1 and stats['alpha_only_pixels'] == 1
    assert any('transparence' in note for note in stats['notes'])


def test_different_sizes_are_refused():
    a = _photo_like((160, 120)).convert('RGBA')
    b = _photo_like((161, 120)).convert('RGBA')
    with pytest.raises(ViewError, match='Tailles différentes'):
        compare_stats(a, b)
    with pytest.raises(ViewError, match='Pas de redimensionnement'):
        render_comparison(a, b, parse_view_params({'t': 'xor', 'other': 2}))


def test_gif_frames_are_compared_as_displayed():
    """La seconde frame est enregistrée rognée : décodée seule, elle ne se superposerait pas."""
    raw, mask = compare_gif_two_frames()
    gif = WorkshopImage(raw)
    stats = compare_stats(gif.composited(0), gif.composited(1))
    assert stats['differing_pixels'] == mask.histogram()[255]
    bbox = stats['bbox']
    assert (bbox['x0'], bbox['y0'], bbox['x1'], bbox['y1']) == mask.getbbox()
    view = gif.render(parse_view_params({'t': 'diff', 'other': 1, 'other_frame': 1}), gif.composited(1))
    assert _white(view).tobytes() == mask.tobytes()


@pytest.mark.parametrize('args, message', [
    ({'t': 'xor'}, 'other'),
    ({'t': 'diff', 'other': 2, 'gain': 0}, 'Gain'),
    ({'t': 'overlay', 'other': 2, 'opacity': 101}, 'Opacité'),
])
def test_invalid_comparison_params(args, message):
    a, b, _ = _pair()
    with pytest.raises(ViewError, match=message):
        render_comparison(a, b, parse_view_params(args))


def test_comparison_needs_the_other_image():
    a_raw, _, _ = compare_pair_one_word()
    with pytest.raises(ViewError):
        WorkshopImage(a_raw).render(parse_view_params({'t': 'xor', 'other': 2}))
