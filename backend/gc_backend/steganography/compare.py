"""Comparaison de deux images ou de deux frames (spec § 6, lot 6).

Deux images presque identiques — la même photo publiée deux fois, deux frames
d'un GIF — cachent souvent leur message dans ce qui les distingue. Trois vues :

- ``xor`` : OU exclusif des composantes, octet par octet (comme StegSolve) ;
- ``diff`` : écart absolu par composante, amplifié (``gain``) pour rendre
  visibles des écarts de 1 ou 2 niveaux ;
- ``overlay`` : superposition, la seconde image par-dessus avec l'opacité choisie.

Les deux images doivent avoir **la même taille** : on ne redimensionne jamais,
les pixels ne se correspondraient plus un à un. On compare les frames **telles
qu'elles s'affichent** (``WorkshopImage.composited``, RGBA 8 bits).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PIL import Image, ImageChops

from .transforms import COMPARE_TRANSFORMS, ViewError, ViewParams  # noqa: F401 (réexporté)

GAINS = (1, 4, 16, 64, 255)
"""Gains proposés pour ``diff`` ; sans gain, l'écart maximal est étiré jusqu'à 255."""
DEFAULT_OPACITY = 50

_NONZERO = [0] + [255] * 255


def size_mismatch(a: Image.Image, b: Image.Image) -> Optional[str]:
    if a.size == b.size:
        return None
    (wa, ha), (wb, hb) = a.size, b.size
    return (f'Tailles différentes : {wa} × {ha} et {wb} × {hb}. Pas de redimensionnement : '
            'les pixels ne se correspondraient plus un à un.')


def check_same_size(a: Image.Image, b: Image.Image) -> None:
    message = size_mismatch(a, b)
    if message:
        raise ViewError(message)


def _rgb(img: Image.Image) -> Image.Image:
    """Couleurs seules (les pixels transparents gardent leur RVB)."""
    return img if img.mode == 'RGB' else img.convert('RGB')


def render_comparison(a: Image.Image, b: Image.Image, params: ViewParams) -> Image.Image:
    """Vue ``xor``, ``diff`` ou ``overlay`` de deux frames affichées (RGBA)."""
    check_same_size(a, b)
    t = params.t
    if t == 'xor':
        return xor_images(_rgb(a), _rgb(b))
    if t == 'diff':
        gain = params.gain
        if gain is not None and not 1 <= gain <= 255:
            raise ViewError('Gain invalide (1 à 255).')
        return amplified_difference(_rgb(a), _rgb(b), gain)
    if t == 'overlay':
        opacity = DEFAULT_OPACITY if params.opacity is None else params.opacity
        if not 0 <= opacity <= 100:
            raise ViewError('Opacité invalide (0 à 100).')
        # 0 et 100 rendent chaque image seule : c'est ce qu'alterne le clignotement.
        return Image.blend(_rgb(a), _rgb(b), opacity / 100)
    raise ViewError(f'Comparaison inconnue : {t}')


def xor_images(a: Image.Image, b: Image.Image) -> Image.Image:
    """OU exclusif octet par octet (Pillow ne le fait que sur des images 1 bit)."""
    raw_a, raw_b = a.tobytes(), b.tobytes()
    xored = (int.from_bytes(raw_a, 'big') ^ int.from_bytes(raw_b, 'big')).to_bytes(len(raw_a), 'big')
    return Image.frombytes(a.mode, a.size, xored)


def amplified_difference(a: Image.Image, b: Image.Image, gain: Optional[int] = None) -> Image.Image:
    """Écart absolu par composante, multiplié par ``gain`` (écart maximal étiré à 255 sans gain)."""
    diff = ImageChops.difference(a, b)
    if gain is None:
        peak = max(high for _, high in diff.getextrema())
        if peak == 0:
            return diff
        gain = 255 / peak
    if gain == 1:
        return diff
    lut = [min(255, round(v * gain)) for v in range(256)]
    return diff.point(lut * len(diff.getbands()))


def compare_stats(a: Image.Image, b: Image.Image) -> Dict[str, Any]:
    """Où et de combien deux frames affichées (RGBA) diffèrent, transparence comprise."""
    check_same_size(a, b)
    width, height = a.size
    diff = ImageChops.difference(a.convert('RGBA'), b.convert('RGBA'))
    masks = [band.point(_NONZERO) for band in diff.split()]
    channels = {name: mask.histogram()[255] for name, mask in zip('RGBA', masks)}
    rgb_mask = ImageChops.lighter(ImageChops.lighter(masks[0], masks[1]), masks[2])
    any_mask = ImageChops.lighter(rgb_mask, masks[3])
    differing = any_mask.histogram()[255]
    rgb_differing = rgb_mask.histogram()[255]
    bbox = any_mask.getbbox()
    extrema = diff.getextrema()
    max_delta = max(high for _, high in extrema[:3])
    max_alpha_delta = extrema[3][1]
    total = width * height
    return {
        'width': width,
        'height': height,
        'total_pixels': total,
        'identical': differing == 0,
        'differing_pixels': differing,
        'differing_ratio': differing / total if total else 0.0,
        'alpha_only_pixels': differing - rgb_differing,
        'channels': channels,
        'max_delta': max_delta,
        'max_alpha_delta': max_alpha_delta,
        'bbox': None if bbox is None else {'x0': bbox[0], 'y0': bbox[1], 'x1': bbox[2], 'y1': bbox[3]},
        'notes': _notes(differing, rgb_differing, max_delta, total),
    }


def _notes(differing: int, rgb_differing: int, max_delta: int, total: int) -> List[str]:
    notes: List[str] = []
    if differing == 0:
        notes.append('Les deux images sont identiques pixel pour pixel (couleurs et transparence).')
        return notes
    if differing > rgb_differing:
        notes.append(
            f'{differing - rgb_differing} pixel(s) ne diffèrent que par leur transparence : '
            'regardez le plan alpha de chaque image.'
        )
    if rgb_differing and max_delta <= 2:
        notes.append(
            f'Écarts de {max_delta} niveau{"x" if max_delta > 1 else ""} au plus : invisibles à l\'œil, '
            'la vue Différence (gain automatique) les montre.'
        )
    if total and differing / total > 0.5:
        notes.append(
            'Plus de la moitié des pixels diffèrent : recompression, autre version de l\'image, '
            'ou message réparti sur toute l\'image (essayez XOR).'
        )
    return notes
