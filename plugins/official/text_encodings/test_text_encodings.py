from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

TextEncodingsPlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)


def _run(**inputs):
    return TextEncodingsPlugin().execute(inputs)


# ----------------------------------------------------------------------
# Vecteurs de référence
# ----------------------------------------------------------------------
def test_base58_bitcoin_reference_vector() -> None:
    assert MODULE.b58encode(b"Hello World!") == "2NEpo7TZRRrLZSi2U"
    assert MODULE.b58decode("2NEpo7TZRRrLZSi2U") == b"Hello World!"
    assert MODULE.b58encode(b"\0\0abc") == "11ZiCa"  # zéros de tête -> « 1 »


def test_z85_specification_vector() -> None:
    # Spécification ZeroMQ RFC 32 : 86 4F D2 6F B5 59 F7 5B <-> « HelloWorld ».
    raw = bytes([0x86, 0x4F, 0xD2, 0x6F, 0xB5, 0x59, 0xF7, 0x5B])
    assert MODULE.z85encode(raw) == "HelloWorld"
    assert MODULE.z85decode("HelloWorld") == raw


def test_base91_reference_vector_and_roundtrip() -> None:
    assert MODULE.b91encode(b"test") == "fPNKd"
    for size in range(0, 64):
        data = bytes((i * 37 + size) % 256 for i in range(size))
        assert MODULE.b91decode(MODULE.b91encode(data)) == data


def test_ascii85_adobe_vector() -> None:
    assert MODULE.a85encode(b"Hello") == "<~87cURDZ~>"
    assert MODULE.a85decode("<~87cURDZ~>") == b"Hello"
    assert MODULE.a85decode("87cURDZ") == b"Hello"


# ----------------------------------------------------------------------
# Décodage automatique
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "encoded, fmt, plain",
    [
        ("SGVsbG8gV29ybGQh", "base64", "Hello World!"),
        ("JBSWY3DPEBLW64TMMQQQ====", "base32", "Hello World!"),
        ("JBSWY3DPEBLW64TMMQQQ", "base32", "Hello World!"),  # remplissage absent
        ("2NEpo7TZRRrLZSi2U", "base58", "Hello World!"),
        ("<~87cURDZ~>", "ascii85", "Hello"),
        ("Rendez-vous%20au%20moulin%20%C3%A0%20midi", "url", "Rendez-vous au moulin à midi"),
        ("&#78;&#111;rd &eacute;t&eacute;", "html", "Nord été"),
        ("U+004E U+006F U+0072 U+0064", "unicode", "Nord"),
        ("\\u004e\\u006f\\u0072\\u0064", "unicode", "Nord"),
        ("Caf=C3=A9 du port", "quoted_printable", "Café du port"),
    ],
)
def test_auto_decoding(encoded: str, fmt: str, plain: str) -> None:
    result = _run(text=encoded)

    assert result["status"] == "ok"
    best = result["results"][0]
    assert best["parameters"]["format"] == fmt
    assert best["text_output"] == plain


def test_auto_ignores_plain_text() -> None:
    for text in ("Bonjour tout le monde", "NORD QUARANTE HUIT", "GEOCACHING", "Le tresor est sous le pont"):
        assert _run(text=text)["status"] == "error", text


# ----------------------------------------------------------------------
# Encodage puis décodage, pour chaque format
# ----------------------------------------------------------------------
@pytest.mark.parametrize("fmt", sorted(MODULE.FORMATS))
def test_every_format_roundtrips(fmt: str) -> None:
    plain = "N 48° 51.234 E 002° 21.456 — Rendez-vous près du pont!!"
    if fmt == "z85":
        plain = plain + " " * (-len(plain.encode("utf-8")) % 4)  # Z85 : blocs de 4 octets
    encoded = _run(text=plain, mode="encode", format=fmt)
    assert encoded["status"] == "ok", encoded["summary"]

    decoded = _run(text=encoded["results"][0]["text_output"], mode="decode", format=fmt)
    assert decoded["status"] == "ok", decoded["summary"]
    assert decoded["results"][0]["text_output"] == plain


def test_explicit_format_shows_binary_as_hex() -> None:
    result = _run(text="/wD+", format="base64")  # octets FF 00 FE

    assert result["results"][0]["text_output"] == "ff 00 fe"
    assert "hexadécimal" in result["results"][0]["metadata"]["warning"]


def test_errors() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="abc", format="base1000")["status"] == "error"
    assert _run(text="abc", mode="encode")["status"] == "error"  # format à choisir
    assert _run(text="0OIl", format="base58")["status"] == "error"  # hors alphabet
