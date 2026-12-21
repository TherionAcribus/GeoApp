"""Plugin : homophonique de l'ACA (nombres 01 à 00, clé de 4 lettres).

Sous l'alphabet de 25 lettres (I/J dans la même case), quatre lignes de
nombres : 01-25, 26-50, 51-75, 76-00 (00 = 100). Chaque ligne commence sous la
lettre de clé correspondante (GOLF : 01 sous G, 26 sous O, 51 sous L, 76 sous
F) et continue dans l'ordre, en revenant au début. Une lettre se chiffre par
l'un des 4 nombres qui sont sous elle (à l'encodage, ils sont pris à tour de
rôle).

Cassage : chaque ligne est un décalage de l'alphabet ; décalages estimés par
les fréquences, puis affinés sur les quadrigrammes ; mots de 4 lettres du
dictionnaire comme clé.
"""

from __future__ import annotations

import itertools
import math
import re
import time
from collections import defaultdict
from typing import Any, Dict, List, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
from gc_backend.plugins.code_solving import aca_search as S

ALPHA25 = "ABCDEFGHIKLMNOPQRSTUVWXYZ"
TOP_SHIFTS = 3


def offsets(key: str) -> List[int]:
    return [ALPHA25.index("I" if c == "J" else c) for c in key]


def encrypt(letters: str, key: str) -> List[str]:
    rows = offsets(key)
    used: Dict[str, int] = defaultdict(int)
    out = []
    for c in letters.replace("J", "I"):
        row = used[c] % 4
        used[c] += 1
        n = 25 * row + (ALPHA25.index(c) - rows[row]) % 25 + 1
        out.append(f"{n % 100:02d}")
    return out


def numbers(text: str) -> List[int]:
    """Nombres de 2 chiffres du chiffré (00 = 100) ; ValueError si le compte de chiffres est impair."""
    digits = re.sub(r"\D", "", text)
    if len(digits) % 2:
        raise ValueError("Le chiffré se lit par paires de chiffres : leur nombre est impair.")
    return [int(digits[i:i + 2]) or 100 for i in range(0, len(digits), 2)]


def decrypt_values(values: Sequence[int], rows: Sequence[int]) -> List[int]:
    """Lettres en indices de ALPHA25."""
    return [(rows[(n - 1) // 25] + (n - 1) % 25) % 25 for n in values]


TO_26 = [ord(c) - 65 for c in ALPHA25]


def decrypt(values: Sequence[int], key: str) -> str:
    return "".join(ALPHA25[v] for v in decrypt_values(values, offsets(key)))


class HomophonicCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "homophonic_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        key = S.letters_only(inputs.get("keyword", ""))
        if key and len(key) != 4:
            return self._error_response("La clé a 4 lettres (une par ligne de nombres).", start)
        if mode == "encode":
            letters = S.letters_only(text)
            if not letters:
                return self._error_response("Le texte ne contient aucune lettre.", start)
            if not key:
                return self._error_response("Pour encoder, donnez la clé de 4 lettres.", start)
            output = " ".join(encrypt(letters, key))
            return self._ok_response([self._make_result(output, 1.0, {"mode": "encode", "keyword": key})],
                                     f"Homophonique {key}", start)
        try:
            values = numbers(text)
        except ValueError as exc:
            return self._error_response(str(exc), start)
        if not values:
            return self._error_response("Le chiffré est fait de nombres de 2 chiffres.", start)
        if key:
            output = decrypt(values, key)
            return self._ok_response([self._make_result(output, 0.9, {"mode": "decode", "keyword": key})],
                                     f"Homophonique : {output[:80]}", start)
        try:
            scorer = S.Scorer.from_input(inputs.get("language", "auto"))
        except ValueError as exc:
            return self._error_response(str(exc), start)
        return S.build_results(self, self.crack(values, scorer), "Homophonique cassé", start, ("keyword",))

    def crack(self, values: List[int], scorer: S.Scorer) -> List[S.Scored]:
        def score(rows: Sequence[int]) -> float:
            return scorer([TO_26[v] for v in decrypt_values(values, rows)])

        found: Dict[Tuple[int, ...], float] = {}
        for word in scorer.dictionary(4, 4):
            if "J" not in word:
                rows = tuple(offsets(word))
                found.setdefault(rows, score(rows))

        # décalages de chaque ligne les plus vraisemblables d'après les fréquences
        log_freq = [sum(math.log(max(m.letter_frequencies[c], 1e-6)) for m in scorer.models) for c in range(26)]
        log_freq[8] = max(log_freq[8], log_freq[9])  # I/J
        by_row: List[List[int]] = [[] for _ in range(4)]
        for n in values:
            by_row[(n - 1) // 25].append((n - 1) % 25)
        candidates = []
        for sample in by_row:
            ranked = sorted(range(25), key=lambda o: -sum(log_freq[TO_26[(o + v) % 25]] for v in sample))
            candidates.append(ranked[:TOP_SHIFTS] if sample else [0])
        for rows in itertools.product(*candidates):
            rows = list(rows)
            best = score(rows)
            improved = True
            while improved:
                improved = False
                for r in range(4):
                    if not by_row[r]:
                        continue
                    keep = rows[r]
                    for o in range(25):
                        rows[r] = o
                        s = score(rows)
                        if s > best:
                            best, keep, improved = s, o, True
                    rows[r] = keep
            found[tuple(rows)] = best
        ranked = sorted(found.items(), key=lambda item: item[1], reverse=True)[:30]
        scored = []
        for rows, s in ranked:
            key = "".join(ALPHA25[o] for o in rows)
            unused = [i + 1 for i in range(4) if not by_row[i]]
            metadata = {"method": "décalage de chaque ligne"}
            if unused:
                metadata["note"] = f"ligne(s) {unused} absente(s) du chiffré : lettre de clé inconnue"
            scored.append((s, "".join(ALPHA25[v] for v in decrypt_values(values, rows)), {"mode": "decode", "keyword": key}, metadata))
        return scorer.rerank(scored, 30)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return HomophonicCipherPlugin().execute(inputs)
