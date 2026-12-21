"""Chiffre Pollux (ACA) : Morse dont chaque symbole est remplacé par un chiffre.

Les dix chiffres se partagent les trois symboles du Morse à séparateurs :
point, trait et séparateur ``x`` (un ``x`` entre deux lettres, ``xx`` entre
deux mots). Chaque symbole peut être écrit avec n'importe lequel de ses
chiffres : le déchiffrement est univoque, le chiffrement non.

La clé se lit sous les chiffres 1 2 3 4 5 6 7 8 9 0 (exemple de l'ACA :
``x-..x.--x.`` : 1 = x, 2 = trait, 3 = point…). Elle peut aussi s'écrire par
groupes (``.=3460 -=278 x=159``), et une partie peut rester inconnue (``?``).

Sans clé (ou avec une clé partielle), toutes les répartitions possibles des
chiffres inconnus sont essayées (3^10 = 59 049 au plus) : d'abord le choix des
séparateurs (pas de ``xxx``, pas plus de 5 symboles entre deux ``x``), puis
points et traits ; seules les répartitions qui ne donnent que des lettres et
des chiffres Morse valides (sans ponctuation) sont classées, par le modèle de
langue.
"""

from __future__ import annotations

import re
import time
from itertools import product
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, parse_bool
    from gc_backend.plugins.code_solving import decode_separated, encode_separated, score_morse_text
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, parse_bool
    from gc_backend.plugins.code_solving import decode_separated, encode_separated, score_morse_text

try:
    from gc_backend.plugins.scoring.language_model import language_model
    from gc_backend.plugins.code_solving.periodic_cracker import resolve_languages
except Exception:  # pragma: no cover - ressources de scoring absentes
    language_model = None  # type: ignore[assignment]

KEY_ORDER = "1234567890"
SYMBOLS = ".-x"
MAX_SEGMENT = 5  # symboles entre deux séparateurs (lettres et chiffres : 5 au plus)
MAX_RESULTS = 10


# ----------------------------------------------------------------------
# Clé
# ----------------------------------------------------------------------
_SYMBOL_ALIASES = {
    ".": ".", "•": ".", "·": ".", "*": ".", "p": ".", "point": ".", "dot": ".",
    "-": "-", "–": "-", "—": "-", "_": "-", "t": "-", "trait": "-", "dash": "-",
    "x": "x", "/": "x", "|": "x", "s": "x", "sep": "x",
    "?": "?",
}


def parse_key(raw: str) -> Dict[str, str]:
    """Clé -> {chiffre: symbole} ; ``?`` ou absent = inconnu. ValueError si illisible."""
    text = str(raw or "").strip()
    if not text:
        return {}
    groups = re.findall(r"([.\-x•·*–—_/|?])\s*[=:]\s*(\d+)", text, flags=re.IGNORECASE)
    if groups:
        key: Dict[str, str] = {}
        for symbol, digits in groups:
            for digit in digits:
                normalized = _SYMBOL_ALIASES[symbol.lower()]
                if digit in key and key[digit] != normalized:
                    raise ValueError(f"Le chiffre {digit} est attribué à deux symboles.")
                key[digit] = normalized
        return {d: s for d, s in key.items() if s != "?"}
    compact = re.sub(r"\s+", "", text)
    if len(compact) != 10:
        raise ValueError(
            "Clé Pollux : 10 symboles sous 1234567890 (ex : x-..x.--x., ? pour un inconnu) "
            "ou des groupes (ex : .=3460 -=278 x=159)."
        )
    key = {}
    for digit, char in zip(KEY_ORDER, compact):
        symbol = _SYMBOL_ALIASES.get(char.lower())
        if symbol is None:
            raise ValueError(f"Symbole de clé inconnu : {char}")
        if symbol != "?":
            key[digit] = symbol
    return key


def key_text(key: Dict[str, str]) -> str:
    return "".join(key.get(digit, "?") for digit in KEY_ORDER)


def decode_with_key(digits: str, key: Dict[str, str], letters_only: bool = False) -> Tuple[str, int]:
    symbols = "".join(key[d] for d in digits)
    return decode_separated(symbols, letters_only=letters_only)


# ----------------------------------------------------------------------
# Cassage
# ----------------------------------------------------------------------
_MAX_X_RUN = re.compile("xxx")
_SEGMENT_TOO_LONG = re.compile(r"[^x]{%d,}" % (MAX_SEGMENT + 1))


def candidate_keys(digits: str, fixed: Dict[str, str]):
    """Répartitions complètes (chiffres présents) compatibles avec ``fixed`` et
    donnant un découpage plausible (séparateurs d'abord, puis points/traits)."""
    present = sorted(set(digits))
    unknown = [d for d in present if d not in fixed]
    fixed_x = {d for d, s in fixed.items() if s == "x"}
    for x_flags in product((False, True), repeat=len(unknown)):
        x_digits = fixed_x | {d for d, flag in zip(unknown, x_flags) if flag}
        if not x_digits & set(digits):
            continue
        skeleton = "".join("x" if d in x_digits else "o" for d in digits)
        if _MAX_X_RUN.search(skeleton) or _SEGMENT_TOO_LONG.search(skeleton):
            continue
        rest = [d for d, flag in zip(unknown, x_flags) if not flag]
        for dots in product(".-", repeat=len(rest)):
            key = dict(fixed)
            key.update({d: "x" for d in x_digits})
            key.update(zip(rest, dots))
            yield key


class PolluxCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "pollux_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        try:
            key = parse_key(str(inputs.get("key", "") or ""))
        except ValueError as exc:
            return self._error_response(str(exc), start)
        if mode == "encode":
            return self._encode(text, key, parse_bool(inputs.get("group_output", True), default=True), start)
        if mode not in {"decode", "detect"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)

        digits = "".join(re.findall(r"\d", text))
        if len(digits) < 3:
            return self._error_response("Le texte doit contenir des chiffres (chiffré Pollux).", start)
        if all(d in key for d in set(digits)):
            decoded, invalid = decode_with_key(digits, key)
            confidence = 0.95 if not invalid else max(0.2, 0.9 - invalid / max(1, len(decoded)))
            result = self._make_result(
                text_output=decoded,
                confidence=round(confidence, 3),
                parameters={"mode": "decode", "key": key_text(key)},
                metadata={"invalid_codes": invalid, "morse": "".join(key[d] for d in digits)},
            )
            summary = f"Pollux (clé {key_text(key)}) : {decoded[:80]}"
            if invalid:
                summary += f" — {invalid} code(s) Morse invalide(s) : vérifiez la clé"
            return self._ok_response([result], summary, start)
        return self._crack(digits, key, inputs, start)

    def _crack(self, digits: str, fixed: Dict[str, str], inputs: Dict[str, Any], start: float) -> Dict[str, Any]:
        if language_model is None:
            return self._error_response("Cassage indisponible : modèle de langue absent.", start)
        try:
            languages = resolve_languages(inputs.get("language", "auto"))
        except ValueError as exc:
            return self._error_response(str(exc), start)
        models = [m for m in (language_model(lang) for lang in languages) if m is not None]
        seen: Dict[str, Tuple[float, Dict[str, str]]] = {}
        tried = valid = 0
        for key in candidate_keys(digits, fixed):
            tried += 1
            decoded, invalid = decode_with_key(digits, key, letters_only=True)
            if invalid or not decoded:
                continue
            valid += 1
            score = score_morse_text(decoded, models)
            if decoded not in seen or score > seen[decoded][0]:
                seen[decoded] = (score, key)
        if not seen:
            return self._error_response(
                f"Aucune répartition des chiffres ne donne du Morse valide ({tried} essayées).", start
            )
        shortlist = sorted(seen.items(), key=lambda item: item[1][0], reverse=True)[:MAX_RESULTS]
        # Classement sur le score rapide (quadrigrammes + vrais mots) ; le score complet,
        # trop indulgent avec les lettres isolées, ne sert qu'à la confiance affichée.
        ranked = [
            (min(0.95, 0.35 + 0.6 * self._score_full(decoded)), decoded, key)
            for decoded, (_quick, key) in shortlist
        ]
        for index in range(1, len(ranked)):  # la confiance suit le classement
            confidence, decoded, key = ranked[index]
            ranked[index] = (min(confidence, ranked[index - 1][0] - 0.02), decoded, key)
        results = [
            self._make_result(
                text_output=decoded,
                confidence=round(min(0.95, confidence), 3),
                parameters={"mode": "decode", "key": key_text(key)},
                metadata={
                    "key_by_symbol": {s: "".join(d for d in KEY_ORDER if key.get(d) == s) for s in SYMBOLS},
                    "method": "cassage" if not fixed else "cassage (clé partielle)",
                    "keys_tried": tried,
                    "valid_keys": valid,
                },
                result_id=f"result_{index}",
            )
            for index, (confidence, decoded, key) in enumerate(ranked[:MAX_RESULTS], 1)
        ]
        best = ranked[0]
        summary = f"Pollux sans clé ({valid} répartitions valides sur {tried}) : {best[1][:80]} (clé {key_text(best[2])})"
        return self._ok_response(results, summary, start)

    def _encode(self, text: str, key: Dict[str, str], group_output: bool, start: float) -> Dict[str, Any]:
        by_symbol = {s: [d for d in KEY_ORDER if key.get(d) == s] for s in SYMBOLS}
        missing = [s for s, digits in by_symbol.items() if not digits]
        if missing:
            return self._error_response(
                "Pour encoder, la clé doit donner au moins un chiffre au point, au trait et au séparateur.", start
            )
        symbols, skipped = encode_separated(text)
        if not symbols:
            return self._error_response("Aucun caractère encodable en Morse.", start)
        counters = {s: 0 for s in SYMBOLS}
        out = []
        for symbol in symbols:  # chiffres de chaque symbole utilisés à tour de rôle
            choices = by_symbol[symbol]
            out.append(choices[counters[symbol] % len(choices)])
            counters[symbol] += 1
        digits = "".join(out)
        output = " ".join(digits[i:i + 5] for i in range(0, len(digits), 5)) if group_output else digits
        metadata: Dict[str, Any] = {"morse": symbols}
        if skipped:
            metadata["skipped"] = "".join(dict.fromkeys(skipped))
        result = self._make_result(
            text_output=output, confidence=1.0, parameters={"mode": "encode", "key": key_text(key)}, metadata=metadata
        )
        return self._ok_response([result], f"Pollux (clé {key_text(key)})", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return PolluxCipherPlugin().execute(inputs)
