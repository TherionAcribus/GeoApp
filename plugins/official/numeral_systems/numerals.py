"""Numérations du monde écrites en Unicode : lecture et écriture.

Familles :

- **positionnelles** : les chiffres 0-9 de toutes les écritures (catégorie
  Unicode Nd : devanagari, arabe, persan, bengali, thaï, tibétain…), les
  chiffres de Suzhou et les baguettes à calculer ;
- **multiplicatives** : chinois et japonais (一 二 三 十 百 千 万 億 兆, chiffres
  financiers 壹 貳 參…), coréen sino-coréen (일 이 삼 십 백 천 만), tamoul
  traditionnel (௧ ௨ ௰ ௱ ௲), éthiopien (፩ ፲ ፻ ፼) ;
- **additives** : hiéroglyphes égyptiens (signes de base répétés), nombres
  égéens (linéaire B) et attiques (valeurs de la base Unicode) ;
- **alphabétiques** : grec (keraia ʹ, ͵ des milliers), hébreu (geresh ׳,
  gershayim ״), arménien, cyrillique (titlo ҃, ҂ des milliers).
"""

from __future__ import annotations

import unicodedata
from typing import Callable, Dict, List, Optional, Sequence, Tuple

# ----------------------------------------------------------------------
# Chiffres positionnels (catégorie Nd)
# ----------------------------------------------------------------------
DIGIT_SCRIPTS: Dict[str, Tuple[str, int]] = {
    "devanagari": ("devanagari (hindi)", 0x0966), "arabic": ("arabe (indo-arabe)", 0x0660),
    "persian": ("persan / ourdou", 0x06F0), "bengali": ("bengali", 0x09E6), "gurmukhi": ("gurmukhi", 0x0A66),
    "gujarati": ("gujarati", 0x0AE6), "oriya": ("oriya", 0x0B66), "tamil": ("tamoul", 0x0BE6),
    "telugu": ("télougou", 0x0C66), "kannada": ("kannada", 0x0CE6), "malayalam": ("malayalam", 0x0D66),
    "thai": ("thaï", 0x0E50), "lao": ("lao", 0x0ED0), "tibetan": ("tibétain", 0x0F20),
    "myanmar": ("birman", 0x1040), "khmer": ("khmer", 0x17E0), "mongolian": ("mongol", 0x1810),
    "nko": ("n'ko", 0x07C0), "fullwidth": ("pleine chasse", 0xFF10),
}


def is_digit_char(char: str) -> bool:
    return unicodedata.category(char) == "Nd" and not char.isascii()


def digit_value(char: str) -> int:
    return unicodedata.digit(char)


def encode_digits(number, script: str) -> str:
    """``number`` : entier ou chaîne de chiffres (les zéros de tête sont gardés)."""
    base = DIGIT_SCRIPTS[script][1]
    return "".join(chr(base + int(d)) for d in str(number))


