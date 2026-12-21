"""Plugin : Nicodemus (ACA).

1. Le clair est écrit en lignes sous le mot-clé, les colonnes sont remises dans
   l'ordre alphabétique des lettres du mot-clé (égalités de gauche à droite) ;
2. chaque colonne est chiffrée en Vigenère par la lettre du mot-clé qui la
   surmonte ;
3. le chiffré est relevé par blocs de 5 lignes : les 5 lettres de chaque
   colonne, colonne après colonne, puis le bloc suivant (le dernier peut être
   moins profond).

Cassage : mots du dictionnaire comme clé ; puis, pour chaque largeur, décalage
de chaque colonne d'après les fréquences des lettres, ordre des colonnes
cherché (toutes les permutations jusqu'à 7 colonnes), décalages affinés.
"""

from __future__ import annotations

import itertools
import math
import random
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
from gc_backend.plugins.code_solving import aca_search as S

DEPTH = 5
DEFAULT_MAX_WIDTH = 10
EXHAUSTIVE_WIDTH = 7
CRACK_BUDGET_SECONDS = 12.0


def column_lengths(n: int, width: int) -> List[int]:
    return [len(range(j, n, width)) for j in range(width)]


def take_off(n: int, width: int, order: Sequence[int], depth: int = DEPTH) -> List[Tuple[int, int, int]]:
    """Segments du chiffré : (colonne d'origine, première ligne, nombre de lettres), dans l'ordre du chiffré."""
    lengths = column_lengths(n, width)
    rows = max(lengths) if lengths else 0
    segments = []
    for top in range(0, rows, depth):
        for column in order:
            count = max(0, min(lengths[column], top + depth) - top)
            if count:
                segments.append((column, top, count))
    return segments


def encrypt(letters: Sequence[int], shifts: Sequence[int], order: Sequence[int], depth: int = DEPTH) -> List[int]:
    width = len(shifts)
    out = []
    for column, top, count in take_off(len(letters), width, order, depth):
        for row in range(top, top + count):
            out.append((letters[row * width + column] + shifts[column]) % 26)
    return out


def decrypt(cipher: Sequence[int], shifts: Sequence[int], order: Sequence[int], depth: int = DEPTH) -> List[int]:
    width = len(shifts)
    plain = [0] * len(cipher)
    k = 0
    for column, top, count in take_off(len(cipher), width, order, depth):
        shift = shifts[column]
        for row in range(top, top + count):
            plain[row * width + column] = (cipher[k] - shift) % 26
            k += 1
    return plain


def key_parts(key: str) -> Tuple[List[int], List[int]]:
    shifts = [ord(c) - 65 for c in key]
    return shifts, S.column_order(shifts)


def consistent_key(shifts: Sequence[int], order: Sequence[int]) -> Optional[str]:
    """Le mot-clé, si ces décalages donnent bien cet ordre de colonnes."""
    if S.column_order(shifts) != list(order):
        return None
    return S.from_values(shifts)


class NicodemusCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "nicodemus_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        letters = S.letters_only(self._text(inputs))
        if not letters:
            return self._error_response("Le texte ne contient aucune lettre.", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        key = S.letters_only(inputs.get("keyword", ""))
        try:
            depth = max(1, int(inputs.get("depth") or DEPTH))
        except (TypeError, ValueError):
            return self._error_response("Profondeur des blocs : un entier.", start)
        values = S.to_values(letters)
        if key:
            shifts, order = key_parts(key)
            parameters = {"mode": mode, "keyword": key, "depth": depth}
            if mode == "encode":
                output = S.group(S.from_values(encrypt(values, shifts, order, depth)))
                return self._ok_response([self._make_result(output, 1.0, parameters)], f"Nicodemus {key}", start)
            output = S.from_values(decrypt(values, shifts, order, depth))
            return self._ok_response([self._make_result(output, 0.9, parameters)], f"Nicodemus : {output[:80]}", start)
        if mode == "encode":
            return self._error_response("Pour encoder, donnez le mot-clé.", start)
        try:
            scorer = S.Scorer.from_input(inputs.get("language", "auto"))
            max_width = max(2, min(15, int(inputs.get("max_width") or DEFAULT_MAX_WIDTH)))
        except (TypeError, ValueError) as exc:
            return self._error_response(str(exc), start)
        candidates = [S.letters_only(w) for w in re.split(r"[,;\s]+", str(inputs.get("candidate_keys", "") or "")) if S.letters_only(w)]
        return S.build_results(self, self.crack(values, depth, scorer, max_width, candidates), "Nicodemus cassé",
                               start, ("keyword",))

    # ------------------------------------------------------------------
    def crack(self, values: List[int], depth: int, scorer: S.Scorer, max_width: int, candidates: Sequence[str]) -> List[S.Scored]:
        n = len(values)
        deadline = time.time() + CRACK_BUDGET_SECONDS
        rng = random.Random(0)
        found: Dict[Tuple[Tuple[int, ...], Tuple[int, ...]], Tuple[float, str]] = {}

        # 1. dictionnaire
        for word in list(candidates) + scorer.dictionary(2, max_width):
            shifts, order = key_parts(word)
            found.setdefault((tuple(shifts), tuple(order)), (scorer(decrypt(values, shifts, order, depth)), "dictionnaire"))
        dictionary_best = sorted(found.items(), key=lambda item: item[1][0], reverse=True)[:5]
        found = dict(dictionary_best)

        # 2. décalages par les fréquences, ordre cherché, décalages affinés
        log_freq = [sum(math.log(max(m.letter_frequencies[c], 1e-6)) for m in scorer.models) for c in range(26)]
        widths = [w for w in range(2, min(max_width, n // 4) + 1)]
        for index, width in enumerate(widths):
            share = (deadline - time.time()) / max(1, len(widths) - index)
            width_deadline = time.time() + share
            for shifts, order, score in self._crack_width(values, width, depth, scorer, log_freq, width_deadline, rng):
                found[(tuple(shifts), tuple(order))] = (score, "fréquences + ordre des colonnes")

        scored = []
        for (shifts, order), (score, method) in found.items():
            text = S.from_values(decrypt(values, shifts, order, depth))
            keyword = consistent_key(shifts, order)
            metadata = {"method": method, "width": len(shifts), "column_order": [c + 1 for c in order],
                        "shifts": S.from_values(shifts)}
            if keyword is None:
                metadata["note"] = "décalages et ordre des colonnes ne forment pas un mot-clé cohérent"
            scored.append((score, text, {"mode": "decode", "keyword": keyword or "", "depth": depth}, metadata))
        return scorer.rerank(scored, 60)

    @staticmethod
    def _frequency_shifts(values: Sequence[int], width: int, depth: int, log_freq: Sequence[float]) -> List[int]:
        """Décalage de chaque colonne du chiffré (dans l'ordre de lecture), d'après les blocs complets."""
        n = len(values)
        full_rows = (n // width) // depth * depth
        samples: List[List[int]] = [[] for _ in range(width)]
        k = 0
        for _top in range(0, full_rows, depth):
            for p in range(width):
                samples[p].extend(values[k:k + depth])
                k += depth
        shifts = []
        for sample in samples:
            if not sample:
                shifts.append(0)
                continue
            shifts.append(max(range(26), key=lambda s: sum(log_freq[(c - s) % 26] for c in sample)))
        return shifts

    def _crack_width(self, values, width, depth, scorer, log_freq, deadline, rng):
        """Meilleures (décalages par colonne d'origine, ordre, note) pour une largeur."""
        sorted_shifts = self._frequency_shifts(values, width, depth, log_freq)

        def evaluate_order(order: Sequence[int], by_position: Sequence[int] = sorted_shifts) -> float:
            shifts = [0] * width
            for p, column in enumerate(order):
                shifts[column] = by_position[p]
            return scorer(decrypt(values, shifts, order, depth))

        if math.factorial(width) <= math.factorial(EXHAUSTIVE_WIDTH):
            ranked = sorted(((evaluate_order(o), o) for o in itertools.permutations(range(width))), reverse=True)[:3]
        else:
            ranked = S.search_permutations(evaluate_order, width, deadline, rng, keep=3)
        results = []
        for _score, order in ranked:
            by_position = list(sorted_shifts)
            best = evaluate_order(order, by_position)
            improved = True
            while improved and time.time() < deadline + 1.0:
                improved = False
                for p in range(width):
                    keep = by_position[p]
                    for s in range(26):
                        if s == keep:
                            continue
                        by_position[p] = s
                        score = evaluate_order(order, by_position)
                        if score > best:
                            best, keep, improved = score, s, True
                    by_position[p] = keep
            shifts = [0] * width
            for p, column in enumerate(order):
                shifts[column] = by_position[p]
            results.append((shifts, list(order), best))
        return results


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return NicodemusCipherPlugin().execute(inputs)
