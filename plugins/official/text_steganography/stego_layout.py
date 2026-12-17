"""Stéganographie par la mise en page : blancs et lettres déguisées.

Lectures proposées (aucune n'est un outil précis : ce sont les procédés « à la main » que
l'on rencontre dans les énigmes) :

- **espaces doublés** entre les mots (invisibles une fois le HTML affiché) : 1 espace = 0,
  2 espaces = 1 (et l'inverse) ;
- **sortes d'espaces** : espace ordinaire = 0, espace insécable ou typographique = 1 ;
- **blancs en fin de ligne** hors SNOW : ligne terminée par un blanc = 1, sinon 0 ; espace = 0
  et tabulation = 1 ; nombre d'espaces par ligne ;
- **homoglyphes** : lettres cyrilliques, grecques ou pleine chasse qui imitent des lettres
  latines (le « а » cyrillique au milieu d'un mot français) : on lit les lettres déguisées
  dans l'ordre, et le binaire « déguisée = 1 ».

Les suites de bits sont lues en octets (8 bits), en ASCII 7 bits et en Bacon (5 bits, A à Z
sur 26 lettres, puis I = J et U = V sur 24).
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

try:
    from .stego_invisible import Candidate, bytes_to_text, latin_ratio, printable_ratio
except ImportError:
    from stego_invisible import Candidate, bytes_to_text, latin_ratio, printable_ratio

MIN_BITS = 8

# Espaces « typographiques » : insécable, fines, cadratin…
_SPACE_KINDS = "              　"
_GAP_RE = re.compile(r"(?<=\S)([ " + _SPACE_KINDS + r"]+)(?=\S)")
_SPACE_NAMES = {" ": "espace", " ": "insécable", " ": "fine insécable", " ": "fine",
                " ": "demi-cadratin", " ": "cadratin", "　": "idéographique"}

HOMOGLYPHS: Dict[str, str] = {
    # cyrillique
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C",
    "Т": "T", "Х": "X", "У": "Y", "Ѕ": "S", "І": "I", "Ј": "J", "Ԛ": "Q", "Ԝ": "W",
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "ѕ": "s", "і": "i",
    "ј": "j", "ԁ": "d", "һ": "h", "ԛ": "q", "ԝ": "w", "ӏ": "l", "ү": "y",
    # grec
    "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K", "Μ": "M", "Ν": "N",
    "Ο": "O", "Ρ": "P", "Τ": "T", "Υ": "Y", "Χ": "X", "ο": "o", "ν": "v",
}
HOMOGLYPHS.update({chr(0xFF21 + i): chr(0x41 + i) for i in range(26)})   # Ａ…Ｚ pleine chasse
HOMOGLYPHS.update({chr(0xFF41 + i): chr(0x61 + i) for i in range(26)})   # ａ…ｚ
_IMITATED = set(HOMOGLYPHS.values())

BACON_26 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
BACON_24 = "ABCDEFGHIKLMNOPQRSTUWXYZ"


def source_lines(text: str) -> List[str]:
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


# ─────────────────────────────────────────────────────────────────────────────
# Lecture d'une suite de bits
# ─────────────────────────────────────────────────────────────────────────────

def _bytes_reading(bits: str, width: int) -> Optional[str]:
    count = len(bits) // width
    if count < 1:
        return None
    values = [int(bits[i * width:(i + 1) * width], 2) for i in range(count)]
    while values and values[-1] == 0:   # bits de remplissage après le message
        values.pop()
    if width == 8:
        message, _ = bytes_to_text(bytes(values))
    else:
        message = "".join(chr(value) for value in values)
    return message


def _bacon_reading(bits: str, alphabet: str) -> Optional[str]:
    count = len(bits) // 5
    if count < 2:
        return None
    letters = []
    for i in range(count):
        value = int(bits[i * 5:(i + 1) * 5], 2)
        if value >= len(alphabet):
            return None
        letters.append(alphabet[value])
    message = "".join(letters)
    # Les intervalles restants après le message valent 0, soit des « A » : on les retire.
    stripped = message.rstrip("A")
    return stripped if len(message) - len(stripped) >= 2 else message


def bit_candidates(bits: str, method: str, label: str, structure: float,
                   details: Optional[Dict[str, object]] = None) -> List[Candidate]:
    """Lectures 8 bits, 7 bits et Bacon d'une suite de bits, dans les deux polarités."""
    if len(bits) < MIN_BITS:
        return []
    found: List[Candidate] = []
    inverted = bits.translate(str.maketrans("01", "10"))
    for polarity, stream in (("", bits), (" (bits inversés)", inverted)):
        for width, what in ((8, "octets"), (7, "ASCII 7 bits")):
            message = _bytes_reading(stream, width)
            if message and printable_ratio(message) >= 0.9 and latin_ratio(message) >= 0.8 \
                    and any(char.isalnum() for char in message):
                found.append(Candidate(message, method, f"{label}, lu en {what}{polarity}", structure,
                                       dict(details or {}, bits=bits[:512])))
        for alphabet, what in ((BACON_26, "Bacon 26 lettres"), (BACON_24, "Bacon 24 lettres")):
            message = _bacon_reading(stream, alphabet)
            if message:
                found.append(Candidate(message, method, f"{label}, lu en {what}{polarity}",
                                       structure - 0.1, dict(details or {}, bits=bits[:512])))
    return found


