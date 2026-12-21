"""Outils de cassage communs aux chiffres ACA (Ragbaby, Nicodemus, Cadenus, Gromark…).

- ``Scorer`` : moyenne des quadrigrammes, la meilleure des langues demandées ;
- ``climb_permutation`` / ``search_permutations`` : montée par échanges de deux
  éléments, avec redémarrages, pour un alphabet chiffré ou un ordre de colonnes ;
- ``column_order`` : ordre de lecture des colonnes sous un mot-clé (lettres
  égales de gauche à droite) ;
- ``dictionary_words`` : mots courants des langues, en majuscules ;
- ``build_results`` : classement, dédoublonnage et confiance des propositions.

Ce module dépend du scoring : il n'est pas réexporté par ``code_solving``.
"""

from __future__ import annotations

import itertools
import random
import re
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from ..scoring.language_model import language_model
from .periodic_cracker import dictionary_keys, resolve_languages

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
WORD_WEIGHT = 1.5
SEGMENT_WEIGHT = 1.0
MAX_RESULTS = 8

Scored = Tuple[float, str, Dict[str, Any], Dict[str, Any]]  # (objectif, texte, paramètres, métadonnées)


def letters_only(text: str) -> str:
    return re.sub(r"[^A-Z]", "", str(text or "").upper())


def to_values(text: str) -> List[int]:
    return [ord(c) - 65 for c in text if "A" <= c <= "Z"]


def from_values(values: Iterable[int]) -> str:
    return "".join(ALPHABET[v] for v in values)


def column_order(key: Sequence[Any]) -> List[int]:
    """Colonnes dans l'ordre de lecture : tri des éléments de la clé, égalités de gauche à droite."""
    return sorted(range(len(key)), key=lambda i: (key[i], i))


def numeric_key(raw: str) -> Optional[List[int]]:
    """« 213 », « 2 1 3 » ou un mot -> rangs 0..n-1 (None si vide ou incohérent)."""
    raw = str(raw or "").strip().upper()
    if not raw:
        return None
    if re.fullmatch(r"[\d\s,;-]+", raw):
        digits = [int(d) for d in re.findall(r"\d+", raw)] if re.search(r"[\s,;-]", raw) else [int(d) for d in raw]
    else:
        digits = [ord(c) for c in letters_only(raw)]
    if not digits:
        return None
    order = column_order(digits)
    ranks = [0] * len(digits)
    for rank, column in enumerate(order):
        ranks[column] = rank
    return ranks


class Scorer:
    """Note d'une suite de lettres 0-25 : la meilleure moyenne de quadrigrammes des langues."""

    def __init__(self, languages: Sequence[str]) -> None:
        self.languages = list(languages)
        self.models = [m for m in (language_model(lang) for lang in self.languages) if m is not None]
        if not self.models:
            raise ValueError("Cassage indisponible : modèle de langue absent.")

    @classmethod
    def from_input(cls, raw: Any) -> "Scorer":
        return cls(resolve_languages(raw))

    def __call__(self, values: Sequence[int]) -> float:
        if len(self.models) == 1:
            return self.models[0].quadgram_mean(values)
        return max(m.quadgram_mean(values) for m in self.models)

    def text(self, text: str) -> float:
        """Avec une prime pour les vrais mots quand le texte garde ses espaces."""
        values = to_values(text.upper())
        if len(values) < 4:
            return -10.0
        words = [w for w in re.split(r"[^A-Z]+", text.upper()) if w]
        best = -10.0
        for model in self.models:
            bonus = 0.0
            if len(words) > 1:
                covered = sum(len(w) for w in words if w.lower() in model.segment_vocab)
                bonus = WORD_WEIGHT * covered / len(values)
            best = max(best, model.quadgram_mean(values) + bonus)
        return best

    def final(self, text: str) -> float:
        """Note de départage d'un texte sans espaces : quadrigrammes moins le coût du découpage
        en mots, qui sépare un clair de ses variantes presque identiques (décalé d'une lettre…)."""
        values = to_values(text.upper())
        lower = from_values(values).lower()
        return max(m.quadgram_mean(values) - SEGMENT_WEIGHT * m.segment_cost(lower) for m in self.models)

    def rerank(self, scored: List["Scored"], top: int = 30) -> List["Scored"]:
        """Les ``top`` meilleures propositions, renotées avec ``final`` (les autres sont écartées)."""
        scored = sorted(scored, key=lambda item: item[0], reverse=True)
        return [(self.final(text), text, p, m) for _s, text, p, m in scored[:top]]

    def dictionary(self, min_len: int = 3, max_len: int = 15) -> List[str]:
        return dictionary_words(tuple(self.languages), min_len, max_len)


