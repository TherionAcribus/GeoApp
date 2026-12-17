"""Transposition par colonnes : le texte est écrit en lignes sous une clé de L
lettres, puis relu colonne par colonne dans l'ordre alphabétique des lettres
de la clé (les lettres répétées de gauche à droite). La dernière ligne peut
être incomplète (grille irrégulière) ou complétée par une lettre de
remplissage.

Variantes :

- **Myszkowski** : les colonnes d'une même lettre répétée sont relues
  ensemble, ligne par ligne, de gauche à droite ;
- **double transposition** : une 2e clé transpose le résultat de la 1re.

La clé peut être un mot (ZEBRAS) ou l'ordre de lecture des colonnes en
chiffres (« 6 3 2 4 1 5 », ou « 632415 » si toutes sont à un chiffre).

Références (Wikipédia), « WE ARE DISCOVERED FLEE AT ONCE » :

- clé ZEBRAS, grille irrégulière -> « EVLNACDTESEAROFODEECWIREE » ;
- Myszkowski, clé TOMATO -> « ROFOACDTEDSEEEACWEIVRLENE ».

Sans clé (transposition simple) : toutes les clés de 2 à 8 colonnes sont
essayées, puis une recherche locale (échanges et déplacements de colonnes)
prend les longueurs suivantes ; les mots courants sont aussi essayés comme
clé (seule façon de retrouver une clé Myszkowski). Le classement se fait sur
les quadrigrammes du texte obtenu.
"""

from __future__ import annotations

import itertools
import random
import re
import time
import zlib
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, remove_diacritics
    from gc_backend.plugins.code_solving.periodic_cracker import dictionary_keys, resolve_languages
    from gc_backend.plugins.scoring.language_model import fitness_from_logp, language_model
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, remove_diacritics
    from gc_backend.plugins.code_solving.periodic_cracker import dictionary_keys, resolve_languages
    from gc_backend.plugins.scoring.language_model import fitness_from_logp, language_model


MIN_SYMBOLS = 8
DEFAULT_MAX_KEY_LENGTH = 12
MAX_KEY_LENGTH = 20
EXHAUSTIVE_MAX_LENGTH = 8  # 8! = 40 320 ordres
MIN_ROWS = 3  # en dessous de 3 lignes, presque tout ordre de colonnes « explique » le texte
CRACK_BUDGET_SECONDS = 20.0
CLIMB_PATIENCE = 400  # mouvements sans gain avant de repartir d'un ordre au hasard
CLIMB_CONFIRMATIONS = 2  # le même optimum retrouvé 2 fois de plus : longueur terminée
CLIMB_RESTARTS = 24  # départs par longueur, au plus (un sur deux : le meilleur ordre légèrement perturbé)
# Texte déjà clairement lisible (moyenne des quadrigrammes) : les longueurs
# suivantes n'ont droit qu'à quelques départs.
CONFIDENT_LOGP = -4.5
CONFIDENT_RESTARTS = 6
LENGTH_PENALTY = 0.5  # objectif - pénalité x L / lettres : une clé longue « explique » mieux un texte court
# Un ordre de colonnes « tourné » donne souvent le même texte, tourné de quelques
# lettres (« ERENDEZVOUS…VILLAG ») : les quadrigrammes ne voient que la coupure,
# le découpage en mots la voit mieux. Classement final : quadrigrammes - poids x
# coût de découpage, sur les meilleurs candidats et les rotations des premiers.
SEGMENT_WEIGHT = 0.2
RERANK_POOL = 40
ROTATED_CANDIDATES = 3
ROTATION_MARGIN = 0.15
MAX_RESULTS = 10
CHARACTER_MODES = ("letters_digits", "all")
VARIANTS = ("standard", "myszkowski")


# ----------------------------------------------------------------------
# Clé et grille
# ----------------------------------------------------------------------
def key_values(raw: str) -> List[int]:
    """Valeurs comparables de la clé : chiffres (ordre de lecture) ou lettres."""
    text = remove_diacritics(str(raw or "")).strip()
    if text and re.fullmatch(r"[\d\s,;.\-/]+", text):
        parts = re.findall(r"\d+", text)
        if len(parts) == 1:
            parts = list(parts[0])  # « 3142 »
        return [int(part) for part in parts]
    return [ord(ch) for ch in text.upper() if ch.isalnum()]


