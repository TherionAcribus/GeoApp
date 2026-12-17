"""Jour julien : conversion entre une date et un compte de jours.

- **Jour julien (JD)** : jours et fraction de jour écoulés depuis le
  1er janvier 4713 av. J.-C. à midi (calendrier julien proleptique).
  Le 1er janvier 2000 à 12 h UT vaut 2451545,0 ; à 0 h il vaut 2451544,5.
- **Numéro de jour julien (JDN)** : la partie entière du JD à midi, un entier
  par date (2451545 pour le 1er janvier 2000).
- **Jour julien modifié (MJD)** : JD - 2400000,5 (MJD 0 = 17 novembre 1858 à 0 h).
- **Quantième / « date julienne »** : le numéro du jour dans l'année, sous la
  forme AAJJJ ou AAAAJJJ (convention industrielle et militaire, 24123 =
  123e jour de 2024). Rien à voir avec le jour julien astronomique, mais le
  même nom circule dans les énigmes.

Autres calendriers (``calendars.py``) : républicain, hébreu, musulman arithmétique,
persan (hégire solaire), zoroastrien (Yazdegard), copte, éthiopien, compte long
maya et Potrzebie (MAD). Une date écrite dans l'un d'eux est reconnue au nom du
mois (« 15 Nissan 5784 », « 18 brumaire an VIII »), à son ère (« Y.Z. »,
« C.M. ») ou au compte long (« 13.0.0.0.0 ») ; toute date est aussi donnée dans
chacun d'eux, quand sa période la couvre.

Numéro de série Excel : système 1900 avec le 29 février 1900 fictif hérité de
Lotus 1-2-3 (n° 60), comme Excel et LibreOffice ; système 1904 des anciens Mac.
Le sens date -> n° de GC Wizard est décalé d'un jour après février 1900 ; ici
2000-01-01 donne 36526, comme Excel.

Calendrier : par défaut, julien jusqu'au 4 octobre 1582 et grégorien à partir
du 15 octobre 1582 (réforme grégorienne), comme l'Observatoire naval américain
et Meeus (Astronomical Algorithms, chap. 7). Les dates sont en temps universel.

Références : 2000-01-01 12:00 = JD 2451545,0 ; 1957-10-04 19:26:24 = JD 2436116,31 ;
333-01-27 12:00 (julien) = JD 1842713,0 ; -4712-01-01 12:00 (julien) = JD 0.
"""

from __future__ import annotations

import re
import time
import unicodedata
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, parse_bool
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, parse_bool

try:
    from .calendars import (  # type: ignore[import-not-found]
        FOREIGN_CALENDARS, ForeignDate, date_from_jdn, describe, jdn_from_date, parse_foreign,
    )
except ImportError:
    from calendars import (  # type: ignore[no-redef]
        FOREIGN_CALENDARS, ForeignDate, date_from_jdn, describe, jdn_from_date, parse_foreign,
    )

SOURCE_CALENDARS = ("auto", "civil") + FOREIGN_CALENDARS
GREGORIAN_START_JDN = 2299161  # 15 octobre 1582 (grégorien) = lendemain du 4 octobre 1582 (julien)
MJD_OFFSET = Decimal("2400000.5")
MIN_YEAR, MAX_YEAR = -4712, 9999
SECONDS_PER_DAY = 86400
CALENDARS = ("auto", "gregorian", "julian")
NUMBER_TYPES = ("auto", "jd", "mjd", "ordinal", "excel", "excel1904")
# Excel (système 1900) reprend le bogue de Lotus 1-2-3 : 1900 y est bissextile. Le n° 60 est un 29 février 1900
# qui n'a pas existé ; à partir du n° 61 (1er mars 1900), le n° est le nombre de jours depuis le 30 décembre 1899.
EXCEL_1900_BASE = jdn_from_date(1899, 12, 30, "gregorian")
EXCEL_1904_BASE = jdn_from_date(1904, 1, 1, "gregorian")  # système 1904 des anciens Mac : n° 0 = 1er janvier 1904
EXCEL_FICTITIOUS_DAY = 60
EXCEL_MAX_SERIAL = 2958465  # 31 décembre 9999
EXCEL_LABELS = {"excel": "Numéro de série Excel", "excel1904": "Numéro de série Excel (système 1904)"}


