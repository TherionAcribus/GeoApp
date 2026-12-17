"""Calendriers du plugin julian_day : conversions avec le numéro de jour julien (JDN).

Tout passe par le JDN (entier, un par jour civil). Sources des algorithmes :

- julien / grégorien : formules entières de Richards (division plancher) ;
- hébreu, copte, éthiopien, musulman arithmétique : Reingold & Dershowitz,
  *Calendrical Calculations* ;
- persan (hégire solaire, calendrier officiel iranien) : algorithme de
  Borkowski repris par jalaali-js, conforme au calendrier astronomique de
  1800 à 2256 ;
- républicain : dates historiques du 1er vendémiaire des ans I à XV (années
  sextiles III, VII et XI fixées par l'équinoxe), puis règle de Romme ;
- maya : compte long, corrélation GMT (13.0.0.0.0 = JDN 584283, 21 décembre 2012) ;
- zoroastrien : ère de Yazdegard (1er farvardin 1 Y.Z. = JDN 1952063), années de
  365 jours, jours gathas après Aban jusqu'en 375 Y.Z. puis en fin d'année
  (comput Qadimi, celui de GC Wizard) ;
- Potrzebie (Knuth, MAD) : jours comptés depuis le 1er octobre 1952, années de
  10 mois de 10 jours, à rebours avant cette date (B.M.) comme GC Wizard. Le
  sens date Potrzebie -> jour est l'inverse exact (celui de GC Wizard décale
  de 10 jours).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Dict, List, Optional, Sequence, Tuple


# ----------------------------------------------------------------------
# Julien et grégorien
# ----------------------------------------------------------------------
def jdn_from_date(year: int, month: int, day: int, calendar: str) -> int:
    """Numéro de jour julien d'une date (année astronomique : 1 av. J.-C. = 0)."""
    a = (14 - month) // 12
    y = year + 4800 - a
    m = month + 12 * a - 3
    jdn = day + (153 * m + 2) // 5 + 365 * y + y // 4
    if calendar == "gregorian":
        return jdn - y // 100 + y // 400 - 32045
    return jdn - 32083


