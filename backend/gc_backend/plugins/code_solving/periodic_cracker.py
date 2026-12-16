"""Cassage sans clé des chiffres à décalage périodique (famille Vigenère).

Vigenère, Beaufort (classique et variante allemande) et Gronsfeld chiffrent la
i-ème lettre avec la lettre ``i mod L`` d'une clé de longueur L, et ne
diffèrent que par les signes de la formule de déchiffrement (lettres 0-25) :

=================  ====================  =================
chiffre            clair                 valeurs de clé
=================  ====================  =================
Vigenère           P = C - K             A-Z
Beaufort           P = K - C             A-Z
Beaufort allemand  P = C + K             A-Z
Gronsfeld          P = C - K             0-9
=================  ====================  =================

Méthodes, dans un budget de temps commun :

1. **statistique** : pour chaque longueur de clé, chaque colonne reçoit la
   valeur de clé la plus vraisemblable d'après les fréquences des lettres de
   la langue, puis la clé est affinée position par position sur l'objectif :
   moyenne des quadrigrammes, plus une prime pour les lettres qui tombent dans
   des mots courants quand le texte garde ses espaces ;
2. **dictionnaire** (clé alphabétique) : chaque mot courant des langues est
   essayé comme clé — indispensable sur un texte court, où une colonne n'a que
   quelques lettres ; **exhaustif** (clé numérique) : toutes les clés de 1 à 4
   chiffres ;
3. **recherche itérée** sur les longueurs les plus prometteuses : quelques
   valeurs de clé tirées au hasard, nouvelle montée.

Deux généralisations, décrites par ``PeriodicCipher`` :

- **tables** (Porta) : le déchiffrement n'est pas une addition mais une table
  par valeur de clé (``tables[k][c] = p``), et plusieurs lettres de clé peuvent
  donner la même valeur (``letter_key`` : A et B -> 0, C et D -> 1…) ;
- **autoclave** (Autokey) : la clé saisie (l'amorce) ne sert qu'aux L
  premières lettres, la suite de la clé est le clair (ou le chiffré) décalé de
  L. Chaque colonne reste fixée par une seule lettre de l'amorce : la même
  recherche s'applique, sans réduction à la période minimale.

Une clé trouvée à la longueur 2L, 3L… est ramenée à sa période minimale. Le
classement retranche ``KEY_LENGTH_PENALTY x L / lettres`` : sur un texte court
sans espaces, une clé trop longue « tord » sinon quelques lettres d'un
quasi-clair pour gagner un peu de score.

Le module ne connaît pas la présentation du texte (casse, accents,
ponctuation) : le plugin lui passe le texte déjà normalisé selon sa propre
règle (les lettres A-Z y font avancer la clé) et une fonction ``render(clé)``
qui produit le texte déchiffré affiché.

Ce module dépend du scoring : il n'est pas réexporté par ``code_solving``.
"""

from __future__ import annotations

import math
import random
import string
import time
import zlib
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import product
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from ..scoring.language_model import LanguageModel, available_languages, fitness_from_logp, language_model
from ..scoring.resources_loader import load_common_words

ALPHABET = string.ascii_uppercase

MIN_LETTERS = 12  # en dessous, presque toute clé « explique » le texte
MIN_COLUMN_LETTERS = 3  # longueur de clé max = lettres / 3
DEFAULT_MAX_KEY_LENGTH = 20
DEFAULT_BUDGET_SECONDS = 4.0
ILS_LENGTHS = 4  # longueurs de clé reprises par recherche itérée, par langue
ILS_PATIENCE = 80  # perturbations sans gain avant d'abandonner une longueur
ASCENT_SWEEPS = 6
AUTO_LANGUAGES = ("fr", "en")
KEY_LENGTH_PENALTY = 1.0
AUTOKEY_LENGTH_PENALTY = 2.0
AUTOKEY_MIN_COLUMN_LETTERS = 4
# Prime « vrais mots » (part des lettres dans des mots courants), comme dans
# substitution_solver : sans elle, un texte court se fait battre par du
# charabia « prononçable ».
WORD_WEIGHT = 1.5
# Clés essayées en bloc (dictionnaire ou exhaustif) : présélection sur les
# premières lettres avec la première langue, puis note complète des meilleures.
DICTIONARY_MIN_WORD = 3
DICTIONARY_MAX_WORD = 15
SCAN_LETTERS = 120
SHORTLIST = 40
EXHAUSTIVE_MAX_KEYS = 20000  # clés numériques : jusqu'à 4 chiffres (11 110 clés)


