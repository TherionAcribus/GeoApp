"""Numération maya : base 20, chiffres faits de points (1) et de barres (5), coquille pour 0.

Formes reconnues au décodage :

- **caractères Unicode** 𝋠…𝋳 (U+1D2E0 à U+1D2F3, valeurs 0 à 19) : des glyphes collés forment
  un nombre, le plus fort d'abord ; ils sont remplacés sur place dans le texte
  (« N 𝋢𝋨° 𝋢𝋱.𝋦𝋣 » donne « N 48° 51.123 ») ;
- **points et barres** en texte, en ligne : un chiffre par groupe (« ••— » = 7, « 0 » = coquille),
  les positions d'un nombre séparées par des espaces, les nombres par « / » ou un retour à la
  ligne ; ou **en colonne** comme sur les stèles : un étage par bloc de lignes, les étages
  séparés par une ligne vide, le plus fort en haut ;
- **notation moderne** des chiffres séparés : « 2.8 », « 12.0.5 » (chaque chiffre < 20).

Lectures : valeur en base 20 pure (comme GC Wizard) ; **compte long** du calendrier, où la
3e position vaut 18 × 20 = 360 (kin, winal, tun, katun, baktun), relisible par le plugin
``julian_day`` ; lettres A = 1 quand tous les nombres vont de 1 à 26.

Encodage : chaque nombre décimal d'un texte est récrit en glyphes Unicode, sur place ; aussi en
points et barres, et en chiffres séparés.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving.positional_numerals import (
        PlaceNumber, from_digits, letters_reading, parse_separated_digits, replace_numbers, to_digits,
    )
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving.positional_numerals import (
        PlaceNumber, from_digits, letters_reading, parse_separated_digits, replace_numbers, to_digits,
    )

BASE = 20
GLYPH_ZERO = 0x1D2E0
GLYPHS = "".join(chr(GLYPH_ZERO + value) for value in range(20))
_GLYPH_RUN = re.compile(f"[{GLYPHS}]+")

DOTS = ".•·●∙⋅o*"
BARS = {"-": 1, "_": 1, "—": 1, "–": 1, "─": 1, "━": 1, "▬": 1, "|": 1, "=": 2, "≡": 3}
ZEROS = "0OØø@θ◎⊙"
DOT_DISPLAY, BAR_DISPLAY = "•", "—"
LONG_COUNT_MIN_PLACES = 5
LONG_COUNT_NAMES = ("kin", "winal", "tun", "katun", "baktun", "piktun", "kalabtun", "kinchiltun", "alautun")


def glyphs_to_digits(run: str) -> List[int]:
    return [ord(char) - GLYPH_ZERO for char in run]


def render_glyphs(value: int) -> str:
    return "".join(GLYPHS[digit] for digit in to_digits(value, BASE))


def render_dots_bars(digit: int) -> str:
    if digit == 0:
        return "0"
    bars, dots = divmod(digit, 5)
    return DOT_DISPLAY * dots + BAR_DISPLAY * bars


def render_number_dots_bars(value: int) -> str:
    return " ".join(render_dots_bars(digit) for digit in to_digits(value, BASE))


def long_count_value(places: List[int]) -> Optional[int]:
    """Valeur en jours du compte long (la 2e position, le winal, doit être < 18).

    Seulement pour une date complète (au moins 5 positions, baktun.katun.tun.winal.kin) : sur
    un nombre plus court, la lecture calendaire n'a pas de sens.
    """
    if len(places) < LONG_COUNT_MIN_PLACES:
        return None
    digits = places[::-1]          # kin d'abord
    if digits[1] >= 18:
        return None
    weight, total = 1, 0
    for position, digit in enumerate(digits):
        total += digit * weight
        weight *= 18 if position == 1 else 20
    return total


def long_count_label(places: List[int]) -> str:
    names = LONG_COUNT_NAMES[:len(places)][::-1]
    return " ".join(f"{digit} {name}" for digit, name in zip(places, names))


# ─────────────────────────────────────────────────────────────────────────────
# Points et barres
# ─────────────────────────────────────────────────────────────────────────────

def parse_digit(token: str) -> int:
    """Un chiffre écrit en points et barres (l'ordre des signes ne compte pas)."""
    if token in ZEROS:
        return 0
    dots = bars = 0
    for char in token:
        if char in DOTS:
            dots += 1
        elif char in BARS:
            bars += BARS[char]
        else:
            raise ValueError(f"Signe inconnu « {char} » dans « {token} ».")
    value = dots + 5 * bars
    if value > 19:
        raise ValueError(f"« {token} » vaut {value} : un chiffre maya va de 0 à 19 "
                         "(au plus 4 points et 3 barres).")
    return value


_NOTATION_CHARS = set(DOTS) | set(BARS) | set(ZEROS) | set(" \t\r\n/")


def is_dots_bars(text: str) -> bool:
    stripped = text.strip()
    return bool(stripped) and all(char in _NOTATION_CHARS for char in stripped) \
        and any(char in DOTS or char in BARS for char in stripped)


def _is_vertical(text: str) -> bool:
    lines = [line.strip() for line in text.replace("\r", "").split("\n")]
    filled = [line for line in lines if line]
    if len(filled) < 2 or any(re.search(r"\s", line) for line in filled):
        return False
    blocks = [block for block in re.split(r"\n\s*\n", text.replace("\r", "").strip()) if block.strip()]
    if len(blocks) >= 2 and any(len(block.strip().split("\n")) >= 2 for block in blocks):
        return True
    # Un seul étage : une ligne de points au-dessus d'une ligne de barres.
    for upper, lower in zip(filled, filled[1:]):
        if all(c in DOTS for c in upper) and all(c in BARS for c in lower):
            return True
    return False


def parse_vertical(text: str) -> List[PlaceNumber]:
    numbers = []
    for chunk in re.split(r"\n\s*/\s*\n|^\s*/\s*$", text.replace("\r", ""), flags=re.MULTILINE):
        blocks = [block for block in re.split(r"\n\s*\n", chunk.strip()) if block.strip()]
        if blocks:
            places = [parse_digit("".join(block.split())) for block in blocks]
            numbers.append(PlaceNumber(places, source=" | ".join(" ".join(b.split()) for b in blocks)))
    return numbers


def parse_inline(text: str) -> List[PlaceNumber]:
    numbers = []
    for chunk in re.split(r"[/\n]", text.replace("\r", "")):
        tokens = chunk.split()
        if tokens:
            numbers.append(PlaceNumber([parse_digit(token) for token in tokens], source=chunk.strip()))
    return numbers


# ─────────────────────────────────────────────────────────────────────────────
# Plugin
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Reading:
    numbers: List[PlaceNumber]
    form: str
    text_output: Optional[str] = None      # texte avec les nombres remplacés sur place
    notes: List[str] = field(default_factory=list)


class MayaNumeralsPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "maya_numerals"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "")
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        try:
            if mode == "encode":
                return self._encode(text, start)
            if mode != "decode":
                return self._error_response(f"Mode '{mode}' non pris en charge.", start)
            return self._decode(text, inputs, start)
        except ValueError as exc:
            return self._error_response(str(exc), start)

    # ------------------------------------------------------------------
    def _readings(self, text: str, layout: str) -> List[Reading]:
        if _GLYPH_RUN.search(text):
            numbers = [PlaceNumber(glyphs_to_digits(m.group(0)), source=m.group(0)) for m in _GLYPH_RUN.finditer(text)]
            replaced = _GLYPH_RUN.sub(lambda m: str(from_digits(glyphs_to_digits(m.group(0)), BASE)), text)
            readings = [Reading(numbers, "caractères Unicode", replaced)]
            runs = [m.group(0) for m in _GLYPH_RUN.finditer(text)]
            if any(len(run) > 1 for run in runs) and all(d <= 9 for run in runs for d in glyphs_to_digits(run)):
                # Glyphe par glyphe : un chiffre décimal chacun (« 𝋤𝋨 » lu 4 puis 8).
                digit_text = _GLYPH_RUN.sub(lambda m: "".join(str(d) for d in glyphs_to_digits(m.group(0))), text)
                single = [PlaceNumber([d], source=GLYPHS[d]) for run in runs for d in glyphs_to_digits(run)]
                readings.append(Reading(single, "un glyphe = un chiffre décimal", digit_text))
            return readings
        modern = parse_separated_digits(text, BASE)
        if modern:
            return [Reading(modern, "chiffres séparés (base 20)")]
        if is_dots_bars(text):
            vertical = layout == "vertical" or (layout == "auto" and _is_vertical(text))
            if vertical:
                return [Reading(parse_vertical(text), "points et barres en colonne (le plus fort en haut)")]
            numbers = parse_inline(text)
            readings = [Reading(numbers, "points et barres en ligne (positions séparées par des espaces)")]
            if any(len(number.places) > 1 for number in numbers):
                split = [PlaceNumber([digit], source=render_dots_bars(digit))
                         for number in numbers for digit in number.places]
                readings.append(Reading(split, "points et barres, chaque groupe étant un nombre"))
            return readings
        raise ValueError(
            "Aucun nombre maya : glyphes 𝋠…𝋳, points et barres (« ••— » = 7, « 0 » = coquille, "
            "positions séparées par des espaces, nombres par « / ») ou chiffres séparés (« 12.0.5 »). "
            "Pour écrire un nombre en maya, choisissez « Encoder »."
        )

    def _decode(self, text: str, inputs: Dict[str, Any], start: float) -> Dict[str, Any]:
        layout = str(inputs.get("layout", "auto") or "auto").lower()
        readings = self._readings(text, layout)
        results: List[Dict[str, Any]] = []
        for index, reading in enumerate(readings):
            values = [number.integer(BASE) for number in reading.numbers]
            output = reading.text_output if reading.text_output is not None else " ".join(map(str, values))
            metadata: Dict[str, Any] = {
                "form": reading.form,
                "numbers": [
                    {"source": n.source, "digits": ".".join(map(str, n.places)), "value": v}
                    for n, v in zip(reading.numbers, values)
                ],
            }
            results.append(self._make_result(output, 0.9 if index == 0 else 0.55,
                                             {"mode": "decode", "reading": "base20"}, metadata,
                                             result_id=f"result_{len(results) + 1}"))
            if index == 0:
                results.extend(self._extra_readings(reading, values, len(results)))
        summary = f"{len(readings[0].numbers)} nombre(s) maya lu(s) ({readings[0].form})"
        return self._ok_response(results, summary, start)

    def _extra_readings(self, reading: Reading, values: List[int], offset: int) -> List[Dict[str, Any]]:
        extra = []
        counts = [long_count_value(number.places) for number in reading.numbers]
        if any(count is not None for count in counts):
            parts = []
            details = []
            for number, count in zip(reading.numbers, counts):
                if count is None:
                    parts.append(str(number.integer(BASE)))
                    continue
                parts.append(str(count))
                details.append({"long_count": ".".join(map(str, number.places)),
                                "units": long_count_label(number.places), "days": count})
            extra.append(self._make_result(
                " ".join(parts), 0.6, {"mode": "decode", "reading": "long_count"},
                {"form": "compte long du calendrier (3e position × 18 : 1 tun = 360 jours)",
                 "long_counts": details,
                 "note": "pour la date, donner le compte long pointé (ex. 13.0.0.0.0) au plugin julian_day"},
                result_id=f"result_{offset + len(extra) + 1}",
            ))
        letters = letters_reading(values)
        if letters:
            extra.append(self._make_result(letters, 0.5, {"mode": "decode", "reading": "letters"},
                                           {"form": "lettres A = 1 … Z = 26"},
                                           result_id=f"result_{offset + len(extra) + 1}"))
        return extra

    def _encode(self, text: str, start: float) -> Dict[str, Any]:
        values = [int(match) for match in re.findall(r"\d+", text)]
        if not values:
            raise ValueError("Aucun nombre à écrire en maya : donnez des nombres décimaux (ex. « N 48° 51.123 »).")
        glyph_text = replace_numbers(text, render_glyphs)
        results = [
            self._make_result(glyph_text, 1.0, {"mode": "encode", "output": "unicode"},
                              {"format": "glyphes Unicode 𝋠…𝋳, chaque nombre remplacé sur place",
                               "note": "les zéros de tête disparaissent (002 s'écrit comme 2)"},
                              result_id="result_unicode"),
            self._make_result(" / ".join(render_number_dots_bars(v) for v in values), 1.0,
                              {"mode": "encode", "output": "dots_bars"},
                              {"format": "points et barres (« 0 » = coquille, positions séparées par des espaces, "
                                         "nombres par « / »)"},
                              result_id="result_dots_bars"),
            self._make_result(" ".join(".".join(map(str, to_digits(v, BASE))) for v in values), 1.0,
                              {"mode": "encode", "output": "digits"},
                              {"format": "chiffres de base 20 séparés par des points, le plus fort d'abord"},
                              result_id="result_digits"),
        ]
        return self._ok_response(results, f"{len(values)} nombre(s) écrit(s) en maya", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return MayaNumeralsPlugin().execute(inputs)
