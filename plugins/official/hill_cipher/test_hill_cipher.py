from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

HillCipherPlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)


def _run(**inputs):
    return HillCipherPlugin().execute(inputs)


def _output(**inputs) -> str:
    result = _run(**inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]["text_output"]


# ----------------------------------------------------------------------
# Vecteurs de référence (Wikipédia, convention colonne)
# ----------------------------------------------------------------------
def test_wikipedia_2x2_vector() -> None:
    assert _output(text="HELP", mode="encode", key="3 3 2 5") == "HIAT"
    assert _output(text="HIAT", key="3 3 2 5") == "HELP"


def test_wikipedia_3x3_vector() -> None:
    assert _output(text="ACT", mode="encode", key="GYBNQKURP") == "POH"
    assert _output(text="POH", key="GYBNQKURP") == "ACT"


def test_wikipedia_short_example_keeps_case_and_spaces() -> None:
    assert _output(text="short example", mode="encode", key="HILL") == "apadj tftwlfj"
    assert _output(text="APADJ TFTWLFJ", key="HILL") == "SHORT EXAMPLE"


def test_key_formats() -> None:
    assert MODULE.parse_key("3 3 2 5", MODULE.DEFAULT_ALPHABET) == [[3, 3], [2, 5]]
    assert MODULE.parse_key("[[3,3],[2,5]]", MODULE.DEFAULT_ALPHABET) == [[3, 3], [2, 5]]
    assert MODULE.parse_key("hill", MODULE.DEFAULT_ALPHABET) == [[7, 8], [11, 11]]
    with pytest.raises(ValueError):
        MODULE.parse_key("ABC", MODULE.DEFAULT_ALPHABET)  # 3 valeurs : pas un carré


def test_matrix_inverse_mod_26() -> None:
    key = [[6, 24, 1], [13, 16, 10], [20, 17, 15]]
    inverse = MODULE.inverse_mod(key, 26)
    assert inverse == [[8, 5, 10], [21, 8, 21], [21, 12, 8]]  # inverse publiée sur Wikipédia
    assert MODULE.inverse_mod([[2, 4], [1, 3]], 26) is None  # déterminant 2


def test_row_convention_is_the_transposed_key() -> None:
    row = _output(text="HELP", mode="encode", key="3 3 2 5", convention="row")
    column = _output(text="HELP", mode="encode", key="3 2 3 5")  # clé transposée
    assert row == column
    decoded = _run(text=row, key="3 3 2 5", convention="auto")
    assert any(r["text_output"] == "HELP" and r["parameters"]["convention"] == "row" for r in decoded["results"])


def test_padding_and_custom_alphabet() -> None:
    encoded = _output(text="ABC", mode="encode", key="3 3 2 5")
    assert len(encoded) == 4  # complété par X
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ.? "
    secret = _output(text="RDV A MIDI.", mode="encode", key="3 3 2 5", alphabet=alphabet)
    assert _output(text=secret, key="3 3 2 5", alphabet=alphabet).startswith("RDV A MIDI.")


# ----------------------------------------------------------------------
# Cassage sans clé
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "plain, key",
    [
        ("RENDEZ VOUS AU VIEUX MOULIN A MIDI", "15 8 17 7"),
        ("LOOK FOR A SMALL MAGNETIC CONTAINER BEHIND THE INFORMATION BOARD NEAR THE CAR PARK", "21 24 2 5"),
        ("LES COORDONNEES FINALES SONT CACHEES DANS LE TEXTE DE LA CHANSON DU PETIT PRINCE", "6 24 1 13 16 10 20 17 15"),
    ],
)
def test_crack_without_key(plain: str, key: str) -> None:
    cipher = _output(text=plain, mode="encode", key=key)

    result = _run(text=cipher, mode="decode")

    assert result["status"] == "ok"
    best = result["results"][0]
    assert best["text_output"].startswith(plain)
    assert best["metadata"]["key_matrix"]["numbers"] == key


def test_crack_refuses_short_text_and_custom_alphabet() -> None:
    assert "trop court" in _run(text="ABCDEFGHIJ")["summary"]
    assert _run(text="A" * 40, alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ.")["status"] == "error"


def test_errors() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="HELP", mode="encode")["status"] == "error"  # clé requise
    assert "non inversible" in _run(text="HELP", key="2 4 1 3")["summary"]
