"""Alphabets à mot-clé (« keyed alphabets ») des chiffres classiques.

Le mot-clé, sans ses lettres répétées, puis les autres lettres dans l'ordre
alphabétique : ``SPRINGFEVER`` -> ``SPRINGFEVABCDHJKLMOQTUWXYZ`` (plan K1 de
l'ACA). Les lettres hors de l'alphabet sont ignorées.
"""

from __future__ import annotations

import string

from .params import remove_diacritics

ALPHABET = string.ascii_uppercase


def keyword_alphabet(keyword: str, alphabet: str = ALPHABET) -> str:
    seen = []
    for char in remove_diacritics(str(keyword or "")).upper() + alphabet:
        if char in alphabet and char not in seen:
            seen.append(char)
    return "".join(seen)


def is_permutation(candidate: str, alphabet: str = ALPHABET) -> bool:
    return len(candidate) == len(alphabet) and set(candidate) == set(alphabet)


__all__ = ["ALPHABET", "is_permutation", "keyword_alphabet"]
