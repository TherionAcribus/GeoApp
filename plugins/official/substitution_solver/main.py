"""Solveur de substitution monoalphabétique (cryptogramme) sans clé.

Chaque symbole du texte chiffré remplace toujours la même lettre du clair.
Sans clé, le plugin cherche la correspondance qui rend le texte le plus
proche d'une langue naturelle :

- la fonction objectif est la log-probabilité moyenne des quadrigrammes, avec
  les tables du scoring (``gc_backend/plugins/scoring/resources/quadgrams``) ;
- la recherche est une recherche locale itérée : montée par échanges de deux
  lettres de la clé jusqu'à un optimum local, puis petites perturbations de
  la meilleure clé et nouvelle montée, avec des relances aléatoires ;
- les candidats retenus (plusieurs langues, plusieurs optimums) sont classés
  par le score linguistique complet, qui tient compte des vrais mots.

L'utilisateur peut imposer des correspondances connues (``Q=E``) ou des mots
connus du clair (``NORD``), placés sur les mots chiffrés de même motif de
lettres. Le texte chiffré peut être fait de lettres, ou de symboles
quelconques transcrits et séparés par des espaces (un alphabet inconnu à
symboles, par exemple), avec ``/`` entre les mots.

Avec une clé (alphabet chiffré de 26 lettres ou mot-clé), le plugin encode et
décode directement.
"""

from __future__ import annotations

import math
import random
import re
import string
import time
import zlib
from dataclasses import dataclass
from functools import lru_cache
from itertools import product
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, remove_diacritics
    from gc_backend.plugins.scoring.resources_loader import (
        available_quadgram_langs,
        load_common_words,
        load_quadgrams,
    )
    from gc_backend.plugins.scoring.scorer import _SEGMENT_SKIP_COST, _lang_vocabulary
except ImportError:  # exécution hors backend (tests directs)
    import pathlib as _pathlib
    import sys as _sys

    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, remove_diacritics
    from gc_backend.plugins.scoring.resources_loader import (
        available_quadgram_langs,
        load_common_words,
        load_quadgrams,
    )
    from gc_backend.plugins.scoring.scorer import _SEGMENT_SKIP_COST, _lang_vocabulary


ALPHABET = string.ascii_uppercase
_LOWER = string.ascii_lowercase

# Un quadrigramme absent des tables vaut -6.0, comme dans le scorer.
_UNKNOWN_LOGP = -6.0
# Calibration du scorer (scorer.py) : -5.4 = charabia, -4.2 = vrai texte.
_LOGP_NOISE = -5.4
_LOGP_TEXT = -4.2

# En dessous, une résolution sans clé n'a pas de sens (trop de solutions).
MIN_SYMBOLS = 15
# En dessous, le résultat reste plausible mais souvent ambigu.
SHORT_TEXT_SYMBOLS = 40
# La montée ne note que le début d'un long texte : c'est largement assez
# pour trouver la clé, qui est ensuite appliquée au texte entier.
MAX_CLIMB_SYMBOLS = 400
# Indice de coïncidence : ~0.074 en français, ~0.066 en anglais, 0.038 pour
# des lettres aléatoires. Une substitution simple le conserve.
LOW_IC_THRESHOLD = 0.052
LOW_IC_MIN_SYMBOLS = 60

# Poids du dictionnaire dans l'objectif (part des lettres dans des mots
# connus, 0..1) face à la moyenne des quadrigrammes, qui varie d'environ
# 1,2 entre charabia et vrai texte.
WORD_WEIGHT = 1.5
# Sans séparation des mots, la seconde phase découpe le clair en mots par
# programmation dynamique, avec le vocabulaire du scorer : un mot coûte le log
# de son rang de fréquence, une lettre inexpliquée coûte plus que le mot le
# plus rare. L'objectif retranche SEGMENT_WEIGHT fois le coût moyen par
# lettre (~1,2-1,5 pour un vrai texte, 1,7-3 pour un quasi-clair). Le
# découpage ne porte que sur les SEGMENT_MAX_SYMBOLS premiers symboles : il
# coûte ~5 fois une évaluation des quadrigrammes.
SEGMENT_WEIGHT = 1.0
SEGMENT_MAX_SYMBOLS = 150

MAX_CRIB_COMBINATIONS = 8
MAX_CRIB_PRODUCT_STEPS = 5000
WORD_SEPARATOR_TOKENS = {"/", "|", "//"}
AUTO_LANGUAGES = ("fr", "en")

