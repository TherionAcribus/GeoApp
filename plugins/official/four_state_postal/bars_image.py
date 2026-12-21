"""Lecture des barres d'un code postal à 4 états dans une image.

Les lecteurs génériques (zxing-cpp, zbar) ne connaissent pas ces codes : on
mesure les barres directement.

1. Image en niveaux de gris (transparence sur fond blanc), seuil d'Otsu ;
   l'encre est la couleur minoritaire.
2. **Ligne du tracker** : toutes les barres traversent la bande centrale ;
   c'est la bande d'au moins 3 rangées consécutives qui croisent le même
   nombre de barres, le plus grand (une ligne de texte imprimée au-dessus ou
   au-dessous change d'une rangée à l'autre).
3. Pour chaque barre coupée par cette ligne, on remonte et on descend dans
   ses colonnes tant que l'encre continue : on obtient son extension vers le
   haut et vers le bas.
4. Les extensions se répartissent en deux groupes (courte = pas
   d'ascendante / descendante, longue = présente), séparés au plus grand
   écart.

L'image est aussi essayée tournée de 90° (code vertical) ; le sens de
lecture (180°) est essayé par le décodeur.
"""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from PIL import Image

MAX_SIDE = 1600
MIN_BARS = 10
STEADY_ROWS = 3  # hauteur minimale (en rangées) de la bande du tracker


def _gray(image: Image.Image) -> Image.Image:
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        image = Image.alpha_composite(background, rgba)
    gray = image.convert("L")
    if max(gray.size) > MAX_SIDE:
        ratio = MAX_SIDE / max(gray.size)
        gray = gray.resize((max(1, int(gray.width * ratio)), max(1, int(gray.height * ratio))), Image.LANCZOS)
    return gray


def _otsu(histogram: Sequence[int]) -> int:
    total = sum(histogram)
    sum_all = sum(i * h for i, h in enumerate(histogram))
    weight_back = sum_back = 0.0
    best, threshold = -1.0, 128
    for value in range(256):
        weight_back += histogram[value]
        if not weight_back:
            continue
        weight_fore = total - weight_back
        if not weight_fore:
            break
        sum_back += value * histogram[value]
        between = weight_back * weight_fore * (sum_back / weight_back - (sum_all - sum_back) / weight_fore) ** 2
        if between > best:
            best, threshold = between, value
    return threshold


def _ink_mask(gray: Image.Image) -> List[bytearray]:
    threshold = _otsu(gray.histogram())
    width = gray.width
    data = gray.tobytes()
    dark = sum(1 for v in data if v <= threshold)
    ink_is_dark = dark <= len(data) / 2
    rows = []
    for y in range(gray.height):
        row = data[y * width:(y + 1) * width]
        rows.append(bytearray((1 if (v <= threshold) == ink_is_dark else 0) for v in row))
    return rows


def _runs(row: Sequence[int]) -> List[Tuple[int, int]]:
    runs, start = [], None
    for x, value in enumerate(row):
        if value and start is None:
            start = x
        elif not value and start is not None:
            runs.append((start, x - 1))
            start = None
    if start is not None:
        runs.append((start, len(row) - 1))
    return runs


def _split(values: Sequence[int]) -> Optional[float]:
    """Seuil entre « court » et « long » au plus grand écart, None si tout est pareil."""
    ordered = sorted(set(values))
    if len(ordered) < 2:
        return None
    gaps = [(b - a, (a + b) / 2) for a, b in zip(ordered, ordered[1:])]
    gap, middle = max(gaps)
    if gap < max(2, 0.2 * ordered[-1]):
        return None
    return middle


def _bars_from_mask(mask: List[bytearray]) -> Optional[str]:
    height = len(mask)
    if not height:
        return None
    counts = [len(_runs(row)) for row in mask]
    if max(counts) < MIN_BARS:
        return None
    # La bande du tracker : des rangées consécutives qui coupent toutes les barres,
    # donc le même nombre (le plus grand). Une ligne de texte change d'une rangée à l'autre.
    streaks = []  # (nombre de barres, longueur, première rangée)
    y = 0
    while y < height:
        end = y
        while end + 1 < height and counts[end + 1] == counts[y]:
            end += 1
        if counts[y] >= MIN_BARS:
            streaks.append((counts[y], end - y + 1, y))
        y = end + 1
    steady = [s for s in streaks if s[1] >= STEADY_ROWS] or streaks
    count, length, first = max(steady, key=lambda s: (s[0], s[1]))
    tracker_row = first + length // 2
    bars = _runs(mask[tracker_row])
    widths = sorted(end - start + 1 for start, end in bars)
    median = widths[len(widths) // 2]
    bars = [(s, e) for s, e in bars if e - s + 1 <= 3 * median + 2]
    if len(bars) < MIN_BARS:
        return None

    def extent(start: int, end: int, step: int) -> int:
        y = tracker_row
        while 0 <= y + step < height and any(mask[y + step][start:end + 1]):
            y += step
        return abs(y - tracker_row)

    ups = [extent(s, e, -1) for s, e in bars]
    downs = [extent(s, e, 1) for s, e in bars]
    up_split, down_split = _split(ups), _split(downs)
    letters = []
    for up, down in zip(ups, downs):
        ascender = up_split is not None and up > up_split
        descender = down_split is not None and down > down_split
        letters.append("F" if ascender and descender else "A" if ascender else "D" if descender else "T")
    return "".join(letters)


def read_bar_strings(image: Image.Image) -> List[str]:
    """Suites de barres F/A/D/T lues dans l'image (à plat, puis tournée de 90°)."""
    gray = _gray(image)
    found = []
    for candidate in (gray, gray.rotate(90, expand=True)):
        bars = _bars_from_mask(_ink_mask(candidate))
        if bars and bars not in found:
            found.append(bars)
    return found


__all__ = ["read_bar_strings"]
