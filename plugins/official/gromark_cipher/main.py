"""Plugin : Gromark (ACA) — Gronsfeld à alphabet mélangé et clé courante.

Alphabet chiffré : le mot-clé (sans répétitions) puis le reste de l'alphabet
sont écrits en lignes sous lui ; les colonnes sont relevées dans l'ordre
alphabétique des lettres du mot-clé (ENIGMA -> AJRXEBKSYGFPVIDOUMHQWNCLTZ).
Clé : une amorce de 5 chiffres, prolongée en ajoutant les chiffres deux à deux
sans retenue (le 1er + le 2e donnent le 6e…). Chaque lettre claire est avancée
du chiffre de clé dans l'alphabet normal, et remplacée par la lettre qui lui
correspond dans l'alphabet chiffré. Le chiffré s'écrit précédé de l'amorce et
suivi du dernier chiffre de clé (contrôle).

Cassage : l'amorce doit être connue (elle est en tête du chiffré) ; l'alphabet
chiffré est cherché (mots du dictionnaire, puis montée par échanges).
"""

from __future__ import annotations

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

CRACK_BUDGET_SECONDS = 14.0


def gromark_alphabet(keyword: str) -> str:
    """Alphabet chiffré : bloc de transposition sous le mot-clé, colonnes dans l'ordre alphabétique."""
    head = ""
    for c in S.letters_only(keyword):
        if c not in head:
            head += c
    if not head:
        return S.ALPHABET
    rest = [c for c in S.ALPHABET if c not in head]
    width = len(head)
    rows = [head] + ["".join(rest[i:i + width]) for i in range(0, len(rest), width)]
    return "".join("".join(row[col] for row in rows if col < len(row)) for col in S.column_order(head))


def running_key(primer: Sequence[int], n: int) -> List[int]:
    key = list(primer)
    m = len(primer)
    while len(key) < n:
        key.append((key[-m] + key[-m + 1]) % 10)
    return key[:n]


def encrypt(letters: str, alphabet: str, primer: Sequence[int]) -> Tuple[str, int]:
    key = running_key(primer, len(letters))
    out = "".join(alphabet[(ord(c) - 65 + k) % 26] for c, k in zip(letters, key))
    return out, key[-1] if key else 0


def decrypt(letters: str, alphabet: str, primer: Sequence[int]) -> str:
    key = running_key(primer, len(letters))
    return "".join(S.ALPHABET[(alphabet.index(c) - k) % 26] for c, k in zip(letters, key))


def parse(text: str) -> Tuple[Optional[str], str, Optional[int]]:
    """(amorce lue en tête, lettres, chiffre de contrôle lu à la fin)."""
    tokens = re.findall(r"[A-Za-z]+|\d+", text)
    primer = check = None
    if tokens and tokens[0].isdigit() and len(tokens[0]) >= 2:
        primer = tokens.pop(0)
    if tokens and tokens[-1].isdigit() and len(tokens[-1]) == 1:
        check = int(tokens.pop())
    return primer, S.letters_only("".join(t for t in tokens if not t.isdigit())), check


class GromarkCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "gromark_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        keyword = S.letters_only(inputs.get("keyword", ""))
        primer_raw = re.sub(r"\D", "", str(inputs.get("primer", "") or ""))
        if mode == "encode":
            letters = S.letters_only(text)
            if not letters:
                return self._error_response("Le texte ne contient aucune lettre.", start)
            if not keyword or len(primer_raw) < 2:
                return self._error_response("Pour encoder, donnez le mot-clé et l'amorce (5 chiffres).", start)
            alphabet = gromark_alphabet(keyword)
            cipher, check = encrypt(letters, alphabet, [int(d) for d in primer_raw])
            output = f"{primer_raw} {S.group(cipher)} {check}"
            return self._ok_response([self._make_result(output, 1.0, {"mode": "encode", "keyword": keyword, "primer": primer_raw},
                                                        {"cipher_alphabet": alphabet})], f"Gromark {keyword} {primer_raw}", start)
        text_primer, letters, check = parse(text)
        if not letters:
            return self._error_response("Le texte ne contient aucune lettre.", start)
        primer_raw = primer_raw or (text_primer or "")
        if len(primer_raw) < 2:
            return self._error_response("Il faut l'amorce : en tête du chiffré (ACA) ou dans le champ « Amorce ».", start)
        primer = [int(d) for d in primer_raw]
        key = running_key(primer, len(letters))
        check_ok = None if check is None else key[-1] == check
        if keyword:
            alphabet = gromark_alphabet(keyword)
            output = decrypt(letters, alphabet, primer)
            metadata = {"cipher_alphabet": alphabet, "check_digit_ok": check_ok}
            return self._ok_response([self._make_result(output, 0.9, {"mode": "decode", "keyword": keyword, "primer": primer_raw}, metadata)],
                                     f"Gromark : {output[:80]}", start)
        try:
            scorer = S.Scorer.from_input(inputs.get("language", "auto"))
        except ValueError as exc:
            return self._error_response(str(exc), start)
        candidates = [S.letters_only(w) for w in re.split(r"[,;\s]+", str(inputs.get("candidate_keys", "") or "")) if S.letters_only(w)]
        scored = self.crack(letters, primer, scorer, candidates)
        for _s, _t, parameters, metadata in scored:
            parameters["primer"] = primer_raw
            metadata["check_digit_ok"] = check_ok
        return S.build_results(self, scored, "Gromark cassé", start, ("keyword", "primer"))

    def crack(self, letters: str, primer: Sequence[int], scorer: S.Scorer, candidates: Sequence[str]) -> List[S.Scored]:
        cipher = S.to_values(letters)
        key = running_key(primer, len(cipher))
        deadline = time.time() + CRACK_BUDGET_SECONDS
        rng = random.Random(0)

        def evaluate(alphabet: Sequence[int]) -> float:
            pos = [0] * 26
            for i, v in enumerate(alphabet):
                pos[v] = i
            return scorer([(pos[c] - k) % 26 for c, k in zip(cipher, key)])

        words: Dict[Tuple[int, ...], str] = {}
        for word in list(candidates) + scorer.dictionary(3, 15):
            words.setdefault(tuple(S.to_values(gromark_alphabet(word))), word)
            if time.time() > deadline - CRACK_BUDGET_SECONDS * 0.7:
                break
        starts = sorted(((evaluate(a), a) for a in words), reverse=True)[:4]
        climbed = S.search_permutations(evaluate, 26, deadline, rng, starts=[list(a) for _s, a in starts], keep=5)
        scored = []
        for score, alphabet in list(climbed) + starts:
            alphabet_text = S.from_values(alphabet)
            keyword = words.get(tuple(alphabet), "")
            output = decrypt(letters, alphabet_text, primer)
            scored.append((score, output, {"mode": "decode", "keyword": keyword},
                           {"cipher_alphabet": alphabet_text,
                            "method": "mot-clé du dictionnaire" if keyword else "alphabet chiffré cherché (montée)"}))
        return scorer.rerank(scored, 20)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return GromarkCipherPlugin().execute(inputs)