def excel_serial(jdn: int, system: str = "excel") -> Optional[int]:
    """Numéro de série Excel d'un jour, ou None avant le début du système."""
    if system == "excel1904":
        return jdn - EXCEL_1904_BASE if jdn >= EXCEL_1904_BASE else None
    serial = jdn - EXCEL_1900_BASE
    if serial >= EXCEL_FICTITIOUS_DAY + 1:
        return serial
    return serial - 1 if serial >= 2 else None  # 1er janvier 1900 = 1 … 28 février 1900 = 59


def jdn_from_excel(serial: int, system: str = "excel") -> int:
    if serial > EXCEL_MAX_SERIAL:
        raise ValueError(f"Excel s'arrête au 31 décembre 9999 (n° {EXCEL_MAX_SERIAL}).")
    if system == "excel1904":
        if serial < 0:
            raise ValueError("Dans le système 1904, les numéros commencent à 0 (1er janvier 1904).")
        return EXCEL_1904_BASE + serial
    if serial == EXCEL_FICTITIOUS_DAY:
        raise ValueError("Le n° 60 est le 29 février 1900 d'Excel, un jour qui n'a pas existé "
                         "(bogue de Lotus 1-2-3 repris par Excel).")
    if serial < 1:
        raise ValueError("Les numéros de série Excel commencent à 1 (1er janvier 1900).")
    return EXCEL_1900_BASE + serial + (1 if serial < EXCEL_FICTITIOUS_DAY else 0)

MONTHS_FR = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)
WEEKDAYS_FR = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
CALENDAR_LABELS = {"gregorian": "grégorien", "julian": "julien"}

_MONTH_NAMES = {
    "janvier": 1, "jan": 1, "january": 1, "janv": 1,
    "fevrier": 2, "fev": 2, "fevr": 2, "feb": 2, "february": 2,
    "mars": 3, "mar": 3, "march": 3,
    "avril": 4, "avr": 4, "apr": 4, "april": 4,
    "mai": 5, "may": 5,
    "juin": 6, "jun": 6, "june": 6,
    "juillet": 7, "juil": 7, "jul": 7, "july": 7,
    "aout": 8, "aug": 8, "august": 8,
    "septembre": 9, "sept": 9, "sep": 9, "september": 9,
    "octobre": 10, "oct": 10, "october": 10,
    "novembre": 11, "nov": 11, "november": 11,
    "decembre": 12, "dec": 12, "december": 12,
}
_BC = re.compile(r"\b(?:av(?:ant)?\.?\s*j\.?\s*-?\s*c\.?|bce?|av\.?\s*n\.?\s*e\.?|avant notre ere)(?=\W|$)")
_AD = re.compile(r"\b(?:ap(?:res)?\.?\s*j\.?\s*-?\s*c\.?|ad|ce)(?=\W|$)")
_TIME = re.compile(r"(\d{1,2})\s*(?::|h)\s*(\d{1,2})?(?:\s*(?::|m(?:in)?)\s*(\d{1,2}(?:[.,]\d+)?))?\s*s?")
_NUMBER_PREFIX = re.compile(r"^\s*(mjd|jjm|jdn|jd|jj)\s*[:=]?\s*", re.IGNORECASE)


# ----------------------------------------------------------------------
# Choix julien / grégorien
# ----------------------------------------------------------------------
def calendar_for_date(year: int, month: int, day: int, calendar: str) -> str:
    if calendar != "auto":
        return calendar
    if (year, month, day) >= (1582, 10, 15):
        return "gregorian"
    if (year, month, day) >= (1582, 10, 5):
        raise ValueError(
            "Du 5 au 14 octobre 1582, les dates n'existent pas : le 4 octobre (julien) a été suivi du "
            "15 octobre (grégorien). Choisissez un calendrier pour forcer le calcul."
        )
    return "julian"


def calendar_for_jdn(jdn: int, calendar: str) -> str:
    if calendar != "auto":
        return calendar
    return "gregorian" if jdn >= GREGORIAN_START_JDN else "julian"


