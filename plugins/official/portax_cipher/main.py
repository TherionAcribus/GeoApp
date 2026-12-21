"""Plugin : Portax (ACA).

Le clair est écrit en lignes sous le mot-clé ; les lignes vont par deux et
chaque paire verticale (haut, bas) est chiffrée avec la réglette réglée par la
lettre de clé de sa colonne (A/B, C/D… Y/Z : 13 réglages). Réglette, sur 13
colonnes : A-M fixe, N-Z décalé du réglage, et dessous les deux lignes
A C E … Y / B D F … Z, décalées de même. La lettre du haut est cherchée dans
la partie haute, celle du bas dans la partie basse : elles sont les coins
opposés d'un rectangle, les deux autres coins les remplacent (celui de la
ligne du haut d'abord) ; dans une même colonne, ce sont les deux autres
lettres de la colonne. Le dernier bloc incomplet est partagé en deux lignes
égales (un X complète un nombre impair de lettres). Le chiffre est son propre
inverse.

Cassage : chaque colonne a son réglage ; mots du dictionnaire comme clé,
puis montée colonne par colonne.
"""

from __future__ import annotations

import random
import re
import time
from typing import Any, Dict, List, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
from gc_backend.plugins.code_solving import aca_search as S

TOP_EVEN = "ACEGIKMOQSUWY"
BOTTOM_ODD = "BDFHJLNPRTVXZ"
DEFAULT_MAX_PERIOD = 10
CRACK_BUDGET_SECONDS = 10.0
RESTARTS_PER_PERIOD = 12
KEY_PENALTY = 1.11  # log10(13) par lettre de clé


def _slide(setting: int) -> Tuple[List[int], List[int], List[int], List[int]]:
    """Les 4 lignes de la réglette (lettres 0-25) sur ses 13 colonnes."""
    up1 = list(range(13))
    up2 = [13 + (setting + c) % 13 for c in range(13)]
    low1 = [ord(TOP_EVEN[(setting + c) % 13]) - 65 for c in range(13)]
    low2 = [ord(BOTTOM_ODD[(setting + c) % 13]) - 65 for c in range(13)]
    return up1, up2, low1, low2


def _pair_tables() -> List[List[List[Tuple[int, int]]]]:
    """tables[réglage][haut][bas] -> (haut chiffré, bas chiffré)."""
    tables = []
    for setting in range(13):
        up1, up2, low1, low2 = _slide(setting)
        upper = {}
        lower = {}
        for c in range(13):
            upper[up1[c]] = (0, c)
            upper[up2[c]] = (1, c)
            lower[low1[c]] = (0, c)
            lower[low2[c]] = (1, c)
        ups, lows = (up1, up2), (low1, low2)
        table = [[(0, 0)] * 26 for _ in range(26)]
        for x in range(26):
            rx, cx = upper[x]
            for y in range(26):
                ry, cy = lower[y]
                if cx == cy:
                    table[x][y] = (ups[1 - rx][cx], lows[1 - ry][cy])
                else:
                    table[x][y] = (ups[rx][cy], lows[ry][cx])
        tables.append(table)
    return tables


TABLES = _pair_tables()


def setting_of(letter: str) -> int:
    return (ord(letter) - 65) // 2


def layout(n: int, period: int) -> List[Tuple[int, int, int]]:
    """(position du haut, position du bas, colonne) de chaque paire ; n pair."""
    pairs = []
    start = 0
    while start < n:
        block = min(2 * period, n - start)
        half = block // 2
        for c in range(half):
            pairs.append((start + c, start + half + c, c))
        start += block
    return pairs


def transform(values: Sequence[int], settings: Sequence[int]) -> List[int]:
    out = list(values)
    for top, bottom, column in layout(len(values), len(settings)):
        out[top], out[bottom] = TABLES[settings[column]][values[top]][values[bottom]]
    return out


def key_text(settings: Sequence[int]) -> str:
    return "".join(chr(65 + 2 * s) for s in settings)


class PortaxCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "portax_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        letters = S.letters_only(self._text(inputs))
        if not letters:
            return self._error_response("Le texte ne contient aucune lettre.", start)
        if len(letters) % 2:
            letters += "X"
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        key = S.letters_only(inputs.get("keyword", ""))
        values = S.to_values(letters)
        if key:
            settings = [setting_of(c) for c in key]
            output = S.from_values(transform(values, settings))
            if mode == "encode":
                output = S.group(output)
            return self._ok_response([self._make_result(output, 1.0 if mode == "encode" else 0.9,
                                                        {"mode": mode, "keyword": key})], f"Portax : {output[:80]}", start)
        if mode == "encode":
            return self._error_response("Pour encoder, donnez le mot-clé.", start)
        try:
            scorer = S.Scorer.from_input(inputs.get("language", "auto"))
            max_period = max(1, min(20, int(inputs.get("max_period") or DEFAULT_MAX_PERIOD)))
        except (TypeError, ValueError) as exc:
            return self._error_response(str(exc), start)
        candidates = [S.letters_only(w) for w in re.split(r"[,;\s]+", str(inputs.get("candidate_keys", "") or "")) if S.letters_only(w)]
        return S.build_results(self, self.crack(values, scorer, max_period, candidates), "Portax cassé", start, ("keyword",))

    def crack(self, values: List[int], scorer: S.Scorer, max_period: int, candidates: Sequence[str]) -> List[S.Scored]:
        n = len(values)
        deadline = time.time() + CRACK_BUDGET_SECONDS
        rng = random.Random(0)
        found: Dict[Tuple[int, ...], Tuple[float, str]] = {}
        names: Dict[Tuple[int, ...], str] = {}  # réglages -> premier mot qui les donne
        for word in list(candidates) + scorer.dictionary(2, max_period):
            settings = tuple(setting_of(c) for c in word)
            names.setdefault(settings, word)
            if settings not in found:
                found[settings] = (scorer(transform(values, settings)), "dictionnaire")
        found = dict(sorted(found.items(), key=lambda item: item[1][0], reverse=True)[:5])

        periods = [p for p in range(1, max_period + 1) if 2 * p <= n]
        for index, period in enumerate(periods):
            period_deadline = time.time() + (deadline - time.time()) / max(1, len(periods) - index)
            for _ in range(RESTARTS_PER_PERIOD):
                if time.time() > period_deadline:
                    break
                settings = [rng.randrange(13) for _ in range(period)]
                best = scorer(transform(values, settings))
                improved = True
                while improved:
                    improved = False
                    for column in range(period):
                        keep = settings[column]
                        for s in range(13):
                            if s == keep:
                                continue
                            settings[column] = s
                            score = scorer(transform(values, settings))
                            if score > best:
                                best, keep, improved = score, s, True
                        settings[column] = keep
                found.setdefault(tuple(settings), (best, "montée colonne par colonne"))
        scored = []
        for settings, (_score, method) in found.items():
            text = S.from_values(transform(values, settings))
            metadata = {"method": method, "period": len(settings), "settings": key_text(settings)}
            scored.append((_score, text, {"mode": "decode", "keyword": names.get(settings, key_text(settings))}, metadata))
        # une clé plus longue « explique » plus facilement un texte court
        return [(score - KEY_PENALTY * m["period"] / n, text, p, m) for score, text, p, m in scorer.rerank(scored, 40)]

def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return PortaxCipherPlugin().execute(inputs)
