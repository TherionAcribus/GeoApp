from __future__ import annotations

from typing import Any, Dict

from plugins.testing import load_plugin_class

PortaCipherPlugin = load_plugin_class(__file__)


def _run(**inputs: Any) -> Dict[str, Any]:
    return PortaCipherPlugin().execute(inputs)


def test_reference_vector() -> None:
    # practicalcryptography.com
    result = _run(text="DEFENDTHEEASTWALLOFTHECASTLE", mode="encode", key="FORTIFICATION")

    assert result["results"][0]["text_output"] == "SYNNJSCVRNRLAHUTUKUCVRYRLANY"


def test_cipher_is_reciprocal_and_keeps_case() -> None:
    encoded = _run(text="Rendez-vous au moulin !", mode="encode", key="CACHE")["results"][0]["text_output"]
    decoded = _run(text=encoded, mode="decode", key="CACHE")["results"][0]["text_output"]
    again = _run(text=encoded, mode="encode", key="CACHE")["results"][0]["text_output"]

    assert decoded == again == "Rendez-vous au moulin !"


def test_letters_of_a_pair_are_equivalent() -> None:
    # A et B désignent le même alphabet, comme C et D…
    first = _run(text="GEOCACHE", mode="encode", key="ACE")
    second = _run(text="GEOCACHE", mode="encode", key="BDF")

    assert first["results"][0]["text_output"] == second["results"][0]["text_output"]
    assert first["results"][0]["metadata"]["key_pairs"] == "AB CD EF"


def test_never_maps_a_letter_into_its_own_half() -> None:
    encoded = _run(text="ABCDEFGHIJKLM", mode="encode", key="XYZ")["results"][0]["text_output"]

    assert all("N" <= ch <= "Z" for ch in encoded)


def test_decode_without_key_cracks_a_random_key() -> None:
    plain = "LE TRESOR EST CACHE SOUS LA GROSSE PIERRE PRES DU PONT"
    cipher = _run(text=plain, mode="encode", key="XKQWZ")["results"][0]["text_output"]

    result = _run(text=cipher, seed=1)

    assert result["status"] == "ok"
    best = result["results"][0]
    assert best["text_output"] == plain
    assert best["metadata"]["cipher"] == "porta"
    # Une lettre par paire : la clé affichée est équivalente à XKQWZ.
    assert best["metadata"]["key_pairs"] == "WX KL QR WX YZ"


def test_dictionary_key_is_shown_as_the_word() -> None:
    plain = "LOOKFORASMALLMAGNETICCONTAINERBEHINDTHEINFORMATIONBOARD"
    cipher = _run(text=plain, mode="encode", key="FOREST")["results"][0]["text_output"]

    best = _run(text=cipher, seed=1)["results"][0]

    assert best["text_output"] == plain
    assert best["metadata"]["key_pairs"] == "EF OP QR EF ST ST"


def test_errors() -> None:
    assert _run(text="", key="A")["status"] == "error"
    assert _run(text="ABC", mode="encode", key="123")["status"] == "error"
    assert "trop court" in _run(text="ABCDEF")["summary"]
