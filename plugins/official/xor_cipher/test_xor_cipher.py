from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

XorCipherPlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)

PLAIN = "Le tresor est cache sous le vieux pont de pierre"


def _run(**inputs):
    return XorCipherPlugin().execute(inputs)


def test_xor_reference_vector() -> None:
    # 'A' (0x41) XOR 0x20 = 'a' ; XOR est son propre inverse.
    assert MODULE.xor_bytes(b"ABC", b"\x20") == b"abc"
    assert MODULE.xor_bytes(MODULE.xor_bytes(b"geocache", b"KEY"), b"KEY") == b"geocache"


def test_encode_with_text_key_then_decode() -> None:
    encoded = _run(text=PLAIN, mode="encode", key="GEO")
    hex_bytes = encoded["results"][0]["text_output"]
    assert hex_bytes.startswith("0B 20 6F 33")  # 'L'^'G', 'e'^'E', ' '^'O', 't'^'G'

    decoded = _run(text=hex_bytes, key="GEO")
    assert decoded["results"][0]["text_output"] == PLAIN
    assert decoded["results"][0]["metadata"]["input_format"] == "hex"


@pytest.mark.parametrize("output_format, detected", [("hex", "hex"), ("decimal", "decimal"), ("binary", "binary"), ("base64", "base64")])
def test_input_format_detection(output_format: str, detected: str) -> None:
    encoded = _run(text=PLAIN, mode="encode", key="42", key_format="decimal", output_format=output_format)

    decoded = _run(text=encoded["results"][0]["text_output"], key="0x2A", key_format="hex")

    assert decoded["results"][0]["metadata"]["input_format"] == detected
    assert decoded["results"][0]["text_output"] == PLAIN


def test_without_key_finds_the_single_byte_key() -> None:
    encoded = _run(text=PLAIN, mode="encode", key="0x5C", key_format="hex")["results"][0]["text_output"]

    result = _run(text=encoded)

    assert result["status"] == "ok"
    best = result["results"][0]
    assert best["text_output"] == PLAIN
    assert best["parameters"]["key"] == "0x5C"


def test_unreadable_result_is_shown_in_hex() -> None:
    result = _run(text="00 FF 10", key="0x01", key_format="hex")

    assert result["results"][0]["text_output"] == "01 FE 11"
    assert "hexadécimal" in result["results"][0]["metadata"]["warning"]


def test_plain_text_without_key_is_not_bruteforced_unless_asked() -> None:
    assert _run(text="Bonjour le monde")["status"] == "error"

    forced = _run(text="Bonjour", input_format="text")
    assert forced["status"] == "ok"
    assert 1 <= len(forced["results"]) <= 10


def test_errors() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="abc", mode="encode")["status"] == "error"  # clé requise
    assert _run(text="300 12", input_format="decimal", key="1")["status"] == "error"  # > 255
    assert _run(text="ABC", input_format="hex", key="1")["status"] == "error"  # longueur impaire