@dataclass(frozen=True)
class PeriodicCipher:
    """Formule de déchiffrement P = text_sign*C + key_sign*K (mod 26).

    ``tables`` remplace la formule : P = tables[K][C]. ``letter_key`` donne la
    valeur de clé de chaque lettre A-Z quand elle n'est pas son rang.
    ``autokey`` : ``"plaintext"`` ou ``"ciphertext"`` (clé = amorce, puis clair
    ou chiffré décalé de la longueur de l'amorce), None pour une clé répétée.
    """

    name: str
    text_sign: int
    key_sign: int
    key_values: Tuple[int, ...] = tuple(range(26))
    tables: Optional[Tuple[Tuple[int, ...], ...]] = None
    letter_key: Optional[Tuple[int, ...]] = None
    autokey: Optional[str] = None
    # Classement : objectif - length_penalty x L / lettres ; L <= lettres / min_column_letters.
    length_penalty: float = KEY_LENGTH_PENALTY
    min_column_letters: int = MIN_COLUMN_LETTERS

    @property
    def alphabetic_key(self) -> bool:
        return self.letter_key is not None or len(self.key_values) == 26

    def key_text(self, key: Sequence[int]) -> str:
        if self.letter_key is not None:
            return "".join(ALPHABET[self.letter_key.index(k)] for k in key)
        if self.alphabetic_key:
            return "".join(ALPHABET[k] for k in key)
        return "".join(str(k) for k in key)

    def key_from_text(self, raw: str) -> List[int]:
        """Clé saisie -> valeurs (lettres A-Z ou chiffres 0-9 selon le chiffre), [] si vide."""
        if self.alphabetic_key:
            letters = [ord(ch) - 65 for ch in str(raw).upper() if "A" <= ch <= "Z"]
            return [self.letter_key[v] for v in letters] if self.letter_key is not None else letters
        return [int(ch) for ch in str(raw) if ch.isdigit()]

    def reduce(self, key: Sequence[int]) -> List[int]:
        """Période minimale d'une clé répétée ; une amorce d'autoclave est gardée telle quelle."""
        return list(key) if self.autokey else minimal_period(key)


VIGENERE = PeriodicCipher("vigenere", 1, -1)
BEAUFORT = PeriodicCipher("beaufort", -1, 1)
BEAUFORT_GERMAN = PeriodicCipher("beaufort_german", 1, 1)
GRONSFELD = PeriodicCipher("gronsfeld", 1, -1, tuple(range(10)))


def _porta_tables() -> Tuple[Tuple[int, ...], ...]:
    """Tables de Porta (réciproques) : la paire de clé k (AB=0 … YZ=12) échange
    la 1re moitié de l'alphabet avec la 2de, décalée de k."""
    tables = []
    for k in range(13):
        row = []
        for p in range(26):
            row.append(13 + (p + k) % 13 if p < 13 else (p - 13 - k) % 13)
        tables.append(tuple(row))
    return tuple(tables)


