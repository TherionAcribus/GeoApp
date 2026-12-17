from __future__ import annotations

from typing import Any, Dict

from plugins.testing import load_plugin_class

ScytalePlugin = load_plugin_class(__file__)


def _run(**inputs: Any) -> Dict[str, Any]:
    return ScytalePlugin().execute(inputs)


def _out(**inputs: Any) -> str:
    return _run(**inputs)["results"][0]["text_output"]


def test_reference_vector() -> None:
    # Wikipédia : 4 lettres par tour
    assert _out(text="I AM HURT VERY BADLY HELP", mode="encode", turns="4") == "IRYYATBHMVAEHEDLURLP"
    assert _out(text="IRYYATBHMVAEHEDLURLP", turns="4") == "IAMHURTVERYBADLYHELP"


def test_incomplete_last_row_roundtrip() -> None:
    plain = "RENDEZVOUSAUMOULIN"  # 18 lettres, 4 par tour : 5 colonnes, dernière ligne de 3
    cipher = _out(text=plain, mode="encode", turns="4")

    assert _out(text=cipher, turns="4") == plain


def test_filler_completes_the_grid() -> None:
    result = _run(text="ABCDEFG", mode="encode", turns="3", filler="X")

    assert result["results"][0]["text_output"] == "ADGBEXCFX"
    assert result["results"][0]["metadata"]["padding_added"] == 2


def test_rows_direction_is_the_inverse() -> None:
    cipher = _out(text="LETRESORESTCACHE", mode="encode", turns="4", direction="rows")

    assert _out(text=cipher, turns="4", direction="rows") == "LETRESORESTCACHE"


def test_search_finds_turns_and_direction() -> None:
    plain = "LETRESORESTCACHESOUSLAGROSSEPIERREPRESDUPONT"
    for direction in ("columns", "rows"):
        cipher = _out(text=plain, mode="encode", turns="7", direction=direction)

        best = _run(text=cipher)["results"][0]

        assert best["text_output"] == plain


def test_errors() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="ABCDEFGH", mode="encode")["status"] == "error"
    assert _run(text="ABCDEFGH", turns="x")["status"] == "error"
    assert _run(text="ABCDEFGH", turns="0")["status"] == "error"
    assert "trop court" in _run(text="ABC")["summary"]
