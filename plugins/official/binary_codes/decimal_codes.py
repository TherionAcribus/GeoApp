"""Codes décimaux binaires : chaque chiffre 0-9 est écrit avec 4 à 10 bits.

Tables comparées à la page « BCD » de kryptografie.de (ordre et écriture des
bits identiques), avec deux corrections :

- la page appelle « Exzess-3 / Stibitz » un code pondéré 8 4 -2 -1 ; on garde
  ce code sous son nom (``8421neg``) et on ajoute le vrai excédent-3
  (chiffre + 3, code de Stibitz) ;
- la page donne pour le 5 3 1 1 la même table que pour le 5 4 2 1 ; on
  utilise une table 5 3 1 1 dont chaque mot a bien la somme de ses poids.

Les codes pondérés se décodent aussi par la somme des poids : une autre
écriture valide (5421 : ``0101`` ou ``1000`` pour 5) est acceptée et signalée.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class DecimalCode:
    key: str
    label: str
    table: Tuple[str, ...]  # mots des chiffres 0 à 9
    weights: Optional[Tuple[int, ...]] = None  # code pondéré : décodage par la somme
    error_detecting: bool = False  # mots de poids fixe : une erreur d'un bit se voit
    note: str = ""

    @property
    def width(self) -> int:
        return len(self.table[0])

    def decode_word(self, word: str) -> Tuple[Optional[int], bool]:
        """(chiffre, écriture canonique ?) ; (None, False) si le mot est invalide."""
        if word in self.table:
            return self.table.index(word), True
        if self.weights and not self.error_detecting:
            value = sum(w for w, bit in zip(self.weights, word) if bit == "1")
            if 0 <= value <= 9:
                return value, False
        return None, False


def _plain(width: int, offset: int = 0) -> Tuple[str, ...]:
    return tuple(f"{d + offset:0{width}b}" for d in range(10))


CODES: Dict[str, DecimalCode] = {code.key: code for code in (
    DecimalCode("8421", "BCD 8-4-2-1 (binaire naturel)", _plain(4), (8, 4, 2, 1)),
    DecimalCode("excess3", "Excédent-3 / code de Stibitz (chiffre + 3)", _plain(4, 3)),
    DecimalCode("aiken", "Aiken 2-4-2-1",
                ("0000", "0001", "0010", "0011", "0100", "1011", "1100", "1101", "1110", "1111"), (2, 4, 2, 1)),
    DecimalCode("gray", "Gray à 4 bits",
                ("0000", "0001", "0011", "0010", "0110", "0111", "0101", "0100", "1100", "1101")),
    DecimalCode("5421", "5-4-2-1",
                ("0000", "0001", "0010", "0011", "0100", "1000", "1001", "1010", "1011", "1100"), (5, 4, 2, 1)),
    DecimalCode("7421", "7-4-2-1",
                ("0000", "0001", "0010", "0011", "0100", "0101", "0110", "1000", "1001", "1010"), (7, 4, 2, 1)),
    DecimalCode("5311", "5-3-1-1",
                ("0000", "0001", "0011", "0100", "0101", "1000", "1001", "1011", "1100", "1101"), (5, 3, 1, 1)),
    DecimalCode("8421neg", "8-4-(-2)-(-1)",
                ("0000", "0111", "0110", "0101", "0100", "1011", "1010", "1001", "1000", "1111"), (8, 4, -2, -1),
                note="appelé « Exzess-3 / Stibitz » sur kryptografie.de"),
    DecimalCode("johnson", "Johnson / Libaw-Craig (5 bits)",
                ("00000", "00001", "00011", "00111", "01111", "11111", "11110", "11100", "11000", "10000"),
                error_detecting=True),
    DecimalCode("2of5", "2 parmi 5 (7-4-2-1-0, Deutsche Bundespost, POSTNET)",
                ("11000", "00011", "00101", "00110", "01001", "01010", "01100", "10001", "10010", "10100"),
                error_detecting=True),
    DecimalCode("2of5_itf", "2 parmi 5 (1-2-4-7-parité, ITF)",
                ("00110", "10001", "01001", "11000", "00101", "10100", "01100", "00011", "10010", "01010"),
                error_detecting=True),
    DecimalCode("rand409", "Biquinaire 1-3-5-7-x (Remington Rand 409)",
                ("00000", "10000", "10001", "01000", "01001", "00100", "00101", "00010", "00011", "00001")),
    DecimalCode("biquinary", "Biquinaire 5-0-4-3-2-1-0",
                ("0100001", "0100010", "0100100", "0101000", "0110000", "1000001", "1000010", "1000100",
                 "1001000", "1010000"), error_detecting=True),
    DecimalCode("ibm650", "Biquinaire 0-5-0-1-2-3-4 (IBM 650)",
                ("1010000", "1001000", "1000100", "1000010", "1000001", "0110000", "0101000", "0100100",
                 "0100010", "0100001"), error_detecting=True),
    DecimalCode("unary", "Code de somme (unaire, 9 bits)",
                tuple("0" * (9 - d) + "1" * d for d in range(10)), error_detecting=True),
    DecimalCode("onehot", "1 parmi 10 (one-hot)",
                tuple("".join("1" if i == d else "0" for i in range(9, -1, -1)) for d in range(10)),
                error_detecting=True),
)}


def split_words(text: str, width: int) -> Optional[List[str]]:
    """Groupes de ``width`` bits : séparés par des blancs ou à la suite ; None si impossible."""
    groups = [g for g in re.split(r"[^01]+", text) if g]
    if not groups:
        return None
    if all(len(g) == width for g in groups):
        return groups
    joined = "".join(groups)
    if len(joined) % width:
        return None
    return [joined[i:i + width] for i in range(0, len(joined), width)]


def decode(code: DecimalCode, text: str) -> Optional[Tuple[str, int, int]]:
    """(chiffres, mots invalides, mots non canoniques) ou None si le découpage échoue."""
    words = split_words(text, code.width)
    if words is None:
        return None
    digits, invalid, alternate = [], 0, 0
    for word in words:
        value, canonical = code.decode_word(word)
        if value is None:
            digits.append("?")
            invalid += 1
        else:
            digits.append(str(value))
            alternate += 0 if canonical else 1
    return "".join(digits), invalid, alternate


def encode(code: DecimalCode, digits: str) -> str:
    cleaned = re.sub(r"\D", "", digits)
    if not cleaned:
        raise ValueError("Aucun chiffre à encoder.")
    return " ".join(code.table[int(d)] for d in cleaned)


__all__ = ["CODES", "DecimalCode", "decode", "encode", "split_words"]
