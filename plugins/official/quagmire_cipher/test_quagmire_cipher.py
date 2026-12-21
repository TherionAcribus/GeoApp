"""Tests du plugin quagmire_cipher.

Vecteurs : fiches QUAGMIRE I à IV de l'ACA et guide de CryptoCrack (mots-clés
PAULBRANDT / BRANDT, indicateurs BRANDT et COUNTRY, références A, C, P).
"""

from __future__ import annotations

import re

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

QuagmireCipherPlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)

MOON = "dontletanyonetellyoutheskyisthelimitwhentherearefootprintsonthemoon"
VECTORS = [
    ("1", "SPRINGFEVER", "", "FLOWER", "A",
     "The Quag One is a periodic cipher with a keyed plain alphabet run against a straight cipher alphabet.",
     "QPMGQ RBUJU YIFDM PYAIF QYYJJ JHJYC JLUUT PIDVW YMFSG AESDW HIZRB LIRVC FCZPE LBPZY YJJJH WLJJL PUP"),
    ("2", "SPRINGFEVER", "", "FLOWER", "A",
     "In the Quag Two a straight plain alphabet is run against a keyed cipher alphabet.",
     "JICIC OSLYK ILFVC HEBDX CCORJ IOEWA FMWKK TXBGW HRJIB KEDBJ WZABU XWHEH UXOXC U"),
    ("3", "AUTOMOBILE", "", "HIGHWAY", "A",
     "The same keyed alphabet is used for plain and cipher alphabets.",
     "KRSLW MITJD VIABM RGQMT MLLIV IFUIX RHTNY ONVRH HIIIR MCAOV EI"),
    ("4", "SENSORY", "PERCEPTION", "EXTRA", "S",
     "This one employs three keywords", "VBMRF CYISP MPBRR HEICX RREIG DX"),
    ("1", "PAULBRANDT", "", "BRANDT", "A", MOON, "HIFUFCIRFKUYKYJPFQSSHZMMQONGKFKTNDQAWDJSKFKVJNHCLIRUCXOWHGUYIDJDUKG"),
    ("2", "PAULBRANDT", "", "BRANDT", "C", MOON, "RMGXKEVLGUQQNWLJKBKXOFCYGADWYHNIDKHZYELMYHNSLBWEDMHXSXEKOWQQVELKQSJ"),
    ("3", "PAULBRANDT", "", "BRANDT", "P", MOON, "FXDIEOGNDBZIIHFCENWDCQMUSLJPJVITJXVKPOFGJVIEFDGOJXQIDHOFCPZIGOFXZPE"),
    ("4", "PAULBRANDT", "BRANDT", "COUNTRY", "P", MOON, "KFBIFICEWQVIICOSXRXNCSBLSNMQLNDCSQJLJEKIGIOVDDHIGYFANHMDLHJGKLFXFJG"),
]


def _letters(text: str) -> str:
    return re.sub(r"[^A-Z]", "", text.upper())


def _run(**inputs):
    return QuagmireCipherPlugin().execute(inputs)


@pytest.mark.parametrize("variant, keyword, keyword2, indicator, reference, plain, cipher", VECTORS)
def test_reference_vectors(variant, keyword, keyword2, indicator, reference, plain, cipher) -> None:
    keys = dict(variant=variant, keyword=keyword, keyword2=keyword2, indicator=indicator, reference=reference)
    encoded = _run(text=plain, mode="encode", **keys)["results"][0]["text_output"]
    assert _letters(encoded) == _letters(cipher)
    decoded = _run(text=cipher, **keys)["results"][0]["text_output"]
    assert _letters(decoded) == _letters(plain)


def test_aca_tableau_rows() -> None:
    plain, cipher = MODULE.alphabets("1", "SPRINGFEVER")
    assert plain == "SPRINGFEVABCDHJKLMOQTUWXYZ"
    # ligne 1 de la fiche : W X Y Z A B… sous S P R I N G…
    row = "".join(cipher[(i + MODULE.shifts(plain, cipher, "F")[0]) % 26] for i in range(26))
    assert row == "WXYZABCDEFGHIJKLMNOPQRSTUV"


def test_punctuation_is_kept() -> None:
    keys = dict(variant="3", keyword="AUTOMOBILE", indicator="HIGHWAY")
    encoded = _run(text="Rendez-vous, 12 h !", mode="encode", **keys)["results"][0]["text_output"]
    assert encoded[6] == "-" and ", 12 " in encoded and encoded.endswith(" !")
    assert _run(text=encoded, **keys)["results"][0]["text_output"] == "RENDEZ-VOUS, 12 H !"


@pytest.mark.parametrize("variant, keyword, cipher, indicator", [
    ("1", "SPRINGFEVER", VECTORS[0][6], "FLOWER"),
    ("2", "SPRINGFEVER", VECTORS[1][6], "FLOWER"),
    ("3", "AUTOMOBILE", VECTORS[2][6], "HIGHWAY"),
    ("1", "PAULBRANDT", VECTORS[4][6], "BRANDT"),
])
def test_indicator_is_found_when_keyword_known(variant, keyword, cipher, indicator) -> None:
    result = _run(text=cipher, variant=variant, keyword=keyword)
    assert result["status"] == "ok", result["summary"]
    assert result["results"][0]["parameters"]["indicator"] == indicator


def test_keyword_is_found_when_indicator_known() -> None:
    result = _run(text=VECTORS[2][6], variant="3", indicator="HIGHWAY")
    assert result["results"][0]["parameters"]["keyword"] == "AUTOMOBILE"
    # mot-clé absent du dictionnaire : à proposer
    proposed = _run(text=VECTORS[0][6], variant="1", indicator="FLOWER", candidate_keys="SPRINGFEVER")
    assert proposed["results"][0]["parameters"]["keyword"] == "SPRINGFEVER"


def test_reference_letter_search() -> None:
    result = _run(text=VECTORS[3][6], variant="4", keyword="SENSORY", keyword2="PERCEPTION", indicator="EXTRA", reference="auto")
    assert result["results"][0]["parameters"]["reference"] == "S"
    assert _letters(result["results"][0]["text_output"]) == "THISONEEMPLOYSTHREEKEYWORDS"


def test_french_message_round_trip_and_crack() -> None:
    message = "LE TRESOR SE TROUVE SOUS LE VIEUX PONT DE PIERRE AU BORD DE LA RIVIERE"
    encoded = _run(text=message, mode="encode", variant="2", keyword="GEOCACHE", indicator="NORD")["results"][0]["text_output"]
    found = _run(text=encoded, variant="2", keyword="GEOCACHE")["results"][0]
    assert found["text_output"] == message and found["parameters"]["indicator"] == "NORD"


def test_candidate_keywords_without_any_key() -> None:
    result = _run(text=VECTORS[2][6], variant="3", candidate_keys="VOITURE, AUTOMOBILE, GEOCACHE")
    assert result["results"][0]["parameters"]["keyword"] == "AUTOMOBILE"


def test_errors() -> None:
    assert _run(text=VECTORS[0][6], variant="5")["status"] == "error"
    assert _run(text=VECTORS[0][6], variant="1")["status"] == "error"  # aucune clé
    assert _run(text="abc", variant="4", keyword="X", indicator="AB", mode="encode")["status"] == "error"
