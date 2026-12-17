"""Numération babylonienne : base 60, chiffres faits de clous (1) et de chevrons (10).

Formes reconnues au décodage :

- **cunéiforme Unicode** : 𒁹 (1) et 𒌋 (10) répétés, comme sur Wikipédia (𒌋𒌋𒁹𒁹𒁹 = 23), ou les
  signes groupés 𒈫 𒐈…𒐎 / 𒐕…𒐝 (2 à 9) et 𒎙 𒌍 𒐏 𒐐 (20 à 50). Les positions d'un nombre sont
  séparées par une espace (𒁹𒁹 𒌋𒌋𒁹𒁹𒁹 𒁹𒁹𒁹 = 2×3600 + 23×60 + 3 = 8583), une position vide
  s'écrit avec le signe tardif 𒑲 (ou 𒑱). Les nombres sont remplacés sur place dans le texte ;
- **clous en ASCII** : « Y » (ou T ▼ V I |) pour 1, « < » pour 10 (« « » pour 20), « 0 » ou « _ »
  pour une position vide ; positions séparées par des espaces, nombres par « / » ou une ligne ;
- **notation moderne** : « 2,23,3 », « 2:23:3 », et « 1;24,51,10 » avec la partie
  fractionnaire après le point-virgule (chaque chiffre < 60).

Les Babyloniens n'écrivaient pas de virgule : la position des unités se devinait. Une seconde
lecture place donc les unités sur la première position (« 1 24 51 10 » = 1;24,51,10 = √2 de la
tablette YBC 7289). Lettres A = 1 quand tous les nombres vont de 1 à 26.

Encodage : chaque nombre décimal d'un texte est récrit en cunéiforme, sur place ; aussi en clous
ASCII et en notation moderne.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Dict, List, Optional

try:
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving.positional_numerals import (
        PlaceNumber, format_fraction, letters_reading, parse_separated_digits, replace_numbers, to_digits,
    )
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving.positional_numerals import (
        PlaceNumber, format_fraction, letters_reading, parse_separated_digits, replace_numbers, to_digits,
    )

BASE = 60
ONE, TEN, ZERO_SIGN = "\U00012079", "\U0001230B", "\U00012472"
SIGN_VALUES: Dict[str, int] = {ONE: 1, "\U0001222B": 2, TEN: 10, "\U00012399": 20, "\U0001230D": 30,
                               "\U0001240F": 40, "\U00012410": 50}
SIGN_VALUES.update({chr(0x12408 + i): 3 + i for i in range(7)})        # 𒐈…𒐎 = 3 à 9
SIGN_VALUES.update({chr(0x12415 + i): 1 + i for i in range(9)})        # 𒐕…𒐝 = 1 à 9 (GESH2)
ZERO_SIGNS = {"\U00012471", "\U00012472"}
COMPACT_ONES = {1: ONE, 2: "\U0001222B", **{3 + i: chr(0x12408 + i) for i in range(7)}}
COMPACT_TENS = {1: TEN, 2: "\U00012399", 3: "\U0001230D", 4: "\U0001240F", 5: "\U00012410"}

_SIGN_CLASS = "".join(sorted(SIGN_VALUES)) + "".join(sorted(ZERO_SIGNS))
# Positions collées par une seule espace : un nombre.
_CUNEIFORM_NUMBER = re.compile(f"[{_SIGN_CLASS}]+(?: [{_SIGN_CLASS}]+)*")

ASCII_ONES = set("YyT▼▽VvI|")
ASCII_TENS = {"<": 1, "‹": 1, "◁": 1, "◀": 1, "≺": 1, "«": 2}
ASCII_ZEROS = set("0_-∅")


def place_from_signs(group: str) -> int:
    if group and all(char in ZERO_SIGNS for char in group):
        return 0
    value = sum(SIGN_VALUES.get(char, 0) for char in group)
    if value > 59:
        raise ValueError(f"« {group} » vaut {value} : une position babylonienne va de 0 à 59.")
    return value


def place_from_ascii(token: str) -> int:
    if token and all(char in ASCII_ZEROS for char in token):
        return 0
    value = 0
    for char in token:
        if char in ASCII_ONES:
            value += 1
        elif char in ASCII_TENS:
            value += 10 * ASCII_TENS[char]
        else:
            raise ValueError(f"Signe inconnu « {char} » dans « {token} ».")
    if value > 59:
        raise ValueError(f"« {token} » vaut {value} : une position babylonienne va de 0 à 59.")
    return value


def render_place(digit: int, compact: bool = False) -> str:
    if digit == 0:
        return ZERO_SIGN
    tens, ones = divmod(digit, 10)
    if compact:
        return (COMPACT_TENS[tens] if tens else "") + (COMPACT_ONES[ones] if ones else "")
    return TEN * tens + ONE * ones


def render_number(value: int, compact: bool = False) -> str:
    return " ".join(render_place(digit, compact) for digit in to_digits(value, BASE))


def render_ascii(value: int) -> str:
    return " ".join("0" if d == 0 else "<" * (d // 10) + "Y" * (d % 10) for d in to_digits(value, BASE))


_ASCII_CHARS = ASCII_ONES | set(ASCII_TENS) | ASCII_ZEROS | set(" \t\r\n/")


def is_ascii_wedges(text: str) -> bool:
    stripped = text.strip()
    return bool(stripped) and all(char in _ASCII_CHARS for char in stripped) \
        and any(char in ASCII_ONES or char in ASCII_TENS for char in stripped)


@dataclass
class Reading:
    numbers: List[PlaceNumber]
    form: str
    text_output: Optional[str] = None
    notes: List[str] = field(default_factory=list)


class BabylonianNumeralsPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "babylonian_numerals"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "")
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        try:
            if mode == "encode":
                compact = str(inputs.get("glyph_style", "wedges") or "wedges").lower() == "compact"
                return self._encode(text, compact, start)
            if mode != "decode":
                return self._error_response(f"Mode '{mode}' non pris en charge.", start)
            return self._decode(text, start)
        except ValueError as exc:
            return self._error_response(str(exc), start)

    # ------------------------------------------------------------------
    def _readings(self, text: str) -> List[Reading]:
        if _CUNEIFORM_NUMBER.search(text):
            numbers = []
            for match in _CUNEIFORM_NUMBER.finditer(text):
                numbers.append(PlaceNumber([place_from_signs(g) for g in match.group(0).split(" ")],
                                           source=match.group(0)))
            replaced = _CUNEIFORM_NUMBER.sub(
                lambda m: str(PlaceNumber([place_from_signs(g) for g in m.group(0).split(" ")]).integer(BASE)), text)
            readings = [Reading(numbers, "cunéiforme Unicode", replaced)]
            if any(len(number.places) > 1 for number in numbers):
                split_text = _CUNEIFORM_NUMBER.sub(
                    lambda m: " ".join(str(place_from_signs(g)) for g in m.group(0).split(" ")), text)
                split = [PlaceNumber([digit]) for number in numbers for digit in number.places]
                readings.append(Reading(split, "cunéiforme, chaque groupe étant un nombre", split_text))
            return readings
        modern = parse_separated_digits(text, BASE, point=";", separators=",:.")
        if modern:
            return [Reading(modern, "notation moderne (base 60)")]
        if is_ascii_wedges(text):
            numbers = []
            for chunk in re.split(r"[/\n]", text.replace("\r", "")):
                tokens = chunk.split()
                if tokens:
                    numbers.append(PlaceNumber([place_from_ascii(t) for t in tokens], source=chunk.strip()))
            readings = [Reading(numbers, "clous en ASCII (positions séparées par des espaces)")]
            if any(len(number.places) > 1 for number in numbers):
                split = [PlaceNumber([digit]) for number in numbers for digit in number.places]
                readings.append(Reading(split, "clous en ASCII, chaque groupe étant un nombre"))
            return readings
        raise ValueError(
            "Aucun nombre babylonien : cunéiforme 𒁹 𒌋 (positions séparées par une espace), clous ASCII "
            "(« <<YYY » = 23) ou notation moderne (« 2,23,3 », « 1;24,51,10 »). "
            "Pour écrire un nombre en babylonien, choisissez « Encoder »."
        )

    def _decode(self, text: str, start: float) -> Dict[str, Any]:
        readings = self._readings(text)
        results: List[Dict[str, Any]] = []
        for index, reading in enumerate(readings):
            values = [number.value(BASE) for number in reading.numbers]
            shown = [format_fraction(value) for value in values]
            output = reading.text_output if reading.text_output is not None else " ".join(shown)
            metadata = {
                "form": reading.form,
                "numbers": [
                    {"source": n.source, "sexagesimal": self._sexagesimal(n), "value": s}
                    for n, s in zip(reading.numbers, shown)
                ],
            }
            results.append(self._make_result(output, 0.9 if index == 0 else 0.55,
                                             {"mode": "decode", "reading": "base60"}, metadata,
                                             result_id=f"result_{len(results) + 1}"))
            if index == 0:
                results.extend(self._extra_readings(reading, values, len(results)))
        summary = f"{len(readings[0].numbers)} nombre(s) babylonien(s) lu(s) ({readings[0].form})"
        return self._ok_response(results, summary, start)

    @staticmethod
    def _sexagesimal(number: PlaceNumber) -> str:
        text = ",".join(map(str, number.places))
        if number.fraction:
            text += ";" + ",".join(map(str, number.fraction))
        return text

    def _extra_readings(self, reading: Reading, values: List[Fraction], offset: int) -> List[Dict[str, Any]]:
        extra = []
        floating = [n for n in reading.numbers if len(n.places) >= 2 and not n.fraction]
        if floating:
            parts = []
            for number in reading.numbers:
                if len(number.places) >= 2 and not number.fraction:
                    shifted = PlaceNumber(number.places[:1], number.places[1:])
                    parts.append(format_fraction(shifted.value(BASE)))
                else:
                    parts.append(format_fraction(number.value(BASE)))
            extra.append(self._make_result(
                " ".join(parts), 0.5, {"mode": "decode", "reading": "floating"},
                {"form": "unités sur la première position (les Babyloniens n'écrivaient pas de virgule)",
                 "example": "1 24 51 10 = 1;24,51,10 ≈ 1,41421296 (√2, tablette YBC 7289)"},
                result_id=f"result_{offset + 1}",
            ))
        integers = [int(v) for v in values if v.denominator == 1]
        letters = letters_reading(integers) if len(integers) == len(values) else None
        if letters:
            extra.append(self._make_result(letters, 0.5, {"mode": "decode", "reading": "letters"},
                                           {"form": "lettres A = 1 … Z = 26"},
                                           result_id=f"result_{offset + len(extra) + 1}"))
        return extra

    def _encode(self, text: str, compact: bool, start: float) -> Dict[str, Any]:
        values = [int(match) for match in re.findall(r"\d+", text)]
        if not values:
            raise ValueError("Aucun nombre à écrire en babylonien : donnez des nombres décimaux "
                             "(ex. « N 48° 51.123 »).")
        style = "signes groupés (𒐏𒐍 = 48)" if compact else "clous et chevrons répétés (𒌋𒌋𒌋𒌋𒁹… = 48)"
        results = [
            self._make_result(replace_numbers(text, lambda v: render_number(v, compact)), 1.0,
                              {"mode": "encode", "output": "unicode"},
                              {"format": f"cunéiforme Unicode, {style}, positions séparées par une espace, "
                                         "𒑲 pour une position vide",
                               "note": "les zéros de tête disparaissent (002 s'écrit comme 2)"},
                              result_id="result_unicode"),
            self._make_result(" / ".join(render_ascii(v) for v in values), 1.0,
                              {"mode": "encode", "output": "ascii"},
                              {"format": "clous ASCII : Y = 1, < = 10, 0 = position vide ; nombres séparés par « / »"},
                              result_id="result_ascii"),
            self._make_result(" ".join(",".join(map(str, to_digits(v, BASE))) for v in values), 1.0,
                              {"mode": "encode", "output": "modern"},
                              {"format": "notation moderne : positions de base 60 séparées par des virgules"},
                              result_id="result_modern"),
        ]
        return self._ok_response(results, f"{len(values)} nombre(s) écrit(s) en babylonien", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return BabylonianNumeralsPlugin().execute(inputs)