def weekday(jdn: int) -> str:
    return WEEKDAYS_FR[jdn % 7]  # JDN 0 était un lundi


# ----------------------------------------------------------------------
# Mise en forme
# ----------------------------------------------------------------------
def format_decimal(value: Decimal) -> str:
    """Au plus 6 décimales (0,09 s), sans zéros inutiles, au moins une décimale."""
    text = format(value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_EVEN).normalize(), "f")
    return text if "." in text else text + ".0"


def format_time(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def iso_date(year: int, month: int, day: int) -> str:
    sign = "-" if year < 0 else ""
    return f"{sign}{abs(year):04d}-{month:02d}-{day:02d}"


def french_date(year: int, month: int, day: int) -> str:
    era = f"{1 - year} av. J.-C." if year <= 0 else str(year)
    return f"{'1er' if day == 1 else day} {MONTHS_FR[month - 1]} {era}"


def _nth(value: int) -> str:
    return "1er" if value == 1 else f"{value}e"


def ordinal_text(year: int, day_of_year: int) -> str:
    return f"{year % 100:02d}{day_of_year:03d}" if 1900 <= year <= 2099 else f"{year:04d}{day_of_year:03d}"


# ----------------------------------------------------------------------
# Lecture des entrées
# ----------------------------------------------------------------------
def _strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _year_from_token(token: str) -> int:
    value = int(token)
    if len(token) <= 2:
        return value + 1900 if value >= 69 else value + 2000
    return value


def parse_date(raw: str, day_first: bool) -> Tuple[int, int, int, int, bool]:
    """Lit une date (et une heure éventuelle). Renvoie année astronomique, mois, jour, secondes, heure présente."""
    s = _strip_accents(raw.strip().lower())
    negative_iso = re.match(r"^\s*-(\d{1,4})[-/.](\d{1,2})[-/.](\d{1,2})\b", s)
    bc = bool(_BC.search(s))
    s = _AD.sub(" ", _BC.sub(" ", s))
    s = re.sub(r"\b(?:utc|ut|gmt)\b", " ", s)
    if negative_iso:
        s = s[negative_iso.end():]

    seconds = 0
    had_time = False
    match = _TIME.search(s)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2) or 0)
        second = float((match.group(3) or "0").replace(",", "."))
        if not (0 <= hour <= 24 and 0 <= minute <= 59 and 0 <= second < 60) or (hour == 24 and (minute or second)):
            raise ValueError(f"Heure invalide dans : {raw!r}")
        seconds = hour * 3600 + minute * 60 + int(round(second))
        had_time = True
        s = s[:match.start()] + " " + s[match.end():]

    if negative_iso:
        year, month, day = -int(negative_iso.group(1)), int(negative_iso.group(2)), int(negative_iso.group(3))
        return _checked(year, month, day, seconds, had_time, raw)

    month_name = next((_MONTH_NAMES[w] for w in re.findall(r"[a-z]+", s) if w in _MONTH_NAMES), None)
    tokens = re.findall(r"\d+", s)
    if month_name is not None:
        if len(tokens) < 2:
            raise ValueError(f"Date incomplète : {raw!r} (jour et année attendus)")
        year_index = next(
            (i for i, t in enumerate(tokens) if len(t) >= 3 or int(t) > 31), len(tokens) - 1
        )
        year_token = tokens[year_index]
        day = int(next(t for i, t in enumerate(tokens) if i != year_index))
        month = month_name
    else:
        if len(tokens) < 3:
            raise ValueError(f"Format de date non reconnu : {raw!r}")
        if len(tokens[0]) >= 3:
            year_token, month, day = tokens[0], int(tokens[1]), int(tokens[2])
        else:
            first, second, year_token = int(tokens[0]), int(tokens[1]), tokens[2]
            if first > 12 >= second:
                day, month = first, second
            elif second > 12 >= first:
                day, month = second, first
            else:
                day, month = (first, second) if day_first else (second, first)
    year = int(year_token) if bc else _year_from_token(year_token)
    if bc:
        if year < 1:
            raise ValueError("Il n'y a pas d'an 0 avant J.-C. : 1 av. J.-C. est suivi de l'an 1.")
        year = 1 - year  # année astronomique
    return _checked(year, month, day, seconds, had_time, raw)


