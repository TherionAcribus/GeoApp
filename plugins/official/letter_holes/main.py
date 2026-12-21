"""Plugin : trous dans les lettres — compte les surfaces fermées des caractères.

Convention (caractères d'imprimerie usuels, comme Arial) :
- majuscules : A D O P Q R = 1, B = 2 ;
- minuscules : a b d e g o p q = 1 ;
- chiffres : 0 4 6 9 = 1, 8 = 2.
Les lettres accentuées comptent comme leur lettre de base (les accents ne
ferment rien), æ et œ comme leurs deux lettres, ø comme o.

Ce qui varie d'une police ou d'une écriture à l'autre est réglable : 4 ouvert
(0) ou fermé (1), g à une boucle (1) ou à deux (2, g d'imprimerie classique),
casse (comme écrit, tout en majuscules, tout en minuscules), symboles (# = 1,
@ = 1, % = 2, & = 2) comptés ou non.

Sortie : le nombre de trous de chaque mot, le total, et le détail lettre par
lettre.
"""

from __future__ import annotations

import re
import time
import unicodedata
from typing import Any, Dict, List, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

UPPER = {"A": 1, "B": 2, "D": 1, "O": 1, "P": 1, "Q": 1, "R": 1}
LOWER = {"a": 1, "b": 1, "d": 1, "e": 1, "g": 1, "o": 1, "p": 1, "q": 1}
DIGITS = {"0": 1, "4": 1, "6": 1, "8": 2, "9": 1}
SYMBOLS = {"#": 1, "@": 1, "%": 2, "&": 2}
LIGATURES = {"æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ø": "o", "Ø": "O", "ß": "ss"}


def base_letters(char: str) -> str:
    """Lettre(s) de base d'un caractère : accents retirés, ligatures décomposées."""
    if char in LIGATURES:
        return LIGATURES[char]
    decomposed = unicodedata.normalize("NFD", char)
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn") or char


def holes(char: str, *, four_open: bool = False, double_g: bool = False, symbols: bool = False) -> int:
    total = 0
    for c in base_letters(char):
        if c == "4":
            total += 0 if four_open else 1
        elif c == "g":
            total += 2 if double_g else 1
        elif c in UPPER:
            total += UPPER[c]
        elif c in LOWER:
            total += LOWER[c]
        elif c in DIGITS:
            total += DIGITS[c]
        elif symbols and c in SYMBOLS:
            total += SYMBOLS[c]
    return total


def apply_case(text: str, case: str) -> str:
    if case == "upper":
        return text.upper()
    if case == "lower":
        return text.lower()
    return text


def words_of(text: str, symbols: bool) -> List[str]:
    extra = re.escape("".join(SYMBOLS)) if symbols else ""
    return re.findall(rf"[\w{extra}]+", text)


class LetterHolesPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "letter_holes"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        case = str(inputs.get("case", "as_written") or "as_written").lower()
        if case not in ("as_written", "upper", "lower"):
            return self._error_response("Casse : as_written, upper ou lower.", start)
        options = {
            "four_open": str(inputs.get("four", "closed") or "closed").lower() == "open",
            "double_g": str(inputs.get("g_shape", "single") or "single").lower() == "double",
            "symbols": bool(inputs.get("count_symbols", False)),
        }
        text = apply_case(text, case)
        words = words_of(text, options["symbols"])
        if not words:
            return self._error_response("Le texte ne contient ni lettre ni chiffre.", start)
        per_word: List[Tuple[str, int, str]] = []
        for word in words:
            counts = [holes(c, **options) for c in word]
            per_word.append((word, sum(counts), "".join(str(n) for n in counts)))
        total = sum(n for _w, n, _d in per_word)
        by_word = " ".join(str(n) for _w, n, _d in per_word)
        by_letter = " ".join(d for _w, _n, d in per_word)
        metadata = {
            "total": total,
            "words": [{"word": w, "holes": n, "letters": d} for w, n, d in per_word],
            "convention": self._convention(options),
        }
        parameters = {"case": case, "four": "open" if options["four_open"] else "closed",
                      "g_shape": "double" if options["double_g"] else "single", "count_symbols": options["symbols"]}
        results = [
            self._make_result(by_word, 0.9, {**parameters, "output": "words"}, {**metadata, "description": "trous de chaque mot"},
                              result_id="result_1"),
            self._make_result(str(total), 0.85, {**parameters, "output": "total"}, {**metadata, "description": "total"},
                              result_id="result_2"),
            self._make_result(by_letter, 0.8, {**parameters, "output": "letters"},
                              {**metadata, "description": "trous de chaque lettre"}, result_id="result_3"),
        ]
        order = {"words": 0, "total": 1, "letters": 2}
        first = order.get(str(inputs.get("output", "words") or "words").lower(), 0)
        results.insert(0, results.pop(first))
        return self._ok_response(results, f"{total} trou(s) ; par mot : {by_word[:80]}", start)

    @staticmethod
    def _convention(options: Dict[str, bool]) -> str:
        parts = ["A D O P Q R = 1, B = 2", "a b d e o p q = 1", f"g = {2 if options['double_g'] else 1}",
                 f"0 6 9 = 1, 4 = {0 if options['four_open'] else 1}, 8 = 2"]
        if options["symbols"]:
            parts.append("# @ = 1, % & = 2")
        return " ; ".join(parts)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return LetterHolesPlugin().execute(inputs)
