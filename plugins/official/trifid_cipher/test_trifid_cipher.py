from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

TrifidCipherPlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)
FELIX = "FELIX MARIE DELASTELLE"


def _run(**inputs):
    return TrifidCipherPlugin().execute(inputs)


def _output(**inputs) -> str:
    result = _run(**inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]["text_output"]


def test_wikipedia_alphabet_and_coordinates() -> None:
    alphabet = MODULE.keyed_alphabet(FELIX, "+")
    assert alphabet == "FELIXMARDSTBCGHJKNOPQUVWYZ+"
    trifid = MODULE.Trifid(alphabet)
    # Table publiée (1-based) : A=131, F=111, N=233, + = 333.
    assert [tuple(d + 1 for d in trifid.coords[ch]) for ch in "AFN+"] == [(1, 3, 1), (1, 1, 1), (2, 3, 3), (3, 3, 3)]


def test_wikipedia_vector() -> None:
    assert _output(text="AIDETOILECIELTAIDERA", mode="encode", key=FELIX, period=5) == "FMJFVOISSUFTFPUFEQQC"
    assert _output(text="FMJFV OISSU FTFPU FEQQC", key=FELIX, period=5) == "AIDET OILEC IELTA IDERA"


def test_dcode_vector_with_underscore() -> None:
    # dCode : alphabet ABC…Z_, période 5, « SECRET » -> « SJLKZT ».
    assert _output(text="SECRET", mode="encode", alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ_", period=5) == "SJLKZT"


@pytest.mark.parametrize("period", [3, 5, 7, 11])
def test_roundtrip_keeps_case_punctuation_and_the_27th_symbol(period: int) -> None:
    message = "Le tresor est cache sous le grand chene, au nord du vieux moulin."
    encoded = _output(text=message, mode="encode", key="GEOCACHE", period=period)
    assert _output(text=encoded, key="GEOCACHE", period=period) == message


def test_spaces_coded_with_the_27th_symbol() -> None:
    encoded = _output(text="RENDEZ VOUS AU MOULIN", mode="encode", key="GEOCACHE", period=5, encode_spaces=True)
    assert " " not in encoded
    assert _output(text=encoded, key="GEOCACHE", period=5, encode_spaces=True) == "RENDEZ VOUS AU MOULIN"


def test_unknown_period_is_searched() -> None:
    message = "Le tresor est cache sous le grand chene, au nord du vieux moulin."
    encoded = _output(text=message, mode="encode", key="GEOCACHE", period=7)

    result = _run(text=encoded, key="GEOCACHE", period="auto")

    assert result["results"][0]["parameters"]["period"] == 7
    assert result["results"][0]["text_output"] == message


@pytest.mark.parametrize("key, period", [("CHATEAU", 7), ("WINDOW", 5)])
def test_unknown_key_dictionary_attack(key: str, period: int) -> None:
    message = "Le tresor est cache sous le grand chene, au nord du vieux moulin."
    encoded = _output(text=message, mode="encode", key=key, period=period)

    result = _run(text=encoded)

    best = result["results"][0]
    assert best["text_output"] == message
    assert best["parameters"] == {"mode": "decode", "key": key, "period": period}
    assert best["metadata"]["method"] == "dictionnaire"


def test_errors() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="ABC", key="A", period="x")["status"] == "error"
    assert _run(text="ABC", alphabet="ABC")["status"] == "error"  # pas 27 symboles
    assert _run(text="ABC", extra_symbol="Q")["status"] == "error"  # 27e symbole = lettre
    assert "trop court" in _run(text="ABCDEFGH")["summary"]
