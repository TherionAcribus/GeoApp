"""Morse fractionné (ACA).

Le message est écrit en Morse à séparateurs (``x`` entre deux lettres,
``xx`` entre deux mots), complété par des ``x`` jusqu'à un multiple de 3,
puis découpé en triplets. Les 26 triplets possibles (tous sauf ``xxx``, dans
l'ordre ``...``, ``..-``, ``..x``, ``.-.`` … ``xx-``) reçoivent les lettres d'un
alphabet à mot-clé : ROUNDTABLE -> ``ROUNDTABLECFGHIJKMPQSVWXYZ``, donc ``...``
= R, ``..-`` = O…

Sans clé : chaque mot courant des langues choisies est essayé comme mot-clé
(l'alphabet de l'ACA en est tiré) ; on garde les alphabets qui ne donnent que
des codes Morse valides, classés par le modèle de langue (avec une prime pour
les vrais mots, que le Morse sépare). Un alphabet complet de 26 lettres peut
aussi être donné comme clé.
"""

from __future__ import annotations

import re
import time
from itertools import product
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, parse_bool
    from gc_backend.plugins.code_solving import (
        decode_separated,
        encode_separated,
        is_permutation,
        keyword_alphabet,
        score_morse_text,
        word_coverage,
    )
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, parse_bool
    from gc_backend.plugins.code_solving import (
        decode_separated,
        encode_separated,
        is_permutation,
        keyword_alphabet,
        score_morse_text,
        word_coverage,
    )

try:
    from gc_backend.plugins.code_solving.periodic_cracker import dictionary_keys, resolve_languages
    from gc_backend.plugins.scoring.language_model import language_model
except Exception:  # pragma: no cover - ressources de scoring absentes
    language_model = None  # type: ignore[assignment]

TRIPLETS: Tuple[str, ...] = tuple("".join(t) for t in product(".-x", repeat=3) if "".join(t) != "xxx")
assert len(TRIPLETS) == 26
MAX_RESULTS = 10


def alphabet_from_key(key: str) -> str:
    """Mot-clé -> alphabet à mot-clé ; un alphabet complet de 26 lettres est pris tel quel."""
    letters = re.sub(r"[^A-Z]", "", key.upper())
    return letters if is_permutation(letters) else keyword_alphabet(key)


def decode_letters(letters: str, alphabet: str, letters_only: bool = False) -> Tuple[str, int, str]:
    index = {char: i for i, char in enumerate(alphabet)}
    symbols = "".join(TRIPLETS[index[char]] for char in letters)
    text, invalid = decode_separated(symbols, letters_only=letters_only)
    return text, invalid, symbols


def encode_text(text: str, alphabet: str) -> Tuple[str, List[str], str]:
    symbols, skipped = encode_separated(text)
    symbols += "x" * (-len(symbols) % 3)  # bourrage de la fiche ACA (« come at once. » finit par .xx)
    letters = "".join(alphabet[TRIPLETS.index(symbols[i:i + 3])] for i in range(0, len(symbols), 3))
    return letters, skipped, symbols


INVALID_PENALTY = 0.5  # par code invalide : plus que ce qu'un mot reconnu rapporte
REFINE_SEEDS = 5
REFINE_BUDGET_SECONDS = 6.0
REFINE_COVERAGE = 0.85


def refine_objective(letters: str, alphabet: str, models) -> Tuple[float, str]:
    """Score d'un alphabet quelconque : codes invalides pénalisés (au lieu d'être rejetés)."""
    decoded, invalid, _ = decode_letters(letters, alphabet, letters_only=True)
    return score_morse_text(decoded.replace("?", ""), models) - INVALID_PENALTY * invalid, decoded


def refine(letters: str, alphabet: str, models, deadline: float) -> Tuple[float, str, str]:
    """Montée par échanges de deux lettres de l'alphabet (seules comptent celles du chiffré)."""
    used = sorted({alphabet.index(char) for char in set(letters)})
    positions = [(i, j) for i in range(26) for j in range(i + 1, 26) if i in used or j in used]
    best, decoded = refine_objective(letters, alphabet, models)
    improved = True
    while improved and time.perf_counter() < deadline:
        improved = False
        for i, j in positions:
            chars = list(alphabet)
            chars[i], chars[j] = chars[j], chars[i]
            candidate = "".join(chars)
            score, text = refine_objective(letters, candidate, models)
            if score > best + 1e-9:
                best, decoded, alphabet, improved = score, text, candidate, True
            if time.perf_counter() >= deadline:
                break
    return best, decoded, alphabet


class FractionatedMorsePlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "fractionated_morse"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        key = str(inputs.get("key", "") or "").strip()
        if mode == "encode":
            alphabet = alphabet_from_key(key)
            letters, skipped, symbols = encode_text(text, alphabet)
            if not letters:
                return self._error_response("Aucun caractère encodable en Morse.", start)
            output = letters
            if parse_bool(inputs.get("group_output", True), default=True):
                output = " ".join(letters[i:i + 5] for i in range(0, len(letters), 5))
            metadata: Dict[str, Any] = {"alphabet": alphabet, "morse": symbols}
            if skipped:
                metadata["skipped"] = "".join(dict.fromkeys(skipped))
            result = self._make_result(output, 1.0, {"mode": "encode", "key": key}, metadata)
            return self._ok_response([result], f"Morse fractionné (alphabet {alphabet})", start)
        if mode not in {"decode", "detect"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)

        letters = re.sub(r"[^A-Z]", "", text.upper())
        if len(letters) < 2:
            return self._error_response("Le chiffré doit contenir des lettres.", start)
        if key:
            alphabet = alphabet_from_key(key)
            decoded, invalid, symbols = decode_letters(letters, alphabet)
            confidence = 0.95 if not invalid else max(0.2, 0.9 - invalid / max(1, len(decoded)))
            result = self._make_result(
                decoded, round(confidence, 3), {"mode": "decode", "key": key},
                {"alphabet": alphabet, "morse": symbols, "invalid_codes": invalid},
            )
            summary = f"Morse fractionné (alphabet {alphabet}) : {decoded[:80]}"
            if invalid:
                summary += f" — {invalid} code(s) Morse invalide(s) : vérifiez la clé"
            return self._ok_response([result], summary, start)
        return self._crack(letters, inputs, start)

    def _crack(self, letters: str, inputs: Dict[str, Any], start: float) -> Dict[str, Any]:
        if language_model is None:
            return self._error_response("Cassage indisponible : modèle de langue absent.", start)
        try:
            languages = resolve_languages(inputs.get("language", "auto"))
        except ValueError as exc:
            return self._error_response(str(exc), start)
        models = [m for m in (language_model(lang) for lang in languages) if m is not None]
        candidates: Dict[str, Tuple[float, str, str]] = {}
        keywords: List[str] = [""] + ["".join(chr(65 + v) for v in word) for word in dictionary_keys(tuple(languages))]
        extra = [k.strip() for k in re.split(r"[,;\n]", str(inputs.get("candidate_keys", "") or "")) if k.strip()]
        tried = valid = 0
        seen_alphabets = set()
        for keyword in extra + keywords:
            alphabet = alphabet_from_key(keyword)
            if alphabet in seen_alphabets:
                continue
            seen_alphabets.add(alphabet)
            tried += 1
            decoded, invalid, _ = decode_letters(letters, alphabet, letters_only=True)
            if invalid or not decoded:
                continue
            valid += 1
            score = score_morse_text(decoded, models)
            if decoded not in candidates or score > candidates[decoded][0]:
                candidates[decoded] = (score, keyword or "(alphabet normal)", alphabet)
        # Affinage : un mot-clé absent du dictionnaire donne souvent un alphabet voisin
        # d'un mot connu (GEOCACHE ~ CHOICE) ; quelques échanges de lettres le corrigent.
        # Seulement si la meilleure lecture n'est pas déjà faite de vrais mots : avec
        # 26 lettres libres, les échanges « améliorent » aussi un texte déjà juste.
        ordered = sorted(candidates.items(), key=lambda item: item[1][0], reverse=True)
        if ordered and word_coverage(ordered[0][0], models) < REFINE_COVERAGE:
            deadline = time.perf_counter() + REFINE_BUDGET_SECONDS
            for seed_text, (_score, _keyword, alphabet) in ordered[:REFINE_SEEDS]:
                if time.perf_counter() >= deadline:
                    break
                score, decoded, better = refine(letters, alphabet, models, deadline)
                if (
                    better != alphabet and decoded and "?" not in decoded
                    and word_coverage(decoded, models) > word_coverage(seed_text, models)
                    and (decoded not in candidates or score > candidates[decoded][0])
                ):
                    candidates[decoded] = (score, better, better)
        if not candidates:
            return self._error_response(
                f"Aucun des {tried} mots-clés essayés ne donne du Morse valide : donnez la clé.", start
            )
        ranked = sorted(candidates.items(), key=lambda item: item[1][0], reverse=True)[:MAX_RESULTS]
        results = []
        previous = 1.0
        for index, (decoded, (_score, keyword, alphabet)) in enumerate(ranked, 1):
            confidence = min(0.95, 0.35 + 0.6 * self._score_full(decoded), previous - 0.02)
            previous = confidence
            results.append(self._make_result(
                decoded, round(confidence, 3), {"mode": "decode", "key": keyword},
                {
                    "alphabet": alphabet,
                    "method": "dictionnaire" if keyword != alphabet else "dictionnaire + échanges de lettres",
                    "keys_tried": tried,
                    "valid_keys": valid,
                },
                result_id=f"result_{index}",
            ))
        best_text, (_s, best_key, _a) = ranked[0]
        summary = f"Morse fractionné sans clé ({valid} mots-clés valides sur {tried}) : {best_text[:80]} (clé {best_key})"
        return self._ok_response(results, summary, start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return FractionatedMorsePlugin().execute(inputs)
