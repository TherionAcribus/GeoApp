"""Décimales de π, e, φ (nombre d'or), √2 et √3, calculées à la demande.

Les chiffres sont calculés en arithmétique entière exacte (séries par
« binary splitting »), la division finale et les racines passent par le
module ``decimal`` (libmpdec, rapide sur les grands nombres). On calcule
avec une marge de 10 chiffres puis on tronque, et chaque précision est
mise en cache pour le processus : 100 000 décimales de π prennent ~1 s la
première fois, puis plus rien.

La précision demandée est arrondie au palier supérieur (1 000, 10 000,
100 000) pour que des requêtes voisines réutilisent le même calcul.

Convention : la position 1 est le premier chiffre après la virgule
(π = 3,1415… : position 1 = 1, position 2 = 4).
"""

from __future__ import annotations

import decimal
import math
from functools import lru_cache
from typing import Callable, Dict, Tuple

MAX_DECIMALS = 100_000  # π au million prendrait ~85 s en Python pur
_GUARD = 10
_TIERS = (1_000, 10_000, MAX_DECIMALS)


def _context(precision: int) -> decimal.Context:
    return decimal.Context(prec=precision, Emax=decimal.MAX_EMAX, Emin=decimal.MIN_EMIN)


def _pi(decimals: int) -> decimal.Decimal:
    """Formule de Chudnovsky (~14 chiffres par terme)."""
    c3_over_24 = 640320 ** 3 // 24

    def split(a: int, b: int) -> Tuple[int, int, int]:
        if b - a == 1:
            if a == 0:
                p = q = 1
            else:
                p = (6 * a - 5) * (2 * a - 1) * (6 * a - 1)
                q = a * a * a * c3_over_24
            t = p * (13591409 + 545140134 * a)
            return p, q, -t if a & 1 else t
        middle = (a + b) // 2
        p1, q1, t1 = split(a, middle)
        p2, q2, t2 = split(middle, b)
        return p1 * p2, q1 * q2, t1 * q2 + p1 * t2

    _, q, t = split(0, decimals // 14 + 2)
    ctx = _context(decimals + _GUARD)
    root = ctx.sqrt(ctx.create_decimal(10005))
    return ctx.divide(ctx.multiply(ctx.multiply(ctx.create_decimal(q), 426880), root), ctx.create_decimal(t))


def _e(decimals: int) -> decimal.Decimal:
    """e = somme des 1/k!, termes regroupés par « binary splitting »."""
    wanted = decimals + _GUARD
    terms = 2
    while math.lgamma(terms + 1) / math.log(10) < wanted:
        terms *= 2
    low, high = terms // 2, terms
    while low < high:  # plus petit N tel que N! > 10^wanted
        middle = (low + high) // 2
        if math.lgamma(middle + 1) / math.log(10) >= wanted:
            high = middle
        else:
            low = middle + 1

    def split(a: int, b: int) -> Tuple[int, int]:
        # somme pour k de a+1 à b de a!/k! = p/q
        if b - a == 1:
            return 1, b
        middle = (a + b) // 2
        p1, q1 = split(a, middle)
        p2, q2 = split(middle, b)
        return p1 * q2 + p2, q1 * q2

    p, q = split(0, low)
    ctx = _context(wanted)
    return ctx.add(1, ctx.divide(ctx.create_decimal(p), ctx.create_decimal(q)))


def _sqrt(value: int) -> Callable[[int], decimal.Decimal]:
    return lambda decimals: _context(decimals + _GUARD).sqrt(decimal.Decimal(value))


def _phi(decimals: int) -> decimal.Decimal:
    ctx = _context(decimals + _GUARD)
    return ctx.divide(ctx.add(1, ctx.sqrt(decimal.Decimal(5))), 2)


# clé -> (nom affiché, symbole, calcul)
CONSTANTS: Dict[str, Tuple[str, str, Callable[[int], decimal.Decimal]]] = {
    "pi": ("Pi", "π", _pi),
    "e": ("e (nombre d'Euler)", "e", _e),
    "phi": ("Nombre d'or", "φ", _phi),
    "sqrt2": ("Racine de 2", "√2", _sqrt(2)),
    "sqrt3": ("Racine de 3", "√3", _sqrt(3)),
}


@lru_cache(maxsize=None)
def _digits_at_tier(constant: str, tier: int) -> Tuple[str, str]:
    value = CONSTANTS[constant][2](tier)
    integer, _, fraction = format(value, "f").partition(".")
    return integer, fraction[:tier]


def decimals(constant: str, count: int) -> str:
    """Les ``count`` premières décimales de ``constant`` (au plus ``MAX_DECIMALS``)."""
    if constant not in CONSTANTS:
        raise ValueError(f"Constante inconnue : {constant}")
    count = max(1, min(int(count), MAX_DECIMALS))
    tier = next(t for t in _TIERS if t >= count)
    return _digits_at_tier(constant, tier)[1][:count]


def integer_part(constant: str) -> str:
    return _digits_at_tier(constant, _TIERS[0])[0]
