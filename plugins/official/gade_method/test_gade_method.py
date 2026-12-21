"""Tests du plugin gade_method : exemple de PSGC (MyCache), formules, cas limites."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

GadeMethodPlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)

MYCACHE = "A=1, B=1, C=2, D=3, E=3, F=3, G=5, H=5, I=8, J=0, K=4, L=6, M=7, N=9"


def _run(**inputs):
    return GadeMethodPlugin().execute(inputs)


def test_psgc_example():
    """Aide du module PowerShell PSGC : MyCache -> 13 25 3 1 3 8 5 -> 112333558 + 04679."""
    result = _run(text="MyCache")
    assert result["results"][0]["text_output"] == MYCACHE
    metadata = result["results"][0]["metadata"]
    assert metadata["values"] == [13, 25, 3, 1, 3, 8, 5]
    assert (metadata["sorted_digits"], metadata["added_digits"]) == ("112333558", "04679")


def test_numbers_and_accents():
    assert _run(text="13 25 3 1 3 8 5")["results"][0]["text_output"] == MYCACHE
    assert _run(text="MÿCàché")["results"][0]["text_output"] == MYCACHE


def test_every_digit_appears():
    line = _run(text="A")["results"][0]["metadata"]["line"]
    assert line == "1023456789"  # 1, puis les chiffres manquants, 0 d'abord
    assert len(_run(text="A")["results"][0]["metadata"]["variables"]) == 10


def test_long_text_is_cut_at_26_variables():
    result = _run(text="ZYXWVUTSRQPONMLKJIHGFEDCBA")
    assert len(result["results"][0]["metadata"]["variables"]) == 26
    assert result["results"][0]["metadata"]["notes"]


@pytest.mark.parametrize("formula, expected", [
    ("N 48° 5A.(B+C)D(E*2) E 007° 1F.GHI", "N 48° 51.336 E 007° 13.558"),
    ("S 33° 5A.BCD W 070° 1F.GHI", "S 33° 51.123 W 070° 13.558"),
    ("(A+B)*K", "8"),
    ("N*100+M", "907"),  # N est une variable, pas le nord
    ("2^3", "8"),
    ("Station (A+B), puis (K*N)", "Station 2, puis 36"),
])
def test_formulas(formula, expected):
    result = _run(text="MyCache", formula=formula)
    assert result["results"][0]["text_output"] == expected


def test_unknown_variable_and_code_are_not_run():
    assert _run(text="MyCache", formula="Z+1")["status"] == "error"
    assert M.arithmetic("__import__('os')") is None
    assert M.arithmetic("9**9**9") is None


def test_empty_text():
    assert _run(text=" ... ")["status"] == "error"