def ranks_of(values: Sequence[int], myszkowski: bool) -> List[int]:
    """Rang de lecture de chaque colonne ; Myszkowski : une lettre répétée garde un rang commun."""
    if myszkowski:
        distinct = sorted(set(values))
        return [distinct.index(v) for v in values]
    order = sorted(range(len(values)), key=lambda i: (values[i], i))
    ranks = [0] * len(values)
    for rank, column in enumerate(order):
        ranks[column] = rank
    return ranks


def reading_order(n: int, ranks: Sequence[int]) -> List[int]:
    """Positions du texte clair (écrit en lignes) dans l'ordre où le chiffré les relit."""
    width = len(ranks)
    rows = (n + width - 1) // width
    order: List[int] = []
    for rank in sorted(set(ranks)):
        columns = [c for c in range(width) if ranks[c] == rank]
        for row in range(rows):
            for column in columns:
                position = row * width + column
                if position < n:
                    order.append(position)
    return order


def encrypt(symbols: Sequence[str], ranks: Sequence[int]) -> List[str]:
    return [symbols[p] for p in reading_order(len(symbols), ranks)]


def decrypt(symbols: Sequence[str], ranks: Sequence[int]) -> List[str]:
    plain: List[str] = [""] * len(symbols)
    for index, position in enumerate(reading_order(len(symbols), ranks)):
        plain[position] = symbols[index]
    return plain


def ranks_text(ranks: Sequence[int]) -> str:
    return " ".join(str(r + 1) for r in ranks)


def split_symbols(text: str, characters: str) -> List[str]:
    """Symboles transposés : lettres et chiffres (défaut) ou tous les caractères hors retours à la ligne."""
    normalized = remove_diacritics(text)
    if characters == "all":
        return [ch for ch in normalized if ch not in "\r\n"]
    return [ch for ch in normalized if ch.isalnum()]


# ----------------------------------------------------------------------
# Cassage sans clé
# ----------------------------------------------------------------------
@dataclass
class Candidate:
    ranks: Tuple[int, ...]
    objective: float
    lang: str
    method: str  # exhaustif | recherche locale | dictionnaire | rotation
    label: str = ""  # mot du dictionnaire
    myszkowski: bool = False
    final: float = 0.0  # classement final (quadrigrammes, découpage, longueur)