def _checked(year: int, month: int, day: int, seconds: int, had_time: bool, raw: str) -> Tuple[int, int, int, int, bool]:
    if not MIN_YEAR <= year <= MAX_YEAR:
        raise ValueError(f"Année hors limites ({MIN_YEAR} à {MAX_YEAR}) dans : {raw!r}")
    if not 1 <= month <= 12:
        raise ValueError(f"Mois invalide ({month}) dans : {raw!r}")
    if not 1 <= day <= 31:
        raise ValueError(f"Jour invalide ({day}) dans : {raw!r}")
    return year, month, day, seconds, had_time


def parse_number(raw: str) -> Tuple[Decimal, str, Optional[str]]:
    """Lit un nombre (virgule ou point décimal). Renvoie la valeur, le texte des chiffres et le type annoncé."""
    text = raw.strip()
    hinted: Optional[str] = None
    prefix = _NUMBER_PREFIX.match(text)
    if prefix:
        hinted = {"mjd": "mjd", "jjm": "mjd", "jd": "jd", "jj": "jd", "jdn": "jd"}[prefix.group(1).lower()]
        text = text[prefix.end():]
    digits = text.replace(" ", "").replace(" ", "").replace(",", ".")
    try:
        return Decimal(digits), digits, hinted
    except InvalidOperation:
        raise ValueError(f"Nombre illisible : {raw!r}") from None


def read_foreign(text: str, source: str) -> Optional[ForeignDate]:
    """Date écrite dans un calendrier autre que julien / grégorien, ou None.

    En automatique, une date qui contient un mois français ou anglais ou « av. J.-C. » reste une date civile
    (« av » serait sinon lu comme le mois hébreu Av)."""
    if source == "civil":
        return None
    if source == "auto":
        normalized = _strip_accents(text.lower())
        if _BC.search(normalized) or any(word in _MONTH_NAMES for word in re.findall(r"[a-z]+", normalized)):
            return None
    return parse_foreign(text, source)


def looks_like_number(text: str) -> bool:
    stripped = _NUMBER_PREFIX.sub("", text.strip())
    return bool(re.fullmatch(r"-?[\d  ]+(?:[.,]\d+)?", stripped.strip()))


class JulianDayPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "julian_day"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "").strip()
        if not text:
            return self._error_response("Aucune date ni aucun nombre fourni", start)
        mode = str(inputs.get("mode", "auto") or "auto").lower()
        if mode not in {"auto", "to_jd", "to_date"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)
        calendar = str(inputs.get("calendar", "auto") or "auto").lower()
        if calendar not in CALENDARS:
            return self._error_response(f"Calendrier inconnu : {calendar} (auto, gregorian ou julian).", start)
        number_type = str(inputs.get("number_type", "auto") or "auto").lower()
        if number_type not in NUMBER_TYPES:
            return self._error_response(f"Type de nombre inconnu : {number_type}.", start)
        source = str(inputs.get("source_calendar", "auto") or "auto").lower()
        if source not in SOURCE_CALENDARS:
            return self._error_response(f"Calendrier de la date saisie inconnu : {source}.", start)
        if mode == "auto":
            mode = "to_date" if source in ("auto", "civil") and looks_like_number(text) else "to_jd"
        try:
            if mode == "to_jd":
                results, summary = self._date_to_days(text, calendar, parse_bool(inputs.get("day_first", True)), source)
            else:
                results, summary = self._days_to_date(text, calendar, number_type)
        except ValueError as exc:
            return self._error_response(str(exc), start)
        return self._ok_response(results, summary, start)

    # ------------------------------------------------------------------
    # Date -> jours
    # ------------------------------------------------------------------
    def _date_to_days(self, text: str, calendar: str, day_first: bool, source: str = "auto") -> Tuple[List[Dict[str, Any]], str]:
        foreign = read_foreign(text, source)
        if foreign is not None:
            jdn, seconds, had_time = foreign.jdn, 0, False
            used = calendar_for_jdn(jdn, calendar)
            year, month, day = date_from_jdn(jdn, used)
        else:
            year, month, day, seconds, had_time = parse_date(text, day_first)
            used = calendar_for_date(year, month, day, calendar)
            jdn = jdn_from_date(year, month, day, used)
            if date_from_jdn(jdn, used) != (year, month, day):
                raise ValueError(f"Le {day}/{month} n'existe pas en {year} (calendrier {CALENDAR_LABELS[used]}).")
        jd = Decimal(jdn) - Decimal("0.5") + Decimal(seconds) / SECONDS_PER_DAY
        mjd = jd - MJD_OFFSET
        jdn_at_time = int((jd + Decimal("0.5")).to_integral_value(rounding="ROUND_FLOOR"))
        day_of_year = jdn - jdn_from_date(year, 1, 1, used) + 1
        other = "julian" if used == "gregorian" else "gregorian"
        other_date = date_from_jdn(jdn, other)

        described = f"{weekday(jdn)} {french_date(year, month, day)}" + (f" à {format_time(seconds)} UT" if had_time else "")
        common = {
            "date": iso_date(year, month, day) + (f" {format_time(seconds)}" if had_time else ""),
            "date_fr": described,
            "calendar": CALENDAR_LABELS[used],
            "weekday": weekday(jdn),
            "time_present": had_time,
        }
        params = {"mode": "to_jd", "calendar": calendar}
        entries = [
            ("jd", format_decimal(jd), "Jour julien (JD)",
             "jours depuis le 1er janvier 4713 av. J.-C. à midi" + ("" if had_time else ", date prise à 0 h UT")),
            ("jdn", str(jdn), "Numéro de jour julien (JDN)",
             "le jour julien à midi de cette date, un entier" if jdn_at_time == jdn else
             f"le jour julien à midi de cette date ; à {format_time(seconds)}, le jour julien entamé est le {jdn_at_time}"),
            ("mjd", format_decimal(mjd), "Jour julien modifié (MJD)", "JD - 2400000,5, depuis le 17 novembre 1858 à 0 h"),
            ("ordinal", ordinal_text(year, day_of_year), "Quantième (« date julienne » AAJJJ)",
             f"{_nth(day_of_year)} jour de l'année {year}"),
            ("other_calendar", iso_date(*other_date), f"Même jour dans le calendrier {CALENDAR_LABELS[other]}",
             french_date(*other_date)),
        ]
        serial = excel_serial(jdn)
        if serial is not None and serial <= EXCEL_MAX_SERIAL:
            value = str(serial) if not seconds else format_decimal(Decimal(serial) + Decimal(seconds) / SECONDS_PER_DAY)
            serial_1904 = excel_serial(jdn, "excel1904")
            note = "système 1900 (par défaut sous Windows et dans LibreOffice)"
            if serial_1904 is not None:
                note += f" ; système 1904 (anciens Mac) : {serial_1904}"
            entries.append(("excel", value, EXCEL_LABELS["excel"], note))
        if foreign is not None:
            entries.append(("date", iso_date(year, month, day), f"Date dans le calendrier {CALENDAR_LABELS[used]}",
                            described))
            common["read_as"] = foreign.calendar
            order = ["date", "jdn", "jd", "mjd", "excel", "ordinal", "other_calendar"]
        elif had_time:
            order = ["jd", "jdn", "mjd", "excel", "ordinal", "other_calendar"]
        else:
            order = ["jdn", "jd", "mjd", "excel", "ordinal", "other_calendar"]
        by_kind = {entry[0]: entry for entry in entries}
        order = [kind for kind in order if kind in by_kind]
        results = []
        for kind in order:
            _, value, label, note = by_kind[kind]
            metadata = dict(common, kind=kind, label=label, note=note, summary=f"{label} : {value}")
            if kind == "ordinal":
                metadata.update(day_of_year=day_of_year, yyyyddd=f"{year:04d}{day_of_year:03d}")
            results.append(self._make_result(value, 1.0, dict(params, output=kind), metadata, result_id=f"result_{kind}"))
        results += self._calendar_results(jdn, 1.0, params, skip=foreign.calendar if foreign else None)
        summary = (
            f"{described} ({CALENDAR_LABELS[used]}) : JD {format_decimal(jd)}, JDN {jdn}, MJD {format_decimal(mjd)}, "
            f"{_nth(day_of_year)} jour de l'année"
        )
        if foreign is not None:
            summary = f"{describe(foreign.calendar, jdn).label} : {foreign.written} = {summary}"
        return results, summary

    def _calendar_results(self, jdn: int, confidence: float, params: Dict[str, Any],
                          skip: Optional[str] = None) -> List[Dict[str, Any]]:
        """La même journée dans les autres calendriers (ceux dont la période la couvre)."""
        results = []
        for calendar in FOREIGN_CALENDARS:
            if calendar == skip:
                continue
            day = describe(calendar, jdn)
            if day is None:
                continue
            metadata = {"kind": calendar, "label": day.label, "note": day.note, "details": day.details,
                        "summary": f"{day.label} : {day.text}"}
            results.append(self._make_result(day.text, confidence, dict(params, output=calendar), metadata,
                                             result_id=f"result_{calendar}"))
        return results

    # ------------------------------------------------------------------
    # Jours -> date
    # ------------------------------------------------------------------
    def _days_to_date(self, text: str, calendar: str, number_type: str) -> Tuple[List[Dict[str, Any]], str]:
        value, digits, hinted = parse_number(text)
        if number_type == "auto" and hinted:
            number_type = hinted
        if number_type != "auto":
            readings = [(number_type, 1.0)]
        else:
            readings = [(kind, confidence) for kind, confidence in self._plausible_readings(value, digits)]
        results = []
        for kind, confidence in readings:
            try:
                result = self._reading(kind, value, digits, calendar)
            except ValueError as exc:
                if number_type != "auto":
                    raise
                continue
            result["confidence"] = confidence
            results.append(result)
        if not results:
            raise ValueError(f"{text!r} ne correspond à aucune date entre {MIN_YEAR} et {MAX_YEAR}.")
        best = results[0]
        # La lecture la plus plausible est détaillée dans les autres calendriers ; les suivantes restent en une ligne.
        expanded = self._calendar_results(best["metadata"]["jdn"], best["confidence"], best["parameters"])
        results[1:1] = expanded
        return results, f"{best['metadata']['label']} {digits} : {best['metadata']['date_fr']}"

    @staticmethod
    def _plausible_readings(value: Decimal, digits: str) -> List[Tuple[str, float]]:
        """Interprétations classées : un JD moderne vaut 24xxxxx, un MJD moderne 4xxxx à 6xxxx,
        un quantième AAJJJ a 5 chiffres (AAAAJJJ : 7, année 1900-2199)."""
        scored: List[Tuple[float, str]] = []
        is_integer = value == value.to_integral_value() and "." not in digits
        if is_integer and not digits.startswith("-"):
            plain = digits.lstrip("+")
            if len(plain) == 5 and 1 <= int(plain[2:]) <= 366:
                scored.append((4, "ordinal"))
            if len(plain) == 7 and 1900 <= int(plain[:4]) <= 2199 and 1 <= int(plain[4:]) <= 366:
                scored.append((4, "ordinal"))
        scored.append((3 if value >= 1721424 else 0.5, "jd"))  # 1721424 = 1er janvier de l'an 1
        if 1 <= value < 100000 and int(value) != EXCEL_FICTITIOUS_DAY:
            scored.append((2.5, "excel"))  # 1900 à 2173 ; plus courant dans les énigmes que le MJD
        if -100000 < value < 100000:
            scored.append((2, "mjd"))
        scored.sort(key=lambda item: item[0], reverse=True)
        confidences = (0.9, 0.6, 0.4)
        return [(kind, confidences[min(i, 2)]) for i, (_, kind) in enumerate(scored)]

    def _reading(self, kind: str, value: Decimal, digits: str, calendar: str) -> Dict[str, Any]:
        if kind == "ordinal":
            return self._ordinal_reading(value, digits, calendar)
        if kind in EXCEL_LABELS:
            if value < 0:
                raise ValueError("Un numéro de série Excel est positif.")
            whole = int(value.to_integral_value(rounding="ROUND_FLOOR"))
            jdn = jdn_from_excel(whole, kind)
            seconds = int(((value - whole) * SECONDS_PER_DAY).to_integral_value(rounding=ROUND_HALF_EVEN))
            if seconds == SECONDS_PER_DAY:
                jdn, seconds = jdn + 1, 0
            jd = Decimal(jdn) - Decimal("0.5") + Decimal(seconds) / SECONDS_PER_DAY
        else:
            jd = value + MJD_OFFSET if kind == "mjd" else value
            if jd < 0:
                raise ValueError("Le jour julien doit être positif (JD 0 = 1er janvier 4713 av. J.-C.).")
            shifted = jd + Decimal("0.5")
            jdn = int(shifted.to_integral_value(rounding="ROUND_FLOOR"))
            seconds = int(((shifted - jdn) * SECONDS_PER_DAY).to_integral_value(rounding=ROUND_HALF_EVEN))
            if seconds == SECONDS_PER_DAY:
                jdn, seconds = jdn + 1, 0
        used = calendar_for_jdn(jdn, calendar)
        year, month, day = date_from_jdn(jdn, used)
        if year > MAX_YEAR:
            raise ValueError(f"Date au-delà de l'an {MAX_YEAR}.")
        other = "julian" if used == "gregorian" else "gregorian"
        label = EXCEL_LABELS.get(kind) or ("Jour julien modifié (MJD)" if kind == "mjd" else "Jour julien (JD)")
        text_output = iso_date(year, month, day) + (f" {format_time(seconds)} UT" if seconds else "")
        metadata = {
            "kind": kind,
            "label": label,
            "date_fr": f"{weekday(jdn)} {french_date(year, month, day)}" + (f" à {format_time(seconds)} UT" if seconds else ""),
            "calendar": CALENDAR_LABELS[used],
            "weekday": weekday(jdn),
            "jd": format_decimal(jd),
            "jdn": jdn,
            "mjd": format_decimal(jd - MJD_OFFSET),
            "other_calendar": f"{iso_date(*date_from_jdn(jdn, other))} ({CALENDAR_LABELS[other]})",
        }
        metadata["summary"] = f"{label} {digits} -> {metadata['date_fr']} ({metadata['calendar']})"
        return self._make_result(text_output, 1.0, {"mode": "to_date", "number_type": kind, "calendar": calendar}, metadata,
                                 result_id=f"result_{kind}")

    def _ordinal_reading(self, value: Decimal, digits: str, calendar: str) -> Dict[str, Any]:
        plain = digits.lstrip("+")
        if not plain.isdigit() or len(plain) not in (4, 5, 7):
            raise ValueError("Un quantième s'écrit AAJJJ (5 chiffres) ou AAAAJJJ (7 chiffres).")
        if len(plain) == 7:
            year = int(plain[:4])
        else:
            year = _year_from_token(plain[:-3])
        day_of_year = int(plain[-3:])
        used = "gregorian" if calendar == "auto" else calendar
        if calendar == "auto" and year < 1583:
            used = "julian"
        first = jdn_from_date(year, 1, 1, used)
        length = jdn_from_date(year + 1, 1, 1, used) - first
        if not 1 <= day_of_year <= length:
            raise ValueError(f"L'année {year} n'a que {length} jours.")
        jdn = first + day_of_year - 1
        y, m, d = date_from_jdn(jdn, used)
        label = "Quantième (AAJJJ)" if len(plain) != 7 else "Quantième (AAAAJJJ)"
        metadata = {
            "kind": "ordinal",
            "label": label,
            "date_fr": f"{weekday(jdn)} {french_date(y, m, d)}",
            "calendar": CALENDAR_LABELS[used],
            "weekday": weekday(jdn),
            "day_of_year": day_of_year,
            "jdn": jdn,
        }
        metadata["summary"] = f"{label} {digits} -> {metadata['date_fr']}"
        return self._make_result(iso_date(y, m, d), 1.0, {"mode": "to_date", "number_type": "ordinal", "calendar": calendar},
                                 metadata, result_id="result_ordinal")


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return JulianDayPlugin().execute(inputs)
