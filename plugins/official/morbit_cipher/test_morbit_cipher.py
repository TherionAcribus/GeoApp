from __future__ import annotations

from typing import Any, Dict
from plugins.testing import load_plugin_class


def test_boxentriq_secretkey_example() -> None:
    MorbitCipherPlugin = load_plugin_class(__file__)
    plugin = MorbitCipherPlugin()

    encoded: Dict[str, Any] = plugin.execute(
        {
            "text": "ONCE UPON A TIME",
            "mode": "encode",
            "key": "SECRETKEY",
        }
    )

    assert encoded["status"] == "ok"
    assert encoded["results"][0]["parameters"]["permutation"] == "721638549"
    assert encoded["results"][0]["text_output"] == "38642 11525 31386 92987 481"


def test_decode_boxentriq_secretkey_example() -> None:
    MorbitCipherPlugin = load_plugin_class(__file__)
    plugin = MorbitCipherPlugin()

    decoded: Dict[str, Any] = plugin.execute(
        {
            "text": "38642 11525 31386 92987 481",
            "mode": "decode",
            "key": "SECRETKEY",
            "strict": "strict",
        }
    )

    assert decoded["status"] == "ok"
    assert decoded["results"][0]["text_output"] == "ONCE UPON A TIME"


def test_digit_permutation_key_matches_keyword_key() -> None:
    MorbitCipherPlugin = load_plugin_class(__file__)
    plugin = MorbitCipherPlugin()

    keyword: Dict[str, Any] = plugin.execute({"text": "HELLO 2026", "mode": "encode", "key": "SECRETKEY"})
    digits: Dict[str, Any] = plugin.execute({"text": "HELLO 2026", "mode": "encode", "key": "721638549"})

    assert keyword["status"] == "ok"
    assert digits["status"] == "ok"
    assert keyword["results"][0]["text_output"] == digits["results"][0]["text_output"]


def test_invalid_key_is_rejected() -> None:
    MorbitCipherPlugin = load_plugin_class(__file__)
    plugin = MorbitCipherPlugin()

    result: Dict[str, Any] = plugin.execute({"text": "12345", "mode": "decode", "key": "ABC"})

    assert result["status"] == "error"
    assert "Cle Morbit requise" in result["summary"]


def test_detect_digits() -> None:
    MorbitCipherPlugin = load_plugin_class(__file__)
    plugin = MorbitCipherPlugin()

    result: Dict[str, Any] = plugin.execute({"text": "38642 11525", "mode": "detect", "strict": "strict"})

    assert result["status"] == "ok"
    assert result["results"][0]["metadata"]["is_match"] is True


# ----------------------------------------------------------------------
# Vecteurs de référence et cassage sans clé
# (fiche MORBIT de l'ACA : WISECRACK ; guide de CryptoCrack : LOVEBIRDS)
# ----------------------------------------------------------------------
ACA = "27435 88151 28274 65679 378"
LOVEBIRDS = "65217 54979 59237 37432 58395 75414 69337 85758 68557 62939 69939 23737 4325"


def _morbit(**inputs):
    from plugins.testing import load_plugin_class as _load

    return _load(__file__)().execute(inputs)


def test_reference_vectors_with_key() -> None:
    assert _morbit(text=ACA, mode="decode", key="WISECRACK")["results"][0]["text_output"] == "ONCE UPON A TIME"
    lovebirds = _morbit(text=LOVEBIRDS, mode="decode", key="LOVEBIRDS")["results"][0]["text_output"]
    assert lovebirds == "LOVE IS GRAND DIVORCE IS A HUNDRED GRAND"


def test_crack_reference_vectors_without_key() -> None:
    aca = _morbit(text=ACA, mode="decode")["results"][0]
    assert aca["text_output"] == "ONCE UPON A TIME"
    assert aca["parameters"]["key"] == "958427136"  # WISECRACK
    lovebirds = _morbit(text=LOVEBIRDS, mode="decode")["results"][0]
    assert lovebirds["text_output"] == "LOVE IS GRAND DIVORCE IS A HUNDRED GRAND"
    assert lovebirds["parameters"]["key"] == "569314728"  # LOVEBIRDS


def test_crack_french_message() -> None:
    encoded = _morbit(text="Le tresor est sous le pont", mode="encode", key="GEOCACHER")["results"][0]["text_output"]
    assert _morbit(text=encoded, mode="decode")["results"][0]["text_output"] == "LE TRESOR EST SOUS LE PONT"


def test_encode_still_requires_a_key() -> None:
    assert _morbit(text="SOS", mode="encode")["status"] == "error"