# Budget de temps total, patience (perturbations sans gain avant une nouvelle
# recherche), fréquence des relances aléatoires et nombre maximal de
# recherches, par niveau d'effort.
EFFORT_SETTINGS = {
    "rapide": {"budget": 1.5, "patience": 40, "restart_every": 20, "initial_restarts": 2, "rounds": 1},
    "normal": {"budget": 4.0, "patience": 120, "restart_every": 30, "initial_restarts": 4, "rounds": 2},
    "approfondi": {"budget": 12.0, "patience": 300, "restart_every": 40, "initial_restarts": 8, "rounds": 4},
}
MIN_RUN_BUDGET = 0.2


# ----------------------------------------------------------------------
# Modèle de langue
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class _LanguageModel:
    lang: str
    table: Tuple[float, ...]  # 26^4 log10-probabilités, index ((a*26+b)*26+c)*26+d
    frequency_order: Tuple[int, ...]  # lettres du clair, de la plus à la moins fréquente
    words: frozenset  # mots courants de la langue, en tuples d'indices de lettres
    segment_vocab: Dict[str, float]  # mot en minuscules -> coût, pour un texte sans espaces
    segment_max_len: int


@lru_cache(maxsize=16)
def _language_model(lang: str) -> Optional[_LanguageModel]:
    quadgrams = load_quadgrams(lang)
    if not quadgrams:
        return None
    table = [_UNKNOWN_LOGP] * (26 ** 4)
    unigram = [0.0] * 26
    for gram, logp in quadgrams.items():
        if len(gram) != 4 or not all("A" <= ch <= "Z" for ch in gram):
            continue
        a, b, c, d = (ord(ch) - 65 for ch in gram)
        table[((a * 26 + b) * 26 + c) * 26 + d] = logp
        unigram[a] += 10.0 ** logp
    order = tuple(sorted(range(26), key=lambda letter: -unigram[letter]))
    words = frozenset(
        tuple(ord(ch) - 65 for ch in word.upper())
        for word in load_common_words(lang)
        if word.isascii() and word.isalpha()
    )
    segment_vocab, segment_max_len = _lang_vocabulary(lang)
    return _LanguageModel(
        lang=lang,
        table=tuple(table),
        frequency_order=order,
        words=words,
        segment_vocab=segment_vocab,
        segment_max_len=segment_max_len,
    )


def _fitness_from_logp(mean_logp: float) -> float:
    fitness = (mean_logp - _LOGP_NOISE) / (_LOGP_TEXT - _LOGP_NOISE)
    return max(0.0, min(1.0, fitness))


# ----------------------------------------------------------------------
# Texte chiffré
# ----------------------------------------------------------------------
@dataclass
class _Cipher:
    units: List[str]  # symboles distincts, l'index est l'identifiant du symbole
    stream: List[int]  # identifiants dans l'ordre de lecture
    layout: List[Tuple[str, Any]]  # ("sym", (id, minuscule)) | ("raw", texte)
    words: List[Tuple[int, ...]]  # mots chiffrés (suites d'identifiants)
    symbols_mode: bool

    @property
    def has_word_boundaries(self) -> bool:
        return len(self.words) > 1


def _parse_letters(text: str) -> _Cipher:
    units: List[str] = []
    index: Dict[str, int] = {}
    stream: List[int] = []
    layout: List[Tuple[str, Any]] = []
    words: List[Tuple[int, ...]] = []
    current: List[int] = []
    for ch in remove_diacritics(text):
        upper = ch.upper()
        if len(upper) == 1 and "A" <= upper <= "Z":
            if upper not in index:
                index[upper] = len(units)
                units.append(upper)
            sid = index[upper]
            stream.append(sid)
            current.append(sid)
            layout.append(("sym", (sid, ch.islower())))
        else:
            if current:
                words.append(tuple(current))
                current = []
            layout.append(("raw", ch))
    if current:
        words.append(tuple(current))
    return _Cipher(units, stream, layout, words, symbols_mode=False)


def _parse_symbols(text: str) -> _Cipher:
    units: List[str] = []
    index: Dict[str, int] = {}
    stream: List[int] = []
    layout: List[Tuple[str, Any]] = []
    words: List[Tuple[int, ...]] = []
    for line_no, line in enumerate(str(text).splitlines()):
        if line_no:
            layout.append(("raw", "\n"))
        current: List[int] = []
        line_started = False
        for token in line.split():
            if token in WORD_SEPARATOR_TOKENS:
                if current:
                    words.append(tuple(current))
                    current = []
                continue
            if token not in index:
                index[token] = len(units)
                units.append(token)
            sid = index[token]
            if not current and line_started:
                layout.append(("raw", " "))
            stream.append(sid)
            current.append(sid)
            layout.append(("sym", (sid, False)))
            line_started = True
        if current:
            words.append(tuple(current))
    return _Cipher(units, stream, layout, words, symbols_mode=True)