# ─────────────────────────────────────────────────────────────────────────────
# Blancs
# ─────────────────────────────────────────────────────────────────────────────

_SENTENCE_END = ".!?:;"
_TYPOGRAPHIC_BEFORE = ":;!?»%€$"


def _typographic(prev: str, nxt: str) -> bool:
    """Espace que la typographie impose (insécable avant « : », entre les chiffres d'un nombre…)."""
    return (nxt in _TYPOGRAPHIC_BEFORE or prev == "«" or "°" in (prev, nxt)
            or (prev.isdigit() and nxt.isdigit()) or prev in "NSEWO" and nxt.isdigit())


def word_gaps(text: str, skip_typographic: bool = False, skip_after_sentence: bool = False) -> List[str]:
    gaps: List[str] = []
    for line in source_lines(text):
        for match in _GAP_RE.finditer(line):
            prev, nxt = line[match.start() - 1], line[match.end()]
            if skip_typographic and _typographic(prev, nxt):
                continue
            if skip_after_sentence and prev in _SENTENCE_END:
                continue
            gaps.append(match.group(1))
    return gaps


def double_space_candidates(text: str) -> List[Candidate]:
    found: List[Candidate] = []
    for skip, note in ((False, ""), (True, ", sans les fins de phrase")):
        gaps = [gap for gap in word_gaps(text, skip_after_sentence=skip) if set(gap) == {" "}]
        if len(gaps) < MIN_BITS:
            continue
        doubles = sum(1 for gap in gaps if len(gap) >= 2)
        if doubles < 2 or doubles == len(gaps):
            continue
        bits = "".join("1" if len(gap) >= 2 else "0" for gap in gaps)
        found.extend(bit_candidates(bits, "double_spaces",
                                    f"espaces doublés entre les mots (2 espaces = 1{note})", 0.75,
                                    {"gaps": len(gaps), "doubles": doubles}))
    return found


def space_kind_candidates(text: str) -> List[Candidate]:
    gaps = [gap for gap in word_gaps(text, skip_typographic=True) if len(gap) == 1]
    special = [gap for gap in gaps if gap != " "]
    if len(gaps) < MIN_BITS or len(special) < 3 or len(special) == len(gaps):
        return []
    kinds = sorted({gap for gap in special})
    names = ", ".join(_SPACE_NAMES.get(kind, f"U+{ord(kind):04X}") for kind in kinds)
    bits = "".join("0" if gap == " " else "1" for gap in gaps)
    return bit_candidates(bits, "space_kinds", f"sortes d'espaces (ordinaire = 0, {names} = 1)", 0.75,
                          {"gaps": len(gaps), "special": len(special)})


