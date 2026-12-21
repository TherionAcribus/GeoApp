"""Tests du plugin color_codes (tables de kryptografie.de, code des résistances)."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class

ColorCodesPlugin = load_plugin_class(__file__)


def _run(**inputs):
    return ColorCodesPlugin().execute(inputs)


def _best(text: str, system: str) -> str:
    result = _run(text=text, system=system)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]["text_output"]


def test_resistor_digits_and_values() -> None:
    assert _best("jaune, violet, rouge, or", "resistor") == "472"
    assert _best("gelb violett rot gold", "resistor") == "472 (4,7 kΩ ± 5 %)"
    assert _best("brown black red gold / yellow violet orange silver", "resistor") == "102473 (1 kΩ ± 5 % ; 47 kΩ ± 10 %)"


def test_cuisenaire() -> None:
    rods = "blanc, rouge, vert clair, rose, jaune, vert foncé, noir, marron, bleu, orange"
    assert _best(rods, "cuisenaire") == "1234567890"
    assert _best("weiß rot hellgrün magenta gelb dunkelgrün schwarz braun blau orange", "cuisenaire") == "1234567890"
    assert "[3/6]" in _best("vert", "cuisenaire")


def test_billiard() -> None:
    assert _best("jaune pleine, bleue rayée, noire, blanche, rayé rouge", "billiard") == "1 10 8 0 11"
    encoded = _run(text="1 9 15 0", mode="encode", system="billiard")["results"][0]["text_output"]
    assert _best(encoded, "billiard") == "1 9 15 0"


def test_din2403() -> None:
    assert _best("jaune + rouge, rouge, grau, gelb und schwarz", "din2403") == "4235"
    encoded = _run(text="4735389", mode="encode", system="din2403")["results"][0]["text_output"]
    assert _best(encoded, "din2403") == "4735389"  # exemple de kryptografie.de (N47 35.389)


def test_krempel() -> None:
    assert _best("2 rouge / jaune jaune / vert orange orange / 5×bleu", "krempel") == "BGQU"
    encoded = _run(text="Geocache", mode="encode", system="krempel")["results"][0]["text_output"]
    assert _best(encoded, "krempel") == "GEOCACHE"


def test_color_music() -> None:
    result = _run(text="red, orange, yellow-green, blue violet, rouge-violet", system="music")["results"][0]
    assert result["text_output"] == "1360B"
    assert result["metadata"]["notes"] == "fa♯ sol♯ si ré♯ fa"


def test_farbcode_and_css() -> None:
    assert _best("#0000B4 #AF0D66 #92F846 #FFC82F", "farbcode") == "ABCD"
    encoded = _run(text="Beispiel", mode="encode", system="farbcode")["results"][0]["text_output"]
    assert _best(encoded, "farbcode") == "BEISPIEL"
    assert _best("#ff0000 #00ff7f rgb(255,165,0)", "css") == "red springgreen orange"
    assert _best("#fe0101", "farbcode") == "O"  # couleur la plus proche


@pytest.mark.parametrize("text", ["Bonjour tout le monde ceci est un texte", ""])
def test_not_colors(text) -> None:
    assert _run(text=text)["status"] == "error"