def _render(cipher: _Cipher, key: Sequence[int]) -> str:
    out: List[str] = []
    for kind, value in cipher.layout:
        if kind == "raw":
            out.append(value)
            continue
        sid, lower = value
        letter = ALPHABET[key[sid]]
        out.append(letter.lower() if lower else letter)
    return "".join(out)


def _index_of_coincidence(stream: Sequence[int]) -> float:
    n = len(stream)
    if n < 2:
        return 0.0
    counts: Dict[int, int] = {}
    for sid in stream:
        counts[sid] = counts.get(sid, 0) + 1
    return sum(c * (c - 1) for c in counts.values()) / (n * (n - 1))


# ----------------------------------------------------------------------
# Contraintes : correspondances et mots connus
# ----------------------------------------------------------------------
_MAPPING_SPLIT = re.compile(r"[,;\n]+")
_MAPPING_PAIR = re.compile(r"^\s*(\S+?)\s*(?:=|:|->|→|>)\s*([A-Za-z])\s*$")


def _parse_known_mappings(raw: Any, cipher: _Cipher) -> Tuple[Dict[int, int], List[str]]:
    """``"Q=E, X=N"`` (symbole chiffré = lettre claire) → {id symbole: lettre}."""
    fixed: Dict[int, int] = {}
    warnings: List[str] = []
    if not raw:
        return fixed, warnings
    lookup = {unit if cipher.symbols_mode else unit.upper(): sid for sid, unit in enumerate(cipher.units)}
    for chunk in _MAPPING_SPLIT.split(str(raw)):
        chunk = chunk.strip()
        if not chunk:
            continue
        match = _MAPPING_PAIR.match(chunk)
        if not match:
            raise ValueError(f"Correspondance illisible : « {chunk} » (format attendu : Q=E)")
        symbol, plain = match.group(1), match.group(2).upper()
        if not cipher.symbols_mode:
            symbol = remove_diacritics(symbol).upper()
        sid = lookup.get(symbol)
        if sid is None:
            warnings.append(f"Le symbole « {symbol} » n'apparaît pas dans le texte : correspondance ignorée.")
            continue
        letter = ord(plain) - 65
        if fixed.get(sid, letter) != letter:
            raise ValueError(f"Le symbole « {symbol} » reçoit deux lettres différentes.")
        if letter in fixed.values() and fixed.get(sid) != letter:
            raise ValueError(f"La lettre {plain} est attribuée à deux symboles différents.")
        fixed[sid] = letter
    return fixed, warnings


def _word_constraint(cipher_word: Sequence[int], plain_word: str, base: Dict[int, int]) -> Optional[Dict[int, int]]:
    """Contraintes induites en plaçant ``plain_word`` sur ``cipher_word``, ou None si incompatible."""
    if len(cipher_word) != len(plain_word):
        return None
    merged = dict(base)
    used = {letter: sid for sid, letter in merged.items()}
    for sid, ch in zip(cipher_word, plain_word):
        letter = ord(ch) - 65
        if sid in merged:
            if merged[sid] != letter:
                return None
            continue
        if letter in used and used[letter] != sid:
            return None
        merged[sid] = letter
        used[letter] = sid
    return merged


def _parse_cribs(raw: Any) -> List[str]:
    if not raw:
        return []
    words = re.split(r"[,;\s]+", remove_diacritics(str(raw)).upper())
    return [w for w in ("".join(ch for ch in word if "A" <= ch <= "Z") for word in words) if w]


