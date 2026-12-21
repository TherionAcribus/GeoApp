"""Chronogramme : additionne les lettres qui sont des chiffres romains.

Dans un chronogramme, une date est cachée dans une phrase : on additionne
les valeurs de toutes les lettres I, V, X, L, C, D et M, sans tenir compte
de l'ordre (pas de soustraction comme dans IV). Classiquement, ces lettres
sont écrites en majuscules dans le texte (« LorD haVe MerCIe Vpon Vs » =
1666). Conventions de l'époque, en option : U compte comme V, J comme I,
W comme deux V (10).

Comptage :

- ``uppercase`` : seulement les lettres en majuscule (le cas classique) ;
- ``all`` : toutes les lettres, quelle que soit leur casse ;
- ``auto`` : les deux, si le texte mélange majuscules et minuscules.

Le total est donné pour tout le texte et, ligne par ligne, pour les
énigmes où chaque ligne donne un nombre.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, parse_bool, remove_diacritics
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, parse_bool, remove_diacritics

ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
ORDER = "MDCLXVI"


def letter_values(u_as_v: bool, j_as_i: bool, w_as_vv: bool) -> Dict[str, Tuple[int, str]]:
    """Lettre majuscule -> (valeur, chiffres romains équivalents)."""
    values = {letter: (value, letter) for letter, value in ROMAN_VALUES.items()}
    if u_as_v:
        values["U"] = (5, "V")
    if j_as_i:
        values["J"] = (1, "I")
    if w_as_vv:
        values["W"] = (10, "VV")
    return values


def count_line(line: str, values: Dict[str, Tuple[int, str]], uppercase_only: bool) -> Tuple[int, str]:
    total, numerals = 0, []
    for char in remove_diacritics(line):
        if uppercase_only and not char.isupper():
            continue
        entry = values.get(char.upper())
        if entry:
            total += entry[0]
            numerals.append(entry[1])
    return total, "".join(numerals)


def sorted_numerals(numerals: str) -> str:
    return "".join(sorted(numerals, key=ORDER.index))


class ChronogramPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "chronogram"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        if mode not in {"decode", "detect"}:
            return self._error_response("Seul le décodage est disponible.", start)
        counting = str(inputs.get("letters", "auto") or "auto").lower()
        if counting not in {"auto", "uppercase", "all"}:
            return self._error_response("Lettres comptées : auto, uppercase ou all", start)
        output_format = str(inputs.get("format", "total") or "total").lower()
        values = letter_values(
            parse_bool(inputs.get("u_as_v", True)),
            parse_bool(inputs.get("j_as_i", True)),
            parse_bool(inputs.get("w_as_vv", True)),
        )

        has_upper = any(char.isupper() for char in text)
        has_lower = any(char.islower() for char in text)
        if counting == "auto":
            modes = ["uppercase", "all"] if has_upper and has_lower else ["all"]
        else:
            modes = [counting]
        if modes == ["uppercase"] and not has_upper:
            return self._error_response("Aucune majuscule dans le texte : choisissez « toutes les lettres ».", start)

        results = []
        for counted in modes:
            lines = [line for line in text.splitlines() if line.strip()]
            per_line = [count_line(line, values, counted == "uppercase") for line in lines]
            total = sum(value for value, _ in per_line)
            numerals = "".join(n for _, n in per_line)
            if not numerals:
                continue
            if output_format == "lines" and len(lines) > 1:
                output = " ".join(str(value) for value, _ in per_line)
            elif output_format == "detailed":
                rows = [f"{line.strip()} → {sorted_numerals(n) or '—'} = {value}" for line, (value, n) in zip(lines, per_line)]
                output = "\n".join(rows + ([f"Total : {total}"] if len(lines) > 1 else []))
            else:
                output = str(total)
            label = "lettres en majuscule" if counted == "uppercase" else "toutes les lettres"
            results.append(self._make_result(
                text_output=output,
                # le comptage des majuscules est le sens habituel d'un chronogramme
                confidence=0.8 if counted == "uppercase" or len(modes) == 1 else 0.5,
                parameters={"mode": "decode", "letters": counted, "format": output_format},
                metadata={
                    "description": f"Chronogramme ({label}) : {sorted_numerals(numerals)} = {total}",
                    "total": total,
                    "numerals": sorted_numerals(numerals),
                    "line_totals": [value for value, _ in per_line],
                },
                result_id=f"result_{len(results) + 1}",
            ))
        if not results:
            return self._error_response("Aucune lettre I, V, X, L, C, D, M dans le texte.", start)
        return self._ok_response(results, results[0]["metadata"]["description"], start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return ChronogramPlugin().execute(inputs)
