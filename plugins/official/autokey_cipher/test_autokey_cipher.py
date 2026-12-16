from __future__ import annotations

from typing import Any, Dict

import pytest

from plugins.testing import load_plugin_class

AutokeyCipherPlugin = load_plugin_class(__file__)


def _run(**inputs: Any) -> Dict[str, Any]:
    return AutokeyCipherPlugin().execute(inputs)


def _encode(text: str, key: str, **options: Any) -> str:
    return _run(text=text, mode="encode", key=key, **options)["results"][0]["text_output"]


def test_reference_vector() -> None:
    # Wikipédia : amorce QUEENLY
    assert _encode("attack at dawn", "QUEENLY") == "qnxepv yt wtwp"
    assert _run(text="QNXEPVYTWTWP", key="QUEENLY")["results"][0]["text_output"] == "ATTACKATDAWN"


@pytest.mark.parametrize("variant", ["vigenere", "beaufort", "beaufort_german"])
@pytest.mark.parametrize("source", ["plaintext", "ciphertext"])
def test_roundtrip(variant: str, source: str) -> None:
    plain = "Le trésor est caché, cherchez bien !"
    cipher = _encode(plain, "CLE", variant=variant, source=source)

    decoded = _run(text=cipher, key="CLE", variant=variant, source=source)["results"][0]["text_output"]

    assert decoded == "Le tresor est cache, cherchez bien !"


def test_key_continues_with_the_plaintext() -> None:
    # Amorce « B » : la 1re lettre est décalée de 1, chaque suivante de la lettre claire précédente.
    assert _encode("ABC", "B") == "BBD"
    assert _encode("ABC", "B", source="ciphertext") == "BCE"


def test_decode_without_key_cracks_the_primer() -> None:
    plain = "RENDEZ VOUS AU PIED DU VIEUX CHENE A COTE DE LA FONTAINE DU VILLAGE"
    cipher = _encode(plain, "QWZRT")

    result = _run(text=cipher, seed=1)

    best = result["results"][0]
    assert best["text_output"] == plain
    assert best["parameters"]["key"] == "QWZRT"
    assert best["metadata"]["cipher"] == "vigenere_autokey_plaintext"


def test_crack_on_ciphertext_source_warns_about_the_first_letters() -> None:
    plain = "LOOKFORASMALLMAGNETICCONTAINERBEHINDTHEINFORMATIONBOARD"
    cipher = _encode(plain, "GEOCACHING", source="ciphertext")

    best = _run(text=cipher, source="ciphertext", seed=1)["results"][0]

    assert len(best["parameters"]["key"]) == 10
    assert best["text_output"][10:] == plain[10:]
    assert any("premières lettres" in warning for warning in best["metadata"]["warnings"])


def test_errors() -> None:
    assert _run(text="", key="A")["status"] == "error"
    assert _run(text="ABC", mode="encode", key="")["status"] == "error"
    assert _run(text="ABC", key="A", variant="porta")["status"] == "error"
    assert _run(text="ABC", key="A", source="key")["status"] == "error"
