"""Tests du plugin punched_media (exemple de carte de kryptografie.de, rubans ASCII et ITA2)."""

from __future__ import annotations

from plugins.testing import load_plugin_class, load_plugin_module

PunchedMediaPlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)


def _run(**inputs):
    return PunchedMediaPlugin().execute(inputs)


def _best(**inputs) -> str:
    result = _run(**inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]["text_output"]


def test_kryptografie_card_example() -> None:
    assert _best(text="A2 A5 A9 02 B7 A9 A5 B3 B2 B3 A1 B9 03 A5 07 03") == "BEISPIELKLARTEXT"


def test_ibm029_letters_digits_and_punctuation() -> None:
    assert MODULE.IBM029["A"] == (12, 1) and MODULE.IBM029["J"] == (11, 1) and MODULE.IBM029["S"] == (0, 2)
    assert _best(text="12-2 12-5 0-3-8 _ 11-4-8 5 12-3-8") == "BE, *5."
    assert _best(text="11-5 0-1 2-8") == "N/:"


def test_card_round_trips() -> None:
    for notation in ("rows", "kryptografie", "grid"):
        encoded = _best(text="N 48° 51.234", mode="encode", notation=notation)
        assert _best(text=encoded) == "N 48 51.234"  # « ° » n'existe pas en IBM 029 : omis


def test_ascii_tape_both_directions() -> None:
    tape = _best(text="Hello Geocacher", mode="encode", medium="tape")
    assert _best(text=tape) == "Hello Geocacher"
    mirrored = "\n".join(line[::-1] for line in tape.splitlines())
    assert _best(text=mirrored) == "Hello Geocacher"


def test_five_hole_tape_uses_ita2() -> None:
    values = [20, 1, 18, 18, 24]  # H E L L O en ITA2
    tape = "\n".join("".join("o" if (v >> i) & 1 else "." for i in range(5)) for v in values)
    assert _best(text=tape) == "HELLO"


def test_errors() -> None:
    assert _run(text="Z9")["status"] == "error"
    assert _run(text="o.o\n.o.", medium="tape")["status"] == "error"
