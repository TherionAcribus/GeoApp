"""Plugin : numérations du monde (Unicode) -> chiffres arabes, et inversement.

Décodage : chaque suite de signes d'une même numération est remplacée par sa
valeur ; le reste du texte est gardé. En automatique, les lettres grecques,
hébraïques et cyrilliques ne sont converties que si elles portent le signe
de nombre (keraia ʹ ou ͵, geresh ׳ / gershayim ״, titlo ҃ ou ҂), et le coréen
que s'il contient un multiplicateur (십, 백, 천, 만…) : sinon ce sont des mots.
L'arménien n'est converti que sur demande.

Encodage : chaque nombre (chiffres 0-9) du texte est écrit dans la numération
choisie.
"""

from __future__ import annotations

import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

try:
    from . import numerals as N  # type: ignore[import-not-found]
except ImportError:
    import numerals as N  # type: ignore[no-redef]

SYSTEMS: Dict[str, str] = {
    "digits": "Chiffres d'une écriture (devanagari, arabe, thaï…)",
    "chinese": "Chinois / japonais",
    "korean": "Coréen (sino-coréen)",
    "tamil": "Tamoul traditionnel (௰ ௱ ௲)",
    "ethiopic": "Éthiopien (guèze)",
    "egyptian": "Hiéroglyphes égyptiens",
    "aegean": "Nombres égéens (linéaire B)",
    "attic": "Nombres attiques (acrophoniques)",
    "suzhou": "Chiffres de Suzhou",
    "rods": "Baguettes à calculer",
    "greek": "Grec (alphabétique)",
    "hebrew": "Hébreu (alphabétique)",
    "armenian": "Arménien (alphabétique)",
    "cyrillic": "Cyrillique (slavon)",
}
ENCODERS: Dict[str, str] = {
    **{f"digits:{key}": f"Chiffres {label}" for key, (label, _) in N.DIGIT_SCRIPTS.items()},
    "chinese": "Chinois (一 二 十 百 千 万)",
    "financial": "Chinois financier (壹 贰 拾 佰 仟)",
    "japanese": "Japonais (一 十 百 千 万 億, sans zéro)",
    "korean": "Coréen (일 이 십 백 천 만)",
    "tamil": "Tamoul traditionnel",
    "ethiopic": "Éthiopien",
    "egyptian": "Hiéroglyphes égyptiens",
    "aegean": "Nombres égéens",
    "suzhou": "Suzhou",
    "rods": "Baguettes à calculer",
    "greek": "Grec",
    "hebrew": "Hébreu",
    "armenian": "Arménien",
    "cyrillic": "Cyrillique",
}

_CJK = set(N.CJK_DIGITS) | set(N.CJK_SMALL) | set(N.CJK_LARGE) | set(N.CJK_SPECIAL)
_KOREAN = set(N.KOREAN_DIGITS) | set(N.KOREAN_SMALL) | set(N.KOREAN_LARGE)
_TAMIL_UNITS = set(N.TAMIL_SMALL) | set(N.TAMIL_LARGE)
_ETHIOPIC = set(N.ETHIOPIC_DIGITS) | {"፻", "፼"}
_GREEK_LETTERS = set(N.GREEK) | {c.upper() for c in N.GREEK if c != "ς"} | {"Ϛ", "Ϝ", "Ϟ", "Ϙ", "Ϡ", "Ͳ"}
_HEBREW_LETTERS = set(N.HEBREW) | set(N.HEBREW_FINALS)
_CYRILLIC_LETTERS = set(N.CYRILLIC) | {c.upper() for c in N.CYRILLIC}


def classify(char: str) -> Optional[str]:
    """Numération « sans ambiguïté » d'un caractère (None pour les lettres d'alphabet)."""
    if char in N.EGYPTIAN:
        return "egyptian"
    if char in N.SUZHOU or char in N.SUZHOU_TENS:
        return "suzhou"
    if N.is_rod(char):
        return "rods"
    if N.is_aegean(char):
        return "aegean"
    if N.is_attic(char):
        return "attic"
    if char in _ETHIOPIC:
        return "ethiopic"
    if char in _TAMIL_UNITS:
        return "tamil"
    if char in _CJK:
        return "chinese"
    if N.is_digit_char(char):
        return "digits"
    return None


