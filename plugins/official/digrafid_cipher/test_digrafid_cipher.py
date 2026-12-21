"""Tests du plugin digrafid_cipher : exemples de l'ACA (périodes 3 et 4), recherche de la période."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

DigrafidCipherPlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)

KEYS = {"horizontal_key": "KEYWORD", "vertical_key": "VERTICAL"}


def _run(**inputs):
    return DigrafidCipherPlugin().execute({**KEYS, **inputs})


def test_aca_tableau():
    h, v = M.alphabets("KEYWORD", "VERTICAL")
    assert M.to_digits("T", "H", h, v) == (4, 8, 4)
    assert M.to_digits("I", "S", h, v) == (5, 6, 3)
    assert M.from_digits(4, 5, 5, h, v) == "HJ"


@pytest.mark.parametrize("period, cipher", [(3, "HJMXWS WJADWG FCSPYI"), (4, "HJTKVHYU FFWDSQYP RI")])
def test_aca_examples(period, cipher):
    assert _run(text="This is the forest pri", mode="encode", period=period)["results"][0]["text_output"] == cipher
    assert _run(text=cipher + ".", period=period)["results"][0]["text_output"] == "THISISTHEFORESTPRI"


def test_period_search():
    plain = "THEHIDDENCACHEISLOCATEDUNDERTHEOLDOAKTREENEARTHERIVERBANKLOOKFORASMALLGREENBOX"
    cipher = _run(text=plain, mode="encode", period=7)["results"][0]["text_output"]
    result = _run(text=cipher)
    assert result["results"][0]["text_output"] == plain
    assert result["results"][0]["parameters"]["period"] == 7


def test_odd_plaintext_is_padded():
    cipher = _run(text="ABC", mode="encode", period=2)["results"][0]["text_output"]
    assert _run(text=cipher, period=2)["results"][0]["text_output"] == "ABCX"


def test_keys_are_required():
    assert DigrafidCipherPlugin().execute({"text": "HJMXWS"})["status"] == "error"
