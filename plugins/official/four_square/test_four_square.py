from __future__ import annotations

from plugins.testing import load_plugin_class

FourSquarePlugin = load_plugin_class(__file__)
WIKIPEDIA = {"key1": "EXAMPLE", "key2": "KEYWORD", "alphabet_mode": "Q_OMITTED"}


def _output(**inputs) -> str:
    result = FourSquarePlugin().execute(inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]["text_output"]


def test_wikipedia_vector() -> None:
    assert _output(text="HELPMEOBIWANKENOBI", mode="encode", **WIKIPEDIA) == "FYGMKYHOBXMFKKKIMD"
    assert _output(text="FYGMKYHOBXMFKKKIMD", **WIKIPEDIA) == "HELPMEOBIWANKENOBI"


def test_keyed_squares_match_wikipedia() -> None:
    result = FourSquarePlugin().execute({"text": "AB", **WIKIPEDIA})
    metadata = result["results"][0]["metadata"]
    assert metadata["square_upper_right"] == ["EXAMP", "LBCDF", "GHIJK", "NORST", "UVWYZ"]
    assert metadata["square_lower_left"] == ["KEYWO", "RDABC", "FGHIJ", "LMNPS", "TUVXZ"]


def test_keeps_case_spaces_and_pads_odd_length() -> None:
    encoded = _output(text="help me obi wan kenobi", mode="encode", **WIKIPEDIA)
    assert encoded == "fygm ky hob xmf kkkimd"
    keys = {"key1": "GEOCACHE", "key2": "MYSTERE"}
    encoded_odd = _output(text="SUD", mode="encode", **keys)
    assert len(encoded_odd) == 4  # 3 lettres + remplissage X
    assert _output(text=encoded_odd, **keys) == "SUDX"


def test_i_equals_j_mode() -> None:
    encoded = _output(text="JOUR", mode="encode", key1="GEOCACHE", key2="MYSTERE")
    assert _output(text=encoded, key1="GEOCACHE", key2="MYSTERE") == "IOUR"


def test_q_is_dropped_with_a_warning_in_q_omitted_mode() -> None:
    result = FourSquarePlugin().execute({"text": "QUAI", "mode": "encode", **WIKIPEDIA})
    assert len(result["results"][0]["text_output"]) == 4  # UAI + remplissage
    assert "Q" in result["results"][0]["metadata"]["warning"]


def test_errors() -> None:
    assert FourSquarePlugin().execute({"text": "", "key1": "A", "key2": "B"})["status"] == "error"
    assert FourSquarePlugin().execute({"text": "ABC", "key1": "A"})["status"] == "error"
