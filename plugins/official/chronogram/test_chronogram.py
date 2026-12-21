"""Tests du plugin chronogram.

Référence : le chronogramme anglais de l'année de la peste et du grand
incendie de Londres, « LORD HAVE MERCIE UPON US » = 1666.
"""

from __future__ import annotations

from plugins.testing import load_plugin_class

ChronogramPlugin = load_plugin_class(__file__)


def _run(**inputs):
    return ChronogramPlugin().execute({"mode": "decode", **inputs})


def test_classic_uppercase_chronogram() -> None:
    result = _run(text="LorD haVe MerCIe Vpon Vs")
    assert result["status"] == "ok"
    first = result["results"][0]
    assert first["parameters"]["letters"] == "uppercase"
    assert first["text_output"] == "1666"
    assert first["metadata"]["numerals"] == "MDCLVVVI"
    # le texte mélange les casses : le comptage de toutes les lettres est proposé ensuite
    assert result["results"][1]["parameters"]["letters"] == "all"


def test_all_letters_with_u_as_v() -> None:
    assert _run(text="Lord have mercie upon us", letters="all")["results"][0]["text_output"] == "1666"
    without_u = _run(text="Lord have mercie upon us", letters="all", u_as_v=False)
    assert without_u["results"][0]["text_output"] == "1656"


def test_j_and_w_conventions() -> None:
    assert _run(text="jw", letters="all")["results"][0]["text_output"] == "11"
    assert _run(text="jw", letters="all", j_as_i=False, w_as_vv=False)["status"] == "error"


def test_order_is_ignored() -> None:
    # IV vaut 6 dans un chronogramme, pas 4
    assert _run(text="IV", letters="all")["results"][0]["text_output"] == "6"


def test_per_line_totals_and_accents() -> None:
    text = "MIX\nDéCIDé\nrien"
    lines = _run(text=text, letters="all", format="lines")["results"][0]
    assert lines["text_output"] == "1011 1101 1"  # « rien » : I = 1
    detailed = _run(text=text, letters="all", format="detailed")["results"][0]["text_output"]
    assert detailed.splitlines()[-1] == "Total : 2113"


def test_errors() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="bonjour", letters="uppercase")["status"] == "error"
    assert _run(text="ABE", letters="all")["status"] == "error"
