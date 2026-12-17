"""Numérations positionnelles à chiffres composés (maya en base 20, babylonienne en base 60).

Outils communs aux plugins ``maya_numerals`` et ``babylonian_numerals`` :

- conversions entre valeur et chiffres d'une base ;
- lecture de la notation moderne des chiffres séparés (« 12.0.5 », « 1;24,51,10 ») ;
- remplacement des nombres décimaux d'un texte par leur écriture dans la numération
  (encodage « sur place » : « N 48° 51.123 » garde ses lettres et sa ponctuation) ;
- lecture alphabétique A = 1 d'une liste de nombres.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Callable, List, Optional, Sequence

_INTEGER_RE = re.compile(r"\d+")


def to_digits(value: int, base: int) -> List[int]:
    """Chiffres de ``value`` en base ``base``, du plus fort au plus faible (0 -> [0])."""
    if value < 0:
        raise ValueError("Nombre négatif : seuls les entiers positifs s'écrivent ainsi.")
    digits = []
    while True:
        value, digit = divmod(value, base)
        digits.append(digit)
        if not value:
            break
    return digits[::-1]


def from_digits(digits: Sequence[int], base: int) -> int:
    value = 0
    for digit in digits:
        value = value * base + digit
    return value


def fraction_value(fraction_digits: Sequence[int], base: int) -> Fraction:
    value = Fraction(0)
    for position, digit in enumerate(fraction_digits, 1):
        value += Fraction(digit, base ** position)
    return value


def format_fraction(value: Fraction, decimals: int = 10) -> str:
    """Valeur décimale lisible : exacte si elle tombe juste, sinon arrondie à ``decimals`` chiffres."""
    if value.denominator == 1:
        return str(value.numerator)
    scaled = round(value * 10 ** decimals)
    integer, rest = divmod(scaled, 10 ** decimals)
    text = f"{integer}.{rest:0{decimals}d}".rstrip("0")
    exact = Fraction(scaled, 10 ** decimals) == value
    return text if exact else text + "…"


@dataclass
class PlaceNumber:
    """Un nombre écrit en chiffres de position : partie entière et partie fractionnaire."""

    places: List[int]
    fraction: List[int] = field(default_factory=list)
    source: str = ""

    def integer(self, base: int) -> int:
        return from_digits(self.places, base)

    def value(self, base: int) -> Fraction:
        return Fraction(self.integer(base)) + fraction_value(self.fraction, base)


def parse_separated_digits(text: str, base: int, point: str = ";",
                           separators: str = ".,:") -> Optional[List[PlaceNumber]]:
    """Notation moderne : chiffres décimaux séparés (« 12.0.5 », « 1;24,51,10 »).

    Les nombres sont séparés par des blancs ou « / ». Chaque chiffre doit être inférieur à la
    base, et un nombre au moins doit avoir plusieurs chiffres : « 8 5 12 » est du décimal
    ordinaire, mais « 48 2,3 » est bien de la notation de position. Renvoie ``None`` si le texte
    n'est pas entièrement dans cette notation.
    """
    groups = [group for group in re.split(r"[\s/]+", text.strip()) if group]
    if not groups:
        return None
    sep = re.escape(separators)
    pattern = re.compile(rf"\d{{1,3}}(?:[{sep}]\d{{1,3}})*(?:{re.escape(point)}\d{{1,3}}(?:[{sep}]\d{{1,3}})*)?")
    numbers = []
    for group in groups:
        if not pattern.fullmatch(group):
            return None
        whole, _, fractional = group.partition(point)
        places = [int(part) for part in re.split(rf"[{sep}]", whole)]
        fraction = [int(part) for part in re.split(rf"[{sep}]", fractional)] if fractional else []
        if any(digit >= base for digit in places + fraction):
            return None
        numbers.append(PlaceNumber(places, fraction, group))
    if all(len(n.places) + len(n.fraction) < 2 for n in numbers):
        return None
    return numbers


def replace_numbers(text: str, render: Callable[[int], str]) -> str:
    """Remplace chaque entier décimal du texte par ``render(valeur)``."""
    return _INTEGER_RE.sub(lambda match: render(int(match.group(0))), text)


def letters_reading(values: Sequence[int]) -> Optional[str]:
    """Lecture A = 1 … Z = 26, si tous les nombres (au moins deux) sont dans cet intervalle."""
    if len(values) < 2 or not all(1 <= value <= 26 for value in values):
        return None
    return "".join(chr(ord("A") + value - 1) for value in values)
