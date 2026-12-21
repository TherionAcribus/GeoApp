"""Tests du plugin nicodemus_cipher : exemple de l'ACA, blocs, cassage."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

NicodemusCipherPlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)


def _run(**inputs):
    return NicodemusCipherPlugin().execute(inputs)


def test_aca_example():
    result = _run(text="the early bird gets the worm", mode="encode", keyword="CAT")
    assert result["results"][0]["text_output"] == "HAYRE VGNKI XKUWM TWMUG TAH"
    assert _run(text="HAYRE VGNKI XKUWM TWMUG TAH.", keyword="CAT")["results"][0]["text_output"] == "THEEARLYBIRDGETSTHEWORM"


@pytest.mark.parametrize("key, depth", [("FOREST", 5), ("ABBA", 5), ("ZEBRAS", 3), ("KEY", 1)])
def test_round_trip(key, depth):
    text = "LACACHESETROUVEAUPIEDDUGRANDCHENEPRESDELAFONTAINE"
    encoded = _run(text=text, mode="encode", keyword=key, depth=depth)["results"][0]["text_output"]
    assert _run(text=encoded, keyword=key, depth=depth)["results"][0]["text_output"] == text


@pytest.mark.parametrize("plain, key", [
    ("THEHIDDENCACHEISLOCATEDUNDERTHEOLDOAKTREENEARTHERIVERBANKLOOKFORASMALLGREENBOXBEHINDTHELARGESTONES", "FOREST"),
    ("LACACHESETROUVEAUPIEDDUGRANDCHENEPRESDELAFONTAINEDUVILLAGECHERCHEZUNEPETITEBOITEVERTESOUSLESPIERRES", "QWERTZ"),
])
def test_crack(plain, key):
    shifts, order = M.key_parts(key)
    cipher = M.S.from_values(M.encrypt(M.S.to_values(plain), shifts, order))
    result = _run(text=cipher)
    assert result["results"][0]["text_output"] == plain
    assert result["results"][0]["parameters"]["keyword"] == key
