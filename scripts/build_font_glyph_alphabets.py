"""Construit les alphabets de GeoApp tirés de polices libres (SIL Open Font License 1.1).

Les images SVG reprennent les contours des glyphes Unicode ; seule la correspondance entre symbole et
valeur est définie ici :
- ``iching`` : hexagrammes du Yi King U+4DC0-U+4DFF (ordre du roi Wen), police Noto Sans Symbols 2 ;
- ``chinese_numbers`` : numération chinoise, police Noto Sans TC (graisse 500) ;
- ``runes`` : futhorc anglo-saxon, translittération des noms Unicode, police Noto Sans Runic ;
- ``hobbit_runes`` : runes de Tolkien dans *Le Hobbit* (valeurs anglo-saxonnes adaptées par Tolkien :
  ea, ee, eo, ng, st, th d'après la proposition Unicode N4013 ; k, sh, oo = U+16F1-U+16F3, ajoutées
  à Unicode 7.0 pour Tolkien), police Noto Sans Runic. La seconde forme de d (carré barré d'une croix)
  n'a pas de point de code : elle est dessinée ici.

Usage : python scripts/build_font_glyph_alphabets.py dossier/des/polices
  (NotoSansSymbols2-Regular.ttf, NotoSansTC-wght.ttf, NotoSansRunic-Regular.ttf)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ALPHABETS = Path(__file__).resolve().parents[1] / "alphabets"
CANVAS = 200
PADDING = 22
OFL = "SIL Open Font License 1.1"

RUNES_FUTHORC = {
    "a": 0x16AA, "æ": 0x16AB, "b": 0x16D2, "c": 0x16B3, "d": 0x16DE, "e": 0x16D6, "f": 0x16A0, "g": 0x16B7,
    "h": 0x16BB, "i": 0x16C1, "j": 0x16C4, "k": 0x16E3, "l": 0x16DA, "m": 0x16D7, "n": 0x16BE, "o": 0x16A9,
    "p": 0x16C8, "q": 0x16E2, "r": 0x16B1, "s": 0x16CB, "t": 0x16CF, "u": 0x16A2, "w": 0x16B9, "x": 0x16C9,
    "y": 0x16A3, "ea": 0x16E0, "eo": 0x16C7, "ia": 0x16E1, "ng": 0x16DD, "oe": 0x16DF, "st": 0x16E5,
    "th": 0x16A6, "gh": 0x16B8,
}
HOBBIT = {
    "a": [0x16AA], "b": [0x16D2], "c": [0x16B3], "d": [0x16DE], "e": [0x16D6], "f": [0x16A0], "g": [0x16B7],
    "h": [0x16BB], "i": [0x16C1], "j": [0x16C1], "k": [0x16F1], "l": [0x16DA], "m": [0x16D7], "n": [0x16BE],
    "o": [0x16A9], "p": [0x16C8], "q": [0x16B3, 0x16B9], "r": [0x16B1], "s": [0x16CB], "t": [0x16CF],
    "u": [0x16A2], "v": [0x16A2], "w": [0x16B9], "x": [0x16C9], "y": [0x16A3], "z": [0x16E3],
    "ea": [0x16E0], "ee": [0x16DF], "eo": [0x16C7], "ng": [0x16DD], "oo": [0x16F3], "sh": [0x16F2],
    "st": [0x16E5], "th": [0x16A6],
}
CHINESE = {
    "0": "〇", "0_": "零", "1": "一", "2": "二", "2_": "兩", "3": "三", "4": "四", "5": "五", "6": "六",
    "7": "七", "8": "八", "9": "九", "10": "十", "20": "廿", "30": "卅", "100": "百", "1000": "千", "10000": "万",
}


def glyph(font: TTFont, codepoint: int):
    """(chemin SVG, boîte) du glyphe, en unités de la police, y vers le haut."""
    glyph_set = font.getGlyphSet()
    name = font.getBestCmap()[codepoint]
    bounds = BoundsPen(glyph_set)
    glyph_set[name].draw(bounds)
    pen = SVGPathPen(glyph_set)
    glyph_set[name].draw(pen)
    return pen.getCommands(), bounds.bounds, glyph_set[name].width


def compose(font: TTFont, codepoints: list) -> str:
    """Un ou plusieurs glyphes côte à côte, centrés et mis à l'échelle dans le canevas carré."""
    shapes = [glyph(font, cp) for cp in codepoints]
    bottom = min(bounds[1] for _, bounds, _ in shapes)
    top = max(bounds[3] for _, bounds, _ in shapes)
    gap = 0.2 * (top - bottom)
    pieces, x = [], 0.0
    for path, (x0, y0, x1, y1), _ in shapes:
        pieces.append((path, x - x0, (x0, y0, x1, y1)))
        x += (x1 - x0) + gap
    width = x - gap
    scale = (CANVAS - 2 * PADDING) / max(width, top - bottom)
    ox = (CANVAS - width * scale) / 2
    oy = (CANVAS + (top - bottom) * scale) / 2 + bottom * scale
    paths = "\n    ".join(f'<path transform="translate({dx:.1f} 0)" d="{p}"/>' for p, dx, _ in pieces)
    return wrap(f'<g transform="translate({ox:.2f} {oy:.2f}) scale({scale:.5f} {-scale:.5f})" fill="#000000">\n    {paths}\n  </g>')


def wrap(body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {CANVAS} {CANVAS}" width="{CANVAS}" height="{CANVAS}">\n'
            f'  <rect width="{CANVAS}" height="{CANVAS}" fill="#ffffff"/>\n  {body}\n</svg>\n')


