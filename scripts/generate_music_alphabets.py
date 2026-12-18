"""Génère les alphabets de notes de musique (images SVG) de GeoApp.

La portée, les têtes de notes, les hampes et les lignes supplémentaires sont dessinées ici ; les clés
et le bémol reprennent les contours de la police Noto Music (SIL Open Font License 1.1,
https://github.com/notofonts/music), qui sert aussi d'étalon : ses clés sont dessinées sur la même
ligne de base que sa portée (lignes tous les 244 unités, la plus basse centrée en y = 12).

Usage : python scripts/generate_music_alphabets.py chemin/vers/NotoMusic-Regular.ttf
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1] / "alphabets"
LINE = 244            # écart entre deux lignes de la portée (unités de la police)
HALF = LINE // 2
BOTTOM = 12           # centre de la ligne du bas
THICK = 24            # épaisseur d'une ligne
NOTE_X = 1350
WIDTH = 1800

# Position des notes, en demi-intervalles depuis la ligne du bas (0 = ligne du bas, 1 = 1er interligne).
TREBLE = {"c": -2, "d": -1, "e": 0, "f": 1, "g": 2, "a": 3, "b": 4}         # do3 à si3 (C4 à B4)
BASS = {"c": 3, "d": 4, "e": 5, "f": 6, "g": 7, "a": 8, "b": 9}            # C3 à B3
ALTO = {"c": 4, "d": 5, "e": 6, "f": 7, "g": 8, "a": 9, "b": 10}           # C4 à B4


def glyph_path(font: TTFont, codepoint: int) -> str:
    glyph_set = font.getGlyphSet()
    pen = SVGPathPen(glyph_set)
    glyph_set[font.getBestCmap()[codepoint]].draw(pen)
    return pen.getCommands()


def note_svg(clef_path: str, position: int, flat_path: str = "") -> str:
    """Portée, clé et une noire à la position donnée (y vers le haut, comme dans la police)."""
    y = BOTTOM + HALF * position
    parts = [f'<rect x="0" y="{BOTTOM + LINE * i - THICK // 2}" width="{WIDTH}" height="{THICK}"/>' for i in range(5)]
    parts.append(f'<path transform="translate(60 0)" d="{clef_path}"/>')
    for ledger in range(-2, position - 1, -2) if position <= -2 else range(10, position + 1, 2):
        parts.append(f'<rect x="{NOTE_X - 260}" y="{BOTTOM + HALF * ledger - THICK // 2}" width="520" height="{THICK}"/>')
    parts.append(f'<ellipse cx="{NOTE_X}" cy="{y}" rx="150" ry="105" transform="rotate(20 {NOTE_X} {y})"/>')
    if position < 4:      # sous la ligne du milieu : hampe montante, à droite
        parts.append(f'<rect x="{NOTE_X + 128}" y="{y}" width="24" height="{int(3.5 * LINE)}"/>')
    else:                 # au-dessus : hampe descendante, à gauche
        parts.append(f'<rect x="{NOTE_X - 152}" y="{y - int(3.5 * LINE)}" width="24" height="{int(3.5 * LINE)}"/>')
    if flat_path:
        parts.append(f'<path transform="translate({NOTE_X - 520} {y - 150})" d="{flat_path}"/>')
    body = "\n    ".join(parts)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 -1450 1800 1950" width="180" height="195">\n'
            '  <rect x="0" y="-1450" width="1800" height="1950" fill="#ffffff"/>\n'
            f'  <g transform="scale(1 -1)" fill="#000000">\n    {body}\n  </g>\n</svg>\n')


def write_alphabet(folder: str, name: str, description: str, tags, images: dict, letters, special: dict) -> None:
    target = ROOT / folder
    (target / "images").mkdir(parents=True, exist_ok=True)
    for filename, svg in images.items():
        (target / "images" / f"{filename}.svg").write_text(svg, encoding="utf-8", newline="\n")
    config = {
        "name": name,
        "description": description,
        "type": "alphabet",
        "category": "music",
        "version": "1.0.0",
        "tags": tags,
        "sources": [
            {"type": "credit", "label": "Portée et notes dessinées par GeoApp (scripts/generate_music_alphabets.py)"},
            {"type": "font", "label": "Clés et bémol : Noto Music, SIL Open Font License 1.1",
             "url": "https://github.com/notofonts/music"},
        ],
        "alphabetConfig": {
            "type": "images",
            "imageFormat": "svg",
            "imageDir": "images",
            "hasUpperCase": False,
            "characters": {"letters": letters, "numbers": [], "special": special},
        },
        "families": ["visual"],
    }
    (target / "alphabet.json").write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8", newline="\n")


def main(font_path: str) -> None:
    font = TTFont(font_path)
    g_clef, f_clef, c_clef = (glyph_path(font, cp) for cp in (0x1D11E, 0x1D122, 0x1D121))
    flat = glyph_path(font, 0x266D)
    letters = list("abcdefg")
    common = ["musique", "notes", "portée", "partition", "visuel"]

    write_alphabet("notes_cle_de_sol", "Notes – clé de sol",
                   "Une note par lettre, de do (C) à si (B) sur la portée en clé de sol (noms anglais A à G).",
                   common + ["clé de sol", "solfège"], {l: note_svg(g_clef, p) for l, p in TREBLE.items()}, letters, {})
    write_alphabet("notes_cle_de_fa", "Notes – clé de fa",
                   "Une note par lettre, de do (C) à si (B) sur la portée en clé de fa (noms anglais A à G).",
                   common + ["clé de fa", "basse"], {l: note_svg(f_clef, p) for l, p in BASS.items()}, letters, {})
    write_alphabet("notes_cle_d_ut", "Notes – clé d'ut",
                   "Une note par lettre, de do (C) à si (B) sur la portée en clé d'ut 3e ligne (noms anglais A à G).",
                   common + ["clé d'ut", "alto"], {l: note_svg(c_clef, p) for l, p in ALTO.items()}, letters, {})
    german = {l: note_svg(g_clef, p) for l, p in TREBLE.items() if l != "b"}
    german["h"] = note_svg(g_clef, TREBLE["b"])
    german["b"] = note_svg(g_clef, TREBLE["b"], flat)
    german["s"] = note_svg(g_clef, TREBLE["e"], flat)
    write_alphabet("notes_noms_allemands", "Notes – noms allemands",
                   "Noms allemands des notes en clé de sol : H = si, B = si bémol, S (Es) = mi bémol, "
                   "comme dans B-A-C-H ou D-S-C-H.",
                   common + ["allemand", "bach", "clé de sol"], german, list("abcdefgh") + ["s"], {})
    syllables = {"do": "c", "ré": "d", "mi": "e", "fa": "f", "sol": "g", "la": "a", "si": "b"}
    write_alphabet("notes_solfege", "Notes – solfège",
                   "Notes en clé de sol lues en solfège : do, ré, mi, fa, sol, la, si.",
                   common + ["solfège", "do ré mi"],
                   {name: note_svg(g_clef, TREBLE[letter]) for name, letter in
                    (("do", "c"), ("re", "d"), ("mi", "e"), ("fa", "f"), ("sol", "g"), ("la", "a"), ("si", "b"))},
                   [], {syllable: ("re" if syllable == "ré" else syllable) for syllable in syllables})
    print("5 alphabets écrits dans", ROOT)


if __name__ == "__main__":
    main(sys.argv[1])