# ----------------------------------------------------------------------
# Multiplicatifs : chinois, japonais, coréen, tamoul, éthiopien
# ----------------------------------------------------------------------
CJK_DIGITS = {
    "〇": 0, "零": 0, "一": 1, "壹": 1, "壱": 1, "二": 2, "两": 2, "兩": 2, "贰": 2, "貳": 2, "弐": 2,
    "三": 3, "叁": 3, "參": 3, "参": 3, "四": 4, "肆": 4, "五": 5, "伍": 5, "六": 6, "陆": 6, "陸": 6,
    "七": 7, "柒": 7, "八": 8, "捌": 8, "九": 9, "玖": 9,
}
CJK_SMALL = {"十": 10, "拾": 10, "百": 100, "佰": 100, "千": 1000, "仟": 1000}
CJK_LARGE = {"万": 10 ** 4, "萬": 10 ** 4, "億": 10 ** 8, "亿": 10 ** 8, "兆": 10 ** 12}
CJK_SPECIAL = {"廿": 20, "卅": 30, "卌": 40}
KOREAN_DIGITS = {"영": 0, "공": 0, "일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}
KOREAN_SMALL = {"십": 10, "백": 100, "천": 1000}
KOREAN_LARGE = {"만": 10 ** 4, "억": 10 ** 8, "조": 10 ** 12}
TAMIL_DIGITS = {chr(0x0BE6 + d): d for d in range(10)}
TAMIL_SMALL = {"௰": 10, "௱": 100}
TAMIL_LARGE = {"௲": 1000}
ETHIOPIC_DIGITS = {chr(0x1369 + i): i + 1 for i in range(9)}
ETHIOPIC_DIGITS.update({chr(0x1372 + i): 10 * (i + 1) for i in range(9)})
ETHIOPIC_SMALL = {"፻": 100}
ETHIOPIC_LARGE = {"፼": 10 ** 4}


def parse_multiplicative(text: str, digits: Dict[str, int], small: Dict[str, int], large: Dict[str, int],
                         add_digits: bool = False, specials: Optional[Dict[str, int]] = None) -> int:
    """Chiffres et multiplicateurs (二千零二十四 = 2024). Sans multiplicateur : lecture positionnelle."""
    specials = specials or {}
    if not any(c in small or c in large or c in specials for c in text) and not add_digits:
        return int("".join(str(digits[c]) for c in text))
    total = section = number = 0
    for char in text:
        if char in digits:
            number = number + digits[char] if add_digits else digits[char]
        elif char in specials:
            section += specials[char]  # 廿三 = 20 + 3
        elif char in small:
            section += (number or 1) * small[char]
            number = 0
        elif char in large:
            section += number
            total += (section or 1) * large[char]
            section = number = 0
    return total + section + number


def _ethiopic_group(text: str) -> int:
    """Groupe < 10 000 : [dizaines+unités] ፻ [dizaines+unités]."""
    hundreds, number = 0, 0
    for char in text:
        if char == "፻":
            hundreds += (number or 1) * 100
            number = 0
        else:
            number += ETHIOPIC_DIGITS[char]
    return hundreds + number


def parse_ethiopic(text: str) -> int:
    """Somme des groupes, chacun multiplié par 10 000 autant de fois qu'il est suivi de ፼ (፻፳፫፼ = 1 230 000)."""
    total, segment, i = 0, "", 0
    while i < len(text):
        if text[i] == "፼":
            run = 0
            while i < len(text) and text[i] == "፼":
                run += 1
                i += 1
            total += (_ethiopic_group(segment) if segment else 1) * 10000 ** run
            segment = ""
        else:
            segment += text[i]
            i += 1
    return total + (_ethiopic_group(segment) if segment else 0)


def encode_cjk(number: int, style: str = "chinese") -> str:
    if number == 0:
        return "零" if style != "japanese" else "〇"
    digits = {"chinese": "零一二三四五六七八九", "financial": "零壹贰叁肆伍陆柒捌玖",
              "japanese": "〇一二三四五六七八九", "korean": "영일이삼사오육칠팔구"}[style]
    units = {"chinese": "十百千", "financial": "拾佰仟", "japanese": "十百千", "korean": "십백천"}[style]
    big = {"chinese": "万亿兆", "financial": "万亿兆", "japanese": "万億兆", "korean": "만억조"}[style]
    zero_word = "" if style in {"japanese", "korean"} else digits[0]

    def four(value: int, leading: bool) -> str:
        out, pending_zero = [], False
        for power, unit in ((3, units[2]), (2, units[1]), (1, units[0]), (0, "")):
            d = value // 10 ** power % 10
            if d == 0:
                if out or not leading:
                    pending_zero = True
                continue
            if pending_zero and (out or not leading):
                out.append(zero_word)
            pending_zero = False
            omit_one = d == 1 and power >= 1 and (style in {"japanese", "korean"} or (power == 1 and leading and not out))
            out.append(("" if omit_one else digits[d]) + unit)
        return "".join(out)

    groups = []
    while number:
        groups.append(number % 10000)
        number //= 10000
    out = []
    for index in range(len(groups) - 1, -1, -1):
        group = groups[index]
        if group == 0:
            continue
        leading = not out
        if not leading and group < 1000:
            out.append(zero_word)
        text = four(group, leading)
        if style == "korean" and group == 1 and index == 1:
            text = ""  # 10 000 = 만 (pas 일만)
        out.append(text + (big[index - 1] if index else ""))
    return "".join(out)


def encode_tamil(number: int) -> str:
    if not 0 < number < 10 ** 6:
        raise ValueError("Tamoul traditionnel : 1 à 999 999.")
    digit = lambda d: chr(0x0BE6 + d)  # noqa: E731
    thousands, rest = divmod(number, 1000)
    out = ""
    if thousands:
        out += ("" if thousands == 1 else encode_tamil(thousands)) + "௲"
    hundreds, rest = divmod(rest, 100)
    if hundreds:
        out += ("" if hundreds == 1 else digit(hundreds)) + "௱"
    tens, units = divmod(rest, 10)
    if tens:
        out += ("" if tens == 1 else digit(tens)) + "௰"
    if units:
        out += digit(units)
    return out


def encode_ethiopic(number: int) -> str:
    if number <= 0:
        raise ValueError("Éthiopien : nombres à partir de 1.")

    def pair(value: int) -> str:
        tens, units = divmod(value, 10)
        return (chr(0x1372 + tens - 1) if tens else "") + (chr(0x1369 + units - 1) if units else "")

    groups = []
    while number:
        groups.append(number % 10000)
        number //= 10000
    out = []
    for power in range(len(groups) - 1, -1, -1):
        group = groups[power]
        if not group:
            continue
        hundreds, rest = divmod(group, 100)
        text = ("" if hundreds == 1 else pair(hundreds)) + "፻" if hundreds else ""
        text += pair(rest)
        if group == 1 and power:
            text = ""  # ፼ seul = 10 000
        out.append(text + "፼" * power)
    return "".join(out)


# ----------------------------------------------------------------------
# Additifs : égyptien (signes de base), égéen, attique
# ----------------------------------------------------------------------
EGYPTIAN = {"\U000133FA": 1, "\U00013386": 10, "\U00013362": 100, "\U000131BC": 1000,
            "\U000130AD": 10000, "\U00013190": 100000, "\U00013068": 1000000}


def is_aegean(char: str) -> bool:
    return 0x10107 <= ord(char) <= 0x10133


def is_attic(char: str) -> bool:
    return 0x10140 <= ord(char) <= 0x1018E


def additive_value(text: str) -> float:
    return sum(EGYPTIAN.get(c) or unicodedata.numeric(c) for c in text)


def encode_egyptian(number: int) -> str:
    if not 0 < number < 10 ** 7:
        raise ValueError("Égyptien : 1 à 9 999 999.")
    out = []
    for char, value in sorted(EGYPTIAN.items(), key=lambda item: -item[1]):
        count, number = divmod(number, value)
        out.append(char * count)
    return "".join(out)


def encode_aegean(number: int) -> str:
    if not 0 < number < 100000:
        raise ValueError("Égéen : 1 à 99 999.")
    out = []
    for power, start in ((4, 0x1012B), (3, 0x10122), (2, 0x10119), (1, 0x10110), (0, 0x10107)):
        d = number // 10 ** power % 10
        if d:
            out.append(chr(start + d - 1))
    return "".join(out)


# ----------------------------------------------------------------------
# Positionnels particuliers : Suzhou, baguettes
# ----------------------------------------------------------------------
SUZHOU = {chr(0x3021 + i): i + 1 for i in range(9)}
SUZHOU_TENS = {"〸": 10, "〹": 20, "〺": 30}


def is_rod(char: str) -> bool:
    return 0x1D360 <= ord(char) <= 0x1D378


def parse_positional(text: str, digit_of: Callable[[str], int]) -> int:
    return int("".join(str(digit_of(c)) for c in text))


def rod_digit(char: str) -> int:
    if char == "〇":
        return 0
    value = int(unicodedata.numeric(char))
    return value if value < 10 else value // 10


def encode_rods(number) -> str:
    out = []
    digits = str(number)  # entier ou chaîne de chiffres
    for position, d in enumerate(reversed(digits)):
        d = int(d)
        if d == 0:
            out.append("〇")
        elif position % 2 == 0:
            out.append(chr(0x1D360 + d - 1))  # unités, centaines… : forme verticale
        else:
            out.append(chr(0x1D369 + d - 1))  # dizaines, milliers… : forme horizontale
    return "".join(reversed(out))


def encode_suzhou(number) -> str:
    return "".join("〇" if d == "0" else chr(0x3020 + int(d)) for d in str(number))


# ----------------------------------------------------------------------
# Alphabétiques : grec, hébreu, arménien, cyrillique
# ----------------------------------------------------------------------
GREEK = dict(zip("αβγδεζηθ", (1, 2, 3, 4, 5, 7, 8, 9)))
GREEK.update({"ϛ": 6, "ϝ": 6, "ς": 6})
GREEK.update(dict(zip("ικλμνξοπ", (10, 20, 30, 40, 50, 60, 70, 80))))
GREEK.update({"ϟ": 90, "ϙ": 90})
GREEK.update(dict(zip("ρστυφχψω", (100, 200, 300, 400, 500, 600, 700, 800))))
GREEK.update({"ϡ": 900, "ͳ": 900})
GREEK_KERAIA = {"ʹ", "ʹ", "'", "′", "´"}
GREEK_THOUSANDS = {"͵", ","}

HEBREW = dict(zip("אבגדהוזחטיכלמנסעפצקרשת",
                  (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 200, 300, 400)))
HEBREW_FINALS = {"ך": 20, "ם": 40, "ן": 50, "ף": 80, "ץ": 90}
HEBREW_FINALS_HIGH = {"ך": 500, "ם": 600, "ן": 700, "ף": 800, "ץ": 900}
GERESH = {"׳", "'", "’"}
GERSHAYIM = {"״", '"', "”"}

ARMENIAN = {}
for _value, _char in zip(
    (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 200, 300, 400, 500, 600, 700, 800, 900,
     1000, 2000, 3000, 4000, 5000, 6000, 7000, 8000, 9000),
    "ԱԲԳԴԵԶԷԸԹԺԻԼԽԾԿՀՁՂՃՄՅՆՇՈՉՊՋՌՍՎՏՐՑՒՓՔ",
):
    ARMENIAN[_char] = _value
    ARMENIAN[_char.lower()] = _value

CYRILLIC = {
    "а": 1, "в": 2, "г": 3, "д": 4, "є": 5, "е": 5, "ѕ": 6, "з": 7, "и": 8, "ѳ": 9,
    "і": 10, "к": 20, "л": 30, "м": 40, "н": 50, "ѯ": 60, "о": 70, "ѻ": 70, "п": 80, "ч": 90, "ҁ": 90,
    "р": 100, "с": 200, "т": 300, "у": 400, "ѵ": 400, "ꙋ": 400, "ф": 500, "х": 600, "ѱ": 700,
    "ѡ": 800, "ѿ": 800, "ц": 900,
}
CYRILLIC_MARKS = {"҃", "҂"}


def parse_greek(text: str) -> int:
    letters = [c for c in text.lower() if c not in GREEK_KERAIA]
    total, multiplier = 0, 1
    i = 0
    while i < len(letters):
        char = letters[i]
        if char in GREEK_THOUSANDS:
            multiplier = 1000
            i += 1
            continue
        if char == "σ" and i + 1 < len(letters) and letters[i + 1] == "τ":
            total += 6 * multiplier  # « ΣΤʹ » : 6 écrit avec sigma et tau
            i += 2
        else:
            total += GREEK[char] * multiplier
            i += 1
        multiplier = 1
    return total


def parse_hebrew(text: str, high_finals: bool = False) -> int:
    finals = HEBREW_FINALS_HIGH if high_finals else HEBREW_FINALS
    marks = GERESH | GERSHAYIM
    letters = [(c, text[i + 1] if i + 1 < len(text) else "") for i, c in enumerate(text) if c not in marks]
    total = group = 0
    for index, (char, following) in enumerate(letters):
        group += HEBREW.get(char) or finals[char]
        if following in GERESH and index < len(letters) - 1:
            total += group * 1000  # ה׳תשפ״ד : les lettres avant le geresh comptent en milliers
            group = 0
    return total + group


def parse_armenian(text: str) -> int:
    return sum(ARMENIAN[c] for c in text if c in ARMENIAN)


def parse_cyrillic(text: str) -> int:
    total, multiplier = 0, 1
    for char in text.lower():
        if char == "҂":
            multiplier = 1000
            continue
        if char == "҃":
            continue
        total += CYRILLIC[char] * multiplier
        multiplier = 1
    return total


def _alphabetic(number: int, table: Sequence[Tuple[int, str]]) -> str:
    out = []
    for value, char in table:
        while number >= value:
            out.append(char)
            number -= value
    return "".join(out)


def encode_greek(number: int) -> str:
    if not 0 < number < 10000:
        raise ValueError("Grec : 1 à 9 999.")
    units = [(900, "ϡ"), (800, "ω"), (700, "ψ"), (600, "χ"), (500, "φ"), (400, "υ"), (300, "τ"), (200, "σ"),
             (100, "ρ"), (90, "ϟ"), (80, "π"), (70, "ο"), (60, "ξ"), (50, "ν"), (40, "μ"), (30, "λ"), (20, "κ"),
             (10, "ι"), (9, "θ"), (8, "η"), (7, "ζ"), (6, "ϛ"), (5, "ε"), (4, "δ"), (3, "γ"), (2, "β"), (1, "α")]
    thousands, rest = divmod(number, 1000)
    return ("͵" + _alphabetic(thousands, units) if thousands else "") + _alphabetic(rest, units) + "ʹ"


def encode_hebrew(number: int) -> str:
    if not 0 < number < 10 ** 6:
        raise ValueError("Hébreu : 1 à 999 999.")
    table = [(400, "ת"), (300, "ש"), (200, "ר"), (100, "ק"), (90, "צ"), (80, "פ"), (70, "ע"), (60, "ס"),
             (50, "נ"), (40, "מ"), (30, "ל"), (20, "כ"), (10, "י"), (9, "ט"), (8, "ח"), (7, "ז"), (6, "ו"),
             (5, "ה"), (4, "ד"), (3, "ג"), (2, "ב"), (1, "א")]

    def below_thousand(value: int) -> str:
        hundreds, rest = (value // 100) * 100, value % 100
        letters = _alphabetic(hundreds, table)
        if rest in (15, 16):
            letters += "טו" if rest == 15 else "טז"  # on évite d'écrire le nom divin
        else:
            letters += _alphabetic(rest, table)
        return letters

    thousands, rest = divmod(number, 1000)
    prefix = below_thousand(thousands) + "׳" if thousands else ""
    body = below_thousand(rest)
    if len(body) == 1:
        body += "׳"
    elif body:
        body = body[:-1] + "״" + body[-1]
    return prefix + body


def encode_armenian(number: int) -> str:
    if not 0 < number < 10000:
        raise ValueError("Arménien : 1 à 9 999.")
    reverse = sorted(((v, c) for c, v in ARMENIAN.items() if c.isupper()), reverse=True)
    out = []
    for power in (1000, 100, 10, 1):
        d = number // power % 10
        if d:
            out.append(dict((v, c) for v, c in reverse)[d * power])
    return "".join(out)


def encode_cyrillic(number: int) -> str:
    if not 0 < number < 10 ** 6:
        raise ValueError("Cyrillique : 1 à 999 999.")
    by_value = {}
    for char, value in CYRILLIC.items():
        by_value.setdefault(value, char)
    by_value.update({5: "є", 70: "о", 90: "ч", 400: "у", 800: "ѡ"})

    def below_thousand(value: int) -> str:
        hundreds, tens, units = value // 100, value // 10 % 10, value % 10
        out = by_value[hundreds * 100] if hundreds else ""
        if tens == 1 and units:
            out += by_value[units] + "і"  # 11-19 : l'unité d'abord
        else:
            out += (by_value[tens * 10] if tens else "") + (by_value[units] if units else "")
        return out

    thousands, rest = divmod(number, 1000)
    letters = ("".join("҂" + c for c in below_thousand(thousands)) if thousands else "") + below_thousand(rest)
    first_letter = next(i for i, c in enumerate(letters) if c != "҂")
    return letters[:first_letter + 1] + "҃" + letters[first_letter + 1:]  # titlo sur la 1re lettre


__all__ = [name for name in dir() if not name.startswith("_")]
