"""Inventaire des couleurs d'une frame (spec § 6, lot 3).

Repère les deux pièges les plus courants des Mystery :
- une couleur **presque identique** à une couleur dominante (texte en
  ``#FFFFFE`` sur fond ``#FFFFFF``) ;
- deux entrées de **palette** qui portent la même couleur (ou presque) : à
  l'écran on ne voit rien, mais les indices diffèrent.
"""

from __future__ import annotations

from itertools import product
from typing import Any, Dict, List, Optional, Tuple

from .transforms import FrameBands

MAX_LISTED_COLORS = 4096
"""Jusqu'à ce nombre de couleurs distinctes, toutes sont listées."""
MAX_COUNTED_COLORS = 262_144
"""Au-delà (photo), la liste des couleurs rares n'a plus de sens."""
RARE_LIMIT = 64
NEAR_TOLERANCE = 3
"""Écart maximal par composante pour dire de deux couleurs qu'elles sont presque identiques."""
NEAR_RATIO = 5
"""Une couleur proche n'est signalée que si sa voisine est au moins 5 fois plus fréquente
(évite de signaler chaque nuance d'un dégradé)."""
NEAR_MIN_PIXELS = 30
"""En dessous, un message serait illisible (un caractère compte déjà 20 à 40 pixels)."""
MIN_COHESION = 0.5
"""Part minimale des pixels d'une couleur qui touchent un autre pixel de la même couleur.

Mesuré le 2026-12-15 : les nuances d'anticrénelage d'un logo sont des pixels
isolés le long des bords (cohésion 0,0), un texte caché forme des traits pleins
(0,94 à 1,0, police bitmap ou vectorielle, 14 à 32 px)."""
MAX_DOMINANT_VARIANTS = 3
"""Nombre maximal de couleurs proches de la dominante. Mesuré le 2026-12-15 sur les PNG
réels de la galerie : dans une photo ou une image redimensionnée, la dominante est
entourée de 4 à 8 variantes ; dans un message caché, de 1 (le message lui-même)."""

_NEIGHBOUR_OFFSETS = [
    (dr, dg, db)
    for dr, dg, db in product(range(-NEAR_TOLERANCE, NEAR_TOLERANCE + 1), repeat=3)
    if (dr, dg, db) != (0, 0, 0)
]

Rgb = Tuple[int, int, int]


def hex_of(rgb: Rgb) -> str:
    return '#{:02X}{:02X}{:02X}'.format(*rgb)


def color_report(fb: FrameBands, *, lossy: bool = False) -> Dict[str, Any]:
    """Inventaire des couleurs de la frame.

    ``lossy`` : image compressée avec perte (JPEG). La compression fabrique des
    grappes de nuances presque identiques et ne garde aucune couleur exacte :
    les couleurs proches n'y sont jamais signalées.
    """
    rgb_image = fb.rgb()
    width, height = rgb_image.size
    total = width * height
    rare_threshold = max(1, total // 10_000)

    listing = rgb_image.getcolors(MAX_LISTED_COLORS)
    mode = 'all'
    if listing is None:
        listing = rgb_image.getcolors(min(total, MAX_COUNTED_COLORS))
        mode = 'rare' if listing is not None else 'too_many'

    counts: Dict[Rgb, int] = {tuple(color): count for count, color in (listing or [])}  # type: ignore[misc]
    if mode == 'all':
        chosen = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    elif mode == 'rare':
        chosen = sorted(counts.items(), key=lambda item: (item[1], item[0]))[:RARE_LIMIT]
    else:
        chosen = []

    colors = []
    for color, count in chosen:
        colors.append({
            'hex': hex_of(color),
            'rgb': list(color),
            'count': count,
            'rare': count <= rare_threshold,
            'near': _dominant_neighbour(color, count, counts) if count >= NEAR_MIN_PIXELS and not lossy else None,
            'cohesion': None,
        })
    # Une dominante entourée de nombreuses nuances : bruit de photo ou de redimensionnement.
    for entry in colors:
        if entry['near'] and _variant_count(_rgb_of(entry['near']['hex']), counts) > MAX_DOMINANT_VARIANTS:
            entry['near'] = None
    # Une couleur proche d'une dominante n'est suspecte que si elle forme des traits pleins.
    candidates = [c for c in colors if c['near']]
    if candidates:
        cohesive = _cohesive_counts(rgb_image, counts)
        for entry in candidates:
            entry['cohesion'] = round(cohesive.get(tuple(entry['rgb']), 0) / entry['count'], 2)
            if entry['cohesion'] < MIN_COHESION:
                entry['near'] = None

    alerts = [
        f"{c['hex']} ({c['count']} px) est presque identique à {c['near']['hex']} ({c['near']['count']} px) "
        "et forme des traits pleins"
        for c in colors if c['near']
    ]
    palette = _palette_report(fb) if fb.has_index else None
    if palette:
        for entry in palette['entries']:
            if entry['duplicates']:
                alerts.append(
                    f"Indice {entry['index']} ({entry['hex']}) : même couleur que l'indice "
                    + ', '.join(str(i) for i in entry['duplicates'])
                )
            elif entry['near']:
                alerts.append(
                    f"Indice {entry['index']} ({entry['hex']}) : couleur presque identique à l'indice "
                    + ', '.join(str(i) for i in entry['near'])
                )

    histograms = {ch: band.histogram() for ch, band in zip('RGB', rgb_image.split())}
    if fb.has_alpha():
        histograms['A'] = fb.band('A').histogram()

    return {
        'total_pixels': total,
        'distinct_colors': len(counts) if mode != 'too_many' else None,
        'listing': mode,
        'singletons': sum(1 for count in counts.values() if count == 1) if mode != 'too_many' else None,
        'rare_threshold': rare_threshold,
        'colors': colors,
        'palette': palette,
        'alerts': alerts,
        'histograms': histograms,
    }


def _rgb_of(hex_color: str) -> Rgb:
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]


