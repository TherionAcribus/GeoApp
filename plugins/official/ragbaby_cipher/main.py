"""Plugin : Ragbaby (ACA).

Alphabet à mot-clé de 24 lettres (I/J et W/X confondus), ou de 26 / 36
(lettres et chiffres). Les lettres de chaque mot sont numérotées à partir du
numéro du mot : 1 pour la 1re lettre du 1er mot, 2 pour la 1re du 2e mot…
(la suite reprend à 1 après la taille de l'alphabet). Chaque lettre est
remplacée par celle qui se trouve autant de rangs plus loin dans l'alphabet à
mot-clé. Les séparations de mots sont gardées ; un mot à trait d'union ou à
apostrophe compte pour un seul mot.

Cassage (alphabet inconnu) : mots du dictionnaire comme mot-clé, puis montée
par échanges sur l'alphabet.
"""

from __future__ import annotations

import random
import re
import time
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

BASES = {
    "24": "ABCDEFGHIKLMNOPQRSTUVWYZ",
    "26": "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "36": "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
}
CRACK_BUDGET_SECONDS = 12.0


def normalize(char: str, size: str) -> str:
    char = char.upper()
    if size == "24":
        return {"J": "I", "X": "W"}.get(char, char)
    return char


def alphabet(keyword: str, size: str) -> str:
    base = BASES[size]
    return keyword_alphabet("".join(normalize(c, size) for c in str(keyword or "")), base)


def positions(text: str, size: str) -> List[Tuple[int, str, int]]:
    """(index dans le texte, caractère normalisé, rang) des caractères chiffrés."""
    base = BASES[size]
    out = []
    word = 0
    for match in re.finditer(r"\S+", text):
        token = match.group(0)
        chars = [(match.start() + i, normalize(ch, size)) for i, ch in enumerate(token)]
        chars = [(i, ch) for i, ch in chars if ch in base]
        if not chars:
            continue
        word += 1
        for k, (i, ch) in enumerate(chars):
            out.append((i, ch, word + k))
    return out


def transform(text: str, ka: str, size: str, sign: int) -> str:
    out = list(text)
    n = len(ka)
    for i, ch, rank in positions(text, size):
        out[i] = ka[(ka.index(ch) + sign * rank) % n]
    return "".join(out)


def keyword_of(ka: str, size: str) -> Optional[str]:
    """Mot-clé (lettres distinctes) qui donne ``ka`` à une rotation près, s'il existe."""
    best = None
    for r in range(len(ka)):
        rotated = ka[r:] + ka[:r]
        for m in range(len(rotated) + 1):
            if alphabet(rotated[:m], size) == rotated:
                if best is None or m < len(best):
                    best = rotated[:m]
                break
    return best


class RagbabyCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "ragbaby_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        size = str(inputs.get("alphabet", "24") or "24")
        if size not in BASES:
            return self._error_response("Alphabet : 24, 26 ou 36 caractères.", start)
        keyword = str(inputs.get("keyword", "") or "").strip()
        if not positions(text, size):
            return self._error_response("Le texte ne contient aucune lettre.", start)
        if keyword:
            ka = alphabet(keyword, size)
            parameters = {"mode": mode, "keyword": keyword.upper(), "alphabet": size}
            sign = 1 if mode == "encode" else -1
            output = transform(text.upper(), ka, size, sign)
            return self._ok_response([self._make_result(output, 1.0 if sign > 0 else 0.9, parameters, {"keyed_alphabet": ka})],
                                     f"Ragbaby ({ka}) : {output[:80]}", start)
        if mode == "encode":
            return self._error_response("Pour encoder, donnez le mot-clé.", start)
        if size == "36":
            return self._error_response("Cassage possible avec les alphabets de 24 ou 26 lettres seulement.", start)
        try:
            scorer = S.Scorer.from_input(inputs.get("language", "auto"))
        except ValueError as exc:
            return self._error_response(str(exc), start)
        candidates = [w.upper() for w in re.split(r"[,;\s]+", str(inputs.get("candidate_keys", "") or "")) if w.strip()]
        return S.build_results(self, self.crack(text.upper(), size, scorer, candidates), "Ragbaby cassé", start,
                               ("keyword",))

    def crack(self, text: str, size: str, scorer: S.Scorer, candidates: Sequence[str]) -> List[S.Scored]:
        base = BASES[size]
        n = len(base)
        items = positions(text, size)
        cipher = [base.index(ch) for _i, ch, _r in items]
        ranks = [r % n for _i, _ch, r in items]
        letter_value = [ord(c) - 65 for c in base]
        deadline = time.time() + CRACK_BUDGET_SECONDS
        rng = random.Random(0)

        def evaluate(ka: Sequence[int]) -> float:
            pos = [0] * n
            for p, v in enumerate(ka):
                pos[v] = p
            return scorer([letter_value[ka[(pos[c] - r) % n]] for c, r in zip(cipher, ranks)])

        def to_ka(word: str) -> List[int]:
            return [base.index(c) for c in alphabet(word, size)]

        words = list(candidates) + scorer.dictionary(3, 15)
        seen, starts = set(), []
        for word in words:
            ka = tuple(to_ka(word))
            if ka in seen:
                continue
            seen.add(ka)
            starts.append((evaluate(ka), ka))
            if time.time() > deadline - CRACK_BUDGET_SECONDS / 2:
                break
        starts.sort(reverse=True)
        best = S.search_permutations(
            evaluate, n, deadline, rng, starts=[list(ka) for _s, ka in starts[:4]], keep=6)
        scored = []
        for score, ka in list(best) + [(s, ka) for s, ka in starts[:4]]:
            ka_text = "".join(base[v] for v in ka)
            output = transform(text, ka_text, size, -1)
            keyword = keyword_of(ka_text, size) or ""
            scored.append((scorer.text(output), output, {"mode": "decode", "keyword": keyword, "alphabet": size},
                           {"keyed_alphabet": ka_text, "method": "dictionnaire + montée sur l'alphabet"}))
        return scored


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return RagbabyCipherPlugin().execute(inputs)
