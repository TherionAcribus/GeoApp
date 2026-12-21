"""Plugin : Cadenus (ACA).

Le message compte 25 × L lettres (L = longueur du mot-clé, 6 au plus à l'ACA).
Il est écrit en 25 lignes sous le mot-clé ; les colonnes sont remises dans
l'ordre alphabétique du mot-clé et chacune est tournée vers le haut : elle
commence à la ligne qui porte sa lettre de clé dans l'alphabet du côté
(A Z Y X V/W U T … C B, V et W dans la même case). Le chiffré se relève par
lignes.

Cassage : mots du dictionnaire de longueur L, puis tous les ordres de colonnes
avec les rotations relatives choisies sur les bigrammes entre colonnes
voisines (programmation dynamique, passage d'une ligne à la suivante compris)
et la rotation d'ensemble choisie sur les quadrigrammes.
"""

from __future__ import annotations

import itertools
import math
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

SIDE = "AZYXVUTSRQPONMLKJIHGFEDCB"  # alphabet du côté, V/W dans la même case
ROWS = 25
TOP_SEQUENCES = 12
MAX_EXHAUSTIVE_WIDTH = 7
KEYWORD_BONUS = 0.1


def rotation(letter: str) -> int:
    return SIDE.index("V" if letter == "W" else letter)


def encrypt(letters: str, key: str) -> str:
    width = len(key)
    order = S.column_order(key)
    out = []
    for i in range(ROWS):
        for column in order:
            out.append(letters[((i + rotation(key[column])) % ROWS) * width + column])
    return "".join(out)


def decrypt_with(cipher: Sequence[Any], order: Sequence[int], rotations: Sequence[int]) -> List[Any]:
    """``order`` : colonne d'origine de chaque colonne du chiffré ; ``rotations`` : par colonne du chiffré."""
    width = len(order)
    plain: List[Any] = [None] * len(cipher)
    for i in range(ROWS):
        for p, column in enumerate(order):
            plain[((i + rotations[p]) % ROWS) * width + column] = cipher[i * width + p]
    return plain


def decrypt(cipher: str, key: str) -> str:
    order = S.column_order(key)
    return "".join(decrypt_with(cipher, order, [rotation(key[c]) for c in order]))


def key_from(order: Sequence[int], rotations: Sequence[int]) -> Optional[str]:
    """Mot-clé (V pour la case V/W) si les rotations et l'ordre sont cohérents."""
    key = [""] * len(order)
    for p, column in enumerate(order):
        key[column] = SIDE[rotations[p] % ROWS]
    return "".join(key) if S.column_order(key) == list(order) else None


class CadenusCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "cadenus_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        letters = S.letters_only(self._text(inputs))
        if not letters:
            return self._error_response("Le texte ne contient aucune lettre.", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        key = S.letters_only(inputs.get("keyword", ""))
        if mode == "encode":
            if not key:
                return self._error_response("Pour encoder, donnez le mot-clé.", start)
            letters += "X" * (-len(letters) % ROWS)
            if len(letters) != ROWS * len(key):
                return self._error_response(
                    f"Le Cadenus chiffre 25 lettres par lettre de clé : {len(key) * ROWS} lettres pour « {key} », "
                    f"le texte (complété) en a {len(letters)}.", start)
            output = S.group(encrypt(letters, key))
            return self._ok_response([self._make_result(output, 1.0, {"mode": "encode", "keyword": key})],
                                     f"Cadenus {key}", start)
        if len(letters) % ROWS:
            return self._error_response(f"Un chiffré Cadenus compte un multiple de 25 lettres (ici {len(letters)}).", start)
        width = len(letters) // ROWS
        if key:
            if len(key) != width:
                return self._error_response(f"{len(letters)} lettres : le mot-clé doit avoir {width} lettres.", start)
            output = decrypt(letters, key)
            return self._ok_response([self._make_result(output, 0.9, {"mode": "decode", "keyword": key})],
                                     f"Cadenus : {output[:80]}", start)
        if width > MAX_EXHAUSTIVE_WIDTH:
            return self._error_response(f"Cassage limité à {MAX_EXHAUSTIVE_WIDTH} colonnes ({MAX_EXHAUSTIVE_WIDTH * ROWS} lettres).", start)
        try:
            scorer = S.Scorer.from_input(inputs.get("language", "auto"))
        except ValueError as exc:
            return self._error_response(str(exc), start)
        candidates = [S.letters_only(w) for w in re.split(r"[,;\s]+", str(inputs.get("candidate_keys", "") or "")) if S.letters_only(w)]
        return S.build_results(self, self.crack(letters, width, scorer, candidates), "Cadenus cassé", start, ("keyword",))

    # ------------------------------------------------------------------
    def crack(self, letters: str, width: int, scorer: S.Scorer, candidates: Sequence[str]) -> List[S.Scored]:
        values = S.to_values(letters)
        scored: List[S.Scored] = []
        seen = set()
        for word in list(candidates) + scorer.dictionary(width, width):
            if len(word) != width or word in seen:
                continue
            seen.add(word)
            text = decrypt(letters, word)
            scored.append((scorer(S.to_values(text)), text, {"mode": "decode", "keyword": word}, {"method": "dictionnaire"}))
        scored = sorted(scored, key=lambda item: item[0], reverse=True)[:5]

        columns = [[values[i * width + p] for i in range(ROWS)] for p in range(width)]
        bigram = [sum(m.bigram_log[a] for m in scorer.models) / len(scorer.models) for a in range(676)]
        # pair[p][q][e] : colonne q décalée de e lignes après la colonne p
        pair = [[[sum(bigram[columns[p][x] * 26 + columns[q][(x + e) % ROWS]] for x in range(ROWS))
                  for e in range(ROWS)] for q in range(width)] for p in range(width)]

        sequences = []
        for sequence in itertools.permutations(range(width)):  # colonnes du chiffré dans l'ordre du clair
            total, rotations = self._best_rotations(sequence, pair)
            sequences.append((total, sequence, rotations))
        sequences.sort(reverse=True)

        for _total, sequence, relative in sequences[:TOP_SEQUENCES]:
            order = [0] * width  # colonne d'origine de chaque colonne du chiffré
            for column, p in enumerate(sequence):
                order[p] = column
            options = []
            for shift in range(ROWS):
                rotations = [(relative[p] + shift) % ROWS for p in range(width)]
                options.append((rotations, key_from(order, rotations)))
            # La vraie rotation d'ensemble redonne un mot-clé cohérent (ses lettres classent les
            # colonnes) ; les autres ne font que faire tourner le texte de quelques lignes.
            if any(keyword for _r, keyword in options):
                options = [(r, keyword) for r, keyword in options if keyword]
            for rotations, keyword in options:
                text = "".join(decrypt_with(letters, order, rotations))
                metadata = {"method": "ordre des colonnes + rotations (bigrammes)",
                            "column_order": [c + 1 for c in order],
                            "rotations": [SIDE[r] for r in rotations]}
                if keyword is None:
                    metadata["note"] = "ordre et rotations ne forment pas un mot-clé cohérent"
                scored.append((scorer(S.to_values(text)), text, {"mode": "decode", "keyword": keyword or ""}, metadata))
        # Le clair n'est défini qu'à une rotation circulaire près : plusieurs départs se valent pour
        # le texte. Le mot-clé de l'ACA est un mot : il départage.
        words = set(scorer.dictionary(width, width)) | set(candidates)
        return [(score + (KEYWORD_BONUS if p["keyword"] in words else 0.0), text, p, m)
                for score, text, p, m in scorer.rerank(scored, 80)]

    @staticmethod
    def _best_rotations(sequence: Sequence[int], pair) -> Tuple[float, List[int]]:
        """Rotations (par colonne du chiffré, la première à 0) maximisant les bigrammes de la suite,
        passage à la ligne suivante compris."""
        width = len(sequence)
        first = sequence[0]
        # état : rotation de la colonne courante ; r(next) = r(cur) - e avec e = r(cur) - r(next)
        best = {0: (0.0, [0])}
        for a in range(width - 1):
            p, q = sequence[a], sequence[a + 1]
            nxt: Dict[int, Tuple[float, List[int]]] = {}
            for r, (score, path) in best.items():
                for rq in range(ROWS):
                    total = score + pair[p][q][(r - rq) % ROWS]
                    if rq not in nxt or total > nxt[rq][0]:
                        nxt[rq] = (total, path + [rq])
            best = nxt
        last = sequence[-1]
        final = []
        for r, (score, path) in best.items():
            wrap = pair[last][first][(r - 0 + 1) % ROWS] if width > 1 else 0.0
            final.append((score + wrap, path))
        total, path = max(final, key=lambda item: item[0])
        rotations = [0] * width
        for p, r in zip(sequence, path):
            rotations[p] = r
        return total, rotations


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return CadenusCipherPlugin().execute(inputs)