def date_from_jdn(jdn: int, calendar: str) -> Tuple[int, int, int]:
    """Inverse de ``jdn_from_date`` (algorithme de Richards)."""
    f = jdn + 1401
    if calendar == "gregorian":
        f += (((4 * jdn + 274277) // 146097) * 3) // 4 - 38
    e = 4 * f + 3
    h = 5 * ((e % 1461) // 4) + 2
    day = (h % 153) // 5 + 1
    month = (h // 153 + 2) % 12 + 1
    year = e // 1461 - 4716 + (14 - month) // 12
    return year, month, day


# ----------------------------------------------------------------------
# Musulman (calendrier arithmétique, époque civile, années abondantes 2, 5, 7, 10…)
# ----------------------------------------------------------------------
ISLAMIC_EPOCH = jdn_from_date(622, 7, 16, "julian")  # vendredi 16 juillet 622 = 1er mouharram 1
ISLAMIC_MONTHS = (
    "Mouharram", "Safar", "Rabia al-awal", "Rabia ath-thani", "Joumada al-oula", "Joumada ath-thania",
    "Rajab", "Chaabane", "Ramadan", "Chawwal", "Dhou al-qi'da", "Dhou al-hijja",
)


def islamic_leap(year: int) -> bool:
    return (14 + 11 * year) % 30 < 11


def islamic_to_jdn(year: int, month: int, day: int) -> int:
    return ISLAMIC_EPOCH - 1 + (year - 1) * 354 + (3 + 11 * year) // 30 + 29 * (month - 1) + month // 2 + day


def islamic_from_jdn(jdn: int) -> Tuple[int, int, int]:
    year = (30 * (jdn - ISLAMIC_EPOCH) + 10646) // 10631
    month = (11 * (jdn - islamic_to_jdn(year, 1, 1)) + 330) // 325
    return year, month, jdn - islamic_to_jdn(year, month, 1) + 1


# ----------------------------------------------------------------------
# Hébreu (mois numérotés depuis Nissan = 1 ; Tichri = 7 ouvre l'année ; Adar II = 13)
# ----------------------------------------------------------------------
HEBREW_EPOCH = jdn_from_date(-3760, 10, 7, "julian")  # 1er tichri de l'an 1
HEBREW_MONTHS = (
    "Nissan", "Iyar", "Sivan", "Tamouz", "Av", "Eloul",
    "Tichri", "Hechvan", "Kislev", "Tevet", "Chevat", "Adar", "Adar II",
)


def hebrew_leap(year: int) -> bool:
    return (7 * year + 1) % 19 < 7


def _hebrew_last_month(year: int) -> int:
    return 13 if hebrew_leap(year) else 12


@lru_cache(maxsize=4096)
def _hebrew_elapsed_days(year: int) -> int:
    months = (235 * year - 234) // 19
    parts = 12084 + 13753 * months
    days = 29 * months + parts // 25920
    return days + 1 if (3 * (days + 1)) % 7 < 3 else days


def _hebrew_correction(year: int) -> int:
    previous, current, following = (_hebrew_elapsed_days(year + k) for k in (-1, 0, 1))
    if following - current == 356:
        return 2
    if current - previous == 382:
        return 1
    return 0


def hebrew_new_year(year: int) -> int:
    return HEBREW_EPOCH + _hebrew_elapsed_days(year) + _hebrew_correction(year)


def hebrew_year_length(year: int) -> int:
    return hebrew_new_year(year + 1) - hebrew_new_year(year)


def hebrew_month_length(year: int, month: int) -> int:
    length = hebrew_year_length(year)
    if month in (2, 4, 6, 10, 13):
        return 29
    if month == 12 and not hebrew_leap(year):
        return 29
    if month == 8 and length not in (355, 385):
        return 29
    if month == 9 and length in (353, 383):
        return 29
    return 30


def hebrew_to_jdn(year: int, month: int, day: int) -> int:
    if month < 7:
        months = list(range(7, _hebrew_last_month(year) + 1)) + list(range(1, month))
    else:
        months = list(range(7, month))
    return hebrew_new_year(year) + day - 1 + sum(hebrew_month_length(year, m) for m in months)


def hebrew_from_jdn(jdn: int) -> Tuple[int, int, int]:
    year = (98496 * (jdn - HEBREW_EPOCH)) // 35975351  # estimation, au plus un an trop basse
    while hebrew_new_year(year + 1) <= jdn:
        year += 1
    month = 7 if jdn < hebrew_to_jdn(year, 1, 1) else 1
    while jdn > hebrew_to_jdn(year, month, hebrew_month_length(year, month)):
        month += 1
    return year, month, jdn - hebrew_to_jdn(year, month, 1) + 1


def hebrew_month_name(year: int, month: int) -> str:
    if month == 12 and hebrew_leap(year):
        return "Adar I"
    return HEBREW_MONTHS[month - 1]


# ----------------------------------------------------------------------
# Persan (hégire solaire) : algorithme de Borkowski (jalaali-js)
# ----------------------------------------------------------------------
PERSIAN_MONTHS = (
    "Farvardin", "Ordibehesht", "Khordad", "Tir", "Mordad", "Shahrivar",
    "Mehr", "Aban", "Azar", "Dey", "Bahman", "Esfand",
)
_PERSIAN_BREAKS = (-61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210, 1635, 2060, 2097, 2192, 2262, 2324,
                   2394, 2456, 3178)
PERSIAN_MIN_YEAR, PERSIAN_MAX_YEAR = 1, _PERSIAN_BREAKS[-1] - 1


def _div(a: int, b: int) -> int:
    """Division tronquée vers zéro (celle de jalaali-js)."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def _mod(a: int, b: int) -> int:
    return a - _div(a, b) * b


def _persian_year_info(year: int) -> Tuple[int, int, int]:
    """(écart depuis la dernière année abondante 0..4, année grégorienne, jour de mars du 1er farvardin)."""
    if not _PERSIAN_BREAKS[0] <= year < _PERSIAN_BREAKS[-1]:
        raise ValueError(f"Année persane hors limites ({PERSIAN_MIN_YEAR} à {PERSIAN_MAX_YEAR}).")
    gy = year + 621
    leap_j = -14
    jp = _PERSIAN_BREAKS[0]
    jump = 0
    for jm in _PERSIAN_BREAKS[1:]:
        jump = jm - jp
        if year < jm:
            break
        leap_j += _div(jump, 33) * 8 + _div(_mod(jump, 33), 4)
        jp = jm
    n = year - jp
    leap_j += _div(n, 33) * 8 + _div(_mod(n, 33) + 3, 4)
    if _mod(jump, 33) == 4 and jump - n == 4:
        leap_j += 1
    leap_g = _div(gy, 4) - _div((_div(gy, 100) + 1) * 3, 4) - 150
    march = 20 + leap_j - leap_g
    if jump - n < 6:
        n = n - jump + _div(jump + 4, 33) * 33
    leap = _mod(_mod(n + 1, 33) - 1, 4)
    return (4 if leap == -1 else leap), gy, march


def persian_leap(year: int) -> bool:
    return _persian_year_info(year)[0] == 0


def persian_to_jdn(year: int, month: int, day: int) -> int:
    _, gy, march = _persian_year_info(year)
    return jdn_from_date(gy, 3, march, "gregorian") + (month - 1) * 31 - _div(month, 7) * (month - 7) + day - 1


def persian_from_jdn(jdn: int) -> Tuple[int, int, int]:
    gy = date_from_jdn(jdn, "gregorian")[0]
    year = gy - 621
    leap, _, march = _persian_year_info(year)
    k = jdn - jdn_from_date(gy, 3, march, "gregorian")
    if k >= 0:
        if k <= 185:
            return year, 1 + k // 31, k % 31 + 1
        k -= 186
    else:
        year -= 1
        k += 179
        if leap == 1:
            k += 1
    return year, 7 + k // 30, k % 30 + 1


def persian_month_length(year: int, month: int) -> int:
    if month <= 6:
        return 31
    if month <= 11:
        return 30
    return 30 if persian_leap(year) else 29


# ----------------------------------------------------------------------
# Copte et éthiopien (12 mois de 30 jours + 5 ou 6 jours épagomènes)
# ----------------------------------------------------------------------
COPTIC_EPOCH = jdn_from_date(284, 8, 29, "julian")  # ère des Martyrs
ETHIOPIAN_EPOCH = jdn_from_date(8, 8, 29, "julian")
COPTIC_MONTHS = (
    "Thout", "Paopi", "Hathor", "Koiak", "Tobi", "Meshir", "Paremhat",
    "Parmouti", "Pashons", "Paoni", "Epip", "Mesori", "Nasie",
)
ETHIOPIAN_MONTHS = (
    "Meskerem", "Tikimt", "Hidar", "Tahsas", "Tir", "Yekatit", "Megabit",
    "Miyazya", "Ginbot", "Sene", "Hamle", "Nehase", "Pagume",
)


def coptic_to_jdn(year: int, month: int, day: int, epoch: int = COPTIC_EPOCH) -> int:
    return epoch - 1 + 365 * (year - 1) + year // 4 + 30 * (month - 1) + day


def coptic_from_jdn(jdn: int, epoch: int = COPTIC_EPOCH) -> Tuple[int, int, int]:
    year = (4 * (jdn - epoch) + 1463) // 1461
    month = (jdn - coptic_to_jdn(year, 1, 1, epoch)) // 30 + 1
    return year, month, jdn + 1 - coptic_to_jdn(year, month, 1, epoch)


def coptic_month_length(year: int, month: int) -> int:
    if month < 13:
        return 30
    return 6 if year % 4 == 3 else 5


# ----------------------------------------------------------------------
# Républicain
# ----------------------------------------------------------------------
REPUBLICAN_MONTHS = (
    "vendémiaire", "brumaire", "frimaire", "nivôse", "pluviôse", "ventôse",
    "germinal", "floréal", "prairial", "messidor", "thermidor", "fructidor",
)
REPUBLICAN_COMPLEMENTARY = (
    "jour de la Vertu", "jour du Génie", "jour du Travail",
    "jour de l'Opinion", "jour des Récompenses", "jour de la Révolution",
)
REPUBLICAN_DECADE_DAYS = (
    "primidi", "duodi", "tridi", "quartidi", "quintidi", "sextidi", "septidi", "octidi", "nonidi", "décadi",
)
# 1er vendémiaire des ans I à XV : l'équinoxe d'automne à Paris fixait le début de l'année.
_REPUBLICAN_STARTS = tuple(
    jdn_from_date(y, 9, d, "gregorian")
    for y, d in ((1792, 22), (1793, 22), (1794, 22), (1795, 23), (1796, 22), (1797, 22), (1798, 22), (1799, 23),
                 (1800, 23), (1801, 23), (1802, 23), (1803, 24), (1804, 23), (1805, 23), (1806, 23))
)
REPUBLICAN_ABOLITION = jdn_from_date(1806, 1, 1, "gregorian")  # lendemain du 10 nivôse an XIV


def _romme_leaps(year: int) -> int:
    return year // 4 - year // 100 + year // 400 - year // 4000


def republican_new_year(year: int) -> int:
    if year <= len(_REPUBLICAN_STARTS):
        return _REPUBLICAN_STARTS[year - 1]
    last = len(_REPUBLICAN_STARTS)
    return _REPUBLICAN_STARTS[-1] + 365 * (year - last) + _romme_leaps(year - 1) - _romme_leaps(last - 1)


def republican_month_length(year: int, month: int) -> int:
    if month < 13:
        return 30
    return republican_new_year(year + 1) - republican_new_year(year) - 360


def republican_to_jdn(year: int, month: int, day: int) -> int:
    return republican_new_year(year) + 30 * (month - 1) + day - 1


def republican_from_jdn(jdn: int) -> Tuple[int, int, int]:
    year = max(1, 1 + (jdn - _REPUBLICAN_STARTS[0]) * 4 // 1461)
    while republican_new_year(year + 1) <= jdn:
        year += 1
    while year > 1 and republican_new_year(year) > jdn:
        year -= 1
    offset = jdn - republican_new_year(year)
    return year, offset // 30 + 1, offset % 30 + 1


_ROMAN = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
          (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))


def to_roman(value: int) -> str:
    out = []
    for number, letters in _ROMAN:
        while value >= number:
            out.append(letters)
            value -= number
    return "".join(out)


def from_roman(text: str) -> int:
    values = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
    total = 0
    for i, ch in enumerate(text):
        value = values[ch]
        total += -value if i + 1 < len(text) and values[text[i + 1]] > value else value
    if to_roman(total).lower() != text:
        raise ValueError(f"Chiffre romain invalide : {text.upper()}")
    return total


def republican_text(year: int, month: int, day: int) -> str:
    if month == 13:
        return f"{REPUBLICAN_COMPLEMENTARY[day - 1]} an {to_roman(year)}"
    return f"{'1er' if day == 1 else day} {REPUBLICAN_MONTHS[month - 1]} an {to_roman(year)}"


# ----------------------------------------------------------------------
# Maya (compte long, tzolk'in, haab')
# ----------------------------------------------------------------------
MAYA_EPOCH = 584283  # corrélation GMT : 0.0.0.0.0 (13.0.0.0.0) = 11 août 3114 av. J.-C. (grégorien)
TZOLKIN_NAMES = (
    "Imix", "Ik'", "Ak'b'al", "K'an", "Chikchan", "Kimi", "Manik'", "Lamat", "Muluk", "Ok",
    "Chuwen", "Eb", "B'en", "Ix", "Men", "K'ib'", "Kab'an", "Etz'nab'", "Kawak", "Ajaw",
)
HAAB_NAMES = (
    "Pop", "Wo", "Sip", "Sotz'", "Sek", "Xul", "Yaxk'in", "Mol", "Ch'en", "Yax",
    "Sak'", "Keh", "Mak", "K'ank'in", "Muwan", "Pax", "K'ayab", "Kumk'u", "Wayeb",
)
_LONG_COUNT_UNITS = (144000, 7200, 360, 20, 1)
_LONG_COUNT_NAMES = ("b'ak'tun", "k'atun", "tun", "winal", "k'in")


def maya_from_jdn(jdn: int) -> Tuple[Tuple[int, ...], str, str]:
    days = jdn - MAYA_EPOCH
    if days < 0:
        raise ValueError("Date antérieure au début du compte long maya (11 août 3114 av. J.-C.).")
    digits = []
    for unit in _LONG_COUNT_UNITS:
        digits.append(days // unit)
        days %= unit
    count = jdn - MAYA_EPOCH
    tzolkin = f"{(count + 3) % 13 + 1} {TZOLKIN_NAMES[(count + 19) % 20]}"
    position = (count + 348) % 365
    haab = f"{position % 20} {HAAB_NAMES[position // 20]}"
    return tuple(digits), tzolkin, haab


def maya_to_jdn(digits: Sequence[int]) -> int:
    limits = (None, 20, 20, 18, 20)
    for value, limit, name in zip(digits, limits, _LONG_COUNT_NAMES):
        if value < 0 or (limit is not None and value >= limit):
            raise ValueError(f"Compte long invalide : {name} = {value} (maximum {limit - 1 if limit else '∞'}).")
    return MAYA_EPOCH + sum(v * u for v, u in zip(digits, _LONG_COUNT_UNITS))


# ----------------------------------------------------------------------
# Zoroastrien (ère de Yazdegard III, comput Qadimi de GC Wizard)
# ----------------------------------------------------------------------
ZOROASTRIAN_EPOCH = 1952063  # 1er farvardin de l'an 1 Y.Z. = 16 juin 632 (julien)
ZOROASTRIAN_REFORM_YEAR = 376  # à partir de 376 Y.Z. (1007), les épagomènes passent de la fin d'Aban à la fin de l'année
ZOROASTRIAN_MONTHS = (
    "Farvardin", "Ardibehesht", "Khordad", "Tir", "Amordad", "Shahrivar",
    "Mehr", "Aban", "Azar", "Dey", "Bahman", "Esfand",
)
GATHA_DAYS = ("Ahunavad", "Ushtavad", "Spentamad", "Vohukhshathra", "Vahishtoisht")


def _gatha_position(year: int) -> int:
    return 240 if year < ZOROASTRIAN_REFORM_YEAR else 360


def zoroastrian_to_jdn(year: int, month: int, day: int) -> int:
    """Mois 13 = les cinq jours gathas (épagomènes)."""
    start = ZOROASTRIAN_EPOCH + (year - 1) * 365
    if month == 13:
        return start + _gatha_position(year) + day - 1
    shift = 5 if 30 * (month - 1) >= _gatha_position(year) else 0
    return start + 30 * (month - 1) + day - 1 + shift


def zoroastrian_from_jdn(jdn: int) -> Tuple[int, int, int]:
    offset = jdn - ZOROASTRIAN_EPOCH
    year, rest = offset // 365 + 1, offset % 365
    gathas = _gatha_position(year)
    if gathas <= rest < gathas + 5:
        return year, 13, rest - gathas + 1
    if rest >= gathas + 5:
        rest -= 5
    return year, rest // 30 + 1, rest % 30 + 1


def zoroastrian_text(year: int, month: int, day: int) -> str:
    if month == 13:
        return f"{GATHA_DAYS[day - 1]} {year} Y.Z."
    return f"{day} {ZOROASTRIAN_MONTHS[month - 1]} {year} Y.Z."


# ----------------------------------------------------------------------
# Potrzebie (Donald Knuth, MAD n° 33, 1957) : jours comptés depuis le 1er octobre 1952
# ----------------------------------------------------------------------
POTRZEBIE_EPOCH = jdn_from_date(1952, 10, 1, "gregorian")  # premier numéro de MAD : 1 Tales 0 C.M.
POTRZEBIE_MONTHS = ("Tales", "Calculated", "To", "Drive", "You", "Humor", "In", "A", "Jugular", "Vein")


def potrzebie_from_jdn(jdn: int) -> Tuple[int, int, int, bool]:
    """(cowznofski, mingo, clarke, avant MAD). Avant l'époque, le compte repart en arrière (B.M.), comme GC Wizard."""
    offset = jdn - POTRZEBIE_EPOCH
    before = offset < 0
    offset = abs(offset)
    return offset // 100, offset % 100 // 10 + 1, offset % 10 + 1, before


def potrzebie_to_jdn(year: int, month: int, day: int, before: bool) -> int:
    offset = 100 * year + 10 * (month - 1) + day - 1
    if before and offset == 0:
        raise ValueError("Le jour 1 Tales 0 est C.M. (premier numéro de MAD), pas B.M.")
    return POTRZEBIE_EPOCH - offset if before else POTRZEBIE_EPOCH + offset


def potrzebie_text(year: int, month: int, day: int, before: bool) -> str:
    return f"{POTRZEBIE_MONTHS[month - 1]} {day}, {year} {'B.M.' if before else 'C.M.'}"


# ----------------------------------------------------------------------
# Description d'un jour dans chaque calendrier
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class CalendarDate:
    calendar: str
    label: str
    text: str
    note: str
    details: Dict[str, Any] = field(default_factory=dict)


CALENDAR_LABELS = {
    "republican": "Calendrier républicain",
    "hebrew": "Calendrier hébreu",
    "islamic": "Calendrier musulman (hégire)",
    "persian": "Calendrier persan (hégire solaire)",
    "zoroastrian": "Calendrier zoroastrien (ère de Yazdegard)",
    "coptic": "Calendrier copte",
    "ethiopian": "Calendrier éthiopien",
    "maya": "Compte long maya",
    "potrzebie": "Calendrier Potrzebie (MAD)",
}
_MONTH_NAME_CALENDARS = ("republican", "hebrew", "islamic", "persian", "coptic", "ethiopian")
FOREIGN_CALENDARS = tuple(CALENDAR_LABELS)


def describe(calendar: str, jdn: int) -> Optional[CalendarDate]:
    """La date du jour ``jdn`` dans ``calendar``, ou None hors de la période du calendrier."""
    label = CALENDAR_LABELS[calendar]
    if calendar == "republican":
        if jdn < _REPUBLICAN_STARTS[0]:
            return None
        y, m, d = republican_from_jdn(jdn)
        note = ("en usage du 22 septembre 1792 au 31 décembre 1805" if jdn < REPUBLICAN_ABOLITION else
                "prolongé après son abolition (1er janvier 1806) : années sextiles selon la règle de Romme à partir de l'an XX")
        details = {"year": y, "month": m, "day": d}
        if m < 13:
            details["decade_day"] = REPUBLICAN_DECADE_DAYS[(d - 1) % 10]
            note = f"{details['decade_day']} ; {note}"
        return CalendarDate(calendar, label, republican_text(y, m, d), note, details)
    if calendar == "hebrew":
        if jdn < HEBREW_EPOCH:
            return None
        y, m, d = hebrew_from_jdn(jdn)
        note = "le jour hébreu commence la veille au coucher du soleil"
        if hebrew_leap(y):
            note += f" ; {y} est une année embolismique (13 mois)"
        return CalendarDate(calendar, label, f"{d} {hebrew_month_name(y, m)} {y}", note,
                            {"year": y, "month": m, "day": d, "leap_year": hebrew_leap(y)})
    if calendar == "islamic":
        if jdn < ISLAMIC_EPOCH:
            return None
        y, m, d = islamic_from_jdn(jdn)
        return CalendarDate(
            calendar, label, f"{d} {ISLAMIC_MONTHS[m - 1]} {y}",
            "calendrier arithmétique : selon l'observation de la lune, la date réelle peut différer d'un ou "
            "deux jours ; le jour commence la veille au coucher du soleil",
            {"year": y, "month": m, "day": d},
        )
    if calendar == "persian":
        try:
            y, m, d = persian_from_jdn(jdn)
        except ValueError:
            return None
        if y < PERSIAN_MIN_YEAR:
            return None
        return CalendarDate(calendar, label, f"{d} {PERSIAN_MONTHS[m - 1]} {y}",
                            "calendrier officiel iranien (algorithme de Borkowski, exact de 1800 à 2256)",
                            {"year": y, "month": m, "day": d})
    if calendar in ("coptic", "ethiopian"):
        epoch = COPTIC_EPOCH if calendar == "coptic" else ETHIOPIAN_EPOCH
        if jdn < epoch:
            return None
        y, m, d = coptic_from_jdn(jdn, epoch)
        names = COPTIC_MONTHS if calendar == "coptic" else ETHIOPIAN_MONTHS
        note = "13e mois : 5 jours épagomènes, 6 les années abondantes" if m == 13 else "12 mois de 30 jours et 5 ou 6 jours épagomènes"
        return CalendarDate(calendar, label, f"{d} {names[m - 1]} {y}", note, {"year": y, "month": m, "day": d})
    if calendar == "maya":
        try:
            digits, tzolkin, haab = maya_from_jdn(jdn)
        except ValueError:
            return None
        long_count = ".".join(str(v) for v in digits)
        return CalendarDate(calendar, label, f"{long_count} ({tzolkin}, {haab})",
                            "corrélation GMT 584283 (13.0.0.0.0 = 21 décembre 2012)",
                            {"long_count": long_count, "tzolkin": tzolkin, "haab": haab})
    if calendar == "zoroastrian":
        if jdn < ZOROASTRIAN_EPOCH:
            return None
        y, m, d = zoroastrian_from_jdn(jdn)
        note = ("comput Qadimi (Iran, GC Wizard), 365 jours sans année bissextile ; chez les Parsis (Shahanshahi), "
                "un mois plus tard depuis le XIIe siècle")
        if m == 13:
            note = f"{_nth_fr(d)} des cinq jours gathas (épagomènes) ; {note}"
        return CalendarDate(calendar, label, zoroastrian_text(y, m, d), note, {"year": y, "month": m, "day": d})
    if calendar == "potrzebie":
        y, m, d, before = potrzebie_from_jdn(jdn)
        return CalendarDate(
            calendar, label, potrzebie_text(y, m, d, before),
            "système humoristique de Donald Knuth : années (cowznofski) de 10 mois (mingo) de 10 jours (clarke), "
            "comptées depuis le premier numéro de MAD (1er octobre 1952)",
            {"cowznofski": y, "mingo": m, "clarke": d, "before_mad": before},
        )
    raise KeyError(calendar)


def _nth_fr(value: int) -> str:
    return "1er" if value == 1 else f"{value}e"


# ----------------------------------------------------------------------
# Lecture d'une date écrite dans un de ces calendriers
# ----------------------------------------------------------------------
_MONTH_PATTERNS: Dict[str, Tuple[Tuple[str, int], ...]] = {
    "republican": (
        (r"vendemiaire", 1), (r"brumaire", 2), (r"frimaire", 3), (r"nivose", 4), (r"pluviose", 5),
        (r"ventose", 6), (r"germinal", 7), (r"floreal", 8), (r"prairial", 9), (r"messidor", 10),
        (r"thermidor", 11), (r"fructidor", 12),
        (r"jours?\s+(?:complementaires?|epagomenes?)|sans\s*culottides?", 13),
    ),
    "hebrew": (
        (r"nis+an", 1), (r"iy+a?r", 2), (r"siv+an", 3), (r"tam+o?uz", 4), (r"av|ab", 5), (r"el+o?ul", 6),
        (r"ti(?:sh|ch|s)re?i", 7), (r"(?:mar)?c?h?e[sc]h?vann?", 8), (r"kis+lev", 9), (r"tev[ae]th?", 10),
        (r"(?:sh|ch|s)e?vath?", 11),
        (r"adar\s*(?:ii|2|bet|beth|sheni)|ve\s*adar", 13), (r"adar\s*(?:i|1|alef|aleph|rishon)", 12), (r"adar", 12),
    ),
    "islamic": (
        (r"m(?:o|u|ou)h?ar+am", 1), (r"s[ao]far", 2),
        (r"rabi[aeu]?l?\s*(?:al|el|ul)?\s*(?:aw+al|aou?el|ou?la|1|i|premier)", 3),
        (r"rabi[aeu]?s?\s*(?:al|el|ath|at|as|ul|us)?\s*(?:th?ani|akh?ir|ii|2|second)", 4),
        (r"d?j(?:ou|u)mad[ai]\s*(?:al|el|ul)?\s*(?:(?:ou|u|o)la|aw+al|1|i)", 5),
        (r"d?j(?:ou|u)mad[ai]\s*(?:al|el|ath|at|ul)?\s*(?:akh?ira|th?ani[ay]?|ii|2)", 6),
        (r"ra?d?ja?b", 7), (r"(?:sh|ch)a+bane?", 8), (r"rama[dz]h?an", 9),
        (r"(?:sh|ch)a?w+al|chaou?al", 10),
        (r"(?:dh?|z)[ou]+l?\s*(?:al)?\s*[qk][aie]{1,2}d[ae]?h?", 11),
        (r"(?:dh?|z)[ou]+l?\s*(?:al)?\s*h[ie]d?j?j?ah?", 12),
    ),
    "persian": (
        (r"farvardin", 1), (r"ordibehe?sht", 2), (r"khordaa?d", 3), (r"tir", 4), (r"a?mordaa?d", 5),
        (r"(?:sh|ch)ahrivar", 6), (r"mehr", 7), (r"aa?baa?n", 8), (r"aa?zar", 9), (r"de[yi]", 10),
        (r"bahman", 11), (r"esfand|espand", 12),
    ),
    "coptic": (
        (r"thout|thoth", 1), (r"paop[ie]|babah?", 2), (r"hathor|hatour|hator", 3), (r"k[h]?oiak|kiy?ahk", 4),
        (r"tob[ie]|touba|tuba", 5), (r"meshir|mechir|amshir", 6), (r"paremhat|baramhat|phamenoth", 7),
        (r"parmou?ti|baramou?da|pharmouthi", 8), (r"pa[cs]hh?ons|bashans", 9), (r"paoni|baouna|paona", 10),
        (r"ep[ie]p|abib", 11), (r"meso?ri|mesra", 12), (r"nasie|nesi|pi\s*kogi\s*enavot", 13),
    ),
    "ethiopian": (
        (r"m[ae]sk[ae]r[ae]m", 1), (r"t[ie]k[ie]mt", 2), (r"h[ie]dar", 3), (r"tah[e]?sas", 4), (r"t[ie]r", 5),
        (r"y[ae]katit", 6), (r"m[ae]g+abit", 7), (r"miy?azi?y?a", 8), (r"g[ie]nbot", 9), (r"s[ae]ne", 10),
        (r"ham[ie]?le", 11), (r"n[ae]hase", 12), (r"pagu?e?men?", 13),
    ),
}
_MONTH_PATTERNS["zoroastrian"] = _MONTH_PATTERNS["persian"][:1] + (
    (r"ard?ibehe?sht|ordibehe?sht", 2),
) + _MONTH_PATTERNS["persian"][2:]
_MONTH_PATTERNS["potrzebie"] = (
    (r"tales|tal", 1), (r"calculated|cal", 2), (r"to", 3), (r"drive|dri", 4), (r"you", 5),
    (r"humou?r|hum", 6), (r"in", 7), (r"a", 8), (r"jugular|jug", 9), (r"vein|vei", 10),
)
_GATHA_PATTERNS = (
    (r"ahunavai?d", 1), (r"ushtavai?d", 2), (r"spenta?mai?d|spentomad", 3),
    (r"vohu\s*kh?sh?athra", 4), (r"vahishtoi?sht", 5),
)
_ZOROASTRIAN_MARK = re.compile(r"\by\s*\.?\s*z\b\.?|yazde[gj]e?r?d|zoroastr")
_POTRZEBIE_MARK = re.compile(r"\b([cb])\s*\.\s*m\b\.?|\b()potrzebie|\b()cowznofski")
_COMPILED = {
    calendar: tuple((re.compile(rf"\b(?:{pattern})\b"), month) for pattern, month in patterns)
    for calendar, patterns in _MONTH_PATTERNS.items()
}
_REPUBLICAN_NAMED_DAYS = (
    (r"jour\s+de\s+la\s+vertu", 1), (r"jour\s+du\s+genie", 2), (r"jour\s+du\s+travail", 3),
    (r"jour\s+de\s+l\s*opinion", 4), (r"jour\s+des\s+recompenses", 5), (r"jour\s+de\s+la\s+revolution", 6),
)
_LONG_COUNT = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.(\d{1,2})\.(\d{1,2})\.(\d{1,2})(?![\d.])")
_REPUBLICAN_YEAR = re.compile(r"\ban\s+([ivxlcdm]+|\d+)\b")
_PERSIAN_ETHIOPIAN_SPLIT = 1600  # « Tir » : année persane (≈ 1400 aujourd'hui) ou éthiopienne (≈ 2017)


def normalize(text: str) -> str:
    stripped = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()
    stripped = re.sub(r"['’`ʿʾ]", "", stripped)
    return re.sub(r"[-_]", " ", stripped)


@dataclass
class ForeignDate:
    calendar: str
    jdn: int
    written: str


def _find_month(text: str, calendar: str) -> Optional[Tuple[int, re.Match]]:
    for regex, month in _COMPILED[calendar]:
        match = regex.search(text)
        if match:
            return month, match
    return None


def _day_and_year(tokens: List[str], raw: str) -> Tuple[int, int]:
    if len(tokens) < 2:
        raise ValueError(f"Date incomplète : {raw!r} (jour et année attendus)")
    year_index = next((i for i, t in enumerate(tokens) if len(t) >= 3), len(tokens) - 1)
    day = int(next(t for i, t in enumerate(tokens) if i != year_index))
    return day, int(tokens[year_index])


def _to_jdn(calendar: str, year: int, month: int, day: int, raw: str) -> int:
    if year < 1:
        raise ValueError(f"Année invalide ({year}) dans : {raw!r}")
    if calendar == "hebrew":
        if month == 13 and not hebrew_leap(year):
            raise ValueError(f"{year} n'est pas une année embolismique : pas d'Adar II.")
        length, convert = hebrew_month_length(year, month), hebrew_to_jdn
    elif calendar == "islamic":
        length, convert = (30 if month % 2 or (month == 12 and islamic_leap(year)) else 29), islamic_to_jdn
    elif calendar == "persian":
        if not PERSIAN_MIN_YEAR <= year <= PERSIAN_MAX_YEAR:
            raise ValueError(f"Année persane hors limites ({PERSIAN_MIN_YEAR} à {PERSIAN_MAX_YEAR}).")
        length, convert = persian_month_length(year, month), persian_to_jdn
    elif calendar == "coptic":
        length, convert = coptic_month_length(year, month), coptic_to_jdn
    elif calendar == "ethiopian":
        length = coptic_month_length(year, month)

        def convert(y: int, m: int, d: int) -> int:
            return coptic_to_jdn(y, m, d, ETHIOPIAN_EPOCH)
    elif calendar == "republican":
        length, convert = republican_month_length(year, month), republican_to_jdn
    elif calendar == "zoroastrian":
        length, convert = (5 if month == 13 else 30), zoroastrian_to_jdn
    else:
        raise KeyError(calendar)
    if not 1 <= month <= 13:
        raise ValueError(f"Mois invalide ({month}) dans : {raw!r}")
    if not 1 <= day <= length:
        raise ValueError(f"Ce mois n'a que {length} jours cette année-là ({raw!r}).")
    return convert(year, month, day)


def parse_foreign(raw: str, source: str) -> Optional[ForeignDate]:
    """Lit une date d'un des calendriers ci-dessus. ``source`` = "auto" ou le nom d'un calendrier.

    En automatique, renvoie None si aucun mois d'un de ces calendriers (ni compte long) n'est reconnu.
    """
    text = normalize(raw)
    if source in ("auto", "maya"):
        match = _LONG_COUNT.search(text)
        if match:
            jdn = maya_to_jdn([int(v) for v in match.groups()])
            return ForeignDate("maya", jdn, match.group(0))
        if source == "maya":
            raise ValueError("Compte long maya attendu, par exemple 13.0.0.0.0.")

    # Potrzebie et zoroastrien se reconnaissent à leur ère (C.M. / B.M., Y.Z.) : leurs noms de mois
    # sont des mots anglais courants (To, In, A…) ou ceux du calendrier persan.
    if source == "potrzebie" or (source == "auto" and _POTRZEBIE_MARK.search(text)):
        return _parse_potrzebie(text, raw)
    if source == "zoroastrian" or (source == "auto" and _ZOROASTRIAN_MARK.search(text)):
        gatha = next(((day, m) for pattern, day in _GATHA_PATTERNS if (m := re.search(rf"\b(?:{pattern})\b", text))), None)
        if gatha:
            day, match = gatha
            tokens = re.findall(r"\d+", text[:match.start()] + " " + text[match.end():])
            if not tokens:
                raise ValueError(f"Année manquante : {raw!r}")
            return ForeignDate("zoroastrian", _to_jdn("zoroastrian", int(tokens[0]), 13, day, raw), raw.strip())
        candidates: Tuple[str, ...] = ("zoroastrian",)
    else:
        candidates = _MONTH_NAME_CALENDARS if source == "auto" else (source,)
    found = [(calendar, hit) for calendar in candidates if (hit := _find_month(text, calendar))]
    if source == "auto" and len(found) > 1:
        names = {c for c, _ in found}
        if names == {"persian", "ethiopian"}:  # seul mois commun : Tir
            years = [int(t) for t in re.findall(r"\d{3,4}", text)]
            keep = "ethiopian" if years and years[0] >= _PERSIAN_ETHIOPIAN_SPLIT else "persian"
            found = [item for item in found if item[0] == keep]
        else:
            found = found[:1]
    if not found:
        if source in ("auto", "republican"):
            named = detect_named_republican_day(raw)
            if named:
                return named
        if source == "auto":
            return None
        return _numeric_foreign(text, source, raw)
    calendar, (month, match) = found[0]
    rest = text[:match.start()] + " " + text[match.end():]

    if calendar == "republican":
        year_match = _REPUBLICAN_YEAR.search(rest)
        year: Optional[int] = None
        if year_match:
            token = year_match.group(1)
            year = int(token) if token.isdigit() else from_roman(token)
            rest = rest[:year_match.start()] + " " + rest[year_match.end():]
        tokens = re.findall(r"\d+", rest)
        if year is None:
            day, year = _day_and_year(tokens, raw)
        elif tokens:
            day = int(tokens[0])
        else:
            raise ValueError(f"Jour manquant : {raw!r}")
        return ForeignDate(calendar, _to_jdn(calendar, year, month, day, raw), raw.strip())

    day, year = _day_and_year(re.findall(r"\d+", rest), raw)
    return ForeignDate(calendar, _to_jdn(calendar, year, month, day, raw), raw.strip())


def _parse_potrzebie(text: str, raw: str) -> ForeignDate:
    """« Calculated 7, 201 C.M. » ou « 7 Cal 201 B.M. » : le premier nombre est le jour, le second l'année."""
    mark = _POTRZEBIE_MARK.search(text)
    before = bool(mark and (mark.group(1) or mark.group(2)) == "b")
    rest = _POTRZEBIE_MARK.sub(" ", text)
    hit = _find_month(rest, "potrzebie")
    if hit:
        month, match = hit
        tokens = re.findall(r"\d+", rest[:match.start()] + " " + rest[match.end():])
        if len(tokens) < 2:
            raise ValueError(f"Date Potrzebie incomplète : {raw!r} (jour et année attendus, ex. Calculated 7, 201 C.M.)")
        day, year = int(tokens[0]), int(tokens[1])
    else:
        tokens = re.findall(r"\d+", rest)
        if len(tokens) < 3:
            raise ValueError(f"Date Potrzebie non reconnue : {raw!r} (ex. Calculated 7, 201 C.M.)")
        day, month, year = int(tokens[0]), int(tokens[1]), int(tokens[2])
    if not 1 <= month <= 10 or not 1 <= day <= 10:
        raise ValueError(f"Date Potrzebie invalide : {raw!r} (10 mois de 10 jours).")
    return ForeignDate("potrzebie", potrzebie_to_jdn(year, month, day, before), raw.strip())


def _republican_named_day(text: str) -> Optional[int]:
    for pattern, day in _REPUBLICAN_NAMED_DAYS:
        if re.search(pattern, text):
            return day
    return None


def _numeric_foreign(text: str, calendar: str, raw: str) -> ForeignDate:
    """Date en chiffres (JJ/MM/AAAA ou AAAA-MM-JJ) dans un calendrier choisi explicitement."""
    if calendar == "hebrew":
        raise ValueError("Pour le calendrier hébreu, écrivez le mois en lettres (Nissan, Tichri, Adar II…).")
    if calendar == "republican":
        named = _republican_named_day(text)
        year_match = _REPUBLICAN_YEAR.search(text)
        if named and year_match:
            token = year_match.group(1)
            year = int(token) if token.isdigit() else from_roman(token)
            return ForeignDate(calendar, _to_jdn(calendar, year, 13, named, raw), raw.strip())
    tokens = re.findall(r"\d+", text)
    if len(tokens) < 3:
        raise ValueError(f"Date non reconnue dans le {CALENDAR_LABELS[calendar].lower()} : {raw!r}")
    if len(tokens[0]) >= 3:
        year, month, day = int(tokens[0]), int(tokens[1]), int(tokens[2])
    else:
        day, month, year = int(tokens[0]), int(tokens[1]), int(tokens[2])
    return ForeignDate(calendar, _to_jdn(calendar, year, month, day, raw), raw.strip())


def detect_named_republican_day(raw: str) -> Optional[ForeignDate]:
    """« jour de la Vertu an II » : jour complémentaire nommé, sans mot de mois."""
    text = normalize(raw)
    named = _republican_named_day(text)
    year_match = _REPUBLICAN_YEAR.search(text)
    if not (named and year_match):
        return None
    token = year_match.group(1)
    year = int(token) if token.isdigit() else from_roman(token)
    return ForeignDate("republican", _to_jdn("republican", year, 13, named, raw), raw.strip())
