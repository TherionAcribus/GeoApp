"""Chiffre de Hill (Lester S. Hill, 1929) : les lettres sont groupées par
blocs de n, chaque bloc est multiplié par une matrice clé n×n modulo la
taille de l'alphabet (26 par défaut, A = 0).

Convention ``column`` (Wikipédia, dCode) : C = K × P, le bloc étant un
vecteur colonne. Convention ``row`` : C = P × K (vecteur ligne), ce qui
revient à transposer la clé. Références : clé 3 3 2 5, « HELP » -> « HIAT » ;
clé GYBNQKURP, « ACT » -> « POH ».

La clé s'écrit en lettres (``HILL``, ``GYBNQKURP`` : n² lettres lues ligne
par ligne) ou en nombres (``3 3 2 5``, ``[[3,3],[2,5]]``). Elle doit être
inversible : déterminant premier avec la taille de l'alphabet.

**Sans clé** (alphabet A-Z, matrices 2×2 et 3×3) : chaque ligne de la
matrice de déchiffrement ne produit qu'une lettre sur n, notée seule sur les
fréquences des lettres (26² ou 26³ lignes possibles) ; les meilleures lignes
sont combinées et le texte entier est noté sur les quadrigrammes.

Les caractères hors alphabet (espaces, ponctuation) restent en place ; la
casse est conservée. À l'encodage, le dernier bloc est complété par ``filler``.
"""

from __future__ import annotations

import itertools
import math
import re
import time
from fractions import Fraction
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, remove_diacritics
    from gc_backend.plugins.scoring.language_model import fitness_from_logp, language_model
    from gc_backend.plugins.code_solving.periodic_cracker import resolve_languages
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, remove_diacritics
    from gc_backend.plugins.scoring.language_model import fitness_from_logp, language_model
    from gc_backend.plugins.code_solving.periodic_cracker import resolve_languages


DEFAULT_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
MAX_SIZE = 6
# Cassage
CRACK_SIZES = (2, 3)
TOP_ROWS = {2: 40, 3: 24}  # lignes gardées par taille avant combinaison
REFINE_POOL = 500  # lignes candidates pour l'affinage
REFINE_SEEDS = 3  # meilleures combinaisons affinées
# 3×3 : paires de lignes voisines notées sur les couples de lettres
PAIR_POOL = 300  # lignes candidates (sur 17 576)
PAIR_MAX_BLOCKS = 60  # blocs utilisés pour noter les paires
TOP_PAIRS = 40
THIRD_ROWS = 4
MIN_BLOCKS = 8  # en dessous, les fréquences d'une ligne ne disent rien
WORD_WEIGHT = 1.5
KEY_PENALTY = 1.0  # retranché x n² / lettres : une grande matrice a plus de liberté
MAX_RESULTS = 8


# ----------------------------------------------------------------------
# Matrices modulo m
# ----------------------------------------------------------------------
Matrix = List[List[int]]


def transpose(matrix: Matrix) -> Matrix:
    return [list(row) for row in zip(*matrix)]


def determinant(matrix: Matrix) -> int:
    """Déterminant entier exact (élimination sur des fractions)."""
    size = len(matrix)
    work = [[Fraction(v) for v in row] for row in matrix]
    det = Fraction(1)
    for col in range(size):
        pivot = next((r for r in range(col, size) if work[r][col] != 0), None)
        if pivot is None:
            return 0
        if pivot != col:
            work[col], work[pivot] = work[pivot], work[col]
            det = -det
        det *= work[col][col]
        for r in range(col + 1, size):
            factor = work[r][col] / work[col][col]
            if factor:
                work[r] = [a - factor * b for a, b in zip(work[r], work[col])]
    return int(det)


