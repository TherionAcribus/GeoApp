"""Construit l'alphabet du télégraphe optique prussien (ligne Berlin–Coblence, 1832-1849) de GeoApp.

Les signaux sont dessinés ici d'après des sources historiques, rien n'est repris d'un autre outil :
- lettres, Ä, Ö, Ü et point : tableau « Telegrafie-ABC » du Museum für Kommunikation de Francfort
  (scan sur Wikimedia Commons, https://commons.wikimedia.org/wiki/File:Telegrafie-ABC.jpg) ;
- chiffres : code d'un étage de bras décrit par Wikipédia (« Prussian semaphore system » et
  https://commons.wikimedia.org/wiki/File:Code-prussian-optical-teleg.png, …-opt-teleg-2.png).

Un mât porte trois étages de bras (haut, milieu, bas), un bras de chaque côté. Un bras pend le long du
mât (invisible) ou se lève à 45° (oblique vers le bas), 90° (horizontal) ou 135° (oblique vers le haut).

Usage : python scripts/build_prussia_telegraph_alphabet.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / "alphabets" / "prussia_telegraph"

# Lettre -> bras levés : (étage, côté, angle). Étages H(aut) M(ilieu) B(as), côtés G(auche) D(roite).
LETTERS = {
    "A": "MG135", "B": "MD90", "C": "HG90 MG135 MD135", "D": "BG135",
    "E": "HD135 MG135 BG135", "F": "MD45 BG135", "G": "MD135 BG135",
    "H": "HD135 MG90 MD135 BG135", "I": "HD135 MG45 MD135 BG135", "J": "HD135 MG45 MD135 BG135",
    "K": "HD90 MG90 BG90", "L": "HG45 HD135 MD45 BG90", "M": "MG45 MD135 BG90",
    "N": "HG90 HD135 MG135 BG45", "O": "HD135 MD90 BG45", "P": "HD90 MG90 MD135 BG45",
    "Q": "HG90 MG135 BD45", "R": "HG90 HD135 MG135 BD45", "S": "HG45 HD135 MG45 BD45",
    "T": "HG90 HD135 MG45 MD135 BD45", "U": "MD90 BD90", "V": "HD90 MG135 MD135 BD90",
    "W": "HG90 HD135 BD135", "X": "HD135 MG90 BD135", "Y": "HG90 MG45 BD135",
    "Z": "HG45 MG45 BD135",
    "AE_umlaut": "HD90 MD45", "OE_umlaut": "HG135 MG90 MD135 BG45",
    "UE_umlaut": "HG45 MG135 MD135 BD90", "dot": "HG45 MD135 BD135",
}
# Chiffre -> bras d'un seul étage (code numérique de la ligne).
DIGITS = {"0": "", "1": "D135", "2": "D90", "3": "D45", "4": "G45", "5": "G90", "6": "G135",
          "7": "G135 D135", "8": "G135 D90", "9": "G135 D45"}

MAST_X, MAST_TOP, MAST_HEIGHT = 70, 12, 180
LEVELS = {"H": 36, "M": 91, "B": 146}          # hauteur des points d'attache sous le haut du mât
ARM = 46
STROKE = 7


def arm(x: float, y: float, side: str, angle: int) -> str:
    sign = -1 if side == "G" else 1
    rad = math.radians(angle - 90)              # 90° = horizontal, 135° vers le haut, 45° vers le bas
    x2, y2 = x + sign * ARM * math.cos(rad), y - ARM * math.sin(rad)
    return f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>'


def svg(parts: list, height: int) -> str:
    body = "\n    ".join(parts)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 140 {height}" width="140" height="{height}">\n'
            f'  <rect width="140" height="{height}" fill="#ffffff"/>\n'
            f'  <g stroke="#000000" stroke-width="{STROKE}" stroke-linecap="butt">\n    {body}\n  </g>\n</svg>\n')


def letter_svg(code: str) -> str:
    parts = [f'<line x1="{MAST_X}" y1="{MAST_TOP}" x2="{MAST_X}" y2="{MAST_TOP + MAST_HEIGHT}"/>']
    for token in code.split():
        level, side, angle = token[0], token[1], int(token[2:])
        parts.append(arm(MAST_X, MAST_TOP + LEVELS[level], side, angle))
    return svg(parts, MAST_TOP * 2 + MAST_HEIGHT)


def digit_svg(code: str) -> str:
    """Un seul étage : un tronçon de mât et ses bras, comme sur les figures du code numérique."""
    top, attach, bottom = 40, 76, 170
    parts = [f'<line x1="{MAST_X}" y1="{top}" x2="{MAST_X}" y2="{bottom}"/>']
    for token in code.split():
        parts.append(arm(MAST_X, attach, token[0], int(token[1:])))
    return svg(parts, MAST_TOP * 2 + MAST_HEIGHT)


def main() -> None:
    images = TARGET / "images"
    images.mkdir(parents=True, exist_ok=True)
    for old in images.iterdir():
        old.unlink()
    for name, code in LETTERS.items():
        (images / f"{name}.svg").write_text(letter_svg(code), encoding="utf-8", newline="\n")
    for name, code in DIGITS.items():
        (images / f"{name}.svg").write_text(digit_svg(code), encoding="utf-8", newline="\n")
    config = {
        "name": "Télégraphe optique prussien",
        "description": "Signaux du télégraphe optique prussien (Pistor, ligne Berlin–Coblence 1832-1849) : "
                       "trois étages de bras sur un mât. Lettres, Ä, Ö, Ü et point d'après le tableau du "
                       "Museum für Kommunikation de Francfort (I et J y ont le même signal) ; chiffres selon le "
                       "code d'un étage.",
        "type": "alphabet",
        "category": "alphabets",
        "version": "2.0.0",
        "tags": ["signaux", "telegraphe", "communication", "prusse", "optique", "pistor"],
        "sources": [
            {"type": "reference", "label": "Tableau « Telegrafie-ABC », Museum für Kommunikation Frankfurt (Wikimedia Commons)",
             "url": "https://commons.wikimedia.org/wiki/File:Telegrafie-ABC.jpg"},
            {"type": "reference", "label": "Wikipédia : Prussian semaphore system (code des chiffres)",
             "url": "https://en.wikipedia.org/wiki/Prussian_semaphore_system"},
            {"type": "credit", "label": "Signaux dessinés par GeoApp (scripts/build_prussia_telegraph_alphabet.py)"},
        ],
        "alphabetConfig": {
            "type": "images",
            "imageFormat": "svg",
            "imageDir": "images",
            "hasUpperCase": True,
            "upperCaseOnly": True,
            "characters": {
                "letters": "all",
                "numbers": "all",
                "special": {"ä": "AE_umlaut", "ö": "OE_umlaut", "ü": "UE_umlaut", ".": "dot"},
            },
        },
        "families": ["communication"],
    }
    (TARGET / "alphabet.json").write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8", newline="\n")
    print(len(LETTERS) + len(DIGITS), "signaux écrits dans", TARGET)


if __name__ == "__main__":
    main()
