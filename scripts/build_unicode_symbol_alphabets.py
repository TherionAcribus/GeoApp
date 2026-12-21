"""Construit les alphabets de symboles Unicode de GeoApp, dessinés avec des polices Noto (SIL OFL 1.1).

Les images SVG reprennent les contours des glyphes ; seules les valeurs sont définies ici :
- ``ogham`` : ogham irlandais U+1680-U+169C, valeurs usuelles des 20 lettres et des 5 forfeda
  (police Noto Sans Ogham) ;
- ``lineaire_b`` : les 74 syllabes du linéaire B U+10000-U+1004D, valeurs tirées des noms Unicode
  (« LINEAR B SYLLABLE B001 DA » -> da ; a2 = ha, a3 = ai, pu2 = phu, ra2 = rya, ra3 = rai,
  ro2 = ryo, ta2 = tya), police Noto Sans Linear B ; les signes non déchiffrés sont laissés de côté ;
- ``zodiaque`` : les 12 signes U+2648-U+2653, numérotés du Bélier (1) aux Poissons (12) ;
- ``planetes`` : symboles astronomiques, numérotés depuis le Soleil (Mercure 1 … Neptune 8, Pluton 9) ;
- ``alchimie`` : éléments, principes et métaux ; les métaux et le soufre valent leur symbole chimique ;
- ``wingdings`` : la police Wingdings de Microsoft (non libre) n'est pas reprise : chaque caractère
  est dessiné par son équivalent Unicode (table de Wikipédia, article « Wingdings »).

Usage : python scripts/build_unicode_symbol_alphabets.py dossier/des/polices
  (NotoSansOgham-Regular.ttf, NotoSansLinearB-Regular.ttf, NotoSansSymbols-Regular.ttf,
  NotoSansSymbols2-Regular.ttf, du dépôt notofonts.github.io)
"""

from __future__ import annotations

import sys
import unicodedata
from pathlib import Path

from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_font_glyph_alphabets import OFL, base_config, compose, write  # noqa: E402

OGHAM = {
    "b": 0x1681, "l": 0x1682, "f": 0x1683, "s": 0x1684, "n": 0x1685, "h": 0x1686, "d": 0x1687, "t": 0x1688,
    "c": 0x1689, "q": 0x168A, "m": 0x168B, "g": 0x168C, "ng": 0x168D, "z": 0x168E, "r": 0x168F, "a": 0x1690,
    "o": 0x1691, "u": 0x1692, "e": 0x1693, "i": 0x1694, "ea": 0x1695, "oi": 0x1696, "ui": 0x1697,
    "ia": 0x1698, "ae": 0x1699, "p": 0x169A, ">": 0x169B, "<": 0x169C,
}
OGHAM_FILES = {">": "debut", "<": "fin"}

LINEAR_B_SPECIAL = {"A2": "ha", "A3": "ai", "PU2": "phu", "RA2": "rya", "RA3": "rai", "RO2": "ryo", "TA2": "tya"}

ZODIAC = ["belier", "taureau", "gemeaux", "cancer", "lion", "vierge", "balance", "scorpion", "sagittaire",
          "capricorne", "verseau", "poissons"]

PLANETS = {  # valeur : (nom du fichier, point de code)
    "0": ("soleil", 0x2609), "1": ("mercure", 0x263F), "2": ("venus", 0x2640), "3": ("terre", 0x2641),
    "4": ("mars", 0x2642), "5": ("jupiter", 0x2643), "6": ("saturne", 0x2644), "7": ("uranus", 0x2645),
    "7_": ("uranus_2", 0x26E2), "8": ("neptune", 0x2646), "9": ("pluton", 0x2647), "lune": ("lune", 0x263D),
}

ALCHEMY = {  # valeur : (nom du fichier, point de code)
    "air": ("air", 0x1F701), "feu": ("feu", 0x1F702), "terre": ("terre", 0x1F703), "eau": ("eau", 0x1F704),
    "quintessence": ("quintessence", 0x1F700), "sel": ("sel", 0x1F714),
    "S": ("soufre", 0x1F70D), "Hg": ("mercure", 0x263F),
    "Au": ("or", 0x2609), "Au_": ("or_2", 0x1F71A), "Ag": ("argent", 0x263D), "Ag_": ("argent_2", 0x1F71B),
    "Fe": ("fer", 0x2642), "Cu": ("cuivre", 0x2640), "Sn": ("etain", 0x2643), "Pb": ("plomb", 0x2644),
    "Sb": ("antimoine", 0x1F72B), "As": ("arsenic", 0x1F73A), "Bi": ("bismuth", 0x1F73E),
}

