"""Braille : décodage et encodage du Braille écrit en texte.

Formes reconnues au décodage (automatiquement, ou choisies) :
- caractères Unicode ⠁⠃⠉ (U+2800 à U+28FF ; la case vide U+2800 est une espace) ;
- numéros de points : « 1245 15 135 », « 1-2-4-5 / 1-5 », « (1,2,4,5)(1,5) » ;
- binaire sur 6 bits, points 1 à 6 (« 110110 ») ou ligne par ligne (points 1 4 / 2 5 / 3 6) ;
- Braille ASCII nord-américain (fichiers .brf), seulement s'il est choisi.

Langues (tables vérifiées contre GC Wizard et Wikipédia) :
- français (CBFU) : majuscule 46 (46 46 = mot en capitales), chiffres en notation
  Louis Braille (3456 puis a à j) ou Antoine (6 puis â à œ, 0 = 3456), lettres accentuées ;
- anglais (UEB) : majuscule 6 (6 6 = mot, 6 6 6 = passage, 6 3 = fin), chiffres 3456 puis a à j,
  signe de lettre 56 ; « anglais abrégé » ajoute les contractions d'une case du grade 2
  (and, the, ch, ing…, mots-signes b = but, x = it…), pas les contractions de deux cases ;
- allemand (Vollschrift) : ä ö ü ß et les groupes au eu ei ch sch st äu ie en une case,
  point final = point 3.

Sans langue choisie, toutes sont essayées et classées sur la langue ; sur demande, la lecture en
miroir aussi (Braille lu du dos de la feuille : colonnes 1-2-3 et 4-5-6 échangées).
"""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

Token = Union[int, str]  # masque de points (0 = case vide), NEWLINE, ou caractère laissé tel quel
NEWLINE = -1
MAX_RESULTS = 10
MIRROR_PENALTY = 0.9  # à score égal, la lecture normale passe devant le miroir


# ----------------------------------------------------------------------
# Cases
# ----------------------------------------------------------------------
def cell(dots: str) -> int:
    """« 1245 » -> masque (point n = bit n - 1)."""
    value = 0
    for ch in dots:
        value |= 1 << (int(ch) - 1)
    return value


def dots_of(mask: int) -> str:
    return "".join(str(n + 1) for n in range(8) if mask >> n & 1) or "0"


def mirror(mask: int) -> int:
    """Échange les colonnes gauche (1 2 3 7) et droite (4 5 6 8)."""
    left, right = mask & 0b111, mask >> 3 & 0b111
    low7, low8 = mask >> 6 & 1, mask >> 7 & 1
    return right | left << 3 | low8 << 6 | low7 << 7


def unicode_of(mask: int) -> str:
    return chr(0x2800 + mask)


NUMBER_SIGN = cell("3456")
LETTERS = {
    "a": "1", "b": "12", "c": "14", "d": "145", "e": "15", "f": "124", "g": "1245", "h": "125", "i": "24",
    "j": "245", "k": "13", "l": "123", "m": "134", "n": "1345", "o": "135", "p": "1234", "q": "12345",
    "r": "1235", "s": "234", "t": "2345", "u": "136", "v": "1236", "w": "2456", "x": "1346", "y": "13456",
    "z": "1356",
}
DIGIT_LETTERS = "jabcdefghi"  # 0 = j, 1 = a … 9 = i
ANTOINE_DIGITS = ("3456", "16", "126", "146", "1456", "156", "1246", "12456", "1256", "246")  # 0 à 9


