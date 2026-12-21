"""Quagmire I, II, III et IV (ACA) : chiffres périodiques à alphabets à mot-clé.

Un alphabet clair ``Pt`` et un alphabet chiffré ``Ct`` (26 lettres) :

- **I** : alphabet clair à mot-clé, alphabet chiffré normal ;
- **II** : alphabet clair normal, alphabet chiffré à mot-clé ;
- **III** : le même alphabet à mot-clé des deux côtés ;
- **IV** : deux mots-clés différents (clair, chiffré).

L'**indicateur** (un mot) donne la période et le décalage de chaque alphabet
chiffré : sa i-ème lettre est placée sous la **lettre de référence** de
l'alphabet clair (A d'habitude ; S dans l'exemple Quagmire IV de l'ACA). La
i-ème lettre du clair (lettres seules) est chiffrée par
``C = Ct[(Pt.index(P) + s_i) mod 26]`` avec
``s_i = Ct.index(indicateur[i]) - Pt.index(référence)``.

Cassage :

- **mot(s)-clé(s) connu(s), indicateur inconnu** : chiffre périodique à
  tables connues, cassé par ``periodic_cracker`` (statistique, dictionnaire
  d'indicateurs, recherche itérée) ;
- **indicateur connu, mot-clé inconnu** : chaque mot courant est essayé comme
  mot-clé (avec, pour le Quagmire IV, l'autre mot-clé connu) ;
- **référence inconnue** (``auto``) : les 26 lettres sont essayées quand
  mots-clés et indicateur sont connus.

Sans mot-clé ni indicateur, seuls les mots-clés proposés (thème de la cache)
sont essayés.
"""

from __future__ import annotations

import re
import string
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving import keyword_alphabet
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving import keyword_alphabet

try:
    from gc_backend.plugins.code_solving.periodic_cracker import (
        PeriodicCipher,
        crack_periodic,
        dictionary_keys,
        resolve_languages,
    )
    from gc_backend.plugins.scoring.language_model import language_model
except Exception:  # pragma: no cover - ressources de scoring absentes
    language_model = None  # type: ignore[assignment]

ALPHABET = string.ascii_uppercase
VARIANTS = ("1", "2", "3", "4")
MAX_RESULTS = 8
WORD_WEIGHT = 1.5
CRACK_BUDGET_SECONDS = 8.0
DEFAULT_MAX_PERIOD = 10  # indicateurs de l'ACA : un mot ; au-delà, un texte court se laisse « expliquer »


# ----------------------------------------------------------------------
# Chiffre
# ----------------------------------------------------------------------
def alphabets(variant: str, keyword: str, keyword2: str = "") -> Tuple[str, str]:
    """(alphabet clair, alphabet chiffré) du Quagmire ``variant``."""
    if variant == "1":
        return keyword_alphabet(keyword), ALPHABET
    if variant == "2":
        return ALPHABET, keyword_alphabet(keyword)
    if variant == "3":
        keyed = keyword_alphabet(keyword)
        return keyed, keyed
    if variant == "4":
        return keyword_alphabet(keyword), keyword_alphabet(keyword2)
    raise ValueError(f"Quagmire inconnu : {variant} (1, 2, 3 ou 4)")


def shifts(plain_alphabet: str, cipher_alphabet: str, indicator: str, reference: str = "A") -> List[int]:
    base = plain_alphabet.index(reference)
    return [(cipher_alphabet.index(letter) - base) % 26 for letter in indicator]


def transform(text: str, plain_alphabet: str, cipher_alphabet: str, offsets: Sequence[int], decrypt: bool) -> str:
    """Chiffre ou déchiffre ; seules les lettres A-Z font avancer l'indicateur, le reste est gardé."""
    out = []
    position = 0
    period = len(offsets)
    for char in text.upper():
        if "A" <= char <= "Z":
            shift = offsets[position % period]
            if decrypt:
                out.append(plain_alphabet[(cipher_alphabet.index(char) - shift) % 26])
            else:
                out.append(cipher_alphabet[(plain_alphabet.index(char) + shift) % 26])
            position += 1
        else:
            out.append(char)
    return "".join(out)


