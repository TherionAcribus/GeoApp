"""Tests unitaires pour le plugin gronsfeld_cipher."""

from __future__ import annotations

from typing import Any, Dict
from plugins.testing import load_plugin_class


def test_encode_decode_roundtrip() -> None:
    GronsfeldCipherPlugin = load_plugin_class(__file__)
    plugin = GronsfeldCipherPlugin()

    plaintext = "BONJOUR LE MONDE"
    encoded: Dict[str, Any] = plugin.execute({"mode": "encode", "text": plaintext, "key": "1234"})
    assert encoded["status"] == "ok"

    cipher = encoded["results"][0]["text_output"]
    decoded: Dict[str, Any] = plugin.execute({"mode": "decode", "text": cipher, "key": "1234"})
    assert decoded["status"] == "ok"
    assert decoded["results"][0]["text_output"] == plaintext


def test_key_is_cleaned_to_digits() -> None:
    GronsfeldCipherPlugin = load_plugin_class(__file__)
    plugin = GronsfeldCipherPlugin()

    # La clé doit ignorer les caractères non numériques
    encoded: Dict[str, Any] = plugin.execute({"mode": "encode", "text": "ABC", "key": "1a2b3"})
    assert encoded["status"] == "ok"


def test_missing_key_errors() -> None:
    GronsfeldCipherPlugin = load_plugin_class(__file__)
    plugin = GronsfeldCipherPlugin()

    result: Dict[str, Any] = plugin.execute({"mode": "encode", "text": "ABC", "key": ""})
    assert result["status"] == "error"


# ---------------------------------------------------------------------------
# Cassage sans clé
# ---------------------------------------------------------------------------

def _encode(text: str, key: str) -> str:
    plugin = load_plugin_class(__file__)()
    return plugin.execute({"mode": "encode", "text": text, "key": key})["results"][0]["text_output"]


def test_decode_without_key_cracks_the_digits() -> None:
    plugin = load_plugin_class(__file__)()
    plain = "LOOK FOR A SMALL MAGNETIC CONTAINER BEHIND THE INFORMATION BOARD NEAR THE CAR PARK"

    result: Dict[str, Any] = plugin.execute({"mode": "decode", "text": _encode(plain, "31415926"), "seed": 1})

    assert result["status"] == "ok"
    best = result["results"][0]
    assert best["text_output"] == plain
    assert best["parameters"]["key"] == "31415926"
    assert best["metadata"]["cipher"] == "gronsfeld"


def test_short_text_with_a_year_as_key() -> None:
    plugin = load_plugin_class(__file__)()
    plain = "RENDEZ VOUS AU VIEUX MOULIN"

    result: Dict[str, Any] = plugin.execute({"mode": "crack", "text": _encode(plain, "1914"), "seed": 1})

    assert result["results"][0]["text_output"] == plain
    assert result["results"][0]["parameters"]["key"] == "1914"
    assert result["results"][0]["metadata"]["bulk_keys_tried"] == 11110  # toutes les clés de 1 à 4 chiffres


def test_crack_refuses_too_short_text() -> None:
    plugin = load_plugin_class(__file__)()

    result: Dict[str, Any] = plugin.execute({"mode": "decode", "text": "BONJOUR"})

    assert result["status"] == "error"
    assert "trop court" in result["summary"]
