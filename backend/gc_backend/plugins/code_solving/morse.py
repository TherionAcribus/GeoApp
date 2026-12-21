"""Morse « à séparateurs » des chiffres de l'ACA (Pollux, Morse fractionné, Morbit).

Le texte est écrit avec trois symboles : ``.`` (point), ``-`` (trait) et
``x`` (séparateur) : un ``x`` entre deux lettres, ``xx`` entre deux mots ;
``xxx`` n'existe pas. Exemple : ``LUCK HELPS`` ->
``.-..x..-x-.-.x-.-xx....x.x.-..x.--.x...``.

Table : lettres, chiffres et la ponctuation de l'UIT (annexe 1 de l'ACA).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence, Tuple

from .params import remove_diacritics

MORSE: Dict[str, str] = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.",
    "H": "....", "I": "..", "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.",
    "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.", "S": "...", "T": "-", "U": "..-",
    "V": "...-", "W": ".--", "X": "-..-", "Y": "-.--", "Z": "--..",
    "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-",
    "5": ".....", "6": "-....", "7": "--...", "8": "---..", "9": "----.",
    ".": ".-.-.-", ",": "--..--", "?": "..--..", "'": ".----.", "!": "-.-.--", "/": "-..-.",
    "(": "-.--.", ")": "-.--.-", "&": ".-...", ":": "---...", ";": "-.-.-.", "=": "-...-",
    "+": ".-.-.", "-": "-....-", "_": "..--.-", '"': ".-..-.", "@": ".--.-.",
}
MORSE_TO_CHAR: Dict[str, str] = {code: char for char, code in MORSE.items()}
LETTERS_AND_DIGITS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")

_SYMBOL_VARIANTS = str.maketrans({
    "•": ".", "·": ".", "∙": ".", "*": ".",
    "–": "-", "—": "-", "−": "-", "_": "-",
    "X": "x", "×": "x", "/": "x", "|": "x",
})


def normalize_symbols(text: str) -> str:
    """Points, traits et séparateurs écrits autrement (• – / |) -> ``.``, ``-``, ``x`` ; le reste est retiré."""
    return re.sub(r"[^.\-x]", "", text.translate(_SYMBOL_VARIANTS))


def encode_separated(text: str, punctuation: bool = False) -> Tuple[str, List[str]]:
    """Texte -> symboles ``.-x`` ; renvoie aussi les caractères non encodables (omis)."""
    words: List[str] = []
    skipped: List[str] = []
    for word in remove_diacritics(text).upper().split():
        codes = []
        for char in word:
            if char in LETTERS_AND_DIGITS or (punctuation and char in MORSE):
                codes.append(MORSE[char])
            elif char not in MORSE:
                skipped.append(char)
        if codes:
            words.append("x".join(codes))
    return "xx".join(words), skipped


def decode_separated(symbols: str, unknown: str = "?", letters_only: bool = False) -> Tuple[str, int]:
    """Symboles ``.-x`` -> texte ; renvoie aussi le nombre de codes inconnus.

    ``xx`` (ou plus) sépare les mots ; les ``x`` du début et de la fin
    (bourrage) sont ignorés. ``letters_only`` compte la ponctuation comme
    inconnue (cassage : un signe de ponctuation est rarement voulu).
    """
    invalid = 0
    words = []
    for word in re.split(r"x{2,}", symbols.strip("x")):
        chars = []
        for code in word.split("x"):
            if not code:
                continue
            char = MORSE_TO_CHAR.get(code)
            if char is None or (letters_only and char not in LETTERS_AND_DIGITS):
                invalid += 1
                chars.append(unknown)
            else:
                chars.append(char)
        if chars:
            words.append("".join(chars))
    return " ".join(words), invalid


# ----------------------------------------------------------------------
# Score des textes issus d'un cassage (Pollux, Morse fractionné, Morbit)
# ----------------------------------------------------------------------
WORD_WEIGHT = 1.5  # comme periodic_cracker : part des lettres dans de vrais mots
SHORT_WORDS = frozenset({"A", "I", "Y", "O", "À"})
LONELY_LETTER_PENALTY = 1.0


def score_morse_text(text: str, models: Sequence[Any]) -> float:
    """Score rapide d'un texte décodé du Morse, pour classer des milliers de clés.

    Moyenne des quadrigrammes (meilleure langue) + prime pour les lettres qui
    forment de vrais mots (le Morse donne les séparations entre mots), moins
    une pénalité pour les lettres isolées qui ne sont pas des mots (« D »,
    « T » : signe d'un mauvais découpage). ``models`` : des ``LanguageModel``
    (``quadgram_mean`` et ``segment_vocab``) ; ce module n'importe pas le scoring.
    """
    letters = [ord(ch) - 65 for ch in text if "A" <= ch <= "Z"]
    if len(letters) < 4:
        return -10.0
    words = text.split()
    best = -10.0
    for model in models:
        covered = sum(
            len(word) for word in words
            if (len(word) == 1 and word in SHORT_WORDS) or word.lower() in model.segment_vocab
        )
        best = max(best, model.quadgram_mean(letters) + WORD_WEIGHT * covered / len(letters))
    lonely = sum(1 for word in words if len(word) == 1 and word not in SHORT_WORDS)
    return best - LONELY_LETTER_PENALTY * lonely / max(1, len(words))


def word_coverage(text: str, models: Sequence[Any]) -> float:
    """Part des lettres dans de vrais mots (meilleure langue)."""
    words = [word for word in text.split() if word.isalpha()]
    total = sum(len(word) for word in words)
    if not total:
        return 0.0
    return max(
        sum(len(w) for w in words if (len(w) == 1 and w in SHORT_WORDS) or w.lower() in model.segment_vocab) / total
        for model in models
    )


__all__ = [
    "LETTERS_AND_DIGITS",
    "MORSE",
    "MORSE_TO_CHAR",
    "decode_separated",
    "encode_separated",
    "normalize_symbols",
    "score_morse_text",
    "word_coverage",
]