def inverse_mod(matrix: Matrix, modulus: int) -> Optional[Matrix]:
    """Inverse modulo ``modulus``, ou None si la matrice n'est pas inversible."""
    size = len(matrix)
    det = determinant(matrix)
    if math.gcd(det % modulus, modulus) != 1:
        return None
    # Inverse rationnelle par Gauss-Jordan, puis adjointe = det x inverse (entière).
    work = [[Fraction(v) for v in row] + [Fraction(int(i == j)) for j in range(size)] for i, row in enumerate(matrix)]
    for col in range(size):
        pivot = next(r for r in range(col, size) if work[r][col] != 0)
        work[col], work[pivot] = work[pivot], work[col]
        head = work[col][col]
        work[col] = [v / head for v in work[col]]
        for r in range(size):
            if r != col and work[r][col] != 0:
                factor = work[r][col]
                work[r] = [a - factor * b for a, b in zip(work[r], work[col])]
    det_inverse = pow(det % modulus, -1, modulus)
    return [[int(work[i][size + j] * det) * det_inverse % modulus for j in range(size)] for i in range(size)]


def multiply_blocks(matrix: Matrix, values: Sequence[int], modulus: int) -> List[int]:
    """Applique la matrice (convention colonne) à chaque bloc de ``values``."""
    size = len(matrix)
    out: List[int] = []
    for start in range(0, len(values), size):
        block = values[start:start + size]
        out.extend(sum(row[k] * block[k] for k in range(size)) % modulus for row in matrix)
    return out


# ----------------------------------------------------------------------
# Clé
# ----------------------------------------------------------------------
def parse_key(raw: str, alphabet: str) -> Matrix:
    text = str(raw).strip()
    if re.search(r"\d", text):
        values = [int(v) for v in re.findall(r"-?\d+", text)]
    else:
        letters = [ch for ch in remove_diacritics(text).upper() if ch in alphabet]
        values = [alphabet.index(ch) for ch in letters]
    size = math.isqrt(len(values))
    if size < 2 or size * size != len(values) or size > MAX_SIZE:
        raise ValueError(
            f"La clé doit compter n² valeurs (4, 9, 16…) ; {len(values)} trouvée(s). Ex : HILL, GYBNQKURP ou 3 3 2 5."
        )
    modulus = len(alphabet)
    return [[values[r * size + c] % modulus for c in range(size)] for r in range(size)]


def matrix_text(matrix: Matrix, alphabet: str) -> Dict[str, Any]:
    return {
        "numbers": " ".join(str(v) for row in matrix for v in row),
        "rows": "; ".join(" ".join(str(v) for v in row) for row in matrix),
        "letters": "".join(alphabet[v] for row in matrix for v in row),
    }


# ----------------------------------------------------------------------
# Texte
# ----------------------------------------------------------------------
class _Text:
    """Lettres de l'alphabet du texte, avec leur position, casse et le reste du texte."""

    def __init__(self, text: str, alphabet: str) -> None:
        self.alphabet = alphabet
        self.case_insensitive = alphabet.upper() == alphabet and any(ch.isalpha() for ch in alphabet)
        self.source = remove_diacritics(text) if self.case_insensitive else text
        self.values: List[int] = []
        self.slots: List[Tuple[int, bool]] = []  # (position, minuscule)
        for position, ch in enumerate(self.source):
            key = ch.upper() if self.case_insensitive else ch
            if key in alphabet and (not self.case_insensitive or len(key) == 1):
                self.values.append(alphabet.index(key))
                self.slots.append((position, ch.islower()))

    def render(self, values: Sequence[int]) -> str:
        chars = list(self.source)
        for (position, lower), value in zip(self.slots, values):
            letter = self.alphabet[value]
            chars[position] = letter.lower() if lower and self.case_insensitive else letter
        extra = "".join(self.alphabet[v] for v in values[len(self.slots):])  # lettres de remplissage
        return "".join(chars) + extra

    def word_spans(self) -> List[Tuple[int, int]]:
        spans: List[Tuple[int, int]] = []
        start = None
        previous = None
        for index, (position, _) in enumerate(self.slots):
            if previous is not None and position != previous + 1:
                spans.append((start, index))
                start = None
            if start is None:
                start = index
            previous = position
        if start is not None:
            spans.append((start, len(self.slots)))
        return spans if len(spans) > 1 else []


