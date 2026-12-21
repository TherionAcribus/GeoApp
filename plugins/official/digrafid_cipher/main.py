"""Plugin : Digrafid (ACA).

Deux alphabets à mot-clé de 27 signes (A-Z et #) : l'horizontal est écrit en
3 lignes de 9 (colonnes numérotées 1 à 9), le vertical en 3 colonnes de 9
(lignes numérotées 1 à 9). Un digramme (a, b) devient 3 chiffres : la colonne
de a, le numéro de la case où se croisent la ligne de a et la colonne de b
(1 à 9), la ligne de b. Les digrammes sont groupés par la période ; dans
chaque groupe, les chiffres sont écrits en 3 lignes, relus ligne par ligne et
recoupés en triplets, qui redonnent des digrammes. Un X complète un nombre
impair de lettres.

Sans les mots-clés, pas de cassage ; avec eux, la période peut être cherchée.
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving import keyword_alphabet
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving import keyword_alphabet
from gc_backend.plugins.code_solving import aca_search as S

ALPHABET27 = S.ALPHABET + "#"
DEFAULT_MAX_PERIOD = 20


def clean(text: str) -> str:
    return re.sub(r"[^A-Z#]", "", str(text or "").upper())


def alphabets(horizontal_key: str, vertical_key: str) -> Tuple[str, str]:
    return keyword_alphabet(clean(horizontal_key), ALPHABET27), keyword_alphabet(clean(vertical_key), ALPHABET27)


def to_digits(a: str, b: str, horizontal: str, vertical: str) -> Tuple[int, int, int]:
    row_h, col_h = divmod(horizontal.index(a), 9)
    col_v, row_v = divmod(vertical.index(b), 9)
    return col_h + 1, 3 * row_h + col_v + 1, row_v + 1


def from_digits(d1: int, d2: int, d3: int, horizontal: str, vertical: str) -> str:
    row_h, col_v = divmod(d2 - 1, 3)
    return horizontal[row_h * 9 + d1 - 1] + vertical[col_v * 9 + d3 - 1]


def _groups(text: str, period: int) -> List[List[str]]:
    pairs = [text[i:i + 2] for i in range(0, len(text), 2)]
    return [pairs[i:i + period] for i in range(0, len(pairs), period)]


def encrypt(text: str, horizontal: str, vertical: str, period: int) -> str:
    if len(text) % 2:
        text += "X"
    out = []
    for group in _groups(text, period):
        triples = [to_digits(p[0], p[1], horizontal, vertical) for p in group]
        sequence = [t[0] for t in triples] + [t[1] for t in triples] + [t[2] for t in triples]
        out.extend(from_digits(*sequence[i:i + 3], horizontal, vertical) for i in range(0, len(sequence), 3))
    return "".join(out)


def decrypt(text: str, horizontal: str, vertical: str, period: int) -> str:
    out = []
    for group in _groups(text, period):
        sequence: List[int] = []
        for p in group:
            sequence.extend(to_digits(p[0], p[1], horizontal, vertical))
        g = len(group)
        out.extend(from_digits(sequence[i], sequence[g + i], sequence[2 * g + i], horizontal, vertical) for i in range(g))
    return "".join(out)


class DigrafidCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "digrafid_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = clean(self._text(inputs))
        if not text:
            return self._error_response("Le texte ne contient aucune lettre.", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        h_key, v_key = clean(inputs.get("horizontal_key", "")), clean(inputs.get("vertical_key", ""))
        if not h_key or not v_key:
            return self._error_response("Il faut les deux mots-clés (alphabets horizontal et vertical).", start)
        horizontal, vertical = alphabets(h_key, v_key)
        try:
            period = int(inputs.get("period") or 0)
            max_period = max(1, int(inputs.get("max_period") or DEFAULT_MAX_PERIOD))
        except (TypeError, ValueError):
            return self._error_response("Période : un entier.", start)
        metadata = {"horizontal": [horizontal[i:i + 9] for i in range(0, 27, 9)],
                    "vertical": [vertical[i:i + 9] for i in range(0, 27, 9)]}

        def parameters(p: int) -> Dict[str, Any]:
            return {"mode": mode, "horizontal_key": h_key, "vertical_key": v_key, "period": p}

        if mode == "encode":
            if period < 1:
                return self._error_response("Pour encoder, donnez la période.", start)
            output = S.group(encrypt(text, horizontal, vertical, period), 2 * period)
            return self._ok_response([self._make_result(output, 1.0, parameters(period), metadata)], f"Digrafid, période {period}", start)
        if len(text) % 2:
            return self._error_response("Un chiffré Digrafid a un nombre pair de signes.", start)
        if period >= 1:
            output = decrypt(text, horizontal, vertical, period)
            return self._ok_response([self._make_result(output, 0.9, parameters(period), metadata)], f"Digrafid : {output[:80]}", start)
        try:
            scorer = S.Scorer.from_input(inputs.get("language", "auto"))
        except ValueError as exc:
            return self._error_response(str(exc), start)
        scored = []
        for p in range(1, min(max_period, len(text) // 2) + 1):
            output = decrypt(text, horizontal, vertical, p)
            scored.append((scorer(S.to_values(output)), output, parameters(p), {**metadata, "method": "période cherchée"}))
        return S.build_results(self, scorer.rerank(scored, 30), "Digrafid, période cherchée", start, ("period",))


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return DigrafidCipherPlugin().execute(inputs)