class _Cracker:
    def __init__(self, symbols: Sequence[str], models, rng: random.Random) -> None:
        self.n = len(symbols)
        # Valeur 0-25 des lettres, -1 sinon (chiffres, ponctuation : ignorés par le score).
        self.values = [ord(ch.upper()) - 65 if "A" <= ch.upper() <= "Z" and len(ch.upper()) == 1 else -1 for ch in symbols]
        self.letters_only = all(v >= 0 for v in self.values)
        self.letters = max(1, sum(1 for v in self.values if v >= 0))
        self.models = models
        self.rng = rng

    def plain_from_columns(self, read_order: Sequence[int]) -> List[int]:
        """Clair pour un ordre de lecture des colonnes (grille irrégulière) : chaque colonne
        est un tronçon contigu du chiffré."""
        n, width = self.n, len(read_order)
        rows, extra = divmod(n, width)
        plain = [0] * n
        offset = 0
        values = self.values
        for column in read_order:
            length = rows + (1 if column < extra else 0)
            plain[column::width] = values[offset:offset + length]
            offset += length
        return plain if self.letters_only else [v for v in plain if v >= 0]

    def score(self, plain: List[int]) -> Tuple[float, str]:
        best = max((model.quadgram_mean(plain), model.lang) for model in self.models)
        return best

    def plain_from_ranks(self, ranks: Sequence[int]) -> List[int]:
        plain = [0] * self.n
        for index, position in enumerate(reading_order(self.n, ranks)):
            plain[position] = self.values[index]
        return plain if self.letters_only else [v for v in plain if v >= 0]

    def climb(self, width: int, deadline: float, restarts: int = CLIMB_RESTARTS) -> Tuple[float, List[int], str]:
        """Recherche locale ; renvoie (objectif, ordre de lecture, langue).

        L'état est le rang de chaque colonne, dans l'ordre des positions : deux
        lettres voisines du clair viennent de deux colonnes voisines, donc les
        mouvements déplacent surtout des blocs de colonnes voisines (ce qui garde
        les morceaux de texte déjà justes), plus des échanges, des déplacements
        dans l'ordre de lecture et des décalages de toutes les colonnes.
        """
        rng = self.rng

        def evaluate(ranks: List[int]) -> Tuple[float, str]:
            return self.score(self.plain_from_columns(sorted(range(width), key=ranks.__getitem__)))

        best_value, best_ranks, best_lang = float("-inf"), list(range(width)), ""
        confirmations = 0
        for attempt in range(restarts):
            if time.perf_counter() >= deadline or confirmations >= CLIMB_CONFIRMATIONS:
                break
            if attempt % 2 and best_lang:
                # Recherche itérée : quelques échanges au hasard depuis le meilleur état.
                ranks = list(best_ranks)
                for _ in range(rng.randint(2, 4)):
                    i, j = rng.sample(range(width), 2)
                    ranks[i], ranks[j] = ranks[j], ranks[i]
            else:
                ranks = list(range(width))
                rng.shuffle(ranks)
            value, lang = evaluate(ranks)
            failures = 0
            while failures < CLIMB_PATIENCE and time.perf_counter() < deadline:
                move = rng.random()
                if move < 0.35:
                    trial = list(ranks)
                    i, j = rng.sample(range(width), 2)
                    trial[i], trial[j] = trial[j], trial[i]
                elif move < 0.75:
                    # Bloc de colonnes voisines déplacé ailleurs.
                    size = rng.randint(1, max(1, width // 2))
                    i = rng.randrange(width - size + 1)
                    block, rest = ranks[i:i + size], ranks[:i] + ranks[i + size:]
                    k = rng.randrange(len(rest) + 1)
                    trial = rest[:k] + block + rest[k:]
                elif move < 0.9:
                    # Colonne déplacée dans l'ordre de lecture (les longueurs des tronçons suivent).
                    order = sorted(range(width), key=ranks.__getitem__)
                    i, j = rng.sample(range(width), 2)
                    order.insert(j, order.pop(i))
                    trial = list(_ranks_from_read_order(order))
                else:
                    shift = rng.randrange(1, width)
                    trial = ranks[shift:] + ranks[:shift]
                if trial == ranks:
                    failures += 1
                    continue
                trial_value, trial_lang = evaluate(trial)
                if trial_value > value + 1e-12:
                    ranks, value, lang, failures = trial, trial_value, trial_lang, 0
                else:
                    failures += 1
            if value > best_value + 1e-9:
                best_value, best_ranks, best_lang, confirmations = value, ranks, lang, 0
            elif value > best_value - 1e-9 and not attempt % 2:
                confirmations += 1  # retrouvé depuis un départ au hasard (une perturbation y retombe trop facilement)
        return best_value, sorted(range(width), key=best_ranks.__getitem__), best_lang


def _ranks_from_read_order(read_order: Sequence[int]) -> Tuple[int, ...]:
    ranks = [0] * len(read_order)
    for rank, column in enumerate(read_order):
        ranks[column] = rank
    return tuple(ranks)


def crack(
    symbols: Sequence[str],
    languages: Sequence[str],
    max_key_length: int,
    use_dictionary: bool,
    myszkowski: bool,
    seed: Optional[int],
    budget: float = CRACK_BUDGET_SECONDS,
) -> List[Candidate]:
    models = [m for m in (language_model(lang) for lang in languages) if m is not None]
    if not models:
        raise ValueError("Aucun modèle de langue disponible.")
    text = "".join(symbols)
    rng = random.Random(seed if seed is not None else zlib.crc32(text.encode("utf-8")))
    cracker = _Cracker(symbols, models, rng)
    n = cracker.n
    max_width = max(2, min(max_key_length, n // MIN_ROWS))
    deadline = time.perf_counter() + budget
    found: Dict[Tuple[Tuple[int, ...], bool], Candidate] = {}

    def keep(candidate: Candidate) -> None:
        key = (candidate.ranks, candidate.myszkowski)
        if key not in found or candidate.objective > found[key].objective:
            found[key] = candidate

    # 1. Toutes les clés courtes (une seule note par longueur gardée en mémoire : les 3 meilleures).
    for width in range(2, min(max_width, EXHAUSTIVE_MAX_LENGTH) + 1):
        best: List[Tuple[float, Tuple[int, ...], str]] = []
        for read_order in itertools.permutations(range(width)):
            value, lang = cracker.score(cracker.plain_from_columns(read_order))
            if len(best) < 3 or value > best[-1][0]:
                best.append((value, read_order, lang))
                best.sort(key=lambda item: item[0], reverse=True)
                del best[3:]
        for value, read_order, lang in best:
            keep(Candidate(_ranks_from_read_order(read_order), value, lang, "exhaustif"))

    # 2. Mots courants comme clé (grille ordinaire, ou Myszkowski si demandé).
    if use_dictionary:
        seen = set()
        for word in dictionary_keys(tuple(languages)):
            if len(word) > max_width:
                continue
            ranks = tuple(ranks_of(word, myszkowski))
            if ranks in seen:
                continue
            seen.add(ranks)
            if time.perf_counter() >= deadline:
                break
            value, lang = cracker.score(cracker.plain_from_ranks(ranks))
            # Clé de lettres toutes différentes : même résultat qu'une grille ordinaire.
            tied = len(set(ranks)) < len(ranks)
            keep(Candidate(ranks, value, lang, "dictionnaire", "".join(chr(65 + v) for v in word), myszkowski and tied))

    # 3. Recherche locale sur les longueurs au-delà de l'essai exhaustif.
    widths = list(range(EXHAUSTIVE_MAX_LENGTH + 1, max_width + 1))
    for index, width in enumerate(widths):
        now = time.perf_counter()
        if now >= deadline:
            break
        share = (deadline - now) / (len(widths) - index)
        confident = max((c.objective for c in found.values()), default=float("-inf")) >= CONFIDENT_LOGP
        value, read_order, lang = cracker.climb(width, now + share, CONFIDENT_RESTARTS if confident else CLIMB_RESTARTS)
        if read_order and lang:
            keep(Candidate(_ranks_from_read_order(read_order), value, lang, "recherche locale"))

    letters = cracker.letters
    by_quadgrams = sorted(found.values(), key=lambda c: c.objective - LENGTH_PENALTY * len(c.ranks) / letters, reverse=True)
    pool = by_quadgrams[:RERANK_POOL]
    # Colonnes décalées des meilleurs candidats « statistiques » (rangs tournés) : le
    # texte obtenu est à peu près le même, décalé de quelques lettres.
    for candidate in [c for c in pool if c.method != "dictionnaire"][:ROTATED_CANDIDATES]:
        for shift in range(1, len(candidate.ranks)):
            ranks = candidate.ranks[shift:] + candidate.ranks[:shift]
            rotated = sorted(range(len(ranks)), key=ranks.__getitem__)
            if (ranks, False) in found:
                if found[(ranks, False)] not in pool:
                    pool.append(found[(ranks, False)])
                continue
            value, lang = cracker.score(cracker.plain_from_columns(rotated))
            if value >= candidate.objective - ROTATION_MARGIN:
                rotation = Candidate(ranks, value, lang, "rotation")
                found[(ranks, False)] = rotation
                pool.append(rotation)
    by_model = {model.lang: model for model in models}
    for candidate in pool:
        plain = cracker.plain_from_ranks(candidate.ranks)
        segment = by_model[candidate.lang].segment_cost("".join(chr(97 + v) for v in plain))
        candidate.final = candidate.objective - SEGMENT_WEIGHT * segment - LENGTH_PENALTY * len(candidate.ranks) / letters
    return sorted(pool, key=lambda c: c.final, reverse=True)


# ----------------------------------------------------------------------
# Plugin
# ----------------------------------------------------------------------
class ColumnarTranspositionPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "columnar_transposition"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        if mode not in {"decode", "encode"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)
        variant = str(inputs.get("variant", "standard") or "standard").lower()
        if variant not in VARIANTS:
            return self._error_response(f"Variante inconnue : {variant} (standard ou myszkowski).", start)
        characters = str(inputs.get("characters", "letters_digits") or "letters_digits").lower()
        if characters not in CHARACTER_MODES:
            return self._error_response(f"Choix de caractères inconnu : {characters}.", start)
        myszkowski = variant == "myszkowski"
        keys = [key_values(inputs.get("key") or ""), key_values(inputs.get("key2") or "")]
        context = inputs.get("context") if isinstance(inputs.get("context"), dict) else {}
        symbols = split_symbols(text, characters)
        if not symbols:
            return self._error_response("Aucun caractère à transposer.", start)

        if not keys[0]:
            if mode == "encode":
                return self._error_response("Indiquez la clé pour chiffrer.", start)
            if keys[1]:
                return self._error_response("Double transposition : indiquez aussi la 1re clé.", start)
            try:
                return self._crack(symbols, inputs, myszkowski, context, start)
            except ValueError as exc:
                return self._error_response(str(exc), start)

        rank_lists = [ranks_of(values, myszkowski) for values in keys if values]
        if any(len(ranks) < 2 for ranks in rank_lists):
            return self._error_response("Une clé doit désigner au moins 2 colonnes.", start)
        padding = 0
        if mode == "encode":
            # Remplissage : une lettre répétée (X) ou une suite de nulles utilisées tour à tour (QKJEU).
            filler = [ch for ch in remove_diacritics(str(inputs.get("filler") or "")) if not ch.isspace()]
            output = list(symbols)
            for ranks in rank_lists:
                if filler and len(output) % len(ranks):
                    added = len(ranks) - len(output) % len(ranks)
                    output += [filler[(padding + i) % len(filler)] for i in range(added)]
                    padding += added
                output = encrypt(output, ranks)
        else:
            output = list(symbols)
            for ranks in reversed(rank_lists):
                output = decrypt(output, ranks)
        result_text = "".join(output)
        confidence = 1.0 if mode == "encode" else self._score_full(result_text, context=context, default=0.5)
        metadata: Dict[str, Any] = {
            "column_order": [ranks_text(ranks) for ranks in rank_lists],
            "grid": [f"{len(ranks)} colonnes, {-(-len(symbols) // len(ranks))} lignes" for ranks in rank_lists],
        }
        if padding:
            metadata["padding_added"] = padding
        result = self._make_result(
            result_text,
            confidence,
            {"mode": mode, "key": str(inputs.get("key") or ""), "key2": str(inputs.get("key2") or ""), "variant": variant},
            metadata,
        )
        summary = ("Chiffrement" if mode == "encode" else "Déchiffrement") + (
            " (double transposition)" if len(rank_lists) == 2 else ""
        )
        return self._ok_response([result], summary, start)

    def _crack(self, symbols, inputs, myszkowski, context, start) -> Dict[str, Any]:
        if len(symbols) < MIN_SYMBOLS:
            raise ValueError(f"Texte trop court pour un cassage sans clé ({len(symbols)} caractères, minimum {MIN_SYMBOLS}).")
        try:
            max_key_length = int(inputs.get("max_key_length") or DEFAULT_MAX_KEY_LENGTH)
        except (TypeError, ValueError):
            max_key_length = DEFAULT_MAX_KEY_LENGTH
        seed = inputs.get("seed")
        use_dictionary = str(inputs.get("use_dictionary", True)).lower() not in {"false", "0", "no", "non"}
        candidates = crack(
            symbols,
            resolve_languages(inputs.get("language")),
            max(2, min(MAX_KEY_LENGTH, max_key_length)),
            use_dictionary,
            myszkowski,
            int(seed) if seed not in (None, "") else None,
        )
        results = []
        seen_outputs = set()
        ceiling = 1.0
        for candidate in candidates:
            output = "".join(decrypt(symbols, candidate.ranks))
            if output in seen_outputs:
                continue
            seen_outputs.add(output)
            # Classement sur l'objectif du cassage : la confiance ne remonte jamais.
            ceiling = min(ceiling, self._score_full(output, context=context, default=fitness_from_logp(candidate.objective)))
            metadata: Dict[str, Any] = {
                "key_length": len(candidate.ranks),
                "column_order": ranks_text(candidate.ranks),
                "method": candidate.method,
                "language": candidate.lang,
                "quadgram_mean_logp": round(candidate.objective, 3),
            }
            if len(symbols) < 5 * len(candidate.ranks):
                metadata["warnings"] = ["Peu de lignes dans la grille : plusieurs ordres restent plausibles, comparez les propositions."]
            results.append(
                self._make_result(
                    output,
                    ceiling,
                    {
                        "mode": "decode",
                        "key": candidate.label or ranks_text(candidate.ranks),
                        "variant": "myszkowski" if candidate.myszkowski else "standard",
                    },
                    metadata,
                    result_id=f"result_{len(results) + 1}",
                )
            )
            if len(results) >= MAX_RESULTS:
                break
        if not results:
            return self._error_response("Aucun ordre de colonnes trouvé", start)
        best = results[0]
        return self._ok_response(
            results, f"Clé la plus probable : {best['parameters']['key']} ({best['metadata']['method']})", start
        )


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return ColumnarTranspositionPlugin().execute(inputs)