PORTA = PeriodicCipher(
    "porta", 1, 1, tuple(range(13)), tables=_porta_tables(), letter_key=tuple(i // 2 for i in range(26))
)


def autokey_cipher(base: PeriodicCipher, source: str = "plaintext") -> PeriodicCipher:
    """Version autoclave d'un chiffre additif (Vigenère, Beaufort…)."""
    if source not in ("plaintext", "ciphertext"):
        raise ValueError(f"Source d'autoclave inconnue : {source} (plaintext ou ciphertext)")
    if base.tables is not None or not base.alphabetic_key:
        raise ValueError("L'autoclave ne s'applique qu'à un chiffre additif à clé alphabétique.")
    # Les L premières lettres du clair sont libres (une par lettre d'amorce) : sur un
    # texte court, une amorce longue « tord » le début du texte pour gagner du score.
    return PeriodicCipher(
        f"{base.name}_autokey_{source}",
        base.text_sign,
        base.key_sign,
        base.key_values,
        autokey=source,
        length_penalty=AUTOKEY_LENGTH_PENALTY,
        min_column_letters=AUTOKEY_MIN_COLUMN_LETTERS,
    )


@dataclass
class CrackCandidate:
    key: str
    lang: str
    method: str  # statistique | dictionnaire | exhaustif | clé candidate
    objective: float
    quadgram_mean: float
    text: str

    @property
    def fitness(self) -> float:
        return fitness_from_logp(self.quadgram_mean)


@dataclass
class CrackReport:
    candidates: List[CrackCandidate]  # du plus au moins probable
    info: Dict[str, Any] = field(default_factory=dict)

    def metadata(self, candidate: CrackCandidate) -> Dict[str, Any]:
        """Métadonnées standard d'une proposition (à fusionner dans ``metadata``)."""
        data: Dict[str, Any] = {
            "key_length": len(candidate.key),
            "method": candidate.method,
            "language": candidate.lang,
            "objective": round(candidate.objective, 4),
            "quadgram_mean_logp": round(candidate.quadgram_mean, 3),
            **self.info,
        }
        if self.info.get("letters", 0) < 8 * max(1, len(candidate.key)):
            data["warnings"] = [
                "Peu de lettres par colonne de clé : plusieurs clés restent plausibles, comparez les propositions."
            ]
        return data


def resolve_languages(raw: Any) -> List[str]:
    """``auto`` (français + anglais), ``all`` ou une langue ; ValueError si indisponible."""
    available = list(available_languages())
    choice = str(raw or "auto").lower()
    if choice == "auto":
        return [lang for lang in AUTO_LANGUAGES if lang in available] or available[:1]
    if choice == "all":
        return available
    if choice not in available:
        raise ValueError(f"Langue « {choice} » non disponible (choix : auto, all, {', '.join(available)}).")
    return [choice]


def minimal_period(key: Sequence[int]) -> List[int]:
    """Plus courte clé équivalente (``CLECLE`` -> ``CLE``)."""
    length = len(key)
    for period in range(1, length + 1):
        if length % period == 0 and all(key[i] == key[i % period] for i in range(length)):
            return list(key[:period])
    return list(key)


def index_of_coincidence(values: Sequence[int]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    counts = [0] * 26
    for value in values:
        counts[value] += 1
    return sum(c * (c - 1) for c in counts) / (n * (n - 1))


def key_length_estimates(stream: Sequence[int], max_length: int, top: int = 3) -> List[int]:
    """Longueurs de clé classées par indice de coïncidence moyen des colonnes (Friedman).

    Indicatif seulement : sur un texte court, les colonnes sont trop petites
    pour que l'indice soit fiable. Les multiples d'une bonne longueur ont un
    indice aussi élevé : un multiple d'une longueur déjà retenue est écarté.
    """
    scores = []
    for length in range(1, max_length + 1):
        usable = [col for col in (stream[j::length] for j in range(length)) if len(col) >= 2]
        if not usable:
            break
        scores.append((sum(index_of_coincidence(col) for col in usable) / len(usable), length))
    ranked: List[int] = []
    for _, length in sorted(scores, reverse=True):
        if any(length % kept == 0 for kept in ranked):
            continue
        ranked.append(length)
        if len(ranked) >= top:
            break
    return ranked


@lru_cache(maxsize=8)
def _dictionary_bulk(cipher: PeriodicCipher, languages: Tuple[str, ...]) -> List[Tuple[Tuple[int, ...], str]]:
    """Mots du dictionnaire en valeurs de clé du chiffre, avec le mot affiché ;
    une seule entrée par clé (Porta : beaucoup de mots donnent la même)."""
    seen: Dict[Tuple[int, ...], str] = {}
    for word in dictionary_keys(languages):
        values = tuple(cipher.letter_key[v] for v in word) if cipher.letter_key is not None else word
        seen.setdefault(values, "".join(ALPHABET[v] for v in word))
    return list(seen.items())


@lru_cache(maxsize=8)
def dictionary_keys(languages: Tuple[str, ...]) -> Tuple[Tuple[int, ...], ...]:
    """Mots courants des langues, utilisables comme clés (A-Z, 3 à 15 lettres), sans doublon."""
    keys: Dict[str, Tuple[int, ...]] = {}
    for lang in languages:
        for word in load_common_words(lang):
            if word.isascii() and word.isalpha() and DICTIONARY_MIN_WORD <= len(word) <= DICTIONARY_MAX_WORD:
                upper = word.upper()
                keys.setdefault(upper, tuple(ord(ch) - 65 for ch in upper))
    return tuple(keys.values())


def exhaustive_keys(cipher: PeriodicCipher, max_length: int) -> List[Tuple[int, ...]]:
    """Toutes les clés courtes d'un chiffre à petit alphabet de clé (Gronsfeld : 1 à 4 chiffres)."""
    keys: List[Tuple[int, ...]] = []
    for length in range(1, max_length + 1):
        if len(keys) + len(cipher.key_values) ** length > EXHAUSTIVE_MAX_KEYS:
            break
        keys.extend(product(cipher.key_values, repeat=length))
    return keys


class _Search:
    def __init__(self, normalized_text: str, cipher: PeriodicCipher, rng: random.Random) -> None:
        stream: List[int] = []
        spans: List[Tuple[int, int]] = []
        start: Optional[int] = None
        for ch in normalized_text:
            upper = ch.upper()
            if len(upper) == 1 and "A" <= upper <= "Z":
                if start is None:
                    start = len(stream)
                stream.append(ord(upper) - 65)
            elif start is not None:
                spans.append((start, len(stream)))
                start = None
        if start is not None:
            spans.append((start, len(stream)))
        self.stream = stream
        # Texte signé : P = signed[i] + key_sign * K, ce qui couvre les quatre chiffres.
        self.signed = [(cipher.text_sign * c) % 26 for c in stream]
        self.key_sign = cipher.key_sign
        self.cipher = cipher
        self.word_spans = spans if len(spans) > 1 else []
        self.word_letters = max(1, sum(end - begin for begin, end in self.word_spans))
        self.rng = rng

    def decrypt(self, key: Sequence[int], letters: Optional[Sequence[int]] = None) -> List[int]:
        """Clair de ``letters`` (préfixe du texte signé, tout le texte par défaut)."""
        signed = self.signed if letters is None else letters
        length = len(key)
        if self.cipher.autokey:
            return self._decrypt_autokey(key, signed)
        tables = self.cipher.tables
        if tables is not None:
            return [tables[key[i % length]][c] for i, c in enumerate(signed)]
        if self.key_sign < 0:
            return [(c - key[i % length]) % 26 for i, c in enumerate(signed)]
        return [(c + key[i % length]) % 26 for i, c in enumerate(signed)]

    def _decrypt_autokey(self, key: Sequence[int], signed: Sequence[int]) -> List[int]:
        length = len(key)
        sign = self.key_sign
        # Clé courante : l'amorce, puis le clair (ou le chiffré brut) décalé de L.
        plain = [(c + sign * k) % 26 for c, k in zip(signed[:length], key)]
        if self.cipher.autokey == "plaintext":
            append = plain.append
            for i in range(length, len(signed)):
                append((signed[i] + sign * plain[i - length]) % 26)
        else:
            stream = self.stream
            plain.extend((signed[i] + sign * stream[i - length]) % 26 for i in range(length, len(signed)))
        return plain

    def objective(self, plain: List[int], model: LanguageModel) -> float:
        total = model.quadgram_mean(plain)
        if self.word_spans:
            words = model.words
            covered = 0
            for begin, end in self.word_spans:
                if tuple(plain[begin:end]) in words:
                    covered += end - begin
            total += WORD_WEIGHT * covered / self.word_letters
        return total

    def frequency_key(self, length: int, model: LanguageModel) -> List[int]:
        log_freq = [math.log(f) for f in model.letter_frequencies]
        sign = self.key_sign
        tables = self.cipher.tables
        key = []
        for column in range(length):
            letters = self.signed[column::length]
            if self.cipher.autokey == "plaintext":
                # Toute la colonne découle de la lettre d'amorce, en chaîne.
                def chained(k: int, letters=letters) -> float:
                    total = 0.0
                    for c in letters:
                        k = (c + sign * k) % 26
                        total += log_freq[k]
                    return total

                key.append(max(self.cipher.key_values, key=chained))
            elif self.cipher.autokey == "ciphertext":
                # Seule la 1re lettre de la colonne dépend de l'amorce.
                key.append(max(self.cipher.key_values, key=lambda k, c=letters[0]: log_freq[(c + sign * k) % 26]))
            elif tables is not None:
                key.append(max(self.cipher.key_values, key=lambda k: sum(log_freq[tables[k][c]] for c in letters)))
            else:
                key.append(
                    max(self.cipher.key_values, key=lambda k: sum(log_freq[(c + sign * k) % 26] for c in letters))
                )
        return key

    def ascend(self, key: List[int], model: LanguageModel, deadline: float) -> float:
        """Affine la clé position par position (toutes les valeurs possibles) jusqu'à stabilité."""
        best = self.objective(self.decrypt(key), model)
        values = self.cipher.key_values
        for _ in range(ASCENT_SWEEPS):
            changed = False
            for position in range(len(key)):
                if time.perf_counter() >= deadline:
                    return best
                kept = key[position]
                for value in values:
                    if value == kept:
                        continue
                    key[position] = value
                    score = self.objective(self.decrypt(key), model)
                    if score > best + 1e-12:
                        best, kept, changed = score, value, True
                key[position] = kept
            if not changed:
                break
        return best

    def iterated_search(self, key: List[int], best: float, model: LanguageModel, deadline: float) -> Tuple[float, List[int]]:
        values = self.cipher.key_values
        failures = 0
        while failures < ILS_PATIENCE and time.perf_counter() < deadline:
            candidate = list(key)
            for _ in range(self.rng.randint(1, min(3, len(key)))):
                candidate[self.rng.randrange(len(key))] = self.rng.choice(values)
            score = self.ascend(candidate, model, deadline)
            if score > best + 1e-12:
                key, best, failures = candidate, score, 0
            else:
                if abs(score - best) <= 1e-12:
                    key = candidate  # même score : on dérive sur le plateau
                failures += 1
        return best, key


def crack_periodic(
    normalized_text: str,
    cipher: PeriodicCipher,
    render: Callable[[str], str],
    *,
    languages: Sequence[str],
    max_key_length: int = DEFAULT_MAX_KEY_LENGTH,
    use_dictionary: bool = True,
    extra_keys: Sequence[str] = (),
    seed: Optional[int] = None,
    budget: float = DEFAULT_BUDGET_SECONDS,
) -> CrackReport:
    """Cherche les clés les plus vraisemblables de ``normalized_text``.

    ``render(clé)`` renvoie le texte déchiffré à afficher (le plugin y applique
    sa casse et sa ponctuation). ValueError si le texte est trop court.
    """
    rng = random.Random(seed if seed is not None else zlib.crc32(normalized_text.encode("utf-8")))
    search = _Search(normalized_text, cipher, rng)
    n = len(search.stream)
    if n < MIN_LETTERS:
        raise ValueError(f"Texte trop court pour un cassage sans clé ({n} lettres, minimum {MIN_LETTERS}).")
    max_length = max(1, min(int(max_key_length), n // cipher.min_column_letters))
    deadline = time.perf_counter() + budget
    models = [m for m in (language_model(lang) for lang in languages) if m is not None]
    candidates: Dict[str, CrackCandidate] = {}

    def record(
        key: Sequence[int], model: LanguageModel, method: str, objective: Optional[float] = None, label: str = ""
    ) -> None:
        full_length = len(key)
        key = cipher.reduce(key)
        plain = search.decrypt(key)
        value = search.objective(plain, model) if objective is None else objective
        # Mot du dictionnaire : affiché tel quel (Porta : sinon une lettre par paire).
        key_text = label if label and len(key) == full_length else cipher.key_text(key)
        output = render(key_text)
        existing = candidates.get(output)
        if existing is None or value > existing.objective:
            candidates[output] = CrackCandidate(key_text, model.lang, method, value, model.quadgram_mean(plain), output)

    # 1. Une clé par longueur : fréquences des colonnes, puis montée.
    per_length: List[Tuple[float, List[int], LanguageModel]] = []
    for model in models:
        for length in range(1, max_length + 1):
            key = search.frequency_key(length, model)
            value = search.ascend(key, model, deadline)
            record(key, model, "statistique", value)
            per_length.append((value, key, model))

    # 2. Clés fournies, puis clés essayées en bloc (dictionnaire ou exhaustif).
    for raw_key in extra_keys:
        key = cipher.key_from_text(raw_key)
        if key:
            for model in models:
                record(key, model, "clé candidate", label=str(raw_key).strip().upper())
    bulk: List[Tuple[Tuple[int, ...], str]] = []
    bulk_method = ""
    if cipher.alphabetic_key and use_dictionary:
        bulk, bulk_method = _dictionary_bulk(cipher, tuple(languages)), "dictionnaire"
    elif not cipher.alphabetic_key:
        bulk, bulk_method = [(key, "") for key in exhaustive_keys(cipher, max_length)], "exhaustif"
    if bulk and models:
        scan = search.signed[:SCAN_LETTERS]
        first = models[0]
        scored = sorted(
            ((first.quadgram_mean(search.decrypt(key, scan)), key, label) for key, label in bulk),
            key=lambda item: item[0],
            reverse=True,
        )
        for _, key, label in scored[:SHORTLIST]:
            for model in models:
                record(key, model, bulk_method, label=label)

    # 3. Recherche itérée sur les longueurs les plus prometteuses.
    per_length.sort(key=lambda item: item[0], reverse=True)
    seen: set = set()
    shortlist = []
    for value, key, model in per_length:
        reduced = cipher.reduce(key)
        if (len(reduced), model.lang) in seen:
            continue
        seen.add((len(reduced), model.lang))
        shortlist.append((value, reduced, model))
        if len(shortlist) >= ILS_LENGTHS * len(models):
            break
    for index, (value, key, model) in enumerate(shortlist):
        now = time.perf_counter()
        if now >= deadline:
            break
        share = (deadline - now) / (len(shortlist) - index)
        best, best_key = search.iterated_search(list(key), value, model, now + share)
        record(best_key, model, "statistique", best)

    ranked = sorted(
        candidates.values(), key=lambda c: c.objective - cipher.length_penalty * len(c.key) / n, reverse=True
    )
    info = {
        "letters": n,
        "max_key_length": max_length,
        "index_of_coincidence": round(index_of_coincidence(search.stream), 4),
        "key_length_estimates": [] if cipher.autokey else key_length_estimates(search.stream, max_length),
        "bulk_keys_tried": len(bulk),
        "word_boundaries": bool(search.word_spans),
        "cipher": cipher.name,
    }
    return CrackReport(ranked, info)


__all__ = [
    "BEAUFORT",
    "BEAUFORT_GERMAN",
    "CrackCandidate",
    "CrackReport",
    "GRONSFELD",
    "PORTA",
    "PeriodicCipher",
    "VIGENERE",
    "autokey_cipher",
    "crack_periodic",
    "index_of_coincidence",
    "key_length_estimates",
    "minimal_period",
    "resolve_languages",
]