def _crib_constraint_sets(
    cribs: List[str], cipher: _Cipher, fixed: Dict[int, int]
) -> Tuple[List[Dict[int, int]], List[str]]:
    """Combinaisons de placements des mots connus sur les mots chiffrés compatibles."""
    warnings: List[str] = []
    if not cribs:
        return [], warnings
    if not cipher.has_word_boundaries:
        warnings.append(
            "Les mots connus ne sont utilisés que si le texte chiffré garde la séparation des mots."
        )
        return [], warnings
    distinct_words = list(dict.fromkeys(cipher.words))
    placements: List[List[Tuple[int, ...]]] = []
    kept_cribs: List[str] = []
    for crib in cribs:
        options = [w for w in distinct_words if _word_constraint(w, crib, fixed) is not None]
        if not options:
            warnings.append(f"Aucun mot chiffré ne peut correspondre à « {crib} » : mot ignoré.")
            continue
        placements.append(options)
        kept_cribs.append(crib)
    if not placements:
        return [], warnings

    combos: List[Dict[int, int]] = []
    truncated = False
    for step, choice in enumerate(product(*placements)):
        if step >= MAX_CRIB_PRODUCT_STEPS:
            truncated = True
            break
        merged: Optional[Dict[int, int]] = dict(fixed)
        for cipher_word, crib in zip(choice, kept_cribs):
            merged = _word_constraint(cipher_word, crib, merged)
            if merged is None:
                break
        if merged is None or merged in combos:
            continue
        if len(combos) >= MAX_CRIB_COMBINATIONS:
            truncated = True
            break
        combos.append(merged)
    if not combos:
        warnings.append("Les mots connus ne peuvent pas être placés ensemble : ils sont ignorés.")
    elif truncated:
        warnings.append(
            f"Mots connus : trop de placements possibles, seuls les {MAX_CRIB_COMBINATIONS} premiers sont essayés."
        )
    return combos, warnings


