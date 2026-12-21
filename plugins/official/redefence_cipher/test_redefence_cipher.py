"""Tests du plugin redefence_cipher : exemple de l'ACA, allers-retours, cassage."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

RedefenceCipherPlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)

ACA_PLAIN = "CIVILWARFIELDCIPHER"
ACA_CIPHER = "IIWRILCPECLFDHVAEIR"


def _run(**inputs):
    return RedefenceCipherPlugin().execute(inputs)


@pytest.mark.parametrize("key, offset", [("213", 0), ("312", 2)])
def test_aca_example(key, offset):
    """« 213 0 » équivaut à « 312 2 » (fiche ACA)."""
    assert M.encrypt(ACA_PLAIN, M.S.numeric_key(key), offset) == ACA_CIPHER
    result = _run(text="IIWRI LCPEC LFDHV AEIR.", key=key, offset=offset)
    assert result["results"][0]["text_output"] == ACA_PLAIN


def test_plain_rail_fence_is_key_123_offset_0():
    assert M.encrypt("WEAREDISCOVEREDFLEEATONCE", [0, 1, 2], 0) == "WECRLTEERDSOEEFEAOCAIVDEN"


@pytest.mark.parametrize("key, offset", [("24315", 2), ("4132", 5), ("21", 1), ("1234567", 0)])
def test_round_trip(key, offset):
    text = "LACACHESETROUVEAUPIEDDUGRANDCHENE"
    encoded = _run(text=text, mode="encode", key=key, offset=offset)["results"][0]["text_output"]
    assert _run(text=encoded, key=key, offset=offset)["results"][0]["text_output"] == text


@pytest.mark.parametrize("plain, key, offset", [
    ("THESECRETMESSAGEISHIDDENINTHEOLDOAKTREENEARTHERIVERBANKLOOKFORTHEREDBOX", "24315", 2),
    ("LACACHESETROUVEAUPIEDDUGRANDCHENEPRESDELAFONTAINEDUVILLAGE", "3142", 3),
    (ACA_PLAIN, "213", 0),
])
def test_crack(plain, key, offset):
    cipher = M.encrypt(plain, M.S.numeric_key(key), offset)
    result = _run(text=cipher)
    assert result["status"] == "ok"
    assert result["results"][0]["text_output"] == plain


def test_encode_needs_a_key():
    assert _run(text="HELLO", mode="encode")["status"] == "error"