def clean_word(raw: Any) -> str:
    return re.sub(r"[^A-Z]", "", str(raw or "").upper())


def periodic_cipher(plain_alphabet: str, cipher_alphabet: str, reference: str) -> "PeriodicCipher":
    """Le Quagmire vu comme chiffre périodique à tables : valeur de clé = décalage s,
    lettre d'indicateur L -> s = Ct.index(L) - Pt.index(référence)."""
    tables = tuple(
        tuple(ord(plain_alphabet[(cipher_alphabet.index(ALPHABET[c]) - s) % 26]) - 65 for c in range(26))
        for s in range(26)
    )
    letter_key = tuple(shifts(plain_alphabet, cipher_alphabet, ALPHABET, reference))
    return PeriodicCipher("quagmire", 1, 1, tuple(range(26)), tables=tables, letter_key=letter_key)


# ----------------------------------------------------------------------
# Score
# ----------------------------------------------------------------------
def quick_score(text: str, models) -> float:
    letters = [ord(ch) - 65 for ch in text if "A" <= ch <= "Z"]
    if len(letters) < 4:
        return -10.0
    words = [w for w in re.split(r"[^A-Z]+", text) if w]
    best = -10.0
    for model in models:
        bonus = 0.0
        if len(words) > 1:
            covered = sum(len(w) for w in words if w.lower() in model.segment_vocab)
            bonus = WORD_WEIGHT * covered / len(letters)
        best = max(best, model.quadgram_mean(letters) + bonus)
    return best


class QuagmireCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "quagmire_cipher"
        self.version = "1.0.0"
        self.max_period = DEFAULT_MAX_PERIOD

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        variant = str(inputs.get("variant", "1") or "1").strip().upper().replace("QUAGMIRE", "").strip()
        variant = {"I": "1", "II": "2", "III": "3", "IV": "4"}.get(variant, variant)
        if variant not in VARIANTS:
            return self._error_response("Type de Quagmire : 1, 2, 3 ou 4.", start)
        keyword = clean_word(inputs.get("keyword"))
        keyword2 = clean_word(inputs.get("keyword2"))
        indicator = clean_word(inputs.get("indicator"))
        reference = clean_word(inputs.get("reference") or "A")
        if reference not in ALPHABET and reference != "AUTO":
            return self._error_response("Lettre de référence : une lettre A-Z, ou auto.", start)
        if variant != "4" and keyword2:
            keyword2 = ""
        letters = re.sub(r"[^A-Z]", "", text.upper())
        if not letters:
            return self._error_response("Le texte ne contient aucune lettre.", start)

        if mode == "encode":
            if not indicator or (variant != "4" and not keyword) or (variant == "4" and not (keyword and keyword2)):
                return self._error_response(self._missing_keys_message(variant, encode=True), start)
            if reference == "AUTO":
                return self._error_response("Pour encoder, choisissez une lettre de référence (A d'habitude).", start)
            plain_alphabet, cipher_alphabet = alphabets(variant, keyword, keyword2)
            output = transform(text, plain_alphabet, cipher_alphabet, shifts(plain_alphabet, cipher_alphabet, indicator, reference), False)
            result = self._make_result(
                output, 1.0, self._parameters("encode", variant, keyword, keyword2, indicator, reference),
                {"plain_alphabet": plain_alphabet, "cipher_alphabet": cipher_alphabet},
            )
            return self._ok_response([result], f"Quagmire {variant} (indicateur {indicator} sous {reference})", start)
        if mode not in {"decode", "detect"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)

        keywords_known = bool(keyword) and (variant != "4" or bool(keyword2))
        if keywords_known and indicator and reference != "AUTO":
            plain_alphabet, cipher_alphabet = alphabets(variant, keyword, keyword2)
            output = transform(text, plain_alphabet, cipher_alphabet, shifts(plain_alphabet, cipher_alphabet, indicator, reference), True)
            result = self._make_result(
                output, 0.9, self._parameters("decode", variant, keyword, keyword2, indicator, reference),
                {"plain_alphabet": plain_alphabet, "cipher_alphabet": cipher_alphabet},
            )
            return self._ok_response([result], f"Quagmire {variant} : {output[:80]}", start)
        if language_model is None:
            return self._error_response("Cassage indisponible : modèle de langue absent.", start)
        try:
            languages = resolve_languages(inputs.get("language", "auto"))
        except ValueError as exc:
            return self._error_response(str(exc), start)
        models = [m for m in (language_model(lang) for lang in languages) if m is not None]
        candidate_keys = [clean_word(k) for k in re.split(r"[,;\s]+", str(inputs.get("candidate_keys", "") or "")) if clean_word(k)]
        try:
            self.max_period = max(1, min(30, int(inputs.get("max_period") or DEFAULT_MAX_PERIOD)))
        except (TypeError, ValueError):
            return self._error_response("Longueur maximale de l'indicateur : un entier.", start)

        if keywords_known and indicator:  # référence inconnue
            return self._try_references(text, variant, keyword, keyword2, indicator, models, start)
        if keywords_known:
            return self._crack_indicator(text, letters, variant, keyword, keyword2, reference, languages, candidate_keys, start)
        if indicator:
            return self._crack_keyword(text, variant, keyword, keyword2, indicator, reference, languages, models, candidate_keys, start)
        if candidate_keys:
            return self._crack_candidates(text, letters, variant, reference, languages, candidate_keys, start)
        return self._error_response(self._missing_keys_message(variant, encode=False), start)

    # ------------------------------------------------------------------
    @staticmethod
    def _missing_keys_message(variant: str, encode: bool) -> str:
        if encode:
            needed = "les deux mots-clés et l'indicateur" if variant == "4" else "le mot-clé et l'indicateur"
            return f"Pour encoder le Quagmire {variant}, il faut {needed}."
        return (
            "Il faut au moins le mot-clé (l'indicateur sera cherché) ou l'indicateur (le mot-clé sera "
            "cherché dans le dictionnaire), ou des mots-clés à essayer (thème de la cache)."
        )

    @staticmethod
    def _parameters(mode, variant, keyword, keyword2, indicator, reference) -> Dict[str, Any]:
        parameters = {"mode": mode, "variant": variant, "keyword": keyword, "indicator": indicator, "reference": reference}
        if variant == "4":
            parameters["keyword2"] = keyword2
        return parameters

    def _results(self, scored: List[Tuple[float, str, Dict[str, Any], Dict[str, Any]]], summary_prefix: str, start: float):
        scored.sort(key=lambda item: item[0], reverse=True)
        results, seen, previous = [], set(), 1.0
        for _score, output, parameters, metadata in scored:
            if output in seen:
                continue
            seen.add(output)
            confidence = min(0.95, 0.35 + 0.6 * self._score_full(output), previous - 0.02)
            previous = confidence
            results.append(self._make_result(output, round(confidence, 3), parameters, metadata, result_id=f"result_{len(results) + 1}"))
            if len(results) >= MAX_RESULTS:
                break
        best = results[0]
        details = ", ".join(f"{k} {v}" for k, v in best["parameters"].items() if k in ("keyword", "keyword2", "indicator", "reference") and v)
        return self._ok_response(results, f"{summary_prefix} : {best['text_output'][:80]} ({details})", start)

    def _try_references(self, text, variant, keyword, keyword2, indicator, models, start):
        plain_alphabet, cipher_alphabet = alphabets(variant, keyword, keyword2)
        scored = []
        for reference in ALPHABET:
            output = transform(text, plain_alphabet, cipher_alphabet, shifts(plain_alphabet, cipher_alphabet, indicator, reference), True)
            scored.append((quick_score(output, models), output, self._parameters("decode", variant, keyword, keyword2, indicator, reference), {"method": "26 lettres de référence"}))
        return self._results(scored, f"Quagmire {variant}, référence cherchée", start)

    def _indicator_candidates(self, text, letters, variant, keyword, keyword2, reference, languages, candidate_keys, budget):
        """Propositions (objectif pénalisé par la longueur de l'indicateur, texte, paramètres, métadonnées).
        ValueError si le texte est trop court."""
        plain_alphabet, cipher_alphabet = alphabets(variant, keyword, keyword2)
        ref = "A" if reference == "AUTO" else reference
        cipher = periodic_cipher(plain_alphabet, cipher_alphabet, ref)

        def render(indicator_text: str) -> str:
            return transform(text, plain_alphabet, cipher_alphabet, shifts(plain_alphabet, cipher_alphabet, indicator_text, ref), True)

        report = crack_periodic(
            letters, cipher, render, languages=languages, extra_keys=candidate_keys,
            max_key_length=self.max_period, budget=budget,
        )
        return [
            (candidate.objective - len(candidate.key) / max(1, len(letters)), candidate.text,
             self._parameters("decode", variant, keyword, keyword2, candidate.key, ref),
             {"method": f"indicateur cherché ({candidate.method})", **report.metadata(candidate)})
            for candidate in report.candidates
        ]

    def _crack_indicator(self, text, letters, variant, keyword, keyword2, reference, languages, candidate_keys, start):
        try:
            scored = self._indicator_candidates(
                text, letters, variant, keyword, keyword2, reference, languages, candidate_keys, CRACK_BUDGET_SECONDS
            )
        except ValueError as exc:
            return self._error_response(str(exc), start)
        if not scored:
            return self._error_response("Aucun indicateur plausible trouvé.", start)
        return self._results(scored, f"Quagmire {variant}, indicateur cherché", start)

    def _crack_keyword(self, text, variant, keyword, keyword2, indicator, reference, languages, models, candidate_keys, start):
        ref = "A" if reference == "AUTO" else reference
        words = candidate_keys + ["".join(chr(65 + v) for v in word) for word in dictionary_keys(tuple(languages))]
        scored = []
        seen = set()
        for word in words:
            if variant == "4":
                pairs = [(word, keyword2)] if keyword2 and not keyword else [(keyword, word)] if keyword else [(word, word)]
            else:
                pairs = [(word, "")]
            for first, second in pairs:
                plain_alphabet, cipher_alphabet = alphabets(variant, first, second)
                if (plain_alphabet, cipher_alphabet) in seen:
                    continue
                seen.add((plain_alphabet, cipher_alphabet))
                if ref not in plain_alphabet or any(letter not in cipher_alphabet for letter in indicator):
                    continue
                output = transform(text, plain_alphabet, cipher_alphabet, shifts(plain_alphabet, cipher_alphabet, indicator, ref), True)
                scored.append((quick_score(output, models), output, self._parameters("decode", variant, first, second, indicator, ref), {"method": "mot-clé cherché (dictionnaire)"}))
        scored.sort(key=lambda item: item[0], reverse=True)
        return self._results(scored[:50], f"Quagmire {variant}, mot-clé cherché ({len(seen)} essayés)", start)

    def _crack_candidates(self, text, letters, variant, reference, languages, candidate_keys, start):
        """Ni mot-clé ni indicateur : chaque mot proposé comme mot-clé, indicateur cherché.
        Les propositions se comparent par l'objectif du cassage (même texte, mêmes modèles)."""
        pairs = [(a, b) for a in candidate_keys for b in candidate_keys] if variant == "4" else [(a, "") for a in candidate_keys]
        pairs = pairs[:8]
        budget = max(1.0, 12.0 / len(pairs))
        scored = []
        for first, second in pairs:
            try:
                scored.extend(self._indicator_candidates(
                    text, letters, variant, first, second, reference, languages, candidate_keys, budget
                ))
            except ValueError as exc:
                return self._error_response(str(exc), start)
        if not scored:
            return self._error_response("Aucun des mots-clés proposés ne donne de texte plausible.", start)
        return self._results(scored, f"Quagmire {variant}, mots-clés proposés", start)

def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return QuagmireCipherPlugin().execute(inputs)
