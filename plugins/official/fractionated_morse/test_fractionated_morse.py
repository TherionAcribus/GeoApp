"""Tests du plugin fractionated_morse.

Vecteurs : fiche FRACTIONATED MORSE de l'ACA (« come at once. », clé
ROUNDTABLE) et guide de CryptoCrack (clé CROWDED).
"""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

FractionatedMorsePlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)

CROWDED = "IKUOK UBDZI KTCZQ OAIFE IHPLK SAZCT HAMEC TQXCZ VNLUI WVMLG TG"


def _run(**inputs):
    return FractionatedMorsePlugin().execute(inputs)


def _best(**inputs) -> str:
    result = _run(**inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]["text_output"]


def test_triplet_table_order() -> None:
    assert MODULE.TRIPLETS[0] == "..." and MODULE.TRIPLETS[1] == "..-" and MODULE.TRIPLETS[-1] == "xx-"
    assert "xxx" not in MODULE.TRIPLETS
    assert MODULE.alphabet_from_key("ROUNDTABLE") == "ROUNDTABLECFGHIJKMPQSVWXYZ"
    assert MODULE.alphabet_from_key("CROWDED") == "CROWDEABFGHIJKLMNPQSTUVXYZ"


def test_aca_example() -> None:
    letters, _, symbols = MODULE.encode_text("Come at once.", MODULE.alphabet_from_key("ROUNDTABLE"))
    assert letters == "CBIILTMHVVFL"
    assert symbols.endswith(".xx")  # bourrage par des x, comme sur la fiche
    assert _best(text="CBIIL TMHVV FL", key="ROUNDTABLE") == "COME AT ONCE"


def test_cryptocrack_example() -> None:
    assert _best(text=CROWDED, key="CROWDED") == "NOBODY GOES THERE ANY MORE BECAUSE ITS TOO CROWDED"
    encoded = _run(text="Nobody goes there any more because it's too crowded.", key="CROWDED", mode="encode")
    assert encoded["results"][0]["text_output"] == CROWDED


def test_full_alphabet_key() -> None:
    assert _best(text="CBIIL TMHVV FL", key="ROUNDTABLECFGHIJKMPQSVWXYZ") == "COME AT ONCE"


def test_crack_reference_examples() -> None:
    assert _best(text=CROWDED) == "NOBODY GOES THERE ANY MORE BECAUSE ITS TOO CROWDED"
    assert _best(text="CBIIL TMHVV FL") == "COME AT ONCE"


@pytest.mark.parametrize("message, key", [
    ("THE FINAL IS LOCATED UNDER THE BIG OAK TREE NEAR THE RIVER", "TREASURE"),
    ("RENDEZ VOUS AU GRAND CHENE PRES DE LA FONTAINE", "MYSTERE"),
    ("CHERCHEZ SOUS LA GROSSE PIERRE DERRIERE LE BANC", "CACHETTE"),
])
def test_crack_dictionary_keywords(message, key) -> None:
    encoded = _run(text=message, key=key, mode="encode")["results"][0]["text_output"]
    assert _best(text=encoded) == message


def test_keyword_outside_dictionary() -> None:
    message = "LE TRESOR EST CACHE SOUS LE VIEUX PONT DE PIERRE"
    encoded = _run(text=message, key="GEOCACHE", mode="encode")["results"][0]["text_output"]
    # le mot-clé du thème, donné en plus, est essayé en premier
    assert _best(text=encoded, candidate_keys="GEOCACHE") == message
    # sans lui : alphabet voisin (CHOICE) puis échanges de lettres, presque tout est retrouvé
    nearly = _run(text=encoded)["results"][0]
    assert nearly["text_output"].startswith("LE TRESOR EST CACHE SOUS LE VIEUX")
    assert "échanges" in nearly["metadata"]["method"]


def test_wrong_key_reports_invalid_codes() -> None:
    result = _run(text=CROWDED, key="ROUNDTABLE")
    assert result["results"][0]["metadata"]["invalid_codes"] > 0