def _runs(text: str) -> List[Tuple[int, int, str]]:
    """(début, fin, numération) des suites de caractères numériques non ambigus."""
    runs: List[Tuple[int, int, str]] = []
    i = 0
    while i < len(text):
        system = classify(text[i])
        if system is None:
            i += 1
            continue
        j = i + 1
        while j < len(text):
            other = classify(text[j])
            if other == system or (system == "rods" and text[j] == "〇") or (system == "suzhou" and text[j] == "〇"):
                j += 1
            elif system == "digits" and other == "tamil" or system == "tamil" and other == "digits":
                system = "tamil"  # ௨௲ : chiffres tamouls + multiplicateurs
                j += 1
            elif system == "chinese" and text[j] == "〇" and other == "chinese":
                j += 1
            else:
                break
        runs.append((i, j, system))
        i = j
    return runs


def _word_runs(text: str, letters: set, marks: set, require_mark: bool) -> List[Tuple[int, int]]:
    spans = []
    for match in re.finditer("[" + re.escape("".join(letters | marks)) + "]+", text):
        chunk = match.group(0)
        if not any(c in letters for c in chunk):
            continue
        if require_mark and not any(c in marks for c in chunk):
            continue
        spans.append((match.start(), match.end()))
    return spans


def value_of(chunk: str, system: str, high_finals: bool = False):
    # Positionnels : les chiffres sont gardés tels quels (zéros de tête des coordonnées : ००२ -> 002).
    if system == "digits":
        return "".join(str(N.digit_value(c)) for c in chunk)
    if system == "chinese":
        if all(c in N.CJK_DIGITS for c in chunk) and len(chunk) > 1:
            return "".join(str(N.CJK_DIGITS[c]) for c in chunk)  # 二〇二四, 〇三五
        return N.parse_multiplicative(chunk, N.CJK_DIGITS, N.CJK_SMALL, N.CJK_LARGE, specials=N.CJK_SPECIAL)
    if system == "korean":
        return N.parse_multiplicative(chunk, N.KOREAN_DIGITS, N.KOREAN_SMALL, N.KOREAN_LARGE)
    if system == "tamil":
        return N.parse_multiplicative(chunk, N.TAMIL_DIGITS, N.TAMIL_SMALL, N.TAMIL_LARGE)
    if system == "ethiopic":
        return N.parse_ethiopic(chunk)
    if system in {"egyptian", "aegean", "attic"}:
        value = N.additive_value(chunk)
        return int(value) if value == int(value) else value  # type: ignore[return-value]
    if system == "suzhou":
        if len(chunk) == 1 and chunk in N.SUZHOU_TENS:
            return N.SUZHOU_TENS[chunk]
        return "".join("0" if c == "〇" else str(N.SUZHOU[c]) for c in chunk)
    if system == "rods":
        return "".join(str(N.rod_digit(c)) for c in chunk)
    if system == "greek":
        return N.parse_greek(chunk)
    if system == "hebrew":
        return N.parse_hebrew(chunk, high_finals)
    if system == "armenian":
        return N.parse_armenian(chunk)
    if system == "cyrillic":
        return N.parse_cyrillic(chunk)
    raise ValueError(system)


def encode_number(number: int, target: str) -> str:
    if target.startswith("digits:"):
        return N.encode_digits(number, target.split(":", 1)[1])
    if target in {"chinese", "financial", "japanese", "korean"}:
        return N.encode_cjk(number, target)
    functions: Dict[str, Callable[[int], str]] = {
        "tamil": N.encode_tamil, "ethiopic": N.encode_ethiopic, "egyptian": N.encode_egyptian,
        "aegean": N.encode_aegean, "suzhou": N.encode_suzhou, "rods": N.encode_rods, "greek": N.encode_greek,
        "hebrew": N.encode_hebrew, "armenian": N.encode_armenian, "cyrillic": N.encode_cyrillic,
    }
    if target not in functions:
        raise ValueError(f"Numération inconnue : {target}")
    return functions[target](number)


class NumeralSystemsPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "numeral_systems"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        system = str(inputs.get("system", "auto") or "auto").lower()
        try:
            if mode == "encode":
                return self._encode(text, system, start)
            if mode not in {"decode", "detect"}:
                return self._error_response(f"Mode '{mode}' non pris en charge.", start)
            return self._decode(text, system, bool(inputs.get("hebrew_high_finals")), start)
        except ValueError as exc:
            return self._error_response(str(exc), start)

    def _spans(self, text: str, system: str) -> List[Tuple[int, int, str]]:
        spans: List[Tuple[int, int, str]] = []
        if system in {"auto"} | {k for k in SYSTEMS if k not in {"greek", "hebrew", "armenian", "cyrillic", "korean"}}:
            spans.extend(run for run in _runs(text) if system == "auto" or run[2] == system)
        explicit = system != "auto"
        alphabetic = {
            "greek": (_GREEK_LETTERS, N.GREEK_KERAIA | N.GREEK_THOUSANDS - {","}),
            "hebrew": (_HEBREW_LETTERS, N.GERESH | N.GERSHAYIM),
            "cyrillic": (_CYRILLIC_LETTERS, N.CYRILLIC_MARKS),
        }
        for name, (letters, marks) in alphabetic.items():
            if system in {"auto", name}:
                spans.extend((a, b, name) for a, b in _word_runs(text, letters, marks, require_mark=not explicit))
        if system == "armenian":
            spans.extend((a, b, "armenian") for a, b in _word_runs(text, set(N.ARMENIAN), set(), False))
        if system in {"auto", "korean"}:
            for a, b in _word_runs(text, _KOREAN, set(), False):
                chunk = text[a:b]
                if explicit or (len(chunk) >= 2 and any(c in N.KOREAN_SMALL or c in N.KOREAN_LARGE for c in chunk)):
                    spans.append((a, b, "korean"))
        spans.sort()
        merged: List[Tuple[int, int, str]] = []
        for span in spans:
            if merged and span[0] < merged[-1][1]:
                continue
            merged.append(span)
        return merged

    def _decode(self, text: str, system: str, high_finals: bool, start: float) -> Dict[str, Any]:
        if system != "auto" and system not in SYSTEMS:
            raise ValueError(f"Numération inconnue : {system}")
        spans = self._spans(text, system)
        if not spans:
            raise ValueError("Aucun nombre reconnu dans une numération connue.")
        out, last, found = [], 0, []
        for a, b, name in spans:
            chunk = text[a:b]
            try:
                value = value_of(chunk, name, high_finals)
            except (KeyError, ValueError):
                continue
            out.append(text[last:a])
            out.append(str(value))
            last = b
            found.append({"source": chunk, "system": name, "description": SYSTEMS[name], "value": value})
        out.append(text[last:])
        if not found:
            raise ValueError("Aucun nombre lisible.")
        if "digits" in {f["system"] for f in found}:
            # séparateurs arabes : ٫ décimal, ٬ milliers
            out = ["".join(out).replace("٫", ".").replace("٬", ",")]
        output = "".join(out)
        systems = sorted({f["system"] for f in found})
        notes = []
        if "hebrew" in systems and any(len(f["source"].strip("׳'’")) == 1 for f in found if f["system"] == "hebrew"):
            notes.append("Hébreu : une lettre suivie d'un geresh (א׳) vaut l'unité ; elle peut aussi noter les milliers.")
        result = self._make_result(
            output, 0.95, {"mode": "decode", "system": system},
            {"description": ", ".join(SYSTEMS[s] for s in systems), "numbers": found, "notes": notes},
        )
        return self._ok_response([result], f"{len(found)} nombre(s) : {output[:80]}", start)

    def _encode(self, text: str, target: str, start: float) -> Dict[str, Any]:
        if target == "auto":
            target = "chinese"
        if target == "digits":
            target = "digits:devanagari"
        if target not in ENCODERS:
            raise ValueError(f"Numération d'écriture inconnue : {target}")
        positional = target.startswith("digits:") or target in {"suzhou", "rods"}
        output = re.sub(
            r"\d+",
            lambda m: encode_number(m.group(0) if positional else int(m.group(0)), target),  # type: ignore[arg-type]
            text,
        )
        result = self._make_result(output, 1.0, {"mode": "encode", "system": target}, {"description": ENCODERS[target]})
        return self._ok_response([result], ENCODERS[target], start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return NumeralSystemsPlugin().execute(inputs)
