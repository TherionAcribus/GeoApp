"""Tests du plugin genetic_code.

Exemples de référence : page « Basentripletts » de kryptografie.de (codons
et pseudo-code ADN pour « Beispielklartext »).
"""

from __future__ import annotations

from plugins.testing import load_plugin_class, load_plugin_module

GeneticCodePlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)

CODONS_EXAMPLE = "CCG GAG AUA UCG CCG AUA GAG CUA AAG CUA GCA CGA ACC GAG UAC ACC"
PSEUDO_EXAMPLE = "AAC CTT GAT GTC GGG GAT CTT GCG GCC GCG CGT GTA GTT CTT TAT GTT"


def _run(**inputs):
    return GeneticCodePlugin().execute(inputs)


def _best(**inputs) -> str:
    result = _run(**inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]["text_output"]


def test_tables_are_complete() -> None:
    assert len(MODULE.CODON_TABLE) == 64
    assert sorted(MODULE.CODON_TABLE.values()).count("*") == 3
    assert len(set(MODULE.PSEUDO_DNA.values())) == 64
    assert MODULE.PSEUDO_DNA["ATG"] == " " and MODULE.PSEUDO_DNA["GTG"] == "."
    assert MODULE.PSEUDO_DNA["AAA"] == "A" and MODULE.PSEUDO_DNA["TTT"] == "9"


def test_codons_example_from_kryptografie() -> None:
    assert _best(text=CODONS_EXAMPLE) == "PEISPIELKLARTEYT"
    # en ADN (T au lieu de U), sans espaces : même résultat dans le cadre 0
    assert _best(text=CODONS_EXAMPLE.replace("U", "T").replace(" ", "")) == "PEISPIELKLARTEYT"


def test_pseudo_dna_example_from_kryptografie() -> None:
    assert _best(text=PSEUDO_EXAMPLE) == "Beispielklartext"
    encoded = _run(text="Beispielklartext", mode="encode", variant="pseudo_dna")
    assert encoded["results"][0]["text_output"] == PSEUDO_EXAMPLE


def test_output_formats_and_stop_codons() -> None:
    assert _best(text="AUG GGC UAA", variant="codons") == "MG*"
    assert _best(text="AUG GGC UAA", variant="codons", stop="space") == "MG "
    assert _best(text="AUG GGC UAA", variant="codons", output="three_letter") == "Met-Gly-Stop"
    assert _best(text="CCG GAG", variant="codons", output="name") == "proline, acide glutamique"
    assert _best(text="UGA UAG", variant="codons", extended=True) == "UO"


def test_strands_and_frames() -> None:
    # brin complémentaire de AUG GGC = UAC CCG
    result = _run(text="TAC CCG", variant="codons", strand="complement")
    assert result["results"][0]["text_output"] == "MG"
    frames = _run(text="XATGGGCTAA", variant="codons", frame="1")  # X ignoré, cadre 1 = TGG GCT AA
    assert frames["results"][0]["text_output"] == "WA"
    assert "base(s) en trop" in frames["results"][0]["metadata"]["description"]


def test_three_letter_abbreviations() -> None:
    assert _best(text="Met-His-Gly-Stop", variant="three_letter") == "MHG*"
    assert _best(text="GlyGluAsnGluThr") == "GENET"
    assert _run(text="Bonjour", variant="three_letter")["status"] == "error"


def test_encode_codons() -> None:
    result = _run(text="Mega", mode="encode")
    assert result["results"][0]["text_output"] == "ATG GAA GGT GCT"
    rna = _run(text="Mega", mode="encode", alphabet="rna")
    assert rna["results"][0]["text_output"] == "AUG GAA GGU GCU"
    # J, O, U sans équivalent : omis et signalés ; l'espace devient un stop
    spaced = _run(text="JO MAGE", mode="encode", stop="space")
    assert spaced["results"][0]["text_output"] == "TAA ATG GCT GGT GAA"
    assert "JO" in spaced["summary"]


def test_round_trip_codons() -> None:
    message = "THE QVICK DRAWN FAWN"  # sans B, J, O, U, X, Z (pas d'acide aminé)
    encoded = _run(text=message, mode="encode", stop="space")["results"][0]["text_output"]
    assert _best(text=encoded, variant="codons", stop="space") == message


def test_plain_text_is_rejected_in_auto_mode() -> None:
    assert _run(text="bonjour le monde")["status"] == "error"
