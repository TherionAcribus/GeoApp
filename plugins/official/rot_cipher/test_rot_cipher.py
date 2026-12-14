from __future__ import annotations

from plugins.testing import load_plugin_class

RotCipherPlugin = load_plugin_class(__file__)


def _run(**inputs):
    return RotCipherPlugin().execute(inputs)


def _by_variant(result):
    return {r["parameters"]["variant"]: r["text_output"] for r in result["results"]}


def test_rot47_reference_vector() -> None:
    # Vecteur de référence classique (dCode, CacheSleuth, GC Wizard).
    result = _run(text="Hello World!", variant="rot47")

    assert result["status"] == "ok"
    assert result["results"][0]["text_output"] == "w6==@ (@C=5P"


def test_rot47_is_an_involution_and_keeps_spaces_and_accents() -> None:
    text = "N 48° 51.234 E 002° 21.456 — été"
    once = _run(text=text, variant="rot47", mode="encode")["results"][0]["text_output"]
    twice = _run(text=once, variant="rot47")["results"][0]["text_output"]

    assert twice == text
    assert " " in once and "°" in once and "é" in once  # hors plage 33-126 : inchangés


def test_rot5_rot13_rot18() -> None:
    variants = _by_variant(_run(text="Nord 4859", variant="all"))

    assert variants["rot13"] == "Abeq 4859"
    assert variants["rot5"] == "Nord 9304"
    assert variants["rot18"] == "Abeq 9304"
    assert variants["rot47"] == "}@C5 cgdh"


def test_all_skips_variants_that_change_nothing() -> None:
    variants = _by_variant(_run(text="BONJOUR"))

    assert "rot5" not in variants  # pas de chiffre
    assert variants["rot13"] == "OBAWBHE"
    assert variants["rot18"] == "OBAWBHE"


def test_errors() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="12", variant="rot13")["status"] == "error"  # rien à décaler
    assert _run(text="abc", variant="rot99")["status"] == "error"
