from __future__ import annotations

from typing import Any, Dict
from plugins.testing import load_plugin_class


def test_dcode_classic_example() -> None:
    BeaufortCipherPlugin = load_plugin_class(__file__)
    plugin = BeaufortCipherPlugin()

    result: Dict[str, Any] = plugin.execute({"text": "DCODE", "mode": "encode", "key": "CLE"})

    assert result["status"] == "ok"
    assert result["results"][0]["text_output"] == "ZJQZH"


def test_classic_beaufort_is_reciprocal() -> None:
    BeaufortCipherPlugin = load_plugin_class(__file__)
    plugin = BeaufortCipherPlugin()

    encoded: Dict[str, Any] = plugin.execute({"text": "HELLO WORLD", "mode": "encode", "key": "FORT"})
    decoded: Dict[str, Any] = plugin.execute({"text": encoded["results"][0]["text_output"], "mode": "decode", "key": "FORT"})

    assert encoded["status"] == "ok"
    assert decoded["status"] == "ok"
    assert decoded["results"][0]["text_output"] == "HELLO WORLD"


def test_german_variant_roundtrip() -> None:
    BeaufortCipherPlugin = load_plugin_class(__file__)
    plugin = BeaufortCipherPlugin()

    encoded: Dict[str, Any] = plugin.execute({"text": "DCODE", "mode": "encode", "key": "CLE", "variant": "german"})
    decoded: Dict[str, Any] = plugin.execute({"text": encoded["results"][0]["text_output"], "mode": "decode", "key": "CLE", "variant": "german"})

    assert encoded["status"] == "ok"
    assert encoded["results"][0]["text_output"] == "BRKBT"
    assert decoded["status"] == "ok"
    assert decoded["results"][0]["text_output"] == "DCODE"


def test_preserves_case_and_punctuation() -> None:
    BeaufortCipherPlugin = load_plugin_class(__file__)
    plugin = BeaufortCipherPlugin()

    result: Dict[str, Any] = plugin.execute({"text": "dCode Beaufort!", "mode": "encode", "key": "CLE"})

    assert result["status"] == "ok"
    assert result["results"][0]["text_output"] == "zJqzh Dylkxxnj!"


def test_beaufort_cipher_requires_key() -> None:
    BeaufortCipherPlugin = load_plugin_class(__file__)
    plugin = BeaufortCipherPlugin()

    result: Dict[str, Any] = plugin.execute({"text": "HELLO", "mode": "encode", "key": ""})

    assert result["status"] == "error"


def test_bruteforce_candidate_keys() -> None:
    BeaufortCipherPlugin = load_plugin_class(__file__)
    plugin = BeaufortCipherPlugin()

    result: Dict[str, Any] = plugin.execute(
        {
            "text": "ZJQZH",
            "mode": "bruteforce",
            "candidate_keys": "ABC,CLE,SECRET",
            "enable_scoring": False,
        }
    )

    assert result["status"] == "ok"
    assert any(item["parameters"]["key"] == "CLE" and item["text_output"] == "DCODE" for item in result["results"])


def test_strict_rejects_unallowed_digits() -> None:
    BeaufortCipherPlugin = load_plugin_class(__file__)
    plugin = BeaufortCipherPlugin()

    result: Dict[str, Any] = plugin.execute({"text": "HELLO 123", "mode": "decode", "key": "CLE", "strict": "strict"})

    assert result["status"] == "error"
    assert "strict" in result["summary"]


# ---------------------------------------------------------------------------
# Cassage sans clé
# ---------------------------------------------------------------------------

def _encode(text: str, key: str, variant: str = "classic") -> str:
    plugin = load_plugin_class(__file__)()
    return plugin.execute({"text": text, "mode": "encode", "key": key, "variant": variant})["results"][0]["text_output"]


def test_decode_without_key_cracks_classic_beaufort() -> None:
    plugin = load_plugin_class(__file__)()
    plain = "Le petit prince regardait les etoiles en pensant a sa rose restee sur sa planete."

    result: Dict[str, Any] = plugin.execute({"text": _encode(plain, "MYSTERIEUX"), "mode": "decode", "seed": 1})

    assert result["status"] == "ok"
    best = result["results"][0]
    assert best["text_output"] == plain
    assert best["parameters"] == {"mode": "decode", "key": "MYSTERIEUX", "variant": "classic", "language": "fr"}
    assert result["summary"].startswith("Clé la plus probable : MYSTERIEUX")


def test_crack_german_variant() -> None:
    plugin = load_plugin_class(__file__)()
    plain = "LOOK FOR A SMALL MAGNETIC CONTAINER BEHIND THE INFORMATION BOARD NEAR THE CAR PARK"

    result: Dict[str, Any] = plugin.execute(
        {"text": _encode(plain, "GEOCACHE", "german"), "mode": "crack", "variant": "german", "seed": 1}
    )

    best = result["results"][0]
    assert best["text_output"] == plain
    assert best["parameters"]["key"] == "GEOCACHE"
    assert best["metadata"]["cipher"] == "beaufort_german"


def test_crack_short_text_with_dictionary_key() -> None:
    plugin = load_plugin_class(__file__)()
    plain = "RENDEZ VOUS AU VIEUX MOULIN"

    result: Dict[str, Any] = plugin.execute({"text": _encode(plain, "MYSTERIEUX"), "mode": "decode", "seed": 1})

    assert result["results"][0]["text_output"] == plain
    assert result["results"][0]["metadata"]["method"] == "dictionnaire"


def test_crack_refuses_too_short_text() -> None:
    plugin = load_plugin_class(__file__)()

    result: Dict[str, Any] = plugin.execute({"text": "ZJQZH", "mode": "decode"})

    assert result["status"] == "error"
    assert "trop court" in result["summary"]
