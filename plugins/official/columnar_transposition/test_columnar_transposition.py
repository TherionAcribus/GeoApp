from __future__ import annotations

from typing import Any, Dict

from plugins.testing import load_plugin_class

ColumnarTranspositionPlugin = load_plugin_class(__file__)

PLAIN = "WE ARE DISCOVERED. FLEE AT ONCE"


def _run(**inputs: Any) -> Dict[str, Any]:
    return ColumnarTranspositionPlugin().execute(inputs)


def _out(**inputs: Any) -> str:
    return _run(**inputs)["results"][0]["text_output"]


# ----------------------------------------------------------------------
# Références (Wikipédia)
# ----------------------------------------------------------------------
def test_irregular_grid_reference() -> None:
    assert _out(text=PLAIN, mode="encode", key="ZEBRAS") == "EVLNACDTESEAROFODEECWIREE"


def test_padded_grid_reference_with_nulls() -> None:
    assert _out(text=PLAIN, mode="encode", key="ZEBRAS", filler="QKJEU") == "EVLNEACDTKESEAQROFOJDEECUWIREE"


def test_myszkowski_reference() -> None:
    assert _out(text=PLAIN, mode="encode", key="TOMATO", variant="myszkowski") == "ROFOACDTEDSEEEACWEIVRLENE"
    assert _out(text="ROFOACDTEDSEEEACWEIVRLENE", key="TOMATO", variant="myszkowski") == "WEAREDISCOVEREDFLEEATONCE"


def test_double_transposition_reference() -> None:
    assert _out(text=PLAIN, mode="encode", key="ZEBRAS", key2="STRIPE") == "CAEENSOIAEDRLEFWEDREEVTOC"
    assert _out(text="CAEEN SOIAE DRLEF WEDRE EVTOC", key="ZEBRAS", key2="STRIPE") == "WEAREDISCOVEREDFLEEATONCE"


def test_numeric_key_is_the_reading_order() -> None:
    # ZEBRAS = colonnes lues dans l'ordre 6 3 2 4 1 5
    assert _out(text="EVLNACDTESEAROFODEECWIREE", key="6 3 2 4 1 5") == "WEAREDISCOVEREDFLEEATONCE"
    assert _out(text="EVLNACDTESEAROFODEECWIREE", key="632415") == "WEAREDISCOVEREDFLEEATONCE"


def test_all_characters_mode_keeps_spaces_and_digits() -> None:
    cipher = _out(text="N 48 12.345", mode="encode", key="CLE", characters="all")

    assert sorted(cipher) == sorted("N 48 12.345")
    assert _out(text=cipher, key="CLE", characters="all") == "N 48 12.345"


# ----------------------------------------------------------------------
# Cassage sans clé
# ----------------------------------------------------------------------
def test_crack_random_order() -> None:
    plain = "RENDEZVOUSAUPIEDDUVIEUXCHENEACOTEDELAFONTAINEDUVILLAGE"
    cipher = _out(text=plain, mode="encode", key="5 4 3 1 2")

    result = _run(text=cipher, seed=1)

    best = result["results"][0]
    # Un ordre « tourné » donne le même texte décalé d'une lettre : le découpage en mots tranche.
    assert best["text_output"] == plain
    assert best["metadata"]["column_order"] == "5 4 3 1 2"


def test_crack_long_key_by_local_search() -> None:
    plain = (
        "FELICITATIONSVOUSAVEZTROUVELACLEDECETTEENIGMELESCOORDONNEESFINALESSONT"
        "NORDQUARANTEHUITDEGRESDOUZEVIRGULETROISCENTQUATRE"
    )
    cipher = _out(text=plain, mode="encode", key="3 9 1 10 6 2 8 4 7 5")

    best = _run(text=cipher, seed=1)["results"][0]

    assert best["text_output"] == plain
    assert best["metadata"]["method"] == "recherche locale"


def test_crack_myszkowski_with_a_dictionary_word() -> None:
    plain = "LOOKFORASMALLMAGNETICCONTAINERBEHINDTHEINFORMATIONBOARDNEARTHECARPARK"
    cipher = _out(text=plain, mode="encode", key="BALLOON", variant="myszkowski")

    best = _run(text=cipher, variant="myszkowski", seed=1)["results"][0]

    assert best["text_output"] == plain
    assert best["parameters"]["variant"] == "myszkowski"
    assert best["metadata"]["method"] == "dictionnaire"


def test_ambiguous_rotation_is_offered_as_an_alternative() -> None:
    # « LES » en tête ou en queue : même coût de découpage, les deux lectures sont proposées.
    plain = "LESCOORDONNEESFINALESSONTNORDQUARANTEHUITDEGRESETDOUZEMINUTES"
    cipher = _out(text=plain, mode="encode", key="4 3 2 1 6 5")

    outputs = [r["text_output"] for r in _run(text=cipher, seed=1)["results"][:3]]

    assert plain in outputs


# ----------------------------------------------------------------------
# Erreurs
# ----------------------------------------------------------------------
def test_errors() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="ABCDEF", mode="encode")["status"] == "error"
    assert _run(text="ABCDEF", key="A")["status"] == "error"
    assert _run(text="ABCDEF", key2="CLE")["status"] == "error"
    assert "trop court" in _run(text="ABCDE")["summary"]
    assert _run(text="ABCDEF", key="CLE", variant="route")["status"] == "error"
