"""Chiffre de Vigenère : encodage, décodage avec clé, essai de clés candidates
et cassage sans clé.

Cassage sans clé (``decode`` ou ``detect`` sans clé ni clé candidate, ou mode
``crack``) :

- **statistique** : pour chaque longueur de clé, chaque colonne reçoit le
  décalage le plus vraisemblable d'après les fréquences des lettres de la
  langue, puis la clé est affinée lettre par lettre sur les quadrigrammes
  (plus une prime pour les vrais mots quand le texte garde ses espaces) ; les
  longueurs les plus prometteuses sont reprises par recherche locale itérée
  (quelques lettres de clé tirées au hasard, puis nouvelle montée) ;
- **dictionnaire** : chaque mot courant des langues choisies est essayé comme
  clé. Indispensable sur un texte court, où les colonnes n'ont que quelques
  lettres et où les statistiques ne suffisent plus.

Une clé trouvée à la longueur 2L, 3L… est ramenée à sa période minimale.
"""

from __future__ import annotations

import math
import random
import re
import string
import time
import zlib
from functools import lru_cache
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.scoring import score_text

    _SCORING_AVAILABLE = True
except Exception:  # pragma: no cover - optional dependency
    score_text = None
    _SCORING_AVAILABLE = False

try:
    from gc_backend.plugins.base import CipherPluginBase, parse_bool
    from gc_backend.plugins.scoring.language_model import (
        LanguageModel,
        available_languages,
        fitness_from_logp,
        language_model,
    )
    from gc_backend.plugins.scoring.resources_loader import load_common_words
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, parse_bool
    from gc_backend.plugins.scoring.language_model import (
        LanguageModel,
        available_languages,
        fitness_from_logp,
        language_model,
    )
    from gc_backend.plugins.scoring.resources_loader import load_common_words


ALPHABET = string.ascii_uppercase

# --- Cassage sans clé ---------------------------------------------------
CRACK_MIN_LETTERS = 12  # en dessous, presque toute clé « explique » le texte
CRACK_MIN_COLUMN_LETTERS = 3  # longueur de clé max = lettres / 3
CRACK_DEFAULT_MAX_KEY_LENGTH = 20
CRACK_BUDGET_SECONDS = 4.0
CRACK_ILS_LENGTHS = 4  # longueurs de clé reprises par recherche itérée
CRACK_ILS_PATIENCE = 80  # perturbations sans gain avant d'abandonner une longueur
CRACK_ASCENT_SWEEPS = 6
CRACK_MAX_RESULTS = 10
# Une clé longue a plus de liberté : sur un texte court, une clé de 15 lettres
# « tord » quelques lettres d'un quasi-clair pour gagner un peu de score. Le
# classement retranche KEY_LENGTH_PENALTY x longueur de clé / nombre de lettres.
KEY_LENGTH_PENALTY = 1.0
AUTO_LANGUAGES = ("fr", "en")
# Prime « vrais mots » (part des lettres dans des mots courants), comme dans
# substitution_solver : sans elle, un texte court se fait battre par du
# charabia « prononçable ».
WORD_WEIGHT = 1.5
# Attaque par dictionnaire : mots de 3 à 15 lettres, présélection sur les
# premières lettres avec la première langue, puis note complète des meilleurs.
DICTIONARY_MIN_WORD = 3
DICTIONARY_MAX_WORD = 15
DICTIONARY_SCAN_LETTERS = 120
DICTIONARY_SHORTLIST = 40


class _CrackCandidate:
    __slots__ = ("key", "lang", "method", "objective", "quadgram_mean", "text")

    def __init__(self, key: str, lang: str, method: str, objective: float, quadgram_mean: float, text: str) -> None:
        self.key = key
        self.lang = lang
        self.method = method
        self.objective = objective
        self.quadgram_mean = quadgram_mean
        self.text = text


def _minimal_period(key: Sequence[int]) -> List[int]:
    """Plus courte clé équivalente (``CLECLE`` -> ``CLE``)."""
    length = len(key)
    for period in range(1, length + 1):
        if length % period == 0 and all(key[i] == key[i % period] for i in range(length)):
            return list(key[:period])
    return list(key)