# ----------------------------------------------------------------------
# Langues
# ----------------------------------------------------------------------
@dataclass
class Language:
    code: str
    label: str
    letters: Dict[str, str]  # lettre ou groupe -> points
    symbols: Dict[str, Tuple[str, ...]]  # symbole -> suite de cases
    capital: str  # majuscule sur la lettre suivante
    capital_word: Tuple[str, ...]  # mot en capitales
    number_separators: Dict[str, str]  # case -> séparateur gardé entre deux chiffres
    antoine: bool = False
    letter_sign: Optional[str] = None
    grade2: bool = False
    # Tables inverses, construites après coup
    cell_letters: Dict[int, str] = field(default_factory=dict)
    sequences: List[Tuple[Tuple[int, ...], str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.cell_letters = {cell(d): letter for letter, d in self.letters.items()}
        seqs = [(tuple(cell(d) for d in dots), sym) for sym, dots in self.symbols.items()]
        self.sequences = sorted(seqs, key=lambda item: -len(item[0]))  # le plus long d'abord


FRENCH = Language(
    "fr", "Français (CBFU)",
    letters={**LETTERS, "à": "12356", "â": "16", "ç": "12346", "è": "2346", "é": "123456", "ê": "126",
             "ë": "1246", "î": "146", "ï": "12456", "ô": "1456", "œ": "246", "ù": "23456", "û": "156",
             "ü": "1256"},
    symbols={",": ("2",), ";": ("23",), ":": ("25",), ".": ("256",), "?": ("26",), "!": ("235",),
             '"': ("2356",), "(": ("236",), ")": ("356",), "'": ("3",), "-": ("36",), "/": ("34",),
             "@": ("345",), "*": ("5", "35"), "°": ("5", "135"), "%": ("5", "346"), "_": ("5", "36"),
             "\\": ("5", "34"), "#": ("5", "3456"), "~": ("5", "26"), "<": ("5", "126"), ">": ("5", "345"),
             "§": ("5", "123456"), "+": ("6", "235"), "=": ("6", "2356"), "÷": ("6", "25"), "×": ("6", "35")},
    capital="46", capital_word=("46", "46"),
    number_separators={"2": ",", "256": "."},
    antoine=True,
)
ENGLISH = Language(
    "en", "Anglais (UEB, intégral)",
    letters=dict(LETTERS),
    symbols={",": ("2",), ";": ("23",), ":": ("25",), ".": ("256",), "!": ("235",), "'": ("3",), "-": ("36",),
             "?": ("236",), '"': ("356",),  # 236 : « ? » en fin de mot, guillemet ouvrant en tête (voir _english_236)
             "(": ("5", "126"), ")": ("5", "345"), "+": ("5", "235"), "=": ("5", "2356"), "*": ("5", "35"),
             "×": ("5", "236"), "÷": ("5", "34"), "@": ("4", "1"), "&": ("4", "12346"), "$": ("4", "234"),
             "€": ("4", "15"), "~": ("4", "35"), "<": ("4", "126"), ">": ("4", "345"), "^": ("4", "26"),
             "°": ("45", "245"), "§": ("45", "234"), "%": ("46", "356"), "_": ("46", "36"),
             "/": ("456", "34"), "#": ("456", "1456"), "|": ("456", "1256")},
    capital="6", capital_word=("6", "6"),
    number_separators={"2": ",", "256": "."},
    letter_sign="56",
)
ENGLISH_GRADE2 = Language(
    "en_grade2", "Anglais abrégé (UEB, contractions d'une case)",
    letters=dict(LETTERS), symbols=dict(ENGLISH.symbols),
    capital="6", capital_word=("6", "6"),
    number_separators={"2": ",", "256": "."},
    letter_sign="56", grade2=True,
)
GERMAN = Language(
    "de", "Allemand (Vollschrift)",
    letters={**LETTERS, "ä": "345", "ö": "246", "ü": "1256", "ß": "2346", "au": "16", "eu": "126", "ei": "146",
             "ch": "1456", "sch": "156", "st": "23456", "äu": "34", "ie": "346"},
    symbols={".": ("3",), ",": ("2",), ";": ("23",), ":": ("25",), "?": ("26",), "!": ("235",), "-": ("36",),
             "'": ("6",), "„": ("236",), "“": ("356",), "(": ("2356",)},  # ( et ) partagent 2356
    capital="46", capital_word=("45",),
    number_separators={"2": ",", "3": "."},
)
LANGUAGES = {lang.code: lang for lang in (FRENCH, ENGLISH, ENGLISH_GRADE2, GERMAN)}

# Grade 2 anglais : contractions d'une case (UEB)
G2_WORDSIGNS = {  # mot isolé
    "12": "but", "14": "can", "145": "do", "15": "every", "124": "from", "1245": "go", "125": "have",
    "245": "just", "13": "knowledge", "123": "like", "134": "more", "1345": "not", "1234": "people",
    "12345": "quite", "1235": "rather", "234": "so", "2345": "that", "136": "us", "1236": "very",
    "2456": "will", "1346": "it", "13456": "you", "1356": "as",
    "16": "child", "146": "shall", "1456": "this", "156": "which", "1256": "out", "34": "still",
    "23": "be", "26": "enough", "2356": "were", "236": "his", "35": "in", "356": "was",
}
G2_STRONG = {  # partout dans le mot
    "12346": "and", "123456": "for", "12356": "of", "2346": "the", "23456": "with",
    "16": "ch", "126": "gh", "146": "sh", "1456": "th", "156": "wh", "1246": "ed", "12456": "er",
    "1256": "ou", "246": "ow", "34": "st", "346": "ing", "345": "ar",
}
G2_WORD_START = {"23": "be", "25": "con", "256": "dis", "26": "en", "35": "in"}
G2_MIDDLE = {"2": "ea", "23": "bb", "25": "cc", "235": "ff", "2356": "gg", "26": "en", "35": "in"}
G2_TRAILING = {cell(d) for d in ("2", "23", "25", "256", "235", "236", "356", "3", "36")}


# ----------------------------------------------------------------------
# Lecture des entrées
# ----------------------------------------------------------------------
BRAILLE_ASCII = {
    " ": "", "!": "2346", '"': "5", "#": "3456", "$": "1246", "%": "146", "&": "12346", "'": "3", "(": "12356",
    ")": "23456", "*": "16", "+": "346", ",": "6", "-": "36", ".": "46", "/": "34", "0": "356", "1": "2",
    "2": "23", "3": "25", "4": "256", "5": "26", "6": "235", "7": "2356", "8": "236", "9": "35", ":": "156",
    ";": "56", "<": "126", "=": "123456", ">": "345", "?": "1456", "@": "4", "[": "246", "\\": "1256",
    "]": "12456", "^": "45", "_": "456", **{letter.upper(): dots for letter, dots in LETTERS.items()},
}
_DOTS_TEXT = re.compile(r"^[\s0-8\-./|;,()\[\]]+$")
_BINARY_CELL = re.compile(r"^[01]{6}$")
ROW_ORDER = (1, 4, 2, 5, 3, 6)  # binaire lu ligne par ligne


def has_unicode_braille(text: str) -> bool:
    return any(0x2800 <= ord(ch) <= 0x28FF for ch in text)


def tokens_from_unicode(text: str) -> List[Token]:
    tokens: List[Token] = []
    for ch in text:
        code = ord(ch)
        if 0x2800 <= code <= 0x28FF:
            tokens.append(code - 0x2800)
        elif ch == "\n":
            tokens.append(NEWLINE)
        elif ch in " \t\r":
            tokens.append(0)
        else:
            tokens.append(ch)
    return tokens


def _cell_groups(text: str) -> List[List[str]]:
    """Découpe une notation en points en mots, puis en cases (chaînes de chiffres)."""
    text = text.strip()
    if "(" in text or "[" in text:
        groups: List[List[str]] = [[]]
        for match in re.finditer(r"[(\[]([^)\]]*)[)\]]|(\n|\s{2,}|/|\|)", text):
            if match.group(1) is not None:
                digits = re.sub(r"[^0-8]", "", match.group(1))
                groups[-1].append(digits or "0")
            else:
                groups.append([])
        return [g for g in groups if g]
    # « / » sépare les mots s'il y a aussi des espaces simples entre cases, sinon il sépare les cases.
    single_spaces = re.search(r"(?<![\s/|])[ \t](?![\s/|])", text) is not None
    word_sep = r"\n|\||/{2,}| {2,}|\t" + (r"|\s*/\s*" if single_spaces else "")
    words = [w for w in re.split(word_sep, text) if w.strip()]
    return [[c for c in re.split(r"[\s/,;]+", w.strip()) if c] for w in words]


def tokens_from_dots(text: str) -> List[Token]:
    tokens: List[Token] = []
    for index, word in enumerate(_cell_groups(text)):
        if index:
            tokens.append(0)
        for raw in word:
            digits = raw.replace("-", "").replace(".", "")
            if not digits.isdigit() or any(ch == "9" for ch in digits):
                raise ValueError(f"Case illisible : {raw!r} (points 1 à 6, ou 1 à 8).")
            if digits != "0" and list(digits) != sorted(set(digits)):
                raise ValueError(f"Case illisible : {raw!r} (les points d'une case s'écrivent dans l'ordre, ex. 1245).")
            tokens.append(0 if set(digits) == {"0"} else cell(digits.replace("0", "")))
    return tokens


def binary_cells(text: str) -> Optional[List[str]]:
    parts = [p for p in re.split(r"[\s/,;|]+", text.strip()) if p]
    if parts and all(_BINARY_CELL.match(p) for p in parts):
        return parts
    return None


def tokens_from_binary(parts: Sequence[str], order: Sequence[int]) -> List[Token]:
    tokens: List[Token] = []
    for bits in parts:
        mask = 0
        for bit, dot in zip(bits, order):
            if bit == "1":
                mask |= 1 << (dot - 1)
        tokens.append(mask)
    return tokens


def tokens_from_braille_ascii(text: str) -> List[Token]:
    tokens: List[Token] = []
    for ch in text:
        if ch == "\n":
            tokens.append(NEWLINE)
        elif ch.upper() in BRAILLE_ASCII:
            tokens.append(cell(BRAILLE_ASCII[ch.upper()]))
        else:
            tokens.append(ch)
    return tokens


# ----------------------------------------------------------------------
# Décodage
# ----------------------------------------------------------------------
@dataclass
class Decoded:
    text: str
    unknown: int
    cells: int


def _digit(mask: int, mode: str) -> Optional[str]:
    if mode == "antoine":
        dots = dots_of(mask)
        return str(ANTOINE_DIGITS.index(dots)) if dots in ANTOINE_DIGITS else None
    for digit, letter in enumerate(DIGIT_LETTERS):
        if mask == cell(LETTERS[letter]):
            return str(digit)
    return None


def _word_bounds(tokens: Sequence[Token]) -> List[Tuple[int, int]]:
    """Pour chaque position, (début, fin exclue) du mot de cases qui la contient."""
    bounds: List[Tuple[int, int]] = [(0, 0)] * len(tokens)
    start = 0
    for i in range(len(tokens) + 1):
        if i == len(tokens) or not isinstance(tokens[i], int) or tokens[i] <= 0:
            for j in range(start, i):
                bounds[j] = (start, i)
            start = i + 1
    return bounds


def decode(tokens: Sequence[Token], lang: Language) -> Decoded:
    out: List[str] = []
    unknown = cells = 0
    number: Optional[str] = None
    caps_one = caps_word = caps_passage = False
    paren_open = False
    letter_next = False
    bounds = _word_bounds(tokens) if lang.grade2 else []
    capital, letter_sign = cell(lang.capital), cell(lang.letter_sign) if lang.letter_sign else None
    capital_word = tuple(cell(d) for d in lang.capital_word)

    def emit(text: str, letter: bool = False) -> None:
        nonlocal caps_one
        if letter and (caps_word or caps_passage):
            text = text.upper()
        elif letter and caps_one:
            text = text[:1].upper() + text[1:]
            caps_one = False
        out.append(text)

    i, n = 0, len(tokens)
    while i < n:
        token = tokens[i]
        if not isinstance(token, int):
            out.append(token)
            number = None
            i += 1
            continue
        if token <= 0:
            out.append("\n" if token == NEWLINE else " ")
            number, caps_one, caps_word = None, False, False
            i += 1
            continue
        cells += 1
        nxt = tokens[i + 1] if i + 1 < n and isinstance(tokens[i + 1], int) else None

        if number:
            digit = _digit(token, number)
            if digit is not None:
                out.append(digit)
                i += 1
                continue
            separator = lang.number_separators.get(dots_of(token))
            if separator and nxt is not None and nxt > 0 and _digit(nxt, number) is not None:
                out.append(separator)
                i += 1
                continue
            number = None
            if token == letter_sign:
                letter_next = True
                i += 1
                continue

        # Symboles de plusieurs cases (le plus long d'abord) : avant les indicateurs qui partagent leur préfixe.
        matched = False
        for seq, symbol in lang.sequences:
            if len(seq) > 1 and tuple(tokens[i:i + len(seq)]) == seq:
                out.append(symbol)
                cells += len(seq) - 1
                i += len(seq)
                matched = True
                break
        if matched:
            continue

        if token == NUMBER_SIGN:
            number = "braille"
            i += 1
            continue
        if lang.antoine and token == cell("6") and nxt is not None and _digit(nxt, "antoine") is not None:
            number = "antoine"
            i += 1
            continue
        if lang.code in ("en", "en_grade2") and token == capital:
            run = 1
            while i + run < n and tokens[i + run] == capital and run < 3:
                run += 1
            if run == 1 and nxt == cell("3"):
                caps_passage = False
                i += 2
                continue
            if run == 3:
                caps_passage = True
            elif run == 2:
                caps_word = True
            else:
                caps_one = True
            cells += run - 1
            i += run
            continue
        if lang.code not in ("en", "en_grade2"):
            if capital_word and tuple(tokens[i:i + len(capital_word)]) == capital_word:
                caps_word = True
                cells += len(capital_word) - 1
                i += len(capital_word)
                continue
            if token == capital:
                caps_one = True
                i += 1
                continue
        if token == letter_sign:
            letter_next = True
            i += 1
            continue

        if lang.grade2 and not letter_next:
            word = _grade2(tokens, i, bounds[i])
            if word is not None:
                emit(word, letter=True)
                i += 1
                continue
        letter_next = False

        if token in lang.cell_letters:
            emit(lang.cell_letters[token], letter=True)
        elif lang.code in ("en", "en_grade2") and token == cell("236"):
            start = bounds[i][0] if bounds else _word_start(tokens, i)
            opening = i == start and nxt is not None and nxt > 0
            out.append('"' if opening else "?")
        elif lang.code == "de" and token == cell("2356"):
            out.append(")" if paren_open else "(")
            paren_open = not paren_open
        else:
            symbol = next((sym for seq, sym in lang.sequences if seq == (token,)), None)
            if symbol is None:
                out.append(f"[{dots_of(token)}]")
                unknown += 1
            else:
                out.append(symbol)
        i += 1
    return Decoded("".join(out), unknown, cells)


def _word_start(tokens: Sequence[Token], i: int) -> int:
    while i > 0 and isinstance(tokens[i - 1], int) and tokens[i - 1] > 0:
        i -= 1
    return i


def _grade2(tokens: Sequence[Token], i: int, bounds: Tuple[int, int]) -> Optional[str]:
    """Contraction d'une case selon sa place dans le mot, ou None pour la lecture lettre à lettre."""
    start, end = bounds
    # Cœur du mot : sans les majuscules en tête ni la ponctuation en queue.
    core_start = start
    while core_start < end - 1 and tokens[core_start] == cell("6"):
        core_start += 1
    core_end = end
    while core_end - 1 > core_start and tokens[core_end - 1] in G2_TRAILING:
        core_end -= 1
    if not core_start <= i < core_end:
        return None
    dots = dots_of(int(tokens[i]))
    if core_end - core_start == 1 and dots in G2_WORDSIGNS:
        return G2_WORDSIGNS[dots]
    if dots in G2_STRONG:
        return G2_STRONG[dots]
    if i == core_start and core_end - core_start > 1 and dots in G2_WORD_START:
        return G2_WORD_START[dots]
    if core_start < i < core_end and dots in G2_MIDDLE and (i < core_end - 1 or dots in ("26", "35")):
        return G2_MIDDLE[dots]
    return None


# ----------------------------------------------------------------------
# Encodage
# ----------------------------------------------------------------------
def encode(text: str, lang: Language, antoine: bool = False) -> Tuple[List[Token], List[str]]:
    """Texte -> cases. Renvoie les cases et les caractères ignorés."""
    cells_out: List[Token] = []
    skipped: List[str] = []
    reverse_symbols = {sym: seq for sym, seq in lang.symbols.items()}
    groups = sorted((k for k in lang.letters if len(k) > 1), key=len, reverse=True)
    i, n = 0, len(text)
    in_number = False
    while i < n:
        ch = text[i]
        if ch.isspace():
            cells_out.append(NEWLINE if ch == "\n" else 0)
            in_number = False
            i += 1
            continue
        if ch.isdigit():
            if not in_number:
                cells_out.append(cell("6") if antoine else NUMBER_SIGN)
                in_number = True
            digit = int(ch)
            cells_out.append(cell(ANTOINE_DIGITS[digit] if antoine else LETTERS[DIGIT_LETTERS[digit]]))
            i += 1
            continue
        if in_number and ch in ",." and i + 1 < n and text[i + 1].isdigit():
            sep = next((d for d, s in lang.number_separators.items() if s == ch), None)
            if sep:
                cells_out.append(cell(sep))
                i += 1
                continue
        was_number, in_number = in_number, False

        lower = ch.lower()
        group = next((g for g in groups if text[i:i + len(g)].lower() == g), None)
        if group or lower in lang.letters or _strip(lower) in lang.letters:
            unit = group or (lower if lower in lang.letters else _strip(lower))
            span = len(group) if group else 1
            if ch.isupper():
                word = re.match(r"\w+", text[i:])
                whole = word is not None and len(word.group(0)) > 1 and word.group(0).isupper()
                starts_word = i == 0 or not text[i - 1].isalpha()
                if whole and starts_word:
                    cells_out.extend(cell(d) for d in lang.capital_word)
                elif not whole:
                    cells_out.append(cell(lang.capital))
            if was_number and lang.letter_sign and unit in DIGIT_LETTERS:
                cells_out.append(cell(lang.letter_sign))
            cells_out.append(cell(lang.letters[unit]))
            i += span
            continue
        symbol = ch
        if lang.code in ("en", "en_grade2") and ch == '"':
            opening = i == 0 or text[i - 1].isspace()
            symbol = "?" if opening else '"'  # 236 ouvre, 356 ferme
        if symbol in reverse_symbols:
            cells_out.extend(cell(d) for d in reverse_symbols[symbol])
        elif lang.code == "de" and ch == ")":
            cells_out.append(cell("2356"))
        else:
            skipped.append(ch)
        i += 1
    return cells_out, skipped


def _strip(ch: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))


def render_unicode(tokens: Sequence[Token]) -> str:
    return "".join("\n" if t == NEWLINE else unicode_of(t) if isinstance(t, int) else t for t in tokens)


def render_dots(tokens: Sequence[Token]) -> str:
    words: List[List[str]] = [[]]
    for t in tokens:
        if isinstance(t, int) and t <= 0:
            words.append([])
        else:
            words[-1].append(dots_of(t) if isinstance(t, int) else t)
    return " / ".join(" ".join(w) for w in words if w)


# ----------------------------------------------------------------------
# Plugin
# ----------------------------------------------------------------------
@dataclass
class Reading:
    tokens: List[Token]
    input_format: str
    mirrored: bool = False
    bit_order: Optional[str] = None


FORMAT_LABELS = {
    "unicode": "caractères Braille Unicode",
    "dots": "numéros de points",
    "binary": "binaire sur 6 bits",
    "braille_ascii": "Braille ASCII",
}


class BraillePlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "braille"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "")
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        language = str(inputs.get("language", "auto") or "auto").lower()
        if language != "auto" and language not in LANGUAGES:
            return self._error_response(f"Langue inconnue : {language} (auto, fr, en, en_grade2, de).", start)
        context = inputs.get("context") if isinstance(inputs.get("context"), dict) else {}
        try:
            if mode == "encode":
                return self._encode(text, language, inputs, start)
            if mode != "decode":
                return self._error_response(f"Mode '{mode}' non pris en charge.", start)
            return self._decode(text, language, inputs, context, start)
        except ValueError as exc:
            return self._error_response(str(exc), start)

    # ------------------------------------------------------------------
    def _readings(self, text: str, inputs: Dict[str, Any]) -> List[Reading]:
        fmt = str(inputs.get("input_format", "auto") or "auto").lower()
        if fmt not in ("auto", *FORMAT_LABELS):
            raise ValueError(f"Forme d'entrée inconnue : {fmt}.")
        if fmt == "braille_ascii":
            return [Reading(tokens_from_braille_ascii(text), fmt)]
        if fmt == "unicode" or (fmt == "auto" and has_unicode_braille(text)):
            if not has_unicode_braille(text):
                raise ValueError("Aucun caractère Braille Unicode (⠁⠃⠉…) dans le texte.")
            return [Reading(tokens_from_unicode(text), "unicode")]
        parts = binary_cells(text)
        if fmt == "binary" or (fmt == "auto" and parts):
            if not parts:
                raise ValueError("Binaire attendu : des groupes de 6 chiffres 0 ou 1.")
            order = str(inputs.get("bit_order", "auto") or "auto").lower()
            orders = {"dots": (1, 2, 3, 4, 5, 6), "rows": ROW_ORDER}
            chosen = orders if order == "auto" else {order: orders[order]}
            return [Reading(tokens_from_binary(parts, o), "binary", bit_order=name) for name, o in chosen.items()]
        if fmt == "dots" or (fmt == "auto" and _DOTS_TEXT.match(text) and re.search(r"[1-8]", text)):
            return [Reading(tokens_from_dots(text), "dots")]
        raise ValueError(
            "Aucun Braille reconnu : caractères ⠁⠃⠉, numéros de points (« 1245 15 135 ») ou binaire "
            "(« 110110 »). Pour du Braille ASCII (.brf), choisissez cette forme d'entrée."
        )

    def _decode(self, text: str, language: str, inputs: Dict[str, Any], context: Dict[str, Any],
                start: float) -> Dict[str, Any]:
        readings = self._readings(text, inputs)
        mirror_mode = str(inputs.get("mirror", "no") or "no").lower()
        if mirror_mode not in ("auto", "no", "yes"):
            raise ValueError(f"Option miroir inconnue : {mirror_mode} (auto, no, yes).")
        variants: List[Reading] = []
        for reading in readings:
            if mirror_mode in ("auto", "no"):
                variants.append(reading)
            if mirror_mode in ("auto", "yes"):
                flipped = [mirror(t) if isinstance(t, int) and t > 0 else t for t in reading.tokens]
                variants.append(Reading(flipped, reading.input_format, True, reading.bit_order))
        languages = list(LANGUAGES.values()) if language == "auto" else [LANGUAGES[language]]

        seen: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        for variant in variants:
            if not any(isinstance(t, int) and t > 0 for t in variant.tokens):
                continue
            for lang in languages:
                decoded = decode(variant.tokens, lang)
                output = decoded.text.strip()
                if not output or output in seen:
                    continue
                known = 1 - decoded.unknown / max(1, decoded.cells)
                score = self._score_full(output, context=context, default=0.5) * known
                if variant.mirrored:
                    score *= MIRROR_PENALTY
                params = {"mode": "decode", "language": lang.code, "input_format": variant.input_format,
                          "mirror": "yes" if variant.mirrored else "no"}
                if variant.bit_order:
                    params["bit_order"] = variant.bit_order
                metadata = {
                    "language": lang.label,
                    "input_format": FORMAT_LABELS[variant.input_format],
                    "mirrored": variant.mirrored,
                    "unknown_cells": decoded.unknown,
                    "cells": render_dots(variant.tokens),
                }
                if variant.bit_order:
                    metadata["bit_order"] = "points 1 à 6" if variant.bit_order == "dots" else "ligne par ligne (1 4 2 5 3 6)"
                if variant.mirrored:
                    metadata["note"] = "lu en miroir (colonnes gauche et droite échangées, Braille vu du dos)"
                seen[output] = (score, {"text": output, "params": params, "metadata": metadata})
        if not seen:
            raise ValueError("Aucune case Braille à décoder.")
        ranked = sorted(seen.values(), key=lambda item: item[0], reverse=True)[:MAX_RESULTS]
        results = [
            self._make_result(item["text"], round(score, 4), item["params"], item["metadata"],
                              result_id=f"result_{index + 1}")
            for index, (score, item) in enumerate(ranked)
        ]
        best = ranked[0][1]
        summary = f"Braille {best['metadata']['language'].split(' (')[0].lower()}"
        if best["metadata"]["mirrored"]:
            summary += " lu en miroir"
        return self._ok_response(results, f"{summary} : {best['text'][:60]}", start)

    def _encode(self, text: str, language: str, inputs: Dict[str, Any], start: float) -> Dict[str, Any]:
        lang = LANGUAGES["fr" if language == "auto" else language]
        if lang.grade2:
            raise ValueError("L'encodage en anglais abrégé n'est pas pris en charge : choisissez l'anglais intégral.")
        antoine = lang.antoine and str(inputs.get("number_system", "louis_braille") or "") == "antoine"
        tokens, skipped = encode(text, lang, antoine)
        if not any(isinstance(t, int) and t > 0 for t in tokens):
            raise ValueError("Rien à encoder en Braille.")
        params = {"mode": "encode", "language": lang.code}
        metadata: Dict[str, Any] = {"language": lang.label}
        if lang.antoine:
            metadata["number_system"] = "Antoine (6 puis â à œ)" if antoine else "Louis Braille (3456 puis a à j)"
        if skipped:
            metadata["skipped"] = "".join(dict.fromkeys(skipped))
        results = [
            self._make_result(render_unicode(tokens), 1.0, dict(params, output="unicode"),
                              dict(metadata, format="caractères Unicode"), result_id="result_unicode"),
            self._make_result(render_dots(tokens), 1.0, dict(params, output="dots"),
                              dict(metadata, format="numéros de points (« / » entre les mots)"), result_id="result_dots"),
        ]
        summary = f"Encodé en Braille ({lang.label})"
        if skipped:
            summary += f" ; ignorés : {metadata['skipped']}"
        return self._ok_response(results, summary, start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return BraillePlugin().execute(inputs)
