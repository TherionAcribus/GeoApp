"""Tests du plugin babylonian_numerals."""

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
bab = load_plugin_module(__file__)

ONE, TEN = "\U00012079", "\U0001230B"


def run(text, **inputs):
    inputs["text"] = text
    return Plugin().execute(inputs)


def outputs(text, **inputs):
    result = run(text, **inputs)
    assert result["status"] == "ok", result["summary"]
    return [r["text_output"] for r in result["results"]]


def test_wikipedia_example():
    # 𒁹𒁹 𒌋𒌋𒁹𒁹𒁹 𒁹𒁹𒁹 = 2×60² + 23×60 + 3 = 8583 (Wikipédia, Babylonian cuneiform numerals).
    text = ONE * 2 + " " + TEN * 2 + ONE * 3 + " " + ONE * 3
    assert outputs(text)[0] == "8583"
    assert "2 23 3" in outputs(text)


def test_grouped_signs_and_zero():
    # 𒐏𒐍 = 40 + 8 ; 𒎙𒐈 = 20 + 3 ; 𒐕…𒐝 (GESH2) valent aussi 1 à 9 ; 𒑲 = position vide.
    assert bab.place_from_signs("\U0001240F\U0001240D") == 48
    assert bab.place_from_signs("\U00012399\U00012408") == 23
    assert bab.place_from_signs("\U0001241D") == 9
    assert outputs(ONE + " \U00012472 \U00012472")[0] == "3600"


def test_encode_round_trip_in_text():
    for style in ("wedges", "compact"):
        encoded = run("N 48° 51.123 E 002° 17.456", mode="encode", glyph_style=style)["results"]
        cuneiform, ascii_, modern = (r["text_output"] for r in encoded)
        assert outputs(cuneiform)[0] == "N 48° 51.123 E 2° 17.456", style
        assert outputs(ascii_)[0] == "48 51 123 2 17 456"
        assert modern == "48 51 2,3 2 17 7,36"
        assert outputs(modern)[0] == "48 51 123 2 17 456"
    assert run("3600", mode="encode")["results"][2]["text_output"] == "1,0,0"


def test_modern_notation_and_fractions():
    # √2 de la tablette YBC 7289 : 1;24,51,10 = 1,41421296…
    assert outputs("1;24,51,10")[0] == "1.414212963…"
    assert outputs("2,23,3")[0] == "8583" and outputs("2:23:3")[0] == "8583"
    assert outputs("0;30")[0] == "0.5"
    assert run("1,75")["status"] == "error"      # 75 >= 60


def test_ascii_wedges_and_floating_reading():
    assert bab.place_from_ascii("<<YYY") == 23 and bab.place_from_ascii("«Y") == 21
    results = outputs("Y <<YYYY <<<<<Y <")
    assert results[0] == str(1 * 60 ** 3 + 24 * 60 ** 2 + 51 * 60 + 10)
    assert results[1] == "1.414212963…"          # unités sur la première position
    assert outputs("<<YYY / Y 0 Y")[0] == "23 3601"


def test_letters_and_errors():
    # H E L L O en clous : 8 5 12 12 15.
    assert "HELLO" in outputs("YYYYYYYY / YYYYY / <YY / <YY / <YYYYY")
    assert run("<<<<<< ")["status"] == "error"   # 60 : hors d'une position
    assert run("Bonjour")["status"] == "error"
