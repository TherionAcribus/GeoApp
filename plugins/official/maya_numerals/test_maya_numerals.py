"""Tests du plugin maya_numerals."""

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
maya = load_plugin_module(__file__)


def run(text, **inputs):
    inputs["text"] = text
    return Plugin().execute(inputs)


def outputs(text, **inputs):
    result = run(text, **inputs)
    assert result["status"] == "ok", result["summary"]
    return [r["text_output"] for r in result["results"]]


def test_unicode_glyphs_in_place():
    # 48 = 2×20 + 8 ; 123 = 6×20 + 3 ; 𝋠…𝋳 = U+1D2E0…U+1D2F3.
    assert maya.GLYPHS[0] == "\U0001D2E0" and maya.GLYPHS[19] == "\U0001D2F3"
    text = "N " + maya.GLYPHS[2] + maya.GLYPHS[8] + "° " + maya.GLYPHS[2] + maya.GLYPHS[11] + "." \
        + maya.GLYPHS[6] + maya.GLYPHS[3]
    assert outputs(text)[0] == "N 48° 51.123"


def test_encode_round_trip():
    encoded = run("N 48° 51.123 E 002° 17.456", mode="encode")["results"]
    glyphs, dots_bars, digits = (r["text_output"] for r in encoded)
    assert outputs(glyphs)[0] == "N 48° 51.123 E 2° 17.456"
    assert digits == "2.8 2.11 6.3 2 17 1.2.16"
    assert outputs(dots_bars)[0] == "48 51 123 2 17 456"
    assert outputs(digits)[0] == "48 51 123 2 17 456"


def test_dots_and_bars_digits():
    assert maya.parse_digit("•••") == 3 and maya.parse_digit("——") == 10 and maya.parse_digit("0") == 0
    assert maya.parse_digit("••••———") == 19 and maya.parse_digit("•=") == 11
    assert run("•••• ————")["status"] == "error"   # 4 barres = 20 : pas un chiffre
    # En ligne : positions séparées par des espaces, nombres par « / » ; lecture « un groupe = un nombre » en plus.
    assert outputs("•• — / ●●● ——") == ["45 70", "2 5 3 10"]


def test_vertical_layout():
    # Étage du haut : 1 point + 3 barres = 16 ; étage du bas : 2 points + 2 barres = 12 -> 16×20 + 12 = 332.
    assert outputs("•\n———\n\n••\n—\n—")[0] == "332"
    # Coquille en bas : 1×20 + 0.
    assert outputs("•\n\n0", layout="vertical")[0] == "20"


def test_long_count():
    # 13.0.0.0.0 = 13 × 144000 = 1 872 000 jours (fin du 13e baktun, 21/12/2012).
    results = run("13.0.0.0.0")["results"]
    assert results[0]["text_output"] == "2080000"           # base 20 pure (comme GC Wizard)
    assert results[1]["text_output"] == "1872000"           # compte long : 1 tun = 360 jours
    assert results[1]["metadata"]["long_counts"][0]["long_count"] == "13.0.0.0.0"
    assert maya.long_count_value([9, 12, 11, 5, 18]) == 9 * 144000 + 12 * 7200 + 11 * 360 + 5 * 20 + 18
    assert maya.long_count_value([1, 2, 0, 18, 0]) is None   # winal 18 : impossible dans un compte long
    assert maya.long_count_value([1, 2, 16]) is None         # trop court pour une date


def test_letters_and_errors():
    assert "HELLO" in outputs("•••— / — / ••—— / ••—— / ———")
    assert run("8 5 12 12 15")["status"] == "error"   # du décimal ordinaire, pas du maya
    assert run("Bonjour")["status"] == "error"
    assert run("Bonjour", mode="encode")["status"] == "error"
