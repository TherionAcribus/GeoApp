"""Plugin : Monome-Dinome (ACA).

Grille de 3 lignes × 8 colonnes remplie par un mot-clé puis le reste de
l'alphabet (I/J dans la même case, ainsi qu'une autre paire, Y/Z
d'habitude). Dix chiffres sont répartis : les deux premiers repèrent les lignes
2 et 3, les huit autres les colonnes. Une lettre de la 1re ligne s'écrit avec
le seul chiffre de sa colonne (monome), une lettre des lignes 2 et 3 avec le
chiffre de sa ligne puis celui de sa colonne (dinome). Les chiffres se donnent
tels quels (6318927054) ou par un mot de 10 lettres numéroté (RMASTERTON).

Cassage : les deux chiffres de ligne ne sont jamais suivis d'un autre chiffre
de ligne, ce qui écarte la plupart des paires ; pour chaque paire restante, le
texte découpé en monomes et dinomes est une substitution simple, cassée par
montée.
"""

from __future__ import annotations

import itertools
import random
import re
import time
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving import keyword_alphabet
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving import keyword_alphabet
from gc_backend.plugins.code_solving import aca_search as S

CRACK_BUDGET_SECONDS = 15.0
IOC_MARGIN = 0.02
BUDGET_SHARES = (0.5, 0.3, 0.2)  # part du temps des paires, de la plus probable à la moins probable


def merged_pair(raw: str) -> Tuple[str, str]:
    """(lettre gardée, lettre confondue) de la seconde paire ; Y/Z par défaut."""
    letters = S.letters_only(raw)
    if len(letters) != 2 or letters[0] == letters[1] or "J" in letters:
        return "Y", "Z"
    return letters[0], letters[1]


def normalize(letters: str, pair: Tuple[str, str]) -> str:
    return letters.replace("J", "I").replace(pair[1], pair[0])


def box(keyword: str, pair: Tuple[str, str]) -> str:
    base = "".join(c for c in S.ALPHABET if c not in ("J", pair[1]))
    return keyword_alphabet(normalize(S.letters_only(keyword), pair), base)


def digit_key(raw: str) -> Optional[List[int]]:
    """10 chiffres distincts, ou un mot de 10 lettres numéroté (10 -> 0)."""
    raw = str(raw or "").strip().upper()
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 10 and len(set(digits)) == 10:
        return [int(d) for d in digits]
    word = S.letters_only(raw)
    if len(word) == 10:
        ranks = [0] * 10
        for rank, column in enumerate(S.column_order(word)):
            ranks[column] = (rank + 1) % 10
        return ranks
    return None


def encrypt(letters: str, grid: str, digits: Sequence[int]) -> str:
    rows, columns = digits[:2], digits[2:]
    out = []
    for c in letters:
        index = grid.index(c)
        row, column = divmod(index, 8)
        out.append(("" if row == 0 else str(rows[row - 1])) + str(columns[column]))
    return "".join(out)


def tokenize(digits: str, rows: Sequence[int]) -> Optional[List[str]]:
    """Monomes et dinomes ; None si un chiffre de ligne n'a pas de colonne après lui."""
    row_chars = {str(r) for r in rows}
    tokens, i = [], 0
    while i < len(digits):
        if digits[i] in row_chars:
            if i + 1 >= len(digits) or digits[i + 1] in row_chars:
                return None
            tokens.append(digits[i:i + 2])
            i += 2
        else:
            tokens.append(digits[i])
            i += 1
    return tokens


def decrypt(digits: str, grid: str, key: Sequence[int]) -> str:
    rows, columns = key[:2], key[2:]
    tokens = tokenize(digits, rows)
    if tokens is None:
        raise ValueError("Ce chiffré ne se découpe pas avec ces chiffres de ligne.")
    out = []
    for token in tokens:
        row = 0 if len(token) == 1 else 1 + list(rows).index(int(token[0]))
        out.append(grid[row * 8 + list(columns).index(int(token[-1]))])
    return "".join(out)


def index_of_coincidence(tokens: Sequence[str]) -> float:
    n = len(tokens)
    if n < 2:
        return 0.0
    return sum(k * (k - 1) for k in Counter(tokens).values()) / (n * (n - 1))


class MonomeDinomePlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "monome_dinome"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        pair = merged_pair(str(inputs.get("merged_pair", "YZ") or "YZ"))
        keyword = S.letters_only(inputs.get("keyword", ""))
        digits_raw = str(inputs.get("digits", "") or "")
        key = digit_key(digits_raw)
        if digits_raw.strip() and key is None:
            return self._error_response("Chiffres : 10 chiffres distincts (6318927054) ou un mot de 10 lettres.", start)
        if mode == "encode":
            letters = normalize(S.letters_only(text), pair)
            if not letters:
                return self._error_response("Le texte ne contient aucune lettre.", start)
            if not keyword or key is None:
                return self._error_response("Pour encoder, donnez le mot-clé de la grille et les 10 chiffres.", start)
            grid = box(keyword, pair)
            output = S.group(encrypt(letters, grid, key))
            return self._ok_response([self._make_result(output, 1.0, self._parameters(mode, keyword, key, pair), {"grid": self._rows(grid)})],
                                     f"Monome-Dinome {keyword}", start)
        digits = re.sub(r"\D", "", text)
        if not digits:
            return self._error_response("Le chiffré est fait de chiffres.", start)
        if keyword and key is not None:
            grid = box(keyword, pair)
            try:
                output = decrypt(digits, grid, key)
            except ValueError as exc:
                return self._error_response(str(exc), start)
            return self._ok_response([self._make_result(output, 0.9, self._parameters(mode, keyword, key, pair), {"grid": self._rows(grid)})],
                                     f"Monome-Dinome : {output[:80]}", start)
        try:
            scorer = S.Scorer.from_input(inputs.get("language", "auto"))
        except ValueError as exc:
            return self._error_response(str(exc), start)
        rows = tuple(key[:2]) if key is not None else None
        scored = self.crack(digits, scorer, rows)
        if not scored:
            return self._error_response("Aucune paire de chiffres de ligne ne découpe ce chiffré.", start)
        return S.build_results(self, scored, "Monome-Dinome cassé", start, ("row_digits",))

    @staticmethod
    def _rows(grid: str) -> List[str]:
        return [grid[i:i + 8] for i in range(0, 24, 8)]

    @staticmethod
    def _parameters(mode: str, keyword: str, key: Sequence[int], pair: Tuple[str, str]) -> Dict[str, Any]:
        return {"mode": mode, "keyword": keyword, "digits": "".join(map(str, key)), "merged_pair": "".join(pair)}

    def crack(self, digits: str, scorer: S.Scorer, rows: Optional[Tuple[int, int]]) -> List[S.Scored]:
        pairs = [rows] if rows else list(itertools.combinations(range(10), 2))
        # Indice de coïncidence attendu d'un clair (lettres confondues comprises) : un mauvais
        # découpage a moins de symboles distincts, donc un indice trop haut.
        target = sum(sum(f * f for f in m.letter_frequencies) for m in scorer.models) / len(scorer.models)
        options = []
        for pair in pairs:
            tokens = tokenize(digits, pair)
            if tokens is None or len(set(tokens)) > 26:
                continue
            options.append((abs(index_of_coincidence(tokens) - target), pair, tokens))
        options.sort()
        if not options:
            return []
        # les paires dont l'indice est loin de celui de la langue sont écartées
        options = [o for o in options if o[0] <= options[0][0] + IOC_MARGIN][:len(BUDGET_SHARES)]
        deadline = time.time() + CRACK_BUDGET_SECONDS
        rng = random.Random(0)
        frequency_order = list(scorer.models[0].frequency_order)
        start_mapping = frequency_order + [v for v in range(26) if v not in frequency_order]
        weights = BUDGET_SHARES[:len(options)]
        scored: List[S.Scored] = []
        for index, (_gap, pair, tokens) in enumerate(options):
            symbols = [t for t, _ in Counter(tokens).most_common()]
            ids = {t: i for i, t in enumerate(symbols)}
            stream = [ids[t] for t in tokens]
            share = (deadline - time.time()) * weights[index] / sum(weights[index:])

            def evaluate(mapping: Sequence[int], stream=stream) -> float:
                return scorer([mapping[s] for s in stream])

            for score, mapping in S.search_permutations(evaluate, 26, time.time() + share, rng,
                                                       starts=[start_mapping], keep=3, movable=len(symbols)):
                text = S.from_values(mapping[s] for s in stream)
                table = {symbol: S.ALPHABET[mapping[i]] for i, symbol in enumerate(symbols)}
                scored.append((score, text, {"mode": "decode", "row_digits": f"{pair[0]}{pair[1]}"},
                               {"method": "substitution des monomes et dinomes", "table": table}))
        return scorer.rerank(scored, 20)

def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return MonomeDinomePlugin().execute(inputs)
