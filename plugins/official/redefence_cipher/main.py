"""Plugin : Redefence (ACA) — rail fence à rangées relevées dans l'ordre d'une clé.

Le clair s'écrit en zigzag sur autant de rangées que la clé a de chiffres, en
commençant à une position quelconque du cycle (le décalage) ; les rangées sont
relevées dans l'ordre de la clé. « 213 0 » : 3 rangées, la rangée du milieu
(1) d'abord, puis celle du haut (2), puis celle du bas (3), départ en haut.
Clé 123… et décalage 0 : rail fence ordinaire.

Cassage : toutes les clés et tous les décalages jusqu'à 7 rangées, montée par
échanges au-delà.
"""

from __future__ import annotations

import itertools
import math
import random
import time
from typing import Any, Dict, List, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
from gc_backend.plugins.code_solving import aca_search as S

DEFAULT_MAX_ROWS = 7
EXHAUSTIVE_ROWS = 7
CRACK_BUDGET_SECONDS = 10.0
RERANK_LETTERS = 60_000  # lettres découpées en mots au départage (texte court : plus de propositions)


def rails(n: int, rows: int, offset: int) -> List[int]:
    """Rangée (0 = haut) de chaque lettre."""
    cycle = 2 * (rows - 1)
    out = []
    for i in range(n):
        p = (i + offset) % cycle
        out.append(p if p < rows else cycle - p)
    return out


def rail_positions(n: int, rows: int, offset: int) -> List[List[int]]:
    positions: List[List[int]] = [[] for _ in range(rows)]
    for i, rail in enumerate(rails(n, rows, offset)):
        positions[rail].append(i)
    return positions


def encrypt(letters: str, ranks: Sequence[int], offset: int) -> str:
    positions = rail_positions(len(letters), len(ranks), offset)
    return "".join(letters[i] for rail in S.column_order(ranks) for i in positions[rail])


def decrypt(cipher: Sequence[Any], ranks: Sequence[int], offset: int) -> List[Any]:
    positions = rail_positions(len(cipher), len(ranks), offset)
    plain: List[Any] = [None] * len(cipher)
    k = 0
    for rail in S.column_order(ranks):
        for i in positions[rail]:
            plain[i] = cipher[k]
            k += 1
    return plain


def key_space_penalty(key: str, n: int) -> float:
    rows = len(key.split()) if " " in key else len(key)
    return math.log10(math.factorial(rows) * 2 * (rows - 1)) / max(1, n)


def key_text(ranks: Sequence[int]) -> str:
    sep = "" if len(ranks) <= 9 else " "
    return sep.join(str(r + 1) for r in ranks)


def ranks_from_order(order: Sequence[int]) -> List[int]:
    ranks = [0] * len(order)
    for rank, rail in enumerate(order):
        ranks[rail] = rank
    return ranks


class RedefenceCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "redefence_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        letters = S.letters_only(self._text(inputs))
        if not letters:
            return self._error_response("Le texte ne contient aucune lettre.", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        ranks = S.numeric_key(str(inputs.get("key", "") or ""))
        try:
            offset = int(inputs.get("offset") or 0)
        except (TypeError, ValueError):
            return self._error_response("Décalage : un entier.", start)
        if ranks is not None and len(ranks) < 2:
            return self._error_response("La clé doit compter au moins 2 rangées.", start)
        if ranks is not None:
            offset %= 2 * (len(ranks) - 1)
            parameters = {"mode": mode, "key": key_text(ranks), "offset": offset}
            if mode == "encode":
                output = encrypt(letters, ranks, offset)
                return self._ok_response([self._make_result(S.group(output), 1.0, parameters)],
                                         f"Redefence {key_text(ranks)} {offset}", start)
            output = "".join(decrypt(letters, ranks, offset))
            return self._ok_response([self._make_result(output, 0.9, parameters)], f"Redefence : {output[:80]}", start)
        if mode == "encode":
            return self._error_response("Pour encoder, donnez la clé (ex. 213).", start)
        try:
            scorer = S.Scorer.from_input(inputs.get("language", "auto"))
            max_rows = max(2, min(12, int(inputs.get("max_rows") or DEFAULT_MAX_ROWS)))
        except (TypeError, ValueError) as exc:
            return self._error_response(str(exc), start)
        return S.build_results(self, self.crack(letters, scorer, max_rows), "Redefence cassé", start, ("key", "offset"))

    def crack(self, letters: str, scorer: S.Scorer, max_rows: int) -> List[S.Scored]:
        values = S.to_values(letters)
        n = len(values)
        deadline = time.time() + CRACK_BUDGET_SECONDS
        rng = random.Random(0)
        best: Dict[Tuple[Tuple[int, ...], int], float] = {}
        for rows in range(2, min(max_rows, n - 1) + 1):
            for offset in range(2 * (rows - 1)):
                positions = rail_positions(n, rows, offset)

                def evaluate(order: Sequence[int], positions=positions) -> float:
                    plain = [0] * n
                    k = 0
                    for rail in order:
                        for i in positions[rail]:
                            plain[i] = values[k]
                            k += 1
                    return scorer(plain)

                if rows <= EXHAUSTIVE_ROWS:
                    for order in itertools.permutations(range(rows)):
                        best[(order, offset)] = evaluate(order)
                else:
                    share = max(0.2, (deadline - time.time()) / (2 * (rows - 1)))
                    for score, order in S.search_permutations(evaluate, rows, time.time() + share, rng, keep=2):
                        best[(order, offset)] = score
                if time.time() > deadline:
                    break
        rerank = max(300, RERANK_LETTERS // max(1, n))
        ranked = sorted(best.items(), key=lambda item: item[1], reverse=True)[:rerank]
        scored = []
        for (order, offset), score in ranked:
            ranks = ranks_from_order(order)
            text = "".join(decrypt(letters, ranks, offset))
            scored.append((score, text, {"mode": "decode", "key": key_text(ranks), "offset": offset},
                           {"rows": len(ranks), "method": "clés essayées"}))
        # Plus de rangées = plus de clés possibles : sur un texte court, de quoi « fabriquer » du texte.
        return [(score - key_space_penalty(p["key"], n), text, p, m) for score, text, p, m in scorer.rerank(scored, rerank)]


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return RedefenceCipherPlugin().execute(inputs)
