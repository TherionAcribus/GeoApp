"""Tests du plugin homophonic_cipher : exemple de l'ACA, homophones, cassage."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

HomophonicCipherPlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)

ACA_CIPHER = "16 26 11 99 69 46 33 03 88 79 54 83 12 06 38 94 67 24 04 00 27 89."


def _run(**inputs):
    return HomophonicCipherPlugin().execute(inputs)


def test_aca_example():
    assert _run(text=ACA_CIPHER, keyword="GOLF")["results"][0]["text_output"] == "WORDDIVISIONSMAYBEKEPT"


def test_four_homophones_per_letter():
    """Sous E (clé GOLF) : 24, 42, 70 et 00."""
    assert _run(text="EEEEE", mode="encode", keyword="GOLF")["results"][0]["text_output"] == "24 42 70 00 24"


@pytest.mark.parametrize("key", ["GOLF", "ZAZA", "JOKE"])
def test_round_trip(key):
    encoded = _run(text="Rendez-vous au pont nord", mode="encode", keyword=key)["results"][0]["text_output"]
    assert _run(text=encoded, keyword=key)["results"][0]["text_output"] == "RENDEZVOUSAUPONTNORD"


def test_odd_digit_count_is_an_error():
    assert _run(text="123")["status"] == "error"
    assert _run(text="16 26", keyword="GOL")["status"] == "error"


@pytest.mark.parametrize("plain, key", [
    ("The hidden cache is located under the old oak tree near the river bank, look for a small green box", "QZXW"),
    ("La cache se trouve au pied du grand chene pres de la fontaine du village", "VERT"),
])
def test_crack(plain, key):
    cipher = _run(text=plain, mode="encode", keyword=key)["results"][0]["text_output"]
    result = _run(text=cipher)
    assert result["results"][0]["text_output"] == M.S.letters_only(plain).replace("J", "I")
    assert result["results"][0]["parameters"]["keyword"] == key


def test_crack_aca_example():
    assert _run(text=ACA_CIPHER)["results"][0]["parameters"]["keyword"] == "GOLF"
