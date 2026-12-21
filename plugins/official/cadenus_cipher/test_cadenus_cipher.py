"""Tests du plugin cadenus_cipher : exemple de l'ACA, rotations, cassage."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

CadenusCipherPlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)

ACA_PLAIN = M.S.letters_only("A severe limitation on the usefulness of the Cadenus is that every message must be a "
                             "multiple of twenty-five letters long.")
ACA_CIPHER = ("SYSTR ETOMT ATTLU SOATL EEESF IYHEA SDFNM SCHBH NEUVS NPMTO FAREN USEIE EIELT ARLME NTIEE "
              "TOGEV ESITF AISLT NGEEU VOWUL")
FRENCH = M.S.letters_only("La cache se trouve au pied du grand chene pres de la fontaine du village. Cherchez une "
                          "petite boite verte sous les pierres du muret, pres du banc en bois, a cote de l eglise.")


def _run(**inputs):
    return CadenusCipherPlugin().execute(inputs)


def test_aca_example():
    assert _run(text=ACA_PLAIN, mode="encode", keyword="EASY")["results"][0]["text_output"] == ACA_CIPHER
    assert _run(text=ACA_CIPHER, keyword="EASY")["results"][0]["text_output"] == ACA_PLAIN


def test_side_alphabet():
    assert M.rotation("A") == 0 and M.rotation("Z") == 1 and M.rotation("E") == 21
    assert M.rotation("V") == M.rotation("W") == 4


def test_length_must_be_a_multiple_of_25():
    assert _run(text="ABCDEFGHIJ")["status"] == "error"
    assert _run(text=ACA_CIPHER, keyword="EASYX")["status"] == "error"


def test_encode_pads_with_x():
    result = _run(text=FRENCH[:120], mode="encode", keyword="CACHE")
    assert len(M.S.letters_only(result["results"][0]["text_output"])) == 125


def test_crack_aca_example():
    result = _run(text=ACA_CIPHER)
    assert result["results"][0]["text_output"] == ACA_PLAIN
    assert result["results"][0]["parameters"]["keyword"] == "EASY"


@pytest.mark.parametrize("key", ["QUIRK", "BRAVO", "CHAT"])
def test_crack(key):
    plain = (FRENCH + "X" * 50)[:25 * len(key)]
    result = _run(text=M.encrypt(plain, key))
    assert result["results"][0]["text_output"] == plain
