"""Atelier stégano : couleurs et palettes (lot 3)."""

from __future__ import annotations

import pytest
from PIL import Image

from gc_backend.steganography.colors import color_report
from gc_backend.steganography.transforms import ViewError, ViewParams, WorkshopImage, parse_view_params

from tests.steganography_corpus import (
    CLEAN_COLOR_CASES,
    _photo_like,
    case_gif_duplicate_white,
    case_near_white_text,
    case_one_level_zone,
    png_bytes,
)


def _white_mask(mask: Image.Image) -> bytes:
    return mask.point(lambda v: 255 if v else 0).tobytes()


def _region_mask(rendered: Image.Image, mask: Image.Image) -> bool:
    """Vrai si la vue rendue sépare exactement les pixels du masque des autres (deux couleurs distinctes)."""
    rgb = rendered.convert('RGB')
    pixels = list(zip(rgb.getdata(), mask.getdata()))
    inside = {p for p, m in pixels if m}
    outside = {p for p, m in pixels if not m}
    return len(inside) == 1 and len(outside) >= 1 and not inside & outside


# ---------------------------------------------------------------------------
# Texte #FFFFFE sur #FFFFFF
# ---------------------------------------------------------------------------

def test_near_white_text_isolated_in_one_click():
    raw, mask = case_near_white_text()
    workshop = WorkshopImage(raw)
    rendered = workshop.render(ViewParams('color_isolate', color='FFFFFE', tol=0))
    assert rendered.convert('L').tobytes() == _white_mask(mask)


def test_near_white_text_revealed_by_random_colormap():
    raw, mask = case_near_white_text()
    assert _region_mask(WorkshopImage(raw).render(ViewParams('random_colormap', seed=1)), mask)


def test_near_white_text_is_reported():
    raw, _ = case_near_white_text()
    report = color_report(WorkshopImage(raw).frame(0))
    assert report['listing'] == 'all'
    assert report['distinct_colors'] == 2
    entry = next(c for c in report['colors'] if c['hex'] == '#FFFFFE')
    assert entry['near']['hex'] == '#FFFFFF'
    assert entry['cohesion'] >= 0.9
    assert any('#FFFFFE' in alert for alert in report['alerts'])


def test_tolerance_groups_close_colors():
    raw, mask = case_near_white_text()
    rendered = WorkshopImage(raw).render(ViewParams('color_isolate', color='FFFFFF', tol=1))
    assert set(rendered.convert('L').tobytes()) == {255}


# ---------------------------------------------------------------------------
# Palette à deux blancs
# ---------------------------------------------------------------------------

def test_gif_duplicate_palette_entries_flagged():
    raw, _ = case_gif_duplicate_white()
    report = color_report(WorkshopImage(raw).frame(0))
    entries = {e['index']: e for e in report['palette']['entries']}
    assert entries[1]['duplicates'] == [0]
    assert entries[0]['duplicates'] == [1]
    assert entries[2]['duplicates'] == []
    assert any('Indice 1' in alert for alert in report['alerts'])


def test_gif_message_visible_by_palette_index_not_by_colormap():
    raw, mask = case_gif_duplicate_white()
    workshop = WorkshopImage(raw)
    by_index = workshop.render(ViewParams('palette_index', seed=1)).convert('RGB')
    colors_inside = {p for p, m in zip(by_index.getdata(), mask.getdata()) if m}
    assert len(colors_inside) == 1
    background = by_index.getpixel((0, 0))
    assert background not in colors_inside
    # Mêmes couleurs à l'écran : la palette aléatoire ne peut pas les séparer.
    by_color = workshop.render(ViewParams('random_colormap', seed=1)).convert('RGB')
    assert {p for p, m in zip(by_color.getdata(), mask.getdata()) if m} == {by_color.getpixel((0, 0))}


def test_index_isolate():
    raw, mask = case_gif_duplicate_white()
    rendered = WorkshopImage(raw).render(ViewParams('index_isolate', index=1))
    assert rendered.convert('L').tobytes() == _white_mask(mask)


# ---------------------------------------------------------------------------
# Écart d'un niveau
# ---------------------------------------------------------------------------

