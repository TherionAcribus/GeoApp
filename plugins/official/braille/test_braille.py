from __future__ import annotations

from typing import Any, Dict, List

from plugins.testing import load_plugin_class, load_plugin_module

BraillePlugin = load_plugin_class(__file__)
braille = load_plugin_module(__file__)


def _run(**inputs: Any) -> Dict[str, Any]:
    return BraillePlugin().execute(inputs)


def _best(text: str, **inputs: Any) -> str:
    result = _run(text=text, **inputs)
    assert result["status"] == "ok", result
    return result["results"][0]["text_output"]


def _cells(dots: str) -> str:
    """« 46 1245 _ 15 » -> caractères Unicode (« _ » = case vide)."""
    return "".join(" " if d == "_" else chr(0x2800 + braille.cell(d)) for d in dots.split())


def _encode(text: str, **inputs: Any) -> List[str]:
    return [r["text_output"] for r in _run(text=text, mode="encode", **inputs)["results"]]


# ----------------------------------------------------------------------
# Tables
# ----------------------------------------------------------------------
def test_letters_and_unicode_offsets() -> None:
    assert braille.cell("1") == 0x01 and braille.cell("123456") == 0x3F
    assert _cells("1 12 14") == "⠁⠃⠉"
    assert _cells("2456 1346 13456 1356") == "⠺⠭⠽⠵"
    assert braille.mirror(braille.cell("1")) == braille.cell("4")
    assert braille.mirror(braille.cell("145")) == braille.cell("124")  # d <-> f


# ----------------------------------------------------------------------
# Français
# ----------------------------------------------------------------------
def test_french_capitals_and_accents() -> None:
    assert _best(_cells("46 1245 15 135 14 1 14 125 24 1345 1245")) == "Geocaching"
    assert _best(_cells("46 46 1245 15 135"), language="fr") == "GEO"
    assert _best(_cells("123456 2346 12356 12346 246"), language="fr") == "éèàçœ"


def test_french_numbers_in_both_notations() -> None:
    assert _best(_cells("3456 145 125 _ 3456 15 1 2 1 12 14"), language="fr") == "48 51,123"  # Louis Braille
    assert _best(_cells("6 1456 1256 _ 6 156 16"), language="fr") == "48 51"  # Antoine
    assert _best(_cells("6 16 3456"), language="fr") == "10"  # en Antoine, 0 = 3456


def test_french_roundtrip_with_coordinates() -> None:
    plain = "Le trésor est à N 48° 51,123 E 002° 17,456 !"
    for system in ("louis_braille", "antoine"):
        cipher = _encode(plain, language="fr", number_system=system)[0]
        assert _best(cipher) == plain, system


# ----------------------------------------------------------------------
# Anglais
# ----------------------------------------------------------------------
def test_english_grade1() -> None:
    assert _best(_cells("6 125 15 123 123 135 _ 3456 1 12 14")) == "Hello 123"
    assert _best(_cells("6 6 1245 15 135 _ 236 1 2 236"), language="en") == 'GEO "a,?'  # 236 en tête de mot : guillemet ouvrant
    assert _best(_cells("236 1 12 356"), language="en") == '"ab"'
    # Signe de lettre : « 1a » et non « 11 »
    assert _best(_cells("3456 1 56 1"), language="en") == "1a"


def test_english_roundtrip() -> None:
    plain = 'Hello World, 42 times? "Yes" (twice) 3b'
    cipher = _encode(plain, language="en")[0]
    assert _best(cipher, language="en") == plain


def test_english_grade2_one_cell_contractions() -> None:
    assert _best(_cells("2346 _ 14 1 2345 _ 12346 _ 1456 15 _ 145 135 1245"), language="en_grade2") == "the cat and the dog"
    assert _best(_cells("1346 _ 24 234 _ 1245 135 135 145"), language="en_grade2") == "it is good"
    assert _best(_cells("6 13456 _ 1235 _ 1235 1 23 24 2345 _ 23 14 1 136 234 15"), language="en_grade2") == "You rather rabbit because"  # bb au milieu, be en tête
    assert _best(_cells("13 1345 246 346 2 _ 146 1 123 123 _ 25 2345 1235 135 123"), language="en_grade2") == "knowing, shall control"


# ----------------------------------------------------------------------
# Allemand
# ----------------------------------------------------------------------
def test_german_vollschrift() -> None:
    assert _best(_cells("234 146 1345"), language="de") == "sein"
    assert _best(_encode("Schöne Straße, eins.", language="de")[0]) == "Schöne Straße, eins."


# ----------------------------------------------------------------------
# Formes d'entrée
# ----------------------------------------------------------------------
def test_dot_notations() -> None:
    expected = "geo"
    assert _best("1245 15 135", language="fr") == expected
    assert _best("1-2-4-5 1-5 1-3-5", language="fr") == expected
    assert _best("1245/15/135", language="fr") == expected
    assert _best("(1,2,4,5)(1,5)(1,3,5)", language="fr") == expected
    assert _best("1245 15 135 / 1 / 135", language="fr") == "geo a o"
    assert _best("1245 15 135 0 1", language="fr") == "geo a"


def test_dots_notation_reads_back_from_encoding() -> None:
    dots = _encode("Rendez-vous au pont", language="fr")[1]
    assert dots.startswith("46 1235 15 1345 145 15 1356 36")
    assert _best(dots, language="fr") == "Rendez-vous au pont"


def test_binary_in_both_bit_orders() -> None:
    g, e, o = "110110", "100010", "101010"  # points 1 à 6
    assert _best(f"{g} {e} {o}", language="fr", bit_order="dots") == "geo"
    rows = {"110110": "111100", "100010": "100100", "101010": "100110"}  # 1 4 / 2 5 / 3 6
    assert _best(" ".join(rows[c] for c in (g, e, o)), language="fr", bit_order="rows") == "geo"
    readings = _run(text=f"{g} {e} {o}", language="fr")["results"]
    assert {r["parameters"]["bit_order"] for r in readings} == {"dots", "rows"}


def test_braille_ascii_only_when_chosen() -> None:
    assert _best("GEO", input_format="braille_ascii", language="fr") == "geo"
    assert _best(",HELLO #ABC", input_format="braille_ascii", language="en") == "Hello 123"
    assert _run(text="GEO")["status"] == "error"


def test_mirror_reading_on_request() -> None:
    flipped = "".join(chr(0x2800 + braille.mirror(ord(ch) - 0x2800)) for ch in _cells("1245 15 135 14 1 14 125 15"))
    assert _best(flipped, language="fr", mirror="yes") == "geocache"
    best = _run(text=flipped, language="fr", mirror="auto")["results"][0]
    assert best["text_output"] == "geocache" and best["metadata"]["mirrored"] is True


def test_mixed_text_keeps_non_braille_characters() -> None:
    assert _best("N ⠼⠙⠓° " + _cells("3456 15 1"), language="fr") == "N 48° 51"


def test_unknown_cells_are_shown_with_their_dots() -> None:
    assert _best(_cells("1 5 1"), language="fr") == "a[5]a"


def test_errors() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="bonjour")["status"] == "error"
    assert _run(text="421 15")["status"] == "error"  # points dans le désordre
    assert _run(text="⠁", language="xx")["status"] == "error"
    assert _run(text="hello", mode="encode", language="en_grade2")["status"] == "error"
