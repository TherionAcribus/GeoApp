"""Carrés de Polybe 5×5 à clé, pour les chiffres de Delastelle (Four-square,
Two-square) : alphabet de 25 lettres, clé écrite d'abord (sans doublon), puis
le reste de l'alphabet dans l'ordre, ligne par ligne.

Deux façons de ramener 26 lettres à 25 :

- ``I=J`` : J est remplacé par I (habitude française, dCode) ;
- ``Q_OMITTED`` : Q est supprimé (exemples de Wikipédia).
"""

from __future__ import annotations

import string
from typing import Dict, List, Tuple

from .params import remove_diacritics

ALPHABET_MODES = ("I=J", "Q_OMITTED")


def square_alphabet(mode: str) -> str:
    if mode == "I=J":
        return string.ascii_uppercase.replace("J", "")
    if mode == "Q_OMITTED":
        return string.ascii_uppercase.replace("Q", "")
    raise ValueError(f"Alphabet inconnu : {mode} (choix : {', '.join(ALPHABET_MODES)})")


def normalize_letter(ch: str, mode: str) -> str:
    """Lettre majuscule du carré, ou "" si elle n'y figure pas (Q en mode Q_OMITTED)."""
    letter = remove_diacritics(ch).upper()
    if len(letter) != 1 or not ("A" <= letter <= "Z"):
        return ""
    if mode == "I=J" and letter == "J":
        return "I"
    if mode == "Q_OMITTED" and letter == "Q":
        return ""
    return letter


class KeyedSquare:
    """Carré 5×5 : ``letters`` lu ligne par ligne, et la position de chaque lettre."""

    def __init__(self, key: str = "", mode: str = "I=J") -> None:
        alphabet = square_alphabet(mode)
        seen: List[str] = []
        for ch in key:
            letter = normalize_letter(ch, mode)
            if letter and letter not in seen:
                seen.append(letter)
        self.letters = "".join(seen) + "".join(ch for ch in alphabet if ch not in seen)
        self.position: Dict[str, Tuple[int, int]] = {ch: divmod(i, 5) for i, ch in enumerate(self.letters)}

    def at(self, row: int, column: int) -> str:
        return self.letters[row * 5 + column]

    def rows(self) -> List[str]:
        return [self.letters[i:i + 5] for i in range(0, 25, 5)]


__all__ = ["ALPHABET_MODES", "KeyedSquare", "normalize_letter", "square_alphabet"]
