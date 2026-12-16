"""Modèle de langue compact pour les solveurs de chiffres (cryptanalyse).

Le scoring (``scorer.py``) juge un texte déjà déchiffré. Les solveurs, eux,
évaluent des dizaines de milliers de clés : il leur faut une évaluation brute
et rapide, sur des lettres codées en entiers 0-25. Ce module prépare, une
fois par langue et par processus :

- la table des quadrigrammes à plat (26^4 log10-probabilités, -6.0 pour un
  quadrigramme inconnu, comme dans le scorer) ;
- les fréquences des lettres, déduites des quadrigrammes ;
- les mots courants en tuples d'entiers (prime « vrais mots » quand la
  séparation des mots est connue) ;
- le vocabulaire de découpage du scorer (coût = log du rang de fréquence),
  pour un texte sans espaces.

Utilisé par les plugins ``substitution_solver`` et ``vigenere_cipher``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Dict, Optional, Sequence, Tuple

from .resources_loader import available_quadgram_langs, load_common_words, load_quadgrams
from .scorer import (
    _QUADGRAM_LOGP_NOISE,
    _QUADGRAM_LOGP_TEXT,
    _QUADGRAM_UNKNOWN_LOGP,
    _SEGMENT_SKIP_COST,
    _lang_vocabulary,
)

UNKNOWN_LOGP = _QUADGRAM_UNKNOWN_LOGP


@dataclass(frozen=True)
class LanguageModel:
    lang: str
    table: Tuple[float, ...]  # index ((a*26+b)*26+c)*26+d
    letter_frequencies: Tuple[float, ...]  # 26 fréquences, somme 1
    bigram_log: Tuple[float, ...]  # 676 log naturels P(ab), index a*26+b, déduits des quadrigrammes
    frequency_order: Tuple[int, ...]  # lettres de la plus à la moins fréquente
    words: frozenset  # mots courants, en tuples d'entiers 0-25
    segment_vocab: Dict[str, float]  # mot en minuscules -> coût de découpage
    segment_max_len: int

    def quadgram_mean(self, letters: Sequence[int]) -> float:
        """Log10-probabilité moyenne par fenêtre de 4 lettres (``UNKNOWN_LOGP`` sans fenêtre)."""
        windows = len(letters) - 3
        if windows <= 0:
            return UNKNOWN_LOGP
        table = self.table
        p = letters
        return sum([table[((a * 26 + b) * 26 + c) * 26 + d] for a, b, c, d in zip(p, p[1:], p[2:], p[3:])]) / windows

    def segment_cost(self, letters: str) -> float:
        """Coût moyen par lettre du meilleur découpage de ``letters`` (minuscules) en mots.

        Même modèle que ``_segment_with_vocabulary`` du scorer : un mot coûte le
        log de son rang de fréquence, une lettre inexpliquée coûte plus que le
        mot le plus rare. ~1,2-1,5 pour un vrai texte, 1,7-3 pour un quasi-clair.
        """
        vocab = self.segment_vocab
        max_len = self.segment_max_len
        n = len(letters)
        cost = [i * _SEGMENT_SKIP_COST for i in range(n + 1)]
        for i in range(n):
            base = cost[i]
            if base + _SEGMENT_SKIP_COST < cost[i + 1]:
                cost[i + 1] = base + _SEGMENT_SKIP_COST
            for j in range(i + 2, min(n, i + max_len) + 1):
                word_cost = vocab.get(letters[i:j])
                if word_cost is not None and base + word_cost < cost[j]:
                    cost[j] = base + word_cost
        return cost[n] / max(1, n)


def available_languages() -> Tuple[str, ...]:
    return tuple(available_quadgram_langs())


@lru_cache(maxsize=16)
def language_model(lang: str) -> Optional[LanguageModel]:
    """Modèle de ``lang``, ou None sans table de quadrigrammes. Mis en cache par processus."""
    quadgrams = load_quadgrams(lang)
    if not quadgrams:
        return None
    table = [UNKNOWN_LOGP] * (26 ** 4)
    unigram = [0.0] * 26
    bigram = [0.0] * 676
    for gram, logp in quadgrams.items():
        if len(gram) != 4 or not all("A" <= ch <= "Z" for ch in gram):
            continue
        a, b, c, d = (ord(ch) - 65 for ch in gram)
        table[((a * 26 + b) * 26 + c) * 26 + d] = logp
        probability = 10.0 ** logp
        unigram[a] += probability
        bigram[a * 26 + b] += probability
    total = sum(unigram) or 1.0
    frequencies = tuple(max(value / total, 1e-6) for value in unigram)
    order = tuple(sorted(range(26), key=lambda letter: -unigram[letter]))
    bigram_total = sum(bigram) or 1.0
    bigram_log = tuple(math.log(max(value / bigram_total, 1e-7)) for value in bigram)
    words = frozenset(
        tuple(ord(ch) - 65 for ch in word.upper())
        for word in load_common_words(lang)
        if word.isascii() and word.isalpha()
    )
    segment_vocab, segment_max_len = _lang_vocabulary(lang)
    return LanguageModel(
        lang=lang,
        table=tuple(table),
        letter_frequencies=frequencies,
        bigram_log=bigram_log,
        frequency_order=order,
        words=words,
        segment_vocab=segment_vocab,
        segment_max_len=segment_max_len,
    )


def fitness_from_logp(mean_logp: float) -> float:
    """Moyenne de quadrigrammes -> 0..1, avec la calibration du scorer (-5.4 charabia, -4.2 texte)."""
    fitness = (mean_logp - _QUADGRAM_LOGP_NOISE) / (_QUADGRAM_LOGP_TEXT - _QUADGRAM_LOGP_NOISE)
    return max(0.0, min(1.0, fitness))


__all__ = [
    "LanguageModel",
    "UNKNOWN_LOGP",
    "available_languages",
    "fitness_from_logp",
    "language_model",
]
