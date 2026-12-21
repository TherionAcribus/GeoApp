"""Tests du module partagé des cassages ACA (aca_search)."""

import random
import time

from gc_backend.plugins.code_solving import aca_search as S


def test_column_order_keeps_ties_left_to_right():
    assert S.column_order("CAT") == [1, 0, 2]
    assert S.column_order("ABBA") == [0, 3, 1, 2]


def test_numeric_key():
    assert S.numeric_key("213") == [1, 0, 2]
    assert S.numeric_key("10 2 3") == [2, 0, 1]
    assert S.numeric_key("CAT") == [1, 0, 2]
    assert S.numeric_key("") is None


def test_climb_permutation_sorts():
    target = list(range(8))

    def evaluate(state):
        return -sum(abs(a - b) for a, b in zip(state, target))

    found = S.search_permutations(evaluate, 8, time.time() + 2, random.Random(0), keep=1)
    assert list(found[0][1]) == target


def test_scorer_prefers_real_text_and_segmented_reading():
    scorer = S.Scorer(["en"])
    assert scorer(S.to_values("THEHIDDENCACHEISHERE")) > scorer(S.to_values("XQZJKVWPQZXKJVQWZXJQ"))
    assert scorer.final("CIVILWARFIELDCIPHER") > scorer.final("IVILWARFIELDCIPHERC")