# ----------------------------------------------------------------------
# Recherche de la clé
# ----------------------------------------------------------------------
class _Search:
    """Recherche locale itérée d'une clé pour un texte, une langue et des contraintes.

    Une clé est une permutation de 26 lettres : ``key[sid]`` est la lettre
    claire du symbole ``sid`` (les positions >= nombre de symboles gardent
    les lettres inutilisées, que les échanges peuvent faire entrer en jeu).

    L'objectif est la log-probabilité moyenne des quadrigrammes, plus, quand
    la séparation des mots est connue, ``WORD_WEIGHT`` fois la part des
    lettres qui tombent dans des mots du dictionnaire de la langue. Sans ce
    terme, un texte court se fait battre par du charabia bien « prononçable ».
    """

    def __init__(
        self,
        stream: Sequence[int],
        n_units: int,
        model: _LanguageModel,
        fixed: Dict[int, int],
        rng: random.Random,
        word_lengths: Sequence[int] = (),
    ) -> None:
        self.climb_stream = list(stream[:MAX_CLIMB_SYMBOLS])
        length = len(self.climb_stream)
        self.windows = max(1, length - 3)
        spans: List[Tuple[int, int]] = []
        position = 0
        for word_length in word_lengths:
            if position + word_length > length:
                break
            spans.append((position, position + word_length))
            position += word_length
        self.word_spans = spans if len(spans) > 1 and model.words else []
        self.word_letters = max(1, sum(end - begin for begin, end in self.word_spans))
        # Découpage en mots (seconde phase), seulement si les mots ne sont pas séparés.
        self.can_segment = not self.word_spans and bool(model.segment_vocab)
        self.segmenting = False
        self.segment_length = min(length, SEGMENT_MAX_SYMBOLS)
        self.n_units = n_units
        self.model = model
        self.fixed = fixed
        self.rng = rng
        counts = [0] * n_units
        for sid in stream:
            counts[sid] += 1
        self.symbol_order = sorted(range(n_units), key=lambda sid: -counts[sid])
        self.free_slots = [sid for sid in range(n_units) if sid not in fixed] + list(range(n_units, 26))
        self.free_symbols = set(sid for sid in range(n_units) if sid not in fixed)
        # Un échange entre deux positions inutilisées ne change rien : on l'écarte.
        self.pairs = [
            (i, j)
            for x, i in enumerate(self.free_slots)
            for j in self.free_slots[x + 1:]
            if i in self.free_symbols or j in self.free_symbols
        ]

    def quadgram_mean(self, key: Sequence[int]) -> float:
        table = self.model.table
        p = [key[sid] for sid in self.climb_stream]
        return sum([table[((a * 26 + b) * 26 + c) * 26 + d] for a, b, c, d in zip(p, p[1:], p[2:], p[3:])]) / self.windows

    def score(self, key: Sequence[int]) -> float:
        table = self.model.table
        p = [key[sid] for sid in self.climb_stream]
        total = sum([table[((a * 26 + b) * 26 + c) * 26 + d] for a, b, c, d in zip(p, p[1:], p[2:], p[3:])]) / self.windows
        if self.word_spans:
            words = self.model.words
            covered = 0
            for begin, end in self.word_spans:
                if tuple(p[begin:end]) in words:
                    covered += end - begin
            total += WORD_WEIGHT * covered / self.word_letters
        elif self.segmenting:
            total -= SEGMENT_WEIGHT * self._segment_cost("".join([_LOWER[x] for x in p[: self.segment_length]]))
        return total

    def _segment_cost(self, letters: str) -> float:
        """Coût moyen par lettre du meilleur découpage en mots (cf. _segment_with_vocabulary du scorer)."""
        vocab = self.model.segment_vocab
        max_len = self.model.segment_max_len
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

    def frequency_key(self) -> List[int]:
        key = [-1] * 26
        for sid, letter in self.fixed.items():
            key[sid] = letter
        available = [letter for letter in self.model.frequency_order if letter not in self.fixed.values()]
        for sid in self.symbol_order:
            if sid not in self.fixed:
                key[sid] = available.pop(0)
        for slot in range(26):
            if key[slot] < 0:
                key[slot] = available.pop(0)
        return key

    def random_key(self) -> List[int]:
        key = self.frequency_key()
        letters = [key[slot] for slot in self.free_slots]
        self.rng.shuffle(letters)
        for slot, letter in zip(self.free_slots, letters):
            key[slot] = letter
        return key

    def climb(self, key: List[int], deadline: float) -> float:
        """Montée par échanges de deux lettres jusqu'à un optimum local."""
        best = self.score(key)
        pairs = self.pairs
        improved = True
        while improved and time.perf_counter() < deadline:
            improved = False
            self.rng.shuffle(pairs)
            for i, j in pairs:
                key[i], key[j] = key[j], key[i]
                candidate = self.score(key)
                if candidate > best:
                    best = candidate
                    improved = True
                else:
                    key[i], key[j] = key[j], key[i]
        return best

    def polish(self, key: List[int], deadline: float) -> float:
        """Sort d'un optimum local par des rotations de trois lettres.

        Deux lettres échangées par erreur se corrigent par un échange ; trois
        lettres permutées en cycle (Z→L, L→M, M→Z) exigent deux échanges dont
        le premier, seul, dégrade le score : la montée ne les trouve pas.
        """
        best = self.score(key)
        slots = self.free_slots
        free_symbols = self.free_symbols
        improved = True
        while improved and time.perf_counter() < deadline:
            improved = False
            for x in range(len(slots)):
                for y in range(x + 1, len(slots)):
                    for z in range(y + 1, len(slots)):
                        i, j, k = slots[x], slots[y], slots[z]
                        if (i in free_symbols) + (j in free_symbols) + (k in free_symbols) < 2:
                            continue
                        if time.perf_counter() >= deadline:
                            return best
                        a, b, c = key[i], key[j], key[k]
                        for rotated in ((b, c, a), (c, a, b)):
                            key[i], key[j], key[k] = rotated
                            candidate = self.score(key)
                            if candidate > best:
                                best = candidate
                                improved = True
                                a, b, c = rotated
                                break
                        key[i], key[j], key[k] = a, b, c
            if improved:
                best = self.climb(key, deadline)
        return best

    def run(self, deadline: float, settings: Dict[str, Any], keep: int = 3) -> List[Tuple[float, float, Tuple[int, ...]]]:
        """Renvoie jusqu'à ``keep`` optimums distincts : (objectif, moyenne quadrigrammes, clé)."""
        optima: Dict[Tuple[int, ...], float] = {}

        def record(score: float, key: List[int]) -> None:
            signature = tuple(key[: self.n_units])
            if score > optima.get(signature, -math.inf):
                optima[signature] = score

        if not self.pairs:  # tout est imposé : une seule clé possible
            key = self.frequency_key()
            record(self.score(key), key)
            return self._top(optima, keep)

        # La fin du temps est réservée au polissage des meilleurs optimums et,
        # sans séparation des mots, à leur affinage avec le découpage en mots
        # (trop lent et trop accidenté pour guider toute la recherche).
        self.segmenting = False
        refine = self.can_segment
        now = time.perf_counter()
        span = max(0.0, deadline - now)
        search_deadline = now + (0.35 if refine else 0.75) * span
        polish_deadline = now + 0.45 * span if refine else deadline

        current = self.frequency_key()
        current_score = self.climb(current, search_deadline)
        record(current_score, current)
        for _ in range(settings["initial_restarts"]):
            if time.perf_counter() >= search_deadline:
                break
            key = self.random_key()
            score = self.climb(key, search_deadline)
            record(score, key)
            if score > current_score:
                current, current_score = key, score

        # Recherche locale itérée ; à court de patience, une nouvelle recherche
        # repart d'une clé aléatoire (dans la limite de ``rounds``).
        failures = 0
        attempts = 0
        rounds = 1
        while time.perf_counter() < search_deadline:
            if failures >= settings["patience"]:
                if rounds >= settings["rounds"]:
                    break
                rounds += 1
                current = self.random_key()
                current_score = self.climb(current, search_deadline)
                record(current_score, current)
                failures = 0
                continue
            attempts += 1
            if attempts % settings["restart_every"] == 0:
                key = self.random_key()
            else:
                key = list(current)
                for _ in range(self.rng.randint(2, 4)):
                    i, j = self.pairs[self.rng.randrange(len(self.pairs))]
                    key[i], key[j] = key[j], key[i]
            score = self.climb(key, search_deadline)
            record(score, key)
            if score > current_score + 1e-9:
                current, current_score = key, score
                failures = 0
            else:
                if abs(score - current_score) <= 1e-9:
                    current = key  # même score : on dérive sur le plateau
                failures += 1

        for _, signature in sorted(((s, sig) for sig, s in optima.items()), reverse=True)[:keep]:
            key = _complete_key(signature)
            record(self.polish(key, polish_deadline), key)

        if refine:
            # Les quadrigrammes seuls préfèrent parfois un quasi-clair « prononçable »
            # (REMARFAIT plutôt que REGARDAIT) : on reprend les meilleurs avec un
            # objectif qui récompense aussi les vrais mots.
            seeds = sorted(((s, sig) for sig, s in optima.items()), reverse=True)[: keep + 2]
            self.segmenting = True
            optima = {}
            best_key: List[int] = []
            best_score = -math.inf
            for _, signature in seeds:
                key = _complete_key(signature)
                score = self.climb(key, deadline)
                record(score, key)
                if score > best_score:
                    best_key, best_score = list(key), score
            # Le temps restant explore autour du meilleur par perturbations, en
            # gardant un dixième du temps pour le polir.
            explore_deadline = deadline - 0.1 * span
            while best_key and time.perf_counter() < explore_deadline:
                key = list(best_key)
                for _ in range(self.rng.randint(2, 3)):
                    i, j = self.pairs[self.rng.randrange(len(self.pairs))]
                    key[i], key[j] = key[j], key[i]
                score = self.climb(key, explore_deadline)
                record(score, key)
                if score >= best_score:
                    best_key, best_score = key, score
            if best_key:
                record(self.polish(best_key, deadline), best_key)
        return self._top(optima, keep)

    def _top(self, optima: Dict[Tuple[int, ...], float], keep: int) -> List[Tuple[float, float, Tuple[int, ...]]]:
        ranked = sorted(((score, sig) for sig, score in optima.items()), reverse=True)
        return [(score, self.quadgram_mean(_complete_key(sig)), sig) for score, sig in ranked[:keep]]


