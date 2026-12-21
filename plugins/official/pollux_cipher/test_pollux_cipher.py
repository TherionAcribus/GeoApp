"""Tests du plugin pollux_cipher.

Vecteurs : fiche POLLUX de l'ACA (« Luck helps. », clé x-..x.--x.) et
guide de CryptoCrack (« When one teaches, two learn. », clé x.--.x.-x.).
"""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

PolluxCipherPlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)

ACA = "08639 34257 02417 68596 30414 56234 90874 5360"
CRYPTOCRACK = "53810 75067 14266 48498 76016 49790 46403 26257 06767 75194 60346 88466 58056 29739 78713 0"


def _run(**inputs):
    return PolluxCipherPlugin().execute(inputs)


def _best(**inputs) -> str:
    result = _run(**inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]["text_output"]


def test_key_parsing() -> None:
    key = MODULE.parse_key("x-..x.--x.")
    assert key["1"] == "x" and key["2"] == "-" and key["0"] == "."
    assert MODULE.parse_key("x-..?.--x?") == {d: s for d, s in key.items() if d not in "50"}  # 5e et 10e positions = chiffres 5 et 0
    assert MODULE.parse_key(".=3460 -=278 x=159") == key
    with pytest.raises(ValueError):
        MODULE.parse_key("x-.")
    with pytest.raises(ValueError):
        MODULE.parse_key(".=12 -=2")


def test_decode_reference_examples() -> None:
    assert _best(text=ACA, key="x-..x.--x.") == "LUCK HELPS"
    assert _best(text=CRYPTOCRACK, key="x.--.x.-x.") == "WHEN ONE TEACHES TWO LEARN"


def test_wrong_key_reports_invalid_codes() -> None:
    result = _run(text=ACA, key="-x..x.--x.")
    assert result["results"][0]["metadata"]["invalid_codes"] > 0


def test_crack_without_key() -> None:
    result = _run(text=CRYPTOCRACK)
    assert result["results"][0]["text_output"] == "WHEN ONE TEACHES TWO LEARN"
    assert result["results"][0]["parameters"]["key"] == "x.--.x.-x."
    # 9 lettres seulement : trouvé grâce à la prime « vrais mots »
    assert _best(text=ACA) == "LUCK HELPS"


def test_partial_key() -> None:
    result = _run(text=ACA, key="x-..?.--x?")
    assert result["results"][0]["text_output"] == "LUCK HELPS"
    assert "clé partielle" in result["results"][0]["metadata"]["method"]


@pytest.mark.parametrize("message", [
    "RENDEZ VOUS AU GRAND CHENE",
    "THE CACHE IS UNDER THE OLD BRIDGE",
    "NORD QUARANTE HUIT",
])
def test_encode_then_crack(message) -> None:
    encoded = _run(text=message, key="x.-..-x.-x", mode="encode")["results"][0]["text_output"]
    assert set(encoded.replace(" ", "")) <= set("0123456789")
    assert _best(text=encoded, key="x.-..-x.-x") == message
    assert _best(text=encoded) == message


def test_encode_requires_all_three_symbols() -> None:
    assert _run(text="SOS", key="..........", mode="encode")["status"] == "error"


def test_not_digits() -> None:
    assert _run(text="bonjour")["status"] == "error"