def transform(text: _Text, matrix: Matrix, filler: Optional[int]) -> Tuple[List[int], int]:
    """(valeurs transformées, nombre de lettres de remplissage ajoutées)."""
    size = len(matrix)
    values = list(text.values)
    padding = (-len(values)) % size
    if padding:
        if filler is None:
            raise ValueError(f"Le nombre de lettres ({len(values)}) n'est pas un multiple de {size}.")
        values += [filler] * padding
    return multiply_blocks(matrix, values, len(text.alphabet)), padding


# ----------------------------------------------------------------------
# Cassage (A-Z, 2×2 et 3×3)
# ----------------------------------------------------------------------
def _triples_by_bigrams(rows, products, model) -> List[Tuple[Tuple[int, ...], ...]]:
    """Matrices 3×3 candidates construites par paires de lignes voisines.

    Sur un texte court, une ligne seule ne produit qu'une douzaine de lettres :
    son classement par fréquences est trop bruité. Deux lignes consécutives
    produisent des couples de lettres voisines (positions 1-2, puis 2-3 de
    chaque bloc), bien plus parlants : on classe les paires (ligne 1, ligne 2),
    puis on complète chacune par les meilleures lignes 3.
    """
    pool = [row for _, row in rows[:PAIR_POOL]]
    blocks = len(products[0][0])
    limit = min(blocks, PAIR_MAX_BLOCKS)
    letters = {
        row: [sum(products[k][row[k]][i] for k in range(3)) % 26 for i in range(limit)]
        for row in pool
    }
    bigram = model.bigram_log

    def pair_score(first, second) -> float:
        return sum(bigram[x * 26 + y] for x, y in zip(letters[first], letters[second]))

    pairs = sorted(
        ((pair_score(a, b), a, b) for a in pool for b in pool if a != b),
        key=lambda item: item[0],
        reverse=True,
    )[:TOP_PAIRS]
    triples = []
    for _, first, second in pairs:
        thirds = sorted(
            ((pair_score(second, c), c) for c in pool if c != first and c != second),
            key=lambda item: item[0],
            reverse=True,
        )[:THIRD_ROWS]
        triples.extend((first, second, third) for _, third in thirds)
    return triples


def crack(values: List[int], spans: List[Tuple[int, int]], size: int, model, deadline: float) -> List[Tuple[float, Matrix]]:
    """Meilleures matrices de déchiffrement (convention colonne) pour une taille et une langue."""
    usable = len(values) - len(values) % size
    blocks = [values[i:i + size] for i in range(0, usable, size)]
    log_freq = [math.log(f) for f in model.letter_frequencies]
    # 1. Chaque ligne candidate, notée sur les lettres qu'elle produit (une sur n).
    # products[k][a] = lettres de la colonne k multipliées par a (calculées une fois).
    columns = list(zip(*blocks))
    products = [[[a * c for c in column] for a in range(26)] for column in columns]
    score_of = [log_freq[v % 26] for v in range(26 * 26 * size)]  # évite un modulo par lettre
    rows: List[Tuple[float, Tuple[int, ...]]] = []
    for row in itertools.product(range(26), repeat=size):
        if math.gcd(math.gcd(*row), 26) != 1:
            continue  # tous pairs ou tous multiples de 13 : jamais dans une matrice inversible
        if size == 2:
            letters = map(sum, zip(products[0][row[0]], products[1][row[1]]))
        else:
            letters = map(sum, zip(products[0][row[0]], products[1][row[1]], products[2][row[2]]))
        rows.append((sum(map(score_of.__getitem__, letters)), row))
    rows.sort(reverse=True)
    top = [row for _, row in rows[:TOP_ROWS[size]]]
    pool = [row for _, row in rows[:REFINE_POOL]]

    words = model.words
    letters = max(1, sum(end - begin for begin, end in spans))

    def objective_of(matrix: Matrix) -> Optional[float]:
        if math.gcd(determinant(matrix) % 26, 26) != 1:
            return None
        plain = multiply_blocks(matrix, values[:usable], 26)
        value = model.quadgram_mean(plain)
        if spans:
            covered = sum(end - begin for begin, end in spans if end <= usable and tuple(plain[begin:end]) in words)
            value += WORD_WEIGHT * covered / letters
        return value

    # 2. Combinaisons de lignes, notées sur le texte entier.
    found: Dict[Tuple[Tuple[int, ...], ...], float] = {}
    if size == 2:
        combos: Sequence[Tuple[Tuple[int, ...], ...]] = list(itertools.permutations(top, 2))
    else:
        combos = _triples_by_bigrams(rows, products, model)
    for combo in combos:
        if time.perf_counter() > deadline:
            break
        value = objective_of([list(r) for r in combo])
        if value is not None:
            found[combo] = value

    # 3. Affinage : sur un texte court, la bonne ligne peut manquer au classement par
    # fréquences. Chaque ligne des meilleures combinaisons est remplacée par la
    # meilleure des REFINE_POOL premières lignes (notée sur le texte entier).
    for combo, value in sorted(found.items(), key=lambda item: item[1], reverse=True)[:REFINE_SEEDS]:
        current, best = list(combo), value
        improved = True
        while improved and time.perf_counter() < deadline:
            improved = False
            for position in range(size):
                for row in pool:
                    if row in current:
                        continue
                    trial = current[:position] + [row] + current[position + 1:]
                    trial_value = objective_of([list(r) for r in trial])
                    if trial_value is not None and trial_value > best + 1e-12:
                        current, best, improved = trial, trial_value, True
        found[tuple(current)] = best

    ranked = sorted(found.items(), key=lambda item: item[1], reverse=True)[:MAX_RESULTS]
    return [(value, [list(r) for r in combo]) for combo, value in ranked]


