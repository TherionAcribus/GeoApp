"""Tests du plugin binary_codes.

Tables comparées à la page « BCD » de kryptografie.de ; exemples EBCDIC
(page de code 273, « Beispielklartext ») et IEEE 754 (π) de kryptografie.de.
"""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

BinaryCodesPlugin = load_plugin_class(__file__)
CODES_MODULE = load_plugin_module(__file__, "decimal_codes.py")

PAGE_TABLES = {  # chiffres 1 2 3 4 5 6 7 8 9 0, tels que sur la page
    "8421": "0001 0010 0011 0100 0101 0110 0111 1000 1001 0000",
    "7421": "0001 0010 0011 0100 0101 0110 1000 1001 1010 0000",
    "aiken": "0001 0010 0011 0100 1011 1100 1101 1110 1111 0000",
    "8421neg": "0111 0110 0101 0100 1011 1010 1001 1000 1111 0000",
    "gray": "0001 0011 0010 0110 0111 0101 0100 1100 1101 0000",
    "johnson": "00001 00011 00111 01111 11111 11110 11100 11000 10000 00000",
    "rand409": "10000 10001 01000 01001 00100 00101 00010 00011 00001 00000",
    "2of5": "00011 00101 00110 01001 01010 01100 10001 10010 10100 11000",
    "biquinary": "0100010 0100100 0101000 0110000 1000001 1000010 1000100 1001000 1010000 0100001",
    "ibm650": "1001000 1000100 1000010 1000001 0110000 0101000 0100100 0100010 0100001 1010000",
    "unary": "000000001 000000011 000000111 000001111 000011111 000111111 001111111 011111111 111111111 000000000",
    "onehot": "0000000010 0000000100 0000001000 0000010000 0000100000 0001000000 0010000000 0100000000 1000000000 0000000001",
}


def _run(**inputs):
    return BinaryCodesPlugin().execute(inputs)


@pytest.mark.parametrize("key, words", PAGE_TABLES.items())
def test_tables_match_kryptografie(key, words) -> None:
    code = CODES_MODULE.CODES[key]
    assert [code.table[(i + 1) % 10] for i in range(10)] == words.split()
    assert _run(text=words, family="decimal", code=key)["results"][0]["text_output"] == "1234567890"


def test_weighted_codes_and_alternate_writings() -> None:
    for code in CODES_MODULE.CODES.values():
        assert len(set(code.table)) == 10
        if code.weights:
            for digit, word in enumerate(code.table):
                assert sum(w for w, b in zip(code.weights, word) if b == "1") == digit
    # 5421 : « 0101 » (4 + 1) est une autre écriture de 5, acceptée et signalée
    result = _run(text="0101 1100", family="decimal", code="5421")["results"][0]
    assert result["text_output"] == "59" and result["metadata"]["notes"]
    assert _run(text="0011 0100 1100", family="decimal", code="excess3")["results"][0]["text_output"] == "019"


def test_auto_prefers_error_detecting_codes() -> None:
    best = _run(text="01001 10010 01010 00011", family="decimal")["results"][0]
    assert best["parameters"]["code"] == "2of5" and best["text_output"] == "4851"
    assert _run(text="0100100001010001", family="decimal")["results"][0]["text_output"] == "4851"


def test_encode_round_trip() -> None:
    for key in CODES_MODULE.CODES:
        encoded = _run(text="N 48° 51.234", family="decimal", code=key, mode="encode")["results"][0]["text_output"]
        assert _run(text=encoded, family="decimal", code=key)["results"][0]["text_output"] == "4851234"


def test_ebcdic() -> None:
    example = "C2 85 89 A2 97 89 85 93 92 93 81 99 A3 85 A7 A3"
    assert _run(text=example, family="ebcdic")["results"][0]["text_output"] == "Beispielklartext"
    assert _run(text="Beispielklartext", family="ebcdic", mode="encode")["results"][0]["text_output"] == example
    binary = " ".join(f"{int(h, 16):08b}" for h in example.split())
    assert _run(text=binary, family="ebcdic", codepage="cp273")["results"][0]["text_output"] == "Beispielklartext"


def test_ieee754() -> None:
    encoded = _run(text="3,14159265358979", family="ieee754", mode="encode")["results"]
    assert [r["text_output"] for r in encoded[:2]] == ["400921FB54442D11", "40490FDB"]
    assert encoded[1]["metadata"]["binary"] == ["0 10000000 10010010000111111011011"]
    assert _run(text="400921FB54442D11", family="ieee754")["results"][0]["text_output"] == "3.14159265358979"
    assert _run(text="40490FDB", family="ieee754")["results"][0]["text_output"] == "3.1415927"
    assert _run(text="0 10000000 10010010000111111011011", family="ieee754")["results"][0]["text_output"] == "3.1415927"
    assert _run(text="42436979 C0080000", family="ieee754")["results"][0]["text_output"] == "48.853 -2.125"


def test_errors() -> None:
    assert _run(text="0102", family="decimal")["status"] == "error"
    assert _run(text="XYZ", family="ebcdic")["status"] == "error"
    assert _run(text="12345", family="ieee754")["status"] == "error"
