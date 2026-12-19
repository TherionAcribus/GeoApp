"""Construit l'alphabet TomTom de GeoApp : chaque lettre est une suite de barres / et \\.

La table des lettres est celle du plugin ``tom_tom`` (une seule source dans le dépôt) ; les barres
sont dessinées ici, sur un même canevas pour que toutes les lettres s'affichent à la même échelle.

Usage : python scripts/build_tomtom_alphabet.py
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "alphabets" / "tomtom"
HEIGHT, SLANT, GAP, STROKE = 100, 28, 22, 9     # hauteur et inclinaison d'une barre, écart entre barres
MAX_BARS = 5
MARGIN = 14


def tomtom_table() -> dict:
    spec = importlib.util.spec_from_file_location("tom_tom_main", ROOT / "plugins" / "official" / "tom_tom" / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.TomTomPlugin().encode_table


def letter_svg(bars: str) -> str:
    width = 2 * MARGIN + SLANT + (MAX_BARS - 1) * (SLANT + GAP)
    used = SLANT + (len(bars) - 1) * (SLANT + GAP)
    x = (width - used) / 2
    lines = []
    for bar in bars:
        top, bottom = (x + SLANT, x) if bar == "/" else (x, x + SLANT)
        lines.append(f'<line x1="{bottom:.1f}" y1="{MARGIN + HEIGHT}" x2="{top:.1f}" y2="{MARGIN}"/>')
        x += SLANT + GAP
    total_h = HEIGHT + 2 * MARGIN
    body = "\n    ".join(lines)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {total_h}" width="{width}" height="{total_h}">\n'
            f'  <rect width="{width}" height="{total_h}" fill="#ffffff"/>\n'
            f'  <g stroke="#000000" stroke-width="{STROKE}" stroke-linecap="butt">\n    {body}\n  </g>\n</svg>\n')


def main() -> None:
    table = tomtom_table()
    images = TARGET / "images"
    images.mkdir(parents=True, exist_ok=True)
    for old in images.iterdir():
        old.unlink()
    for letter, bars in table.items():
        if len(letter) == 1 and letter.isalpha():
            (images / f"{letter.lower()}.svg").write_text(letter_svg(bars), encoding="utf-8", newline="\n")
    config = json.loads((TARGET / "alphabet.json").read_text(encoding="utf-8"))
    config["version"] = "2.0.0"
    config["description"] = "Alphabet TomTom : chaque lettre est une suite de barres obliques / et \\."
    config["sources"] = [
        {"type": "reference", "label": "Omniglot", "url": "https://www.omniglot.com/conscripts/atomtom.htm",
         "description": "Documentation sur Omniglot"},
        {"type": "credit", "label": "Barres dessinées par GeoApp (scripts/build_tomtom_alphabet.py, table du plugin tom_tom)"},
    ]
    config["alphabetConfig"]["imageFormat"] = "svg"
    (TARGET / "alphabet.json").write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8", newline="\n")
    print(len(list(images.iterdir())), "lettres écrites dans", TARGET)


if __name__ == "__main__":
    main()