def _variant_count(color: Rgb, counts: Dict[Rgb, int]) -> int:
    """Nombre de couleurs présentes à au plus ``NEAR_TOLERANCE`` niveaux de ``color``."""
    r, g, b = color
    return sum(1 for dr, dg, db in _NEIGHBOUR_OFFSETS if (r + dr, g + dg, b + db) in counts)


def _dominant_neighbour(color: Rgb, count: int, counts: Dict[Rgb, int]) -> Optional[Dict[str, Any]]:
    """Couleur à au plus ``NEAR_TOLERANCE`` niveaux, nettement plus fréquente, ou ``None``."""
    best: Optional[Tuple[Rgb, int]] = None
    r, g, b = color
    for dr, dg, db in _NEIGHBOUR_OFFSETS:
        other = counts.get((r + dr, g + dg, b + db))
        if other is not None and other >= NEAR_RATIO * count and (best is None or other > best[1]):
            best = ((r + dr, g + dg, b + db), other)
    if best is None:
        return None
    return {'hex': hex_of(best[0]), 'count': best[1]}


def _cohesive_counts(rgb_image, counts: Dict[Rgb, int]) -> Dict[Rgb, int]:
    """Pour chaque couleur, nombre de ses pixels dont un voisin (4-connexité) a exactement la même couleur.

    Une seule passe sur l'image, quel que soit le nombre de couleurs candidates.
    """
    from PIL import Image, ImageChops

    touching = None
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        diff = ImageChops.difference(rgb_image, ImageChops.offset(rgb_image, dx, dy))
        r, g, b = diff.split()
        largest = ImageChops.lighter(ImageChops.lighter(r, g), b)
        same = largest.point([255] + [0] * 255)
        touching = same if touching is None else ImageChops.lighter(touching, same)
    # Les pixels sans voisin identique prennent une couleur absente de l'image.
    sentinel = next(
        (c for c in ((0, 0, 1), (1, 0, 0), (0, 1, 0), (1, 1, 1), (2, 0, 0)) if c not in counts),
        None,
    )
    if sentinel is None:
        return {}
    marked = Image.composite(rgb_image, Image.new('RGB', rgb_image.size, sentinel), touching)
    listing = marked.getcolors(len(counts) + 1) or []
    return {tuple(color): count for count, color in listing if tuple(color) != sentinel}  # type: ignore[misc]


def _palette_report(fb: FrameBands) -> Dict[str, Any]:
    palette = fb.palette or []
    alpha = fb.palette_alpha or [255] * len(palette)
    usage = fb.band('I').histogram()
    used = [i for i in range(min(len(palette), 256)) if usage[i] > 0]

    entries = []
    for i in used:
        color = palette[i]
        duplicates = [j for j in used if j != i and palette[j] == color and alpha[j] == alpha[i]]
        near = [
            j for j in used
            if j != i and palette[j] != color
            and max(abs(a - b) for a, b in zip(palette[j], color)) <= NEAR_TOLERANCE
        ]
        entries.append({
            'index': i,
            'hex': hex_of(color),
            'alpha': alpha[i] if i < len(alpha) else 255,
            'count': usage[i],
            'duplicates': duplicates,
            'near': near,
        })
    return {
        'size': len(palette),
        'used': len(used),
        'entries': entries,
    }