WINGDINGS = [  # positions 0x21 à 0x7E, d'après le tableau de Wikipédia
    0x1F589, 0x2702, 0x2701, 0x1F453, 0x1F56D, 0x1F56E, 0x1F56F, 0x1F57F, 0x2706, 0x1F582, 0x1F583, 0x1F4EA,
    0x1F4EB, 0x1F4EC, 0x1F4ED, 0x1F5C0, 0x1F5C1, 0x1F5CE, 0x1F5CF, 0x1F5D0, 0x1F5C4, 0x23F3, 0x1F5AE, 0x1F5B0,
    0x1F5B2, 0x1F5B3, 0x1F5B4, 0x1F5AB, 0x1F5AC, 0x2707, 0x270D, 0x1F58E, 0x270C, 0x1F58F, 0x1F44D, 0x1F44E,
    0x261C, 0x261E, 0x261D, 0x1F597, 0x1F590, 0x263A, 0x1F610, 0x2639, 0x1F4A3, 0x1F571, 0x1F3F3, 0x1F3F1,
    0x2708, 0x263C, 0x1F322, 0x2744, 0x1F546, 0x271E, 0x1F548, 0x2720, 0x2721, 0x262A, 0x262F, 0x1F549, 0x2638,
    0x2648, 0x2649, 0x264A, 0x264B, 0x264C, 0x264D, 0x264E, 0x264F, 0x2650, 0x2651, 0x2652, 0x2653, 0x1F670,
    0x1F675, 0x26AB, 0x1F53E, 0x25FC, 0x1F78F, 0x1F790, 0x2751, 0x2752, 0x1F79F, 0x29EB, 0x25C6, 0x2756,
    0x1F799, 0x2327, 0x2BB9, 0x2318, 0x1F3F5, 0x1F3F6, 0x1F676, 0x1F677,
]
PUNCTUATION_FILES = {
    "!": "exclamation", '"': "guillemet", "#": "diese", "$": "dollar", "%": "pourcent", "&": "esperluette",
    "'": "apostrophe", "(": "parenthese_ouvrante", ")": "parenthese_fermante", "*": "asterisque", "+": "plus",
    ",": "virgule", "-": "tiret", ".": "point", "/": "barre_oblique", ":": "deux_points", ";": "point_virgule",
    "<": "inferieur", "=": "egal", ">": "superieur", "?": "interrogation", "@": "arobase", "[": "crochet_ouvrant",
    "\\": "barre_inverse", "]": "crochet_fermant", "^": "circonflexe", "_": "souligne", "`": "accent_grave",
    "{": "accolade_ouvrante", "|": "barre_verticale", "}": "accolade_fermante", "~": "tilde",
}


def linear_b() -> dict:
    """Valeur -> point de code des syllabes du linéaire B."""
    out = {}
    for cp in range(0x10000, 0x10050):
        try:
            name = unicodedata.name(chr(cp))
        except ValueError:
            continue
        if not name.startswith("LINEAR B SYLLABLE"):
            continue
        value = name.split()[-1]
        out[LINEAR_B_SPECIAL.get(value, value.lower())] = cp
    return out


