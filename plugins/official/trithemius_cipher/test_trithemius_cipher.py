from __future__ import annotations

from typing import Any, Dict

from plugins.testing import load_plugin_class

TrithemiusCipherPlugin = load_plugin_class(__file__)


def _run(**inputs: Any) -> Dict[str, Any]:
    return TrithemiusCipherPlugin().execute(inputs)


def test_classic_progressive_shift() -> None:
    # Décalages 0, 1, 2, 3… : un Vigenère de clé ABCDEF…
    assert _run(text="AAAAAA", mode="encode")["results"][0]["text_output"] == "ABCDEF"
    assert _run(text="GEOCACHE", mode="encode")["results"][0]["text_output"] == "GFQFEHNL"


def test_start_step_and_case() -> None:
    encoded = _run(text="Au pont !", mode="encode", start="C", step="-1")["results"][0]["text_output"]

    assert encoded == "Cv pnlq !"  # décalages 2, 1, 0, -1, -2, -3
    decoded = _run(text=encoded, mode="decode", start="2", step="-1")["results"][0]["text_output"]
    assert decoded == "Au pont !"


def test_shift_can_advance_on_every_character() -> None:
    encoded = _run(text="A A", mode="encode", advance_on_all="all")["results"][0]["text_output"]

    assert encoded == "A C"


def test_decode_without_settings_tries_every_combination() -> None:
    plain = "LE TRESOR EST CACHE SOUS LA GROSSE PIERRE"
    cipher = _run(text=plain, mode="encode", start="7", step="3")["results"][0]["text_output"]

    result = _run(text=cipher)

    best = result["results"][0]
    assert best["text_output"] == plain
    assert (best["parameters"]["start"], best["parameters"]["step"]) == (7, 3)
    confidences = [r["confidence"] for r in result["results"]]
    assert confidences == sorted(confidences, reverse=True)


def test_search_finds_the_advance_mode() -> None:
    plain = "THE CACHE IS UNDER THE BRIDGE"
    cipher = _run(text=plain, mode="encode", advance_on_all="all")["results"][0]["text_output"]

    best = _run(text=cipher)["results"][0]

    assert best["text_output"] == plain
    assert best["parameters"]["advance_on_all"] == "all"


def test_errors() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="ABCDEFGH", start="x1")["status"] == "error"
    assert "trop court" in _run(text="ABC")["summary"]