# ----------------------------------------------------------------------
# Plugin
# ----------------------------------------------------------------------
class HillCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "hill_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        alphabet = str(inputs.get("alphabet") or DEFAULT_ALPHABET)
        if len(set(alphabet)) != len(alphabet) or len(alphabet) < 2:
            return self._error_response("L'alphabet doit contenir au moins 2 caractères, sans doublon.", start)
        raw_key = str(inputs.get("key") or "").strip()
        convention = str(inputs.get("convention", "column") or "column").lower()
        try:
            if mode == "encode":
                if not raw_key:
                    return self._error_response("Le chiffrement demande une clé (ex : HILL ou 3 3 2 5).", start)
                return self._with_key(text, raw_key, alphabet, convention, inputs, encode=True, start=start)
            if mode in {"decode", "detect"}:
                if raw_key:
                    return self._with_key(text, raw_key, alphabet, convention, inputs, encode=False, start=start)
                return self._crack(text, alphabet, inputs, mode, start)
        except ValueError as exc:
            return self._error_response(str(exc), start)
        return self._error_response(f"Mode '{mode}' non pris en charge.", start)

    def _with_key(self, text, raw_key, alphabet, convention, inputs, *, encode: bool, start: float):
        if convention not in {"column", "row", "auto"} or (encode and convention == "auto"):
            raise ValueError("Convention : column ou row (auto seulement pour déchiffrer)")
        key = parse_key(raw_key, alphabet)
        modulus = len(alphabet)
        parsed = _Text(text, alphabet)
        if not parsed.values:
            raise ValueError("Aucune lettre de l'alphabet dans le texte.")
        filler_char = str(inputs.get("filler") or "X")[:1].upper()
        filler = alphabet.index(filler_char) if filler_char in alphabet else 0
        conventions = ["column", "row"] if convention == "auto" else [convention]
        results = []
        for name in conventions:
            oriented = key if name == "column" else transpose(key)
            matrix = oriented if encode else inverse_mod(oriented, modulus)
            if matrix is None:
                det = determinant(key)
                raise ValueError(
                    f"Clé non inversible : déterminant {det} (≡ {det % modulus} mod {modulus}) non premier avec {modulus}."
                )
            values, padding = transform(parsed, matrix, filler)
            output = parsed.render(values)
            metadata = {
                "key_matrix": matrix_text(key, alphabet),
                "determinant": determinant(key) % modulus,
                "convention": name,
                "padding_added": padding,
            }
            if not encode:
                metadata["decryption_matrix"] = matrix_text(matrix, alphabet)
                if padding:
                    metadata["warning"] = (
                        f"Le nombre de lettres n'est pas un multiple de {len(key)} : "
                        f"{padding} lettre(s) de remplissage ajoutée(s) en fin de texte."
                    )
            confidence = 1.0 if encode else self._score_full(output, context=inputs.get("context") or {}, default=0.5)
            results.append(
                self._make_result(
                    output, confidence,
                    {"mode": "encode" if encode else "decode", "key": raw_key, "convention": name},
                    metadata, result_id=f"result_{len(results) + 1}",
                )
            )
        results.sort(key=lambda r: r["confidence"], reverse=True)
        return self._ok_response(results, "Chiffrement de Hill" if encode else "Déchiffrement de Hill", start)

    def _crack(self, text: str, alphabet: str, inputs: Dict[str, Any], mode: str, start: float) -> Dict[str, Any]:
        if alphabet != DEFAULT_ALPHABET:
            raise ValueError("Le cassage sans clé n'est possible qu'avec l'alphabet A-Z.")
        parsed = _Text(text, alphabet)
        size_choice = str(inputs.get("key_size", "auto") or "auto").lower()
        sizes = list(CRACK_SIZES) if size_choice == "auto" else [int(size_choice)]
        if any(size not in CRACK_SIZES for size in sizes):
            raise ValueError("Cassage possible pour des matrices 2×2 ou 3×3.")
        letters = len(parsed.values)
        sizes = [size for size in sizes if letters // size >= MIN_BLOCKS]
        if not sizes:
            raise ValueError(
                f"Texte trop court pour un cassage sans clé ({letters} lettres ; il faut au moins {MIN_BLOCKS} blocs)."
            )
        languages = resolve_languages(inputs.get("language"))
        spans = parsed.word_spans()
        budget = time.perf_counter() + 20.0
        candidates: Dict[str, Tuple[float, float, int, str, Matrix]] = {}
        for size in sizes:
            for lang in languages:
                model = language_model(lang)
                if model is None:
                    continue
                for objective, decryption in crack(parsed.values, spans, size, model, budget):
                    values = multiply_blocks(decryption, parsed.values[: letters - letters % size], 26)
                    values += parsed.values[letters - letters % size:]  # reste hors bloc, inchangé
                    output = parsed.render(values)
                    ranked = objective - KEY_PENALTY * size * size / letters
                    if output not in candidates or ranked > candidates[output][0]:
                        candidates[output] = (ranked, objective, size, lang, decryption)
        if not candidates:
            return self._error_response("Aucune matrice inversible trouvée.", start)
        ranked = sorted(candidates.items(), key=lambda item: item[1][0], reverse=True)
        limit = 1 if mode == "detect" else MAX_RESULTS
        results = []
        for position, (output, (_, objective, size, lang, decryption)) in enumerate(ranked[:limit], 1):
            key = inverse_mod(decryption, 26)
            metadata = {
                "key_size": size,
                "language": lang,
                "convention": "column",
                "key_matrix": matrix_text(key, alphabet),
                "key_matrix_row_convention": matrix_text(transpose(key), alphabet),
                "decryption_matrix": matrix_text(decryption, alphabet),
                "objective": round(objective, 4),
                "letters": letters,
            }
            if letters < 20 * size:
                metadata["warning"] = "Texte court pour cette taille de matrice : vérifiez les autres propositions."
            confidence = self._score_full(output, context=inputs.get("context") or {}, default=fitness_from_logp(objective))
            results.append(
                self._make_result(
                    output, confidence,
                    {"mode": "decode", "key": matrix_text(key, alphabet)["numbers"], "convention": "column"},
                    metadata, result_id=f"result_{position}",
                )
            )
        best_key = results[0]["metadata"]["key_matrix"]
        return self._ok_response(
            results, f"Clé la plus probable : {best_key['letters']} ({best_key['rows']})", start
        )


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return HillCipherPlugin().execute(inputs)
