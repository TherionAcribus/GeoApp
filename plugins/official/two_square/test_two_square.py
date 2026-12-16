from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class

TwoSquarePlugin = load_plugin_class(__file__)
WIKIPEDIA = {"key1": "EXAMPLE", "key2": "KEYWORD", "alphabet_mode": "Q_OMITTED"}


def _run(**inputs):
    return TwoSquarePlugin().execute(inputs)


def _output(**inputs) -> str:
    result = _run(**inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]["text_output"]


def test_wikipedia_vertical_vector_with_transparencies() -> None:
    # « HE » et « AN » restent inchangés (même colonne).
    assert _output(text="HELPMEOBIWANKENOBI", mode="encode", **WIKIPEDIA) == "HEDLXWSDJYANHOTKDG"
    assert _output(text="HEDLXWSDJYANHOTKDG", **WIKIPEDIA) == "HELPMEOBIWANKENOBI"


@pytest.mark.parametrize("arrangement, same_row", [("vertical", "reverse"), ("horizontal", "keep")])
def test_unambiguous_variants_roundtrip(arrangement: str, same_row: str) -> None:
    message = "Rendez-vous au vieux moulin a midi pres du pont"
    keys = {"key1": "GEOCACHE", "key2": "MYSTERE", "arrangement": arrangement, "same_row": same_row}
    encoded = _output(text=message, mode="encode", **keys)
    assert _output(text=encoded, **keys) == message


def test_horizontal_same_row_is_reversed() -> None:
    # Carrés EXAMPLE / KEYWORD : E (ligne 1 à gauche) et K (ligne 1 à droite) -> « KE ».
    assert _output(text="EK", mode="encode", arrangement="horizontal", **WIKIPEDIA) == "KE"


def test_horizontal_reverse_rule_picks_the_plausible_reading() -> None:
    message = "LES COORDONNEES FINALES SONT CACHEES DANS LE TEXTE DE LA CHANSON"
    keys = {"key1": "GEOCACHE", "key2": "MYSTERE", "arrangement": "horizontal"}
    encoded = _output(text=message, mode="encode", **keys)

    result = _run(text=encoded, **keys)

    best = result["results"][0]["text_output"]
    differing = sum(a != b for a, b in zip(best, message))
    assert differing <= 2  # au plus une paire ambiguë mal lue
    assert len(result["results"]) >= 2  # les lectures alternatives sont proposées


def test_auto_arrangement_on_decode() -> None:
    encoded = _output(text="RENDEZ VOUS AU MOULIN", mode="encode", key1="GEOCACHE", key2="MYSTERE")
    result = _run(text=encoded, key1="GEOCACHE", key2="MYSTERE", arrangement="auto")
    assert any(r["text_output"] == "RENDEZ VOUS AU MOULIN" for r in result["results"])


def test_errors() -> None:
    assert _run(text="ABC", key1="A", key2="B", arrangement="diagonal")["status"] == "error"
    assert _run(text="ABC", key1="A", key2="B", arrangement="horizontal", same_row="swap")["status"] == "error"
