"""Plugin : clés de contrôle (Luhn, EAN, ISBN, IBAN, VIN, NIR, MRZ…).

Vérifier : un numéro complet est-il valide ? Sinon, quelle clé attendre ?
Les chiffres inconnus s'écrivent « ? » (ou « _ », « * ») : le plugin liste
les complétions valides, ce que demandent souvent les énigmes.

Calculer : ajoute la clé à un numéro qui n'en a pas.

Une ligne = un numéro ; espaces, tirets, points et barres sont ignorés.
"""

from __future__ import annotations

import itertools
import re
import time
from typing import Any, Dict, List, Optional

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

try:
    from . import algorithms as A  # type: ignore[import-not-found]
except ImportError:
    import algorithms as A  # type: ignore[no-redef]

MAX_COMBINATIONS = 100_000
MAX_SHOWN = 30
MAX_LINES = 50


def normalize(line: str) -> str:
    line = line.strip().upper()
    line = re.sub(r"[\s\-./]", "", line)
    return re.sub(r"[_*]", "?", line)


def _candidates(number: str, system: str) -> List[A.System]:
    """Systèmes à essayer, les spécifiques d'abord."""
    if system != "auto":
        if system not in A.SYSTEMS:
            raise ValueError(f"Système inconnu : {system}")
        return [A.SYSTEMS[system]]
    probes = {number.replace("?", "0"), number.replace("?", "A")}
    ordered = sorted(A.SYSTEMS.values(), key=lambda s: s.generic)
    found = []
    for s in ordered:
        if not any(s.fits(p) for p in probes):
            continue
        if s.key == "mrz" and not re.search(r"[A-Z<]", number.replace("?", "")):
            continue  # numéro tout en chiffres : Luhn, Verhoeff et Damm suffisent
        found.append(s)
    return found


def _completions(number: str, system: A.System) -> tuple:
    """Remplit les « ? » : (complétions valides, nombre de combinaisons essayées)."""
    positions = [i for i, c in enumerate(number) if c == "?"]
    a, b = system.span(len(number))
    choices = [system.alphabet if a <= i < b else A.DIGITS for i in positions]
    total = 1
    for c in choices:
        total *= len(c)
    if total > MAX_COMBINATIONS:
        raise ValueError(
            f"Trop d'inconnues : {total} combinaisons (maximum {MAX_COMBINATIONS}). "
            "Remplacez quelques « ? » par des chiffres."
        )
    chars = list(number)
    valid = []
    for combo in itertools.product(*choices):
        for i, c in zip(positions, combo):
            chars[i] = c
        candidate = "".join(chars)
        if system.valid(candidate):
            valid.append(candidate)
    return valid, total


LUHN_LENGTHS = {9, 14, 15, 16, 19}  # SIREN, SIRET, IMEI, cartes bancaires


def _auto_filter(results: List[Dict[str, Any]], length: int) -> List[Dict[str, Any]]:
    """En automatique, un numéro quelconque passe un algorithme générique une fois sur dix :
    les génériques ne sont gardés que si aucun système spécifique ne convient
    (sauf Luhn aux longueurs où il est la norme)."""
    specific = [r for r in results if not A.SYSTEMS[r["metadata"]["system"]].generic]
    if not specific:
        return results
    luhn = [r for r in results if r["metadata"]["system"] == "luhn" and length in LUHN_LENGTHS]
    return specific + luhn


class CheckDigitsPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "check_digits"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        lines = [normalize(line) for line in text.splitlines()]
        lines = [line for line in lines if line]
        if not lines:
            return self._error_response("Aucun numéro fourni", start)
        if len(lines) > MAX_LINES:
            return self._error_response(f"Trop de lignes ({len(lines)}, maximum {MAX_LINES}).", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        system = str(inputs.get("system", "auto") or "auto").lower()
        if mode not in {"decode", "encode", "detect"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)

        results: List[Dict[str, Any]] = []
        errors: List[str] = []
        for line in lines:
            try:
                if mode == "encode":
                    results.extend(self._compute(line, system))
                elif "?" in line:
                    results.extend(self._complete(line, system))
                else:
                    results.extend(self._verify(line, system))
            except ValueError as exc:
                errors.append(f"{line} : {exc}")
        if not results:
            return self._error_response(" ; ".join(errors) or "Aucun système ne correspond.", start)
        results.sort(key=lambda r: -r["confidence"])
        summary = results[0]["metadata"]["message"]
        if len(results) > 1:
            summary += f" (+{len(results) - 1} autre(s))"
        response = self._ok_response(results, summary, start)
        if errors:
            response["warnings"] = errors
        return response

    # ------------------------------------------------------------------
    def _result(self, output: str, confidence: float, system: A.System, number: str, message: str, **meta: Any):
        metadata = {"system": system.key, "description": A.describe(system, number), "message": message, **meta}
        if "?" not in output and "\n" not in output:
            metadata["digit_sums"] = A.digit_sums(output)
        if system.note:
            metadata["note"] = system.note
        return self._make_result(output, confidence, {"system": system.key}, metadata)

    def _verify(self, number: str, system: str) -> List[Dict[str, Any]]:
        valid, invalid = [], []
        for s in _candidates(number, system):
            if not s.fits(number):
                raise ValueError(f"format incompatible avec {s.label}")
            label = A.describe(s, number)
            if s.valid(number):
                confidence = 0.6 if s.generic else 0.9
                valid.append(self._result(number, confidence, s, number, f"{label} : {number} valide", valid=True))
                continue
            try:
                expected = s.expected(number)
            except ValueError as exc:
                invalid.append(self._result(number, 0.2, s, number, f"{label} : {number} invalide ({exc})", valid=False))
                continue
            _, given = s.split(number)
            fixed = s.replace_check(number, expected)
            invalid.append(self._result(
                fixed, 0.3, s, number,
                f"{label} : {number} invalide, clé attendue {expected} au lieu de {given} -> {fixed}",
                valid=False, given_check=given, expected_check=expected, source=number,
            ))
        if system != "auto":
            return valid + invalid
        out = _auto_filter(valid, len(number))
        if not out:
            # aucun système ne valide : les clés attendues des systèmes spécifiques
            out = [r for r in invalid if not A.SYSTEMS[r["metadata"]["system"]].generic]
        if not out:
            raise ValueError("aucun algorithme ne valide ce numéro")
        return out

    def _complete(self, number: str, system: str) -> List[Dict[str, Any]]:
        out = []
        candidates = _candidates(number, system)
        if not candidates:
            raise ValueError("aucun système ne correspond à ce format")
        for s in candidates:
            valid, tried = _completions(number, s)
            if not valid:
                if system != "auto":
                    raise ValueError(f"aucune complétion valide pour {s.label}")
                continue
            label = A.describe(s, valid[0])
            shown = valid[:MAX_SHOWN]
            more = f" (+{len(valid) - MAX_SHOWN})" if len(valid) > MAX_SHOWN else ""
            if len(valid) == 1:
                message = f"{label} : {valid[0]}"
                confidence = 0.6 if s.generic else 0.9
            else:
                message = f"{label} : {len(valid)} complétions sur {tried}"
                confidence = 0.4 if s.generic else 0.7
            out.append(self._result(
                "\n".join(shown) + more, confidence, s, valid[0], message,
                completions=shown, completion_count=len(valid), combinations=tried, source=number,
            ))
        if system == "auto":
            out = _auto_filter(out, len(number))
        if not out:
            raise ValueError("aucune complétion valide")
        return out

    def _compute(self, body: str, system: str) -> List[Dict[str, Any]]:
        if "?" in body:
            raise ValueError("en calcul, donnez le numéro sans clé (les « ? » se traitent en vérification)")
        out = []
        systems = [A.SYSTEMS[system]] if system != "auto" else sorted(A.SYSTEMS.values(), key=lambda s: s.generic)
        if system != "auto" and system not in A.SYSTEMS:
            raise ValueError(f"Système inconnu : {system}")
        for s in systems:
            probe = s.with_check(body, s.alphabet[0] * s.check_len)
            if not s.fits(probe):
                if system != "auto":
                    raise ValueError(f"format incompatible avec {s.label}")
                continue
            if system == "auto" and s.key == "mrz" and not re.search(r"[A-Z<]", body):
                continue
            try:
                check = s.expected(probe)
            except ValueError as exc:
                if system != "auto":
                    raise
                continue
            number = s.with_check(body, check)
            label = A.describe(s, number)
            out.append(self._result(
                number, 0.5 if s.generic else 0.8, s, number, f"{label} : clé {check} -> {number}",
                check=check, source=body,
            ))
        if not out:
            raise ValueError("aucun système ne correspond à ce format")
        return out


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return CheckDigitsPlugin().execute(inputs)