def _complete_key(signature: Sequence[int]) -> List[int]:
    """Prolonge une clé partielle (symboles présents) en permutation de 26 lettres."""
    key = list(signature)
    remaining = [letter for letter in range(26) if letter not in key]
    return key + remaining[: 26 - len(key)]


# ----------------------------------------------------------------------
# Clé explicite (encode / décode)
# ----------------------------------------------------------------------
def _cipher_alphabet_from_key(raw_key: str) -> str:
    """Alphabet chiffré (A clair → 1re lettre) depuis 26 lettres ou un mot-clé."""
    letters = "".join(ch for ch in remove_diacritics(raw_key).upper() if "A" <= ch <= "Z")
    if not letters:
        raise ValueError("La clé doit contenir au moins une lettre A-Z")
    if len(letters) == 26 and len(set(letters)) == 26:
        return letters
    seen = "".join(dict.fromkeys(letters))
    return seen + "".join(ch for ch in ALPHABET if ch not in seen)


def _translate(text: str, source: str, target: str) -> str:
    table = {}
    for s, t in zip(source, target):
        table[ord(s)] = t
        table[ord(s.lower())] = t.lower()
    return remove_diacritics(text).translate(table)


# ----------------------------------------------------------------------
# Plugin
# ----------------------------------------------------------------------
@dataclass
class _Candidate:
    text: str
    lang: str
    objective: float
    mean_logp: float
    key: List[int]
    constraints: Dict[int, int]
    rank_score: float = 0.0


class SubstitutionSolverPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "substitution_solver"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        raw_key = str(inputs.get("key", "") or "").strip()
        try:
            if mode == "encode":
                if not raw_key:
                    return self._error_response("L'encodage demande une clé (alphabet chiffré ou mot-clé).", start)
                return self._with_key(text, raw_key, encode=True, start=start)
            if mode in {"decode", "detect", "bruteforce"}:
                if raw_key:
                    return self._with_key(text, raw_key, encode=False, start=start)
                return self._solve(text, inputs, start)
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)
        except ValueError as exc:
            return self._error_response(str(exc), start)

    # -- clé connue ----------------------------------------------------
    def _with_key(self, text: str, raw_key: str, *, encode: bool, start: float) -> Dict[str, Any]:
        cipher_alphabet = _cipher_alphabet_from_key(raw_key)
        if encode:
            output = _translate(text, ALPHABET, cipher_alphabet)
        else:
            output = _translate(text, cipher_alphabet, ALPHABET)
        result = self._make_result(
            text_output=output,
            confidence=1.0 if encode else 0.5,
            parameters={"mode": "encode" if encode else "decode", "key": cipher_alphabet},
            metadata={"plain_alphabet": ALPHABET, "cipher_alphabet": cipher_alphabet},
        )
        return self._ok_response([result], "Encodage réussi" if encode else "Décodage avec la clé", start)

    # -- résolution sans clé ---------------------------------------------
    def _solve(self, text: str, inputs: Dict[str, Any], start: float) -> Dict[str, Any]:
        symbols_mode = str(inputs.get("input_format", "letters") or "letters").lower() == "symbols"
        cipher = _parse_symbols(text) if symbols_mode else _parse_letters(text)
        if not cipher.stream:
            return self._error_response("Aucun symbole à déchiffrer dans le texte.", start)
        if len(cipher.units) > 26:
            return self._error_response(
                f"{len(cipher.units)} symboles distincts : une substitution simple en compte au plus 26 "
                "(substitution homophonique non prise en charge).",
                start,
            )

        fixed, warnings = _parse_known_mappings(inputs.get("known_mappings"), cipher)
        n_symbols = len(cipher.stream)
        if n_symbols < MIN_SYMBOLS and len(fixed) < len(cipher.units):
            return self._error_response(
                f"Texte trop court pour une résolution sans clé ({n_symbols} symboles, minimum {MIN_SYMBOLS}). "
                "Indiquez des correspondances connues ou la clé.",
                start,
            )
        if n_symbols < SHORT_TEXT_SYMBOLS:
            warnings.append(
                f"Texte court ({n_symbols} symboles) : plusieurs solutions sont plausibles, comparez les alternatives."
            )
        ic = _index_of_coincidence(cipher.stream)
        low_ic = n_symbols >= LOW_IC_MIN_SYMBOLS and ic < LOW_IC_THRESHOLD
        if low_ic:
            warnings.append(
                f"Indice de coïncidence faible ({ic:.3f}) : le texte n'est probablement pas une substitution simple."
            )

        languages = self._languages(inputs.get("language"))
        effort = str(inputs.get("effort", "normal") or "normal").lower()
        settings = EFFORT_SETTINGS.get(effort, EFFORT_SETTINGS["normal"])
        crib_sets, crib_warnings = _crib_constraint_sets(_parse_cribs(inputs.get("known_words")), cipher, fixed)
        warnings.extend(crib_warnings)
        # Les placements des mots connus sont tous énumérés : quand il y en a, la
        # recherche libre n'apporterait que des solutions qui les contredisent.
        constraint_sets = crib_sets or [fixed]
        seed = inputs.get("seed")
        rng = random.Random(int(seed) if seed not in (None, "") else zlib.crc32(text.encode("utf-8")))

        runs = [(lang, constraints) for constraints in constraint_sets for lang in languages]
        word_lengths = [len(word) for word in cipher.words]
        budget_end = time.perf_counter() + settings["budget"]
        candidates: Dict[str, _Candidate] = {}
        skipped = 0
        for index, (lang, constraints) in enumerate(runs):
            now = time.perf_counter()
            if now >= budget_end:
                skipped = len(runs) - index
                break
            share = max(MIN_RUN_BUDGET, (budget_end - now) / (len(runs) - index))
            model = _language_model(lang)
            search = _Search(cipher.stream, len(cipher.units), model, constraints, rng, word_lengths)
            for objective, mean_logp, signature in search.run(min(budget_end, now + share), settings):
                key = _complete_key(signature)
                output = _render(cipher, key)
                existing = candidates.get(output)
                if existing is None or objective > existing.objective:
                    candidates[output] = _Candidate(output, lang, objective, mean_logp, key, constraints)
        if skipped:
            warnings.append(f"Budget de temps atteint : {skipped} recherche(s) non lancée(s) (essayez l'effort « approfondi »).")
        if not candidates:
            return self._error_response("Aucune solution trouvée dans le temps imparti.", start)

        # Le classement suit l'objectif de la recherche (quadrigrammes + mots de la
        # langue) : il départage mieux deux clés voisines que le score générique,
        # qui ne sert qu'à exprimer la confiance (il voit aussi les coordonnées).
        max_results = self._max_results(inputs.get("max_results"))
        ranked = sorted(candidates.values(), key=lambda c: c.objective, reverse=True)[:max_results]
        context = inputs.get("context") or {}
        reliability = min(1.0, max(0.3, n_symbols / 60))
        results = []
        ceiling = 1.0
        for position, candidate in enumerate(ranked, 1):
            fitness = _fitness_from_logp(candidate.mean_logp)
            candidate.rank_score = self._score_full(candidate.text, context=context, default=fitness)
            confidence = min(ceiling, candidate.rank_score * reliability * (0.5 if low_ic else 1.0))
            ceiling = confidence
            results.append(self._result(position, candidate, cipher, confidence, ic, warnings, effort))
        best = ranked[0]
        summary = (
            f"Meilleure solution ({best.lang}) : {best.text[:60]}{'…' if len(best.text) > 60 else ''}"
            f" — {len(results)} proposition(s)"
        )
        return self._ok_response(results, summary, start)

    def _result(
        self,
        position: int,
        candidate: _Candidate,
        cipher: _Cipher,
        confidence: float,
        ic: float,
        warnings: List[str],
        effort: str,
    ) -> Dict[str, Any]:
        n_units = len(cipher.units)
        mapping = sorted(
            ((cipher.units[sid], ALPHABET[candidate.key[sid]]) for sid in range(n_units)),
            key=lambda pair: pair[1],
        )
        parameters: Dict[str, Any] = {"mode": "decode", "language": candidate.lang, "effort": effort}
        metadata: Dict[str, Any] = {
            "language": candidate.lang,
            "objective": round(candidate.objective, 4),
            "linguistic_score": round(candidate.rank_score, 4),
            "quadgram_mean_logp": round(candidate.mean_logp, 3),
            "quadgram_fitness": round(_fitness_from_logp(candidate.mean_logp), 3),
            "symbols": len(cipher.stream),
            "distinct_symbols": n_units,
            "index_of_coincidence": round(ic, 4),
            "mapping": " ".join(f"{symbol}→{plain}" for symbol, plain in mapping),
            "imposed": " ".join(
                f"{cipher.units[sid]}→{ALPHABET[letter]}" for sid, letter in sorted(candidate.constraints.items())
            ),
            "warnings": list(warnings),
        }
        if not cipher.symbols_mode:
            # Alphabet chiffré complet (A clair → ...), réutilisable comme clé.
            plain_to_cipher = {candidate.key[sid]: cipher.units[sid] for sid in range(n_units)}
            spare = [ch for ch in ALPHABET if ch not in cipher.units]
            cipher_alphabet = "".join(
                plain_to_cipher[letter] if letter in plain_to_cipher else spare.pop(0) for letter in range(26)
            )
            parameters["key"] = cipher_alphabet
            metadata["plain_alphabet"] = ALPHABET
            metadata["cipher_alphabet"] = cipher_alphabet
        return self._make_result(
            text_output=candidate.text,
            confidence=round(confidence, 4),
            parameters=parameters,
            metadata=metadata,
            result_id=f"result_{position}",
        )

    @staticmethod
    def _languages(raw: Any) -> List[str]:
        available = list(available_quadgram_langs())
        choice = str(raw or "auto").lower()
        if choice == "auto":
            return [lang for lang in AUTO_LANGUAGES if lang in available] or available[:1]
        if choice == "all":
            return available
        if choice not in available:
            raise ValueError(f"Langue « {choice} » non disponible (choix : auto, all, {', '.join(available)}).")
        return [choice]

    @staticmethod
    def _max_results(raw: Any) -> int:
        try:
            return max(1, min(20, int(raw)))
        except (TypeError, ValueError):
            return 5


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return SubstitutionSolverPlugin().execute(inputs)