def test_one_level_zone_amplified():
    raw, mask = case_one_level_zone()
    rendered = WorkshopImage(raw).render(ViewParams('amplify', c='R', bits=1))
    assert rendered.tobytes() == _white_mask(mask)


def test_one_level_zone_equalized():
    raw, mask = case_one_level_zone()
    assert _region_mask(WorkshopImage(raw).render(ViewParams('equalize')), mask)


# ---------------------------------------------------------------------------
# Images propres : aucune alerte
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('name', sorted(CLEAN_COLOR_CASES))
def test_clean_images_raise_no_alert(name):
    workshop = WorkshopImage(CLEAN_COLOR_CASES[name]())
    for frame in range(workshop.frame_count):
        assert color_report(workshop.frame(frame))['alerts'] == []


def test_photo_listing_is_rare_colors():
    report = color_report(WorkshopImage(png_bytes(_photo_like((300, 300)))).frame(0))
    assert report['listing'] in ('all', 'rare')
    if report['listing'] == 'rare':
        assert len(report['colors']) <= 64
        assert report['colors'][0]['count'] <= report['colors'][-1]['count']


def test_histograms():
    raw, _ = case_near_white_text()
    report = color_report(WorkshopImage(raw).frame(0))
    assert set(report['histograms']) == {'R', 'G', 'B'}
    assert sum(report['histograms']['B']) == report['total_pixels']


# ---------------------------------------------------------------------------
# Vues et paramètres
# ---------------------------------------------------------------------------

def test_views_include_color_views():
    rgb_views = [v['params']['t'] for v in WorkshopImage(png_bytes(_photo_like())).views()]
    assert 'random_colormap' in rgb_views and 'equalize' in rgb_views
    assert 'palette_index' not in rgb_views
    raw, _ = case_gif_duplicate_white()
    assert 'palette_index' in [v['params']['t'] for v in WorkshopImage(raw).views()]


def test_labels():
    workshop = WorkshopImage(png_bytes(_photo_like()))
    assert workshop.view_label(ViewParams('color_isolate', color='FFFFFE', tol=2)) == 'Couleur #FFFFFE ± 2'
    assert workshop.view_label(ViewParams('amplify', c='B', bits=2)) == 'Canal bleu amplifié (2 bits faibles)'
    assert workshop.view_label(ViewParams('random_colormap', seed=3)) == 'Palette aléatoire (tirage 3)'


def test_parse_color():
    assert parse_view_params({'t': 'color_isolate', 'color': '#fffffe', 'tol': '2'}).color == 'FFFFFE'
    with pytest.raises(ViewError):
        parse_view_params({'t': 'color_isolate', 'color': 'blanc'})


@pytest.mark.parametrize('params', [
    ViewParams('color_isolate'),
    ViewParams('color_isolate', color='FFFFFF', tol=40),
    ViewParams('amplify', c='R', bits=5),
    ViewParams('index_isolate', index=1),   # image sans palette
    ViewParams('palette_index'),
])
def test_impossible_color_views(params):
    with pytest.raises(ViewError):
        WorkshopImage(png_bytes(_photo_like())).render(params)


def test_antialiased_hidden_text_is_reported():
    from tests.steganography_corpus import case_antialiased_near_white_text

    raw, _ = case_antialiased_near_white_text()
    report = color_report(WorkshopImage(raw).frame(0))
    assert any('#FDFDFD' in alert for alert in report['alerts'])


def test_lossy_images_never_report_near_colors():
    raw, _ = case_near_white_text()
    report = color_report(WorkshopImage(raw).frame(0), lossy=True)
    assert report['alerts'] == []
    assert all(c['near'] is None for c in report['colors'])


def test_noisy_dominant_is_not_reported():
    """Dominante entourée de nombreuses nuances (photo, redimensionnement) : pas d'alerte."""
    import random

    rng = random.Random(5)
    img = Image.new('RGB', (200, 100), (200, 200, 200))
    for y in range(100):
        for x in range(200):
            if rng.random() < 0.3:
                d = rng.randint(-3, 3)
                img.putpixel((x, y), (200 + d, 200 + rng.randint(-2, 2), 200 + d))
    img.paste((201, 201, 201), (20, 20, 80, 60))  # bloc cohérent, mais dans le bruit
    assert color_report(WorkshopImage(png_bytes(img)).frame(0))['alerts'] == []
