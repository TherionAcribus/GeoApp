"""Tests du plugin portax_cipher : réglette de l'ACA, exemple, cassage."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

PortaxCipherPlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)


def _run(**inputs):
    return PortaxCipherPlugin().execute(inputs)


def _pair(top, bottom, key):
    return M.S.from_values(M.TABLES[M.setting_of(key)][ord(top) - 65][ord(bottom) - 65])


@pytest.mark.parametrize("top, bottom, key, expected", [
    ("I", "N", "U", "JL"), ("N", "O", "U", "UA"), ("N", "A", "U", "DB"),  # réglette U/V de la fiche
    ("T", "A", "E", "NM"), ("B", "G", "E", "QH"),  # réglette E/F
])
def test_aca_slide(top, bottom, key, expected):
    assert _pair(top, bottom, key) == expected


def test_aca_example():
    result = _run(text="the early bird gets the worm", mode="encode", keyword="EASY")
    assert result["results"][0]["text_output"] == "NIJAM PBGQC WKHQJ EUIKY MPAT"
    assert _run(text="NIJAM PBGQC WKHQJ EUIKY MPAT.", keyword="EASY")["results"][0]["text_output"] == "THEEARLYBIRDGETSTHEWORMX"


def test_cipher_is_an_involution():
    for setting in range(13):
        for x in range(26):
            for y in range(26):
                a, b = M.TABLES[setting][x][y]
                assert M.TABLES[setting][a][b] == (x, y)


def test_last_block_split_in_two_equal_rows():
    """Période 7 : « shallbe / uplifte » puis « dneve / rmore » (fiche ACA)."""
    pairs = M.layout(24, 7)
    assert pairs[7:] == [(14, 19, 0), (15, 20, 1), (16, 21, 2), (17, 22, 3), (18, 23, 4)]


def test_crack():
    plain = ("The hidden cache is located under the old oak tree near the river bank, look for a small green box "
             "behind the large stones at the water's edge and sign the log")
    cipher = _run(text=plain, mode="encode", keyword="QWERTYU")["results"][0]["text_output"]
    result = _run(text=cipher)
    assert result["results"][0]["text_output"].startswith(M.S.letters_only(plain))