def trailing_candidates(text: str) -> List[Candidate]:
    lines = [line for line in source_lines(text) if line.strip()]
    if len(lines) < MIN_BITS:
        return []
    tails = [line[len(line.rstrip(" \t")):] for line in lines]
    with_tail = sum(1 for tail in tails if tail)
    if with_tail < 2:
        return []
    found: List[Candidate] = []
    if with_tail < len(lines):
        bits = "".join("1" if tail else "0" for tail in tails)
        found.extend(bit_candidates(bits, "trailing_lines", "lignes terminées par un blanc (= 1)", 0.7,
                                    {"lines": len(lines), "with_trailing": with_tail}))
    chars = "".join(tails)
    if " " in chars and "\t" in chars:
        bits = chars.replace(" ", "0").replace("\t", "1")
        found.extend(bit_candidates(bits, "trailing_chars", "blancs de fin de ligne (espace = 0, tabulation = 1)",
                                    0.7, {"chars": len(chars)}))
    counts = [len(tail) for tail in tails if tail]
    if len(counts) >= 3 and set(tails) <= {" " * n for n in range(1, 40)}:
        digits = "".join(str(n) for n in counts) if max(counts) <= 9 else " ".join(str(n) for n in counts)
        found.append(Candidate(digits, "trailing_counts", "nombre d'espaces en fin de ligne", 0.5,
                               {"lines": len(counts)}))
    return found


# ─────────────────────────────────────────────────────────────────────────────
# Homoglyphes
# ─────────────────────────────────────────────────────────────────────────────

_WORD_RE = re.compile(r"[^\W\d_]+")


def _is_latin_letter(char: str) -> bool:
    return char.isalpha() and ord(char) < 0x250


def homoglyph_positions(text: str) -> List[int]:
    """Lettres déguisées : dans un mot qui a aussi des lettres latines (« cаche »), ou mot d'une
    lettre entre deux mots latins (« il а »). Un mot entièrement grec ou cyrillique est un vrai
    mot étranger, pas un déguisement."""
    words = list(_WORD_RE.finditer(text))
    positions: List[int] = []
    for index, word in enumerate(words):
        letters = word.group(0)
        if not any(char in HOMOGLYPHS for char in letters):
            continue
        disguised = any(_is_latin_letter(char) for char in letters)
        if not disguised and len(letters) == 1:
            before = words[index - 1].group(0) if index else ""
            after = words[index + 1].group(0) if index + 1 < len(words) else ""
            disguised = any(map(_is_latin_letter, before)) and any(map(_is_latin_letter, after))
        if disguised:
            positions.extend(word.start() + offset for offset, char in enumerate(letters) if char in HOMOGLYPHS)
    return positions


def homoglyph_candidates(text: str) -> List[Candidate]:
    positions = homoglyph_positions(text)
    if len(positions) < 2:
        return []
    letters = [char for char in text if char.isalpha()]
    latin = sum(1 for char in letters if ord(char) < 0x250)
    if latin < 0.7 * len(letters):
        return []  # texte réellement cyrillique ou grec
    disguised = "".join(HOMOGLYPHS[text[index]] for index in positions)
    found = [Candidate(disguised, "homoglyphs", "lettres déguisées (homoglyphes) dans l'ordre", 0.8,
                       {"count": len(positions),
                        "chars": " ".join(f"{text[i]}=U+{ord(text[i]):04X}" for i in positions[:20])})]
    marked = set(positions)
    bits = "".join("1" if index in marked else "0"
                   for index, char in enumerate(text) if index in marked or char in _IMITATED)
    found.extend(bit_candidates(bits, "homoglyph_bits",
                                "homoglyphes en binaire (lettre déguisée = 1, lettre latine imitable = 0)",
                                0.65, {"count": len(positions)}))
    return found


def normalize_homoglyphs(text: str) -> str:
    return "".join(HOMOGLYPHS.get(char, char) for char in text)


def candidates(text: str) -> List[Candidate]:
    found: List[Candidate] = []
    found.extend(double_space_candidates(text))
    found.extend(space_kind_candidates(text))
    found.extend(trailing_candidates(text))
    found.extend(homoglyph_candidates(text))
    return found