def boxed_cross() -> str:
    """Seconde forme du d de Tolkien : un carré barré de ses deux diagonales."""
    a, b = PADDING + 18, CANVAS - PADDING - 18
    return wrap(f'<g fill="none" stroke="#000000" stroke-width="13" stroke-linejoin="miter">\n'
                f'    <rect x="{a}" y="{a}" width="{b - a}" height="{b - a}"/>\n'
                f'    <path d="M{a} {a} L{b} {b} M{b} {a} L{a} {b}"/>\n  </g>')


def write(folder: str, images: dict, config: dict) -> None:
    target = ALPHABETS / folder
    img_dir = target / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    for old in img_dir.iterdir():
        old.unlink()
    for name, svg in images.items():
        (img_dir / f"{name}.svg").write_text(svg, encoding="utf-8", newline="\n")
    for stray in target.iterdir():
        if stray.is_file() and stray.name != "alphabet.json":
            stray.unlink()
    (target / "alphabet.json").write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8", newline="\n")
    print(f"{folder}: {len(images)} images")


def base_config(name, description, tags, families, letters, special, sources) -> dict:
    return {
        "name": name, "description": description, "type": "alphabet", "category": "alphabets",
        "version": "2.0.0", "tags": tags, "sources": sources,
        "alphabetConfig": {"type": "images", "imageFormat": "svg", "imageDir": "images", "hasUpperCase": False,
                           "characters": {"letters": letters, "numbers": [], "special": special}},
        "families": families,
    }


def main(font_dir: str) -> None:
    fonts = Path(font_dir)
    symbols = TTFont(fonts / "NotoSansSymbols2-Regular.ttf")
    runic = TTFont(fonts / "NotoSansRunic-Regular.ttf")
    cjk = instancer.instantiateVariableFont(TTFont(fonts / "NotoSansTC-wght.ttf"), {"wght": 500})
    noto = lambda label: {"type": "font", "label": f"{label}, {OFL}", "url": "https://notofonts.github.io/"}

    numbers = {str(n): str(n) for n in range(1, 65)}
    write("iching", {str(n): compose(symbols, [0x4DC0 + n - 1]) for n in range(1, 65)}, base_config(
        "I Ching", "Les 64 hexagrammes du Yi King, numérotés dans l'ordre du roi Wen (1 = Qian, 2 = Kun…).",
        ["nombres", "ancien", "iching", "yi king", "hexagrammes"], ["numeric"], [], numbers,
        [noto("Hexagrammes : Noto Sans Symbols 2"),
         {"type": "reference", "label": "Unicode : Yijing Hexagram Symbols (U+4DC0-U+4DFF)",
          "url": "https://www.unicode.org/charts/PDF/U4DC0.pdf"}]))

    write("chinese_numbers", {key: compose(cjk, [ord(ch)]) for key, ch in CHINESE.items()}, base_config(
        "Chiffres chinois", "Numération chinoise : 〇 et 零 (zéro), 一 à 九, 十 (10), 廿 (20), 卅 (30), 百 (100), "
        "千 (1000), 万 (10 000) ; 兩 = deux (forme liang).",
        ["nombres", "chinois", "japonais", "sinogrammes"], ["numeric"], [], {key: key for key in CHINESE},
        [noto("Caractères : Noto Sans TC")]))

    letters = [k for k in RUNES_FUTHORC if len(k) == 1 and k.isascii()]
    write("runes", {("ae" if k == "æ" else k): compose(runic, [cp]) for k, cp in RUNES_FUTHORC.items()}, base_config(
        "Runes anglo-saxonnes (futhorc)",
        "Futhorc anglo-saxon, valeurs tirées des noms Unicode (ᚪ a, ᚫ æ, ᚳ c, ᛄ j, ᛣ k, ᛢ q, ᛉ x, ᚣ y…). "
        "Pas de rune pour v ni z.",
        ["ancien", "runes", "anglo-saxon", "futhorc"], ["runes"], letters,
        {k: ("ae" if k == "æ" else k) for k in RUNES_FUTHORC if k not in letters},
        [noto("Runes : Noto Sans Runic"),
         {"type": "reference", "label": "Wikipédia : Anglo-Saxon runes", "url": "https://en.wikipedia.org/wiki/Anglo-Saxon_runes"}]))

    hobbit_images = {k: compose(runic, cps) for k, cps in HOBBIT.items()}
    hobbit_images["d_"] = boxed_cross()
    write("hobbit_runes", hobbit_images, base_config(
        "Runes du Hobbit",
        "Runes de Tolkien dans Le Hobbit (carte de Thror) : runes anglo-saxonnes aux valeurs de Tolkien, "
        "q = cw, i = j, u = v ; ea, ee, eo, ng, oo, sh, st, th ; d_ = seconde forme du d.",
        ["fiction", "ancien", "runes", "hobbit", "tolkien"], ["fiction", "runes"],
        [k for k in HOBBIT if len(k) == 1], {k: k for k in list(HOBBIT) + ["d_"] if len(k) > 1},
        [noto("Runes : Noto Sans Runic"),
         {"type": "reference", "label": "Proposition Unicode N4013 (runes de Tolkien)", "url": "https://www.unicode.org/wg2/docs/n4013.pdf"},
         {"type": "reference", "label": "BabelStone : Moon Runes", "url": "https://babelstone.co.uk/Fonts/MoonRunes.html"}]))


if __name__ == "__main__":
    main(sys.argv[1])