def dictionary_words(languages: Tuple[str, ...], min_len: int = 3, max_len: int = 15) -> List[str]:
    return [from_values(w) for w in dictionary_keys(languages) if min_len <= len(w) <= max_len]


def climb_permutation(
    evaluate: Callable[[List[int]], float],
    state: List[int],
    deadline: float,
    rng: random.Random,
    movable: Optional[int] = None,
) -> Tuple[float, List[int]]:
    """Montée par échanges de deux éléments (les ``movable`` premiers avec n'importe quel autre)."""
    state = list(state)
    best = evaluate(state)
    n = len(state)
    limit = n if movable is None else movable
    pairs = [(i, j) for i in range(limit) for j in range(i + 1, n)]
    improved = True
    while improved and time.time() < deadline:
        improved = False
        rng.shuffle(pairs)
        for i, j in pairs:
            state[i], state[j] = state[j], state[i]
            score = evaluate(state)
            if score > best:
                best = score
                improved = True
            else:
                state[i], state[j] = state[j], state[i]
    return best, state


def search_permutations(
    evaluate: Callable[[List[int]], float],
    size: int,
    deadline: float,
    rng: random.Random,
    starts: Sequence[Sequence[int]] = (),
    keep: int = 5,
    movable: Optional[int] = None,
    max_restarts: int = 200,
) -> List[Tuple[float, Tuple[int, ...]]]:
    """Montées depuis les points de départ donnés, puis depuis des perturbations du meilleur
    et des états au hasard, jusqu'à l'échéance. Renvoie les ``keep`` meilleurs états distincts."""
    found: Dict[Tuple[int, ...], float] = {}
    queue = [list(s) for s in starts]
    restarts = 0
    best_state: Optional[List[int]] = None
    best_score = float("-inf")
    while time.time() < deadline and restarts < max_restarts:
        if queue:
            state = queue.pop(0)
        elif best_state is not None and restarts % 2:
            state = list(best_state)
            for _ in range(max(2, size // 6)):
                i, j = rng.randrange(size), rng.randrange(size)
                state[i], state[j] = state[j], state[i]
        else:
            state = list(range(size))
            rng.shuffle(state)
        score, state = climb_permutation(evaluate, state, deadline, rng, movable)
        found[tuple(state)] = score
        if score > best_score:
            best_score, best_state = score, state
        restarts += 1
    ranked = sorted(found.items(), key=lambda item: item[1], reverse=True)
    return [(score, state) for state, score in ranked[:keep]]


def all_orders(width: int) -> Iterable[Tuple[int, ...]]:
    return itertools.permutations(range(width))


def build_results(plugin: Any, scored: List[Scored], summary_prefix: str, start: float,
                  detail_keys: Sequence[str] = ("key",), max_results: int = MAX_RESULTS) -> Dict[str, Any]:
    """Propositions classées par objectif, sans doublon de texte, confiance décroissante."""
    if not scored:
        return plugin._error_response("Aucune solution plausible trouvée.", start)
    scored = sorted(scored, key=lambda item: item[0], reverse=True)
    results, seen, previous = [], set(), 1.0
    for _score, output, parameters, metadata in scored:
        if output in seen:
            continue
        seen.add(output)
        confidence = min(0.95, 0.35 + 0.6 * plugin._score_full(output), previous - 0.02)
        previous = confidence
        results.append(plugin._make_result(output, round(confidence, 3), parameters, metadata,
                                           result_id=f"result_{len(results) + 1}"))
        if len(results) >= max_results:
            break
    best = results[0]
    details = ", ".join(f"{k} {best['parameters'][k]}" for k in detail_keys
                        if best["parameters"].get(k) not in (None, ""))
    suffix = f" ({details})" if details else ""
    return plugin._ok_response(results, f"{summary_prefix} : {best['text_output'][:80]}{suffix}", start)


def group(text: str, size: int = 5) -> str:
    return " ".join(text[i:i + size] for i in range(0, len(text), size))


__all__ = [
    "ALPHABET", "Scorer", "all_orders", "build_results", "climb_permutation", "column_order",
    "dictionary_words", "from_values", "group", "letters_only", "numeric_key", "search_permutations",
    "to_values",
]
