"""Tests du plugin ragbaby_cipher : exemple de l'ACA, alphabets, cassage."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

RagbabyCipherPlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)


def _run(**inputs):
    return RagbabyCipherPlugin().execute(inputs)


def test_aca_example():
    assert M.alphabet("GROSBEAK", "24") == "GROSBEAKCDFHILMNPQTUVWYZ"
    assert _run(text="Word divisions are kept.", mode="encode", keyword="GROSBEAK")["results"][0]["text_output"] == \
        "YBBL HNGQDUFGL DEF HFYR."
    assert _run(text="YBBL HNGQDUFGL DEF HFYR.", keyword="GROSBEAK")["results"][0]["text_output"] == "WORD DIVISIONS ARE KEPT."


def test_hyphenated_word_counts_once():
    """« two=square » : une seule numérotation, le signe n'avance pas le compteur (fiche ACA)."""
    ranks = [r for _i, _c, r in M.positions("ONE TWO=SQUARE", "24")]
    assert ranks == [1, 2, 3, 2, 3, 4, 5, 6, 7, 8, 9, 10]


def test_j_and_x_are_merged_in_24_letters():
    encoded = _run(text="JINX", mode="encode", keyword="GROSBEAK")["results"][0]["text_output"]
    assert _run(text=encoded, keyword="GROSBEAK")["results"][0]["text_output"] == "IINW"


@pytest.mark.parametrize("size", ["26", "36"])
def test_round_trip_other_alphabets(size):
    text = "MEET AT 9 AM, NEAR THE OLD-MILL"
    encoded = _run(text=text, mode="encode", keyword="SECRET", alphabet=size)["results"][0]["text_output"]
    decoded = _run(text=encoded, keyword="SECRET", alphabet=size)["results"][0]["text_output"]
    assert decoded == text


def test_keyword_recovered_from_rotated_alphabet():
    ka = M.alphabet("NIGHTFALL", "24")
    assert M.keyword_of(ka[7:] + ka[:7], "24") == "NIGHTFAL"


def test_crack(monkeypatch):
    monkeypatch.setattr(M, "CRACK_BUDGET_SECONDS", 5.0)
    plain = ("The hidden cache is located under the old oak tree near the river bank, look for a small green box "
             "behind the large stones at the water's edge").upper()
    cipher = M.transform(plain, M.alphabet("NIGHTFALL", "24"), "24", 1)
    result = _run(text=cipher)
    assert result["status"] == "ok"
    assert result["results"][0]["text_output"] == plain.replace("X", "W")