def main(font_dir: str) -> None:
    fonts = Path(font_dir)
    ogham = TTFont(fonts / "NotoSansOgham-Regular.ttf")
    linear = TTFont(fonts / "NotoSansLinearB-Regular.ttf")
    symbols = TTFont(fonts / "NotoSansSymbols-Regular.ttf")
    symbols2 = TTFont(fonts / "NotoSansSymbols2-Regular.ttf")
    noto = lambda label: {"type": "font", "label": f"{label}, {OFL}", "url": "https://notofonts.github.io/"}
    unicode_chart = lambda label, block: {"type": "reference", "label": f"Unicode : {label}",
                                          "url": f"https://www.unicode.org/charts/PDF/U{block}.pdf"}

    def symbol(cp: int) -> str:
        for font in (symbols, symbols2):
            if cp in font.getBestCmap():
                return compose(font, [cp])
        raise KeyError(f"U+{cp:04X} absent des polices de symboles")

    # Ogham
    letters = [k for k in OGHAM if len(k) == 1 and k.isalpha()]
    write("ogham", {OGHAM_FILES.get(k, k): compose(ogham, [cp]) for k, cp in OGHAM.items()}, base_config(
        "Ogham", "Ogham irlandais : 20 lettres (b l f s n, h d t c q, m g ng z r, a o u e i) et les forfeda "
        "ea, oi, ui, ia, ae, p. Fearn vaut f (ou v), straif z (ou st). > et < : marques de début et de fin.",
        ["ancien", "ogham", "irlandais", "celte"], ["runes"], letters,
        {k: OGHAM_FILES.get(k, k) for k in OGHAM if k not in letters},
        [noto("Ogham : Noto Sans Ogham"), unicode_chart("Ogham (U+1680-U+169F)", "1680")]))

    # Linéaire B
    syllables = linear_b()
    vowels = [v for v in syllables if len(v) == 1]
    write("lineaire_b", {v: compose(linear, [cp]) for v, cp in syllables.items()}, base_config(
        "Linéaire B", "Syllabaire mycénien : 74 syllabes (a, e, i, o, u, da, de… zo), valeurs des noms Unicode ; "
        "a2 = ha, a3 = ai, pu2 = phu, ra2 = rya, ra3 = rai, ro2 = ryo, ta2 = tya. Signes non déchiffrés omis.",
        ["ancien", "grec", "mycénien", "syllabaire", "linéaire b"], ["runes"], vowels,
        {v: v for v in syllables if v not in vowels},
        [noto("Linéaire B : Noto Sans Linear B"), unicode_chart("Linear B Syllabary (U+10000-U+1007F)", "10000")]))

    # Zodiaque
    zodiac_config = base_config(
        "Signes du zodiaque", "Les 12 signes numérotés dans l'ordre : 1 Bélier, 2 Taureau, 3 Gémeaux, 4 Cancer, "
        "5 Lion, 6 Vierge, 7 Balance, 8 Scorpion, 9 Sagittaire, 10 Capricorne, 11 Verseau, 12 Poissons.",
        ["nombres", "zodiaque", "astrologie", "symboles"], ["visual", "numeric"], [],
        {str(i + 1): name for i, name in enumerate(ZODIAC)},
        [noto("Signes : Noto Sans Symbols"), unicode_chart("Miscellaneous Symbols (U+2600-U+26FF)", "2600")])
    zodiac_config["category"] = "symbols"
    write("zodiaque", {name: symbol(0x2648 + i) for i, name in enumerate(ZODIAC)}, zodiac_config)

    # Planètes
    planets_config = base_config(
        "Planètes", "Symboles astronomiques numérotés depuis le Soleil : 0 Soleil, 1 Mercure, 2 Vénus, 3 Terre, "
        "4 Mars, 5 Jupiter, 6 Saturne, 7 Uranus (deux symboles), 8 Neptune, 9 Pluton ; et la Lune.",
        ["nombres", "planètes", "astronomie", "symboles"], ["visual", "numeric"], [],
        {value: file for value, (file, _cp) in PLANETS.items()},
        [noto("Symboles : Noto Sans Symbols et Noto Sans Symbols 2"),
         unicode_chart("Miscellaneous Symbols (U+2600-U+26FF)", "2600")])
    planets_config["category"] = "symbols"
    write("planetes", {file: symbol(cp) for file, cp in PLANETS.values()}, planets_config)

    # Alchimie
    alchemy_config = base_config(
        "Symboles alchimiques", "Les quatre éléments (air, feu, terre, eau), la quintessence et le sel ; le soufre "
        "et les métaux valent leur symbole chimique : Au or (☉ ou 🜚), Ag argent (☽ ou 🜛), Hg mercure, Fe fer, "
        "Cu cuivre, Sn étain, Pb plomb, Sb antimoine, As arsenic, Bi bismuth, S soufre.",
        ["alchimie", "chimie", "métaux", "symboles"], ["visual"], [],
        {value: file for value, (file, _cp) in ALCHEMY.items()},
        [noto("Symboles : Noto Sans Symbols"), unicode_chart("Alchemical Symbols (U+1F700-U+1F77F)", "1F700")])
    alchemy_config["category"] = "symbols"
    write("alchimie", {file: symbol(cp) for file, cp in ALCHEMY.values()}, alchemy_config)

    # Wingdings
    images, special = {}, {}
    for offset, cp in enumerate(WINGDINGS):
        char = chr(0x21 + offset)
        if char.isdigit():
            images[char] = symbol(cp)
        elif char.isalpha():
            images[f"{char.lower()}_{'uppercase' if char.isupper() else 'lowercase'}"] = symbol(cp)
        else:
            images[PUNCTUATION_FILES[char]] = symbol(cp)
            special[char] = PUNCTUATION_FILES[char]
    wingdings_config = base_config(
        "Wingdings", "Police Wingdings (Windows) : chaque caractère tapé devient un symbole (A ✌, B 🖏, C 👍, "
        "a ♋…). Majuscules et minuscules sont différentes. Symboles dessinés d'après leur équivalent Unicode.",
        ["wingdings", "symboles", "police", "windows"], ["visual"], "all", special,
        [noto("Symboles : Noto Sans Symbols et Noto Sans Symbols 2"),
         {"type": "reference", "label": "Wikipédia : Wingdings (équivalents Unicode)",
          "url": "https://en.wikipedia.org/wiki/Wingdings"}])
    wingdings_config["category"] = "symbols"
    wingdings_config["alphabetConfig"]["hasUpperCase"] = True
    wingdings_config["alphabetConfig"]["characters"]["numbers"] = "all"
    write("wingdings", images, wingdings_config)


if __name__ == "__main__":
    main(sys.argv[1])