def _index_of_coincidence(values: Sequence[int]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    counts = [0] * 26
    for value in values:
        counts[value] += 1
    return sum(c * (c - 1) for c in counts) / (n * (n - 1))


def _key_length_estimates(stream: Sequence[int], max_length: int, top: int = 3) -> List[int]:
    """Longueurs de clé classées par indice de coïncidence moyen des colonnes (Friedman).

    Indicatif seulement : sur un texte court, les colonnes sont trop petites
    pour que l'indice soit fiable. Les multiples d'une bonne longueur ont un
    indice aussi élevé : un multiple d'une longueur déjà retenue est écarté.
    """
    scores = []
    for length in range(1, max_length + 1):
        columns = [stream[j::length] for j in range(length)]
        usable = [col for col in columns if len(col) >= 2]
        if not usable:
            break
        scores.append((sum(_index_of_coincidence(col) for col in usable) / len(usable), length))
    ranked: List[int] = []
    for _, length in sorted(scores, reverse=True):
        if any(length % kept == 0 for kept in ranked):
            continue
        ranked.append(length)
        if len(ranked) >= top:
            break
    return ranked


@lru_cache(maxsize=8)
def _dictionary_keys(languages: Tuple[str, ...]) -> Tuple[Tuple[str, Tuple[int, ...]], ...]:
    """Mots courants des langues, utilisables comme clés (A-Z, 3 à 15 lettres), sans doublon."""
    keys: Dict[str, Tuple[int, ...]] = {}
    for lang in languages:
        for word in load_common_words(lang):
            if not (word.isascii() and word.isalpha()):
                continue
            if DICTIONARY_MIN_WORD <= len(word) <= DICTIONARY_MAX_WORD:
                upper = word.upper()
                keys.setdefault(upper, tuple(ord(ch) - 65 for ch in upper))
    return tuple(keys.items())


class _Cracker:
    """Cassage d'un texte, une langue à la fois, avec un budget de temps commun."""

    def __init__(self, text: str, rng: random.Random) -> None:
        self.stream: List[int] = []
        spans: List[Tuple[int, int]] = []
        start = None
        for ch in text:
            upper = ch.upper()
            if upper in ALPHABET and len(upper) == 1:
                if start is None:
                    start = len(self.stream)
                self.stream.append(ord(upper) - 65)
            elif start is not None:
                spans.append((start, len(self.stream)))
                start = None
        if start is not None:
            spans.append((start, len(self.stream)))
        self.word_spans = spans if len(spans) > 1 else []
        self.word_letters = max(1, sum(end - begin for begin, end in self.word_spans))
        self.rng = rng

    # -- évaluation -------------------------------------------------------
    def decrypt(self, key: Sequence[int]) -> List[int]:
        length = len(key)
        return [(c - key[i % length]) % 26 for i, c in enumerate(self.stream)]

    def objective(self, plain: List[int], model: LanguageModel) -> float:
        total = model.quadgram_mean(plain)
        if self.word_spans:
            words = model.words
            covered = 0
            for begin, end in self.word_spans:
                if tuple(plain[begin:end]) in words:
                    covered += end - begin
            total += WORD_WEIGHT * covered / self.word_letters
        return total

    # -- statistique --------------------------------------------------------
    def frequency_key(self, length: int, model: LanguageModel) -> List[int]:
        log_freq = [math.log(f) for f in model.letter_frequencies]
        key = []
        for column in range(length):
            letters = self.stream[column::length]
            key.append(max(range(26), key=lambda shift: sum(log_freq[(c - shift) % 26] for c in letters)))
        return key

    def ascend(self, key: List[int], model: LanguageModel, deadline: float) -> float:
        """Affine la clé lettre par lettre (26 décalages par position) jusqu'à stabilité."""
        best = self.objective(self.decrypt(key), model)
        for _ in range(CRACK_ASCENT_SWEEPS):
            changed = False
            for position in range(len(key)):
                if time.perf_counter() >= deadline:
                    return best
                kept = key[position]
                for shift in range(26):
                    if shift == kept:
                        continue
                    key[position] = shift
                    value = self.objective(self.decrypt(key), model)
                    if value > best + 1e-12:
                        best, kept, changed = value, shift, True
                key[position] = kept
            if not changed:
                break
        return best

    def iterated_search(self, key: List[int], best: float, model: LanguageModel, deadline: float) -> Tuple[float, List[int]]:
        failures = 0
        while failures < CRACK_ILS_PATIENCE and time.perf_counter() < deadline:
            candidate = list(key)
            for _ in range(self.rng.randint(1, min(3, len(key)))):
                candidate[self.rng.randrange(len(key))] = self.rng.randrange(26)
            value = self.ascend(candidate, model, deadline)
            if value > best + 1e-12:
                key, best, failures = candidate, value, 0
            else:
                if abs(value - best) <= 1e-12:
                    key = candidate  # même score : on dérive sur le plateau
                failures += 1
        return best, key


class VigenereCipherPlugin(CipherPluginBase):
    """Encode/decode using Vigenère cipher."""

    def __init__(self) -> None:
        super().__init__()
        self.name = "vigenere_cipher"
        self.version = "1.1.0"

    # ------------------------------------------------------------------
    # Core Vigenere logic
    # ------------------------------------------------------------------
    @staticmethod
    def _clean_key(key: str) -> str:
        return "".join([c for c in key.upper() if c in string.ascii_uppercase])

    def _full_key(self, key: str, length: int) -> str:
        cleaned = self._clean_key(key)
        if not cleaned:
            raise ValueError("La clé doit contenir au moins une lettre A-Z")
        return (cleaned * (length // len(cleaned) + 1))[:length]

    def encode(self, text: str, key: str) -> str:
        full_key = self._full_key(key, len(text))
        result = []
        key_index = 0
        for ch in text:
            if ch.upper() in string.ascii_uppercase:
                shift = ord(full_key[key_index]) - ord("A")
                encoded_char = chr((ord(ch.upper()) - ord("A") + shift) % 26 + ord("A"))
                if ch.islower():
                    encoded_char = encoded_char.lower()
                result.append(encoded_char)
                key_index += 1
            else:
                result.append(ch)
        return "".join(result)

    def decode(self, text: str, key: str) -> str:
        full_key = self._full_key(key, len(text))
        result = []
        key_index = 0
        for ch in text:
            if ch.upper() in string.ascii_uppercase:
                shift = ord(full_key[key_index]) - ord("A")
                decoded_char = chr((ord(ch.upper()) - ord("A") - shift) % 26 + ord("A"))
                if ch.islower():
                    decoded_char = decoded_char.lower()
                result.append(decoded_char)
                key_index += 1
            else:
                result.append(ch)
        return "".join(result)

    @staticmethod
    def _parse_candidate_keys(keys_input: Any) -> List[str]:
        if not keys_input:
            return []
        if isinstance(keys_input, list):
            raw = keys_input
        else:
            raw = re.split(r"[;,\s]+", str(keys_input))
        return [key.strip() for key in raw if key.strip()]

    def _get_score(self, text: str, context: Dict[str, Any]) -> Dict[str, Any] | None:
        if not _SCORING_AVAILABLE or not score_text:
            return None
        try:
            return score_text(text, context=context)
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Cassage sans clé
    # ------------------------------------------------------------------
    @staticmethod
    def _crack_languages(raw: Any) -> List[str]:
        available = list(available_languages())
        choice = str(raw or "auto").lower()
        if choice == "auto":
            return [lang for lang in AUTO_LANGUAGES if lang in available] or available[:1]
        if choice == "all":
            return available
        if choice not in available:
            raise ValueError(f"Langue « {choice} » non disponible (choix : auto, all, {', '.join(available)}).")
        return [choice]

    def crack(
        self,
        text: str,
        *,
        languages: Sequence[str],
        max_key_length: int,
        use_dictionary: bool,
        extra_keys: Sequence[str] = (),
        seed: Optional[int] = None,
        budget: float = CRACK_BUDGET_SECONDS,
    ) -> Tuple[List[_CrackCandidate], Dict[str, Any]]:
        """Cherche les clés les plus vraisemblables ; renvoie (candidats triés, informations)."""
        rng = random.Random(seed if seed is not None else zlib.crc32(text.encode("utf-8")))
        cracker = _Cracker(text, rng)
        n = len(cracker.stream)
        if n < CRACK_MIN_LETTERS:
            raise ValueError(
                f"Texte trop court pour un cassage sans clé ({n} lettres, minimum {CRACK_MIN_LETTERS})."
            )
        max_length = max(1, min(max_key_length, n // CRACK_MIN_COLUMN_LETTERS))
        deadline = time.perf_counter() + budget
        models = [m for m in (language_model(lang) for lang in languages) if m is not None]
        candidates: Dict[str, _CrackCandidate] = {}

        def record(key: Sequence[int], model: LanguageModel, method: str, objective: Optional[float] = None) -> None:
            key = _minimal_period(key)
            plain = cracker.decrypt(key)
            value = cracker.objective(plain, model) if objective is None else objective
            key_text = "".join(ALPHABET[k] for k in key)
            output = self.decode(text, key_text)
            existing = candidates.get(output)
            if existing is None or value > existing.objective:
                candidates[output] = _CrackCandidate(
                    key_text, model.lang, method, value, model.quadgram_mean(plain), output
                )

        # 1. Une clé par longueur : fréquences des colonnes, puis montée.
        per_length: List[Tuple[float, int, List[int], LanguageModel]] = []
        for model in models:
            for length in range(1, max_length + 1):
                key = cracker.frequency_key(length, model)
                value = cracker.ascend(key, model, deadline)
                record(key, model, "statistique", None)
                per_length.append((value, length, key, model))

        # 2. Clés candidates et mots du dictionnaire.
        for raw_key in extra_keys:
            cleaned = self._clean_key(raw_key)
            if cleaned:
                for model in models:
                    record([ord(ch) - 65 for ch in cleaned], model, "clé candidate")
        dictionary_size = 0
        if use_dictionary and models:
            entries = _dictionary_keys(tuple(languages))
            dictionary_size = len(entries)
            scan = cracker.stream[:DICTIONARY_SCAN_LETTERS]
            first = models[0]
            scored = []
            for word, key in entries:
                length = len(key)
                plain = [(c - key[i % length]) % 26 for i, c in enumerate(scan)]
                scored.append((first.quadgram_mean(plain), key))
            scored.sort(reverse=True)
            for _, key in scored[:DICTIONARY_SHORTLIST]:
                for model in models:
                    record(key, model, "dictionnaire")

        # 3. Recherche itérée sur les longueurs les plus prometteuses.
        per_length.sort(key=lambda item: item[0], reverse=True)
        seen_lengths: set = set()
        shortlist = []
        for value, length, key, model in per_length:
            period = len(_minimal_period(key))
            if (period, model.lang) in seen_lengths:
                continue
            seen_lengths.add((period, model.lang))
            shortlist.append((value, _minimal_period(key), model))
            if len(shortlist) >= CRACK_ILS_LENGTHS * len(models):
                break
        for index, (value, key, model) in enumerate(shortlist):
            now = time.perf_counter()
            if now >= deadline:
                break
            share = (deadline - now) / (len(shortlist) - index)
            best, best_key = cracker.iterated_search(list(key), value, model, now + share)
            record(best_key, model, "statistique", best)

        ranked = sorted(
            candidates.values(), key=lambda c: c.objective - KEY_LENGTH_PENALTY * len(c.key) / n, reverse=True
        )
        info = {
            "letters": n,
            "max_key_length": max_length,
            "index_of_coincidence": round(_index_of_coincidence(cracker.stream), 4),
            "key_length_estimates": _key_length_estimates(cracker.stream, max_length),
            "dictionary_keys_tried": dictionary_size,
            "word_boundaries": bool(cracker.word_spans),
        }
        return ranked, info

    def _crack_response(self, response: Dict[str, Any], text: str, inputs: Dict[str, Any], mode: str) -> None:
        languages = self._crack_languages(inputs.get("language"))
        try:
            max_key_length = int(inputs.get("max_key_length") or CRACK_DEFAULT_MAX_KEY_LENGTH)
        except (TypeError, ValueError):
            max_key_length = CRACK_DEFAULT_MAX_KEY_LENGTH
        max_key_length = max(1, min(40, max_key_length))
        seed = inputs.get("seed")
        ranked, info = self.crack(
            text,
            languages=languages,
            max_key_length=max_key_length,
            use_dictionary=parse_bool(inputs.get("use_dictionary", True)),
            extra_keys=self._parse_candidate_keys(inputs.get("candidate_keys")) + (
                [str(inputs["key"])] if inputs.get("key") else []
            ),
            seed=int(seed) if seed not in (None, "") else None,
        )
        context = inputs.get("context", {})
        limit = 1 if mode == "detect" else min(CRACK_MAX_RESULTS, int(inputs.get("max_results", 10) or 10))
        short_warning = None
        if info["letters"] < 8 * max(1, len(ranked[0].key) if ranked else 1):
            short_warning = (
                "Peu de lettres par colonne de clé : plusieurs clés restent plausibles, comparez les propositions."
            )
        for position, candidate in enumerate(ranked[:limit], 1):
            fitness = fitness_from_logp(candidate.quadgram_mean)
            confidence = self._score_full(candidate.text, context=context, default=fitness)
            metadata = {
                "key_length": len(candidate.key),
                "method": candidate.method,
                "language": candidate.lang,
                "objective": round(candidate.objective, 4),
                "quadgram_mean_logp": round(candidate.quadgram_mean, 3),
                **info,
            }
            if short_warning:
                metadata["warnings"] = [short_warning]
            response["results"].append(
                {
                    "id": f"result_{position}",
                    "text_output": candidate.text,
                    "confidence": confidence,
                    "parameters": {"mode": "decode", "key": candidate.key, "language": candidate.lang},
                    "metadata": metadata,
                }
            )
        best = ranked[0] if ranked else None
        response["summary"].update(
            {
                "best_result_id": "result_1" if best else None,
                "total_results": len(response["results"]),
                "message": (
                    f"Clé la plus probable : {best.key} ({best.lang}, {best.method})" if best
                    else "Aucune clé trouvée"
                ),
            }
        )

    # ------------------------------------------------------------------
    # Execute
    # ------------------------------------------------------------------
    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start_time = time.time()
        mode = str(inputs.get("mode", "decode")).lower()
        text = inputs.get("text", "")
        key = inputs.get("key", "")
        strict_mode = str(inputs.get("strict", "smooth")).lower() == "strict"
        enable_scoring = parse_bool(inputs.get("enable_scoring", True))
        context = inputs.get("context", {})
        candidate_keys = self._parse_candidate_keys(inputs.get("candidate_keys"))
        max_results = min(int(inputs.get("max_results", 10) or 10), 50)
        do_bruteforce = mode == "bruteforce" or parse_bool(inputs.get("bruteforce", False))
        # Sans clé ni clé candidate, décoder veut dire casser.
        do_crack = mode == "crack" or (
            mode in {"decode", "detect"} and not do_bruteforce and not self._clean_key(str(key or "")) and not candidate_keys
        )

        response = {
            "status": "success",
            "plugin_info": {
                "name": self.name,
                "version": self.version,
                "execution_time": 0,
            },
            "inputs": inputs.copy(),
            "results": [],
            "summary": {"best_result_id": None, "total_results": 0, "message": ""},
        }

        if not isinstance(text, str) or text == "":
            response["status"] = "error"
            response["summary"]["message"] = "Aucun texte fourni"
            response["plugin_info"]["execution_time"] = int((time.time() - start_time) * 1000)
            return response

        try:
            if do_crack:
                self._crack_response(response, text, inputs, mode)

            elif mode == "encode":
                encoded = self.encode(text, key)
                response["results"].append(
                    {
                        "id": "result_1",
                        "text_output": encoded,
                        "confidence": 1.0,
                        "parameters": {"mode": mode, "key": key},
                        "metadata": {"processed_chars": len(text)},
                    }
                )
                response["summary"].update(
                    {"best_result_id": "result_1", "total_results": 1, "message": "Encodage réussi"}
                )

            elif mode == "decode" and not do_bruteforce:
                decoded = self.decode(text, key)
                confidence = 0.5
                scoring_result = self._get_score(decoded, context) if enable_scoring else None
                if scoring_result and "score" in scoring_result:
                    confidence = float(scoring_result["score"])

                result = {
                    "id": "result_1",
                    "text_output": decoded,
                    "confidence": confidence,
                    "parameters": {"mode": mode, "key": key, "strict": "strict" if strict_mode else "smooth"},
                    "metadata": {"processed_chars": len(text)},
                }
                if scoring_result:
                    result["scoring"] = scoring_result

                response["results"].append(result)
                response["summary"].update(
                    {"best_result_id": "result_1", "total_results": 1, "message": "Décodage réussi"}
                )

            elif do_bruteforce:
                keys = candidate_keys or ([str(key)] if key else [])
                if not keys:
                    response["status"] = "error"
                    response["summary"]["message"] = "Aucune clé candidate fournie"
                    response["plugin_info"]["execution_time"] = int((time.time() - start_time) * 1000)
                    return response

                for idx, candidate_key in enumerate(keys[:max_results], 1):
                    decoded = self.decode(text, candidate_key)
                    confidence = self._score_full(decoded, context=context, default=0.3) if enable_scoring else 0.3
                    result = {
                        "id": f"result_{idx}",
                        "text_output": decoded,
                        "confidence": confidence,
                        "parameters": {"mode": "decode", "key": candidate_key, "bruteforce": True},
                        "metadata": {"processed_chars": len(text)},
                    }
                    response["results"].append(result)

                response["results"].sort(key=lambda r: r.get("confidence", 0.0), reverse=True)
                response["summary"].update(
                    {
                        "best_result_id": response["results"][0]["id"] if response["results"] else None,
                        "total_results": len(response["results"]),
                        "message": f"{len(response['results'])} solution(s) testée(s)",
                    }
                )

            elif mode == "detect":
                keys = candidate_keys or ([str(key)] if key else [])
                best_result = None
                for candidate_key in keys[:max_results]:
                    decoded = self.decode(text, candidate_key)
                    confidence = 0.4
                    scoring_result = self._get_score(decoded, context) if enable_scoring else None
                    if scoring_result and "score" in scoring_result:
                        confidence = float(scoring_result["score"])
                    result = {
                        "id": "result_1",
                        "text_output": decoded,
                        "confidence": confidence,
                        "parameters": {"mode": "detect", "key": candidate_key},
                        "metadata": {"processed_chars": len(text)},
                    }
                    if scoring_result:
                        result["scoring"] = scoring_result
                    if best_result is None or result["confidence"] > best_result["confidence"]:
                        best_result = result

                if best_result is None:
                    response["status"] = "error"
                    response["summary"]["message"] = "Aucun résultat détecté"
                else:
                    response["results"].append(best_result)
                    response["summary"].update(
                        {
                            "best_result_id": "result_1",
                            "total_results": 1,
                            "message": "Détection Vigenère effectuée",
                        }
                    )

            else:
                response["status"] = "error"
                response["summary"]["message"] = f"Mode '{mode}' non pris en charge."

        except Exception as exc:
            response["status"] = "error"
            response["summary"]["message"] = str(exc)

        response["plugin_info"]["execution_time"] = int((time.time() - start_time) * 1000)
        return response


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return VigenereCipherPlugin().execute(inputs)
