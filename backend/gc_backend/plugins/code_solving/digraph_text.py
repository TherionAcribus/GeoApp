"""Texte traité par paires de lettres (Four-square, Two-square…) : les lettres
du carré sont extraites, transformées par paires, puis remises à leur place ;
espaces, ponctuation et casse restent en place, la lettre de remplissage
éventuelle est ajoutée en fin de texte.
"""

from __future__ import annotations

from typing import Callable, List, Tuple

from .params import remove_diacritics
from .polybius_square import normalize_letter


class DigraphText:
    def __init__(self, text: str, mode: str) -> None:
        self.source = remove_diacritics(text)
        self.letters: List[str] = []
        self.slots: List[Tuple[int, bool]] = []  # (position, minuscule)
        self.dropped = 0  # lettres absentes du carré (Q en mode Q_OMITTED)
        for position, ch in enumerate(self.source):
            letter = normalize_letter(ch, mode)
            if letter:
                self.letters.append(letter)
                self.slots.append((position, ch.islower()))
            elif ch.isalpha():
                self.dropped += 1

    def transform(self, pair_function: Callable[[str, str], Tuple[str, str]], filler: str) -> Tuple[str, int]:
        """(texte transformé, nombre de lettres de remplissage ajoutées)."""
        letters = list(self.letters)
        padding = len(letters) % 2
        if padding:
            letters.append(filler)
        out: List[str] = []
        for i in range(0, len(letters), 2):
            out.extend(pair_function(letters[i], letters[i + 1]))
        chars = list(self.source)
        kept = {position for position, _ in self.slots}
        # Lettres absentes du carré (Q en mode Q_OMITTED) : retirées du résultat.
        dropped_positions = {position for position, ch in enumerate(self.source) if ch.isalpha() and position not in kept}
        for (position, lower), letter in zip(self.slots, out):
            chars[position] = letter.lower() if lower else letter
        text = "".join(ch for position, ch in enumerate(chars) if position not in dropped_positions)
        return text + "".join(out[len(self.slots):]), padding


__all__ = ["DigraphText"]
