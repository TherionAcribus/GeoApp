"""Tests du plugin turning_grille : exemple de dCode, chiffrés de Wikipédia, tailles impaires, Cardan."""

from __future__ import annotations

import random

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

TurningGrillePlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)

DCODE_GRILLE = "..../..XX/...X/X..."
# Wikipédia (en), « Grille (cryptography) » : le même message, grille 8 × 8 tournée dans les deux sens.
WIKI_CLOCKWISE = "ITIT ILOH GEHE TCDF LENS IIST FANB FSET EPES HENN URRE NEEN TRCG PR&I ODCT SLOE"
WIKI_ANTICLOCKWISE = "LEIT CIAH GTHE TIDF LENB IIET FONS FSST URES NEDN EPRE HEEN TRTG PROI ONEC SL&C"
WIKI_PLAIN = "THEFLEISSNERGRILLECANBETURNEDTOEIGHTDIFFERENTPOSITIONSSTEPHENC&C"


def _run(**inputs):
    return TurningGrillePlugin().execute(inputs)


def test_dcode_example():
    """dCode : FLEISSNERGRILLE (+ G de remplissage) -> SLLRGEFLRISEINEG, sens horaire."""
    n, holes = M.parse_grille(DCODE_GRILLE)
    assert M.encrypt("FLEISSNERGRILLEG", n, holes, True) == "SLLRGEFLRISEINEG"
    result = _run(text="SLLRG EFLRI SEINE G", grille=DCODE_GRILLE, direction="clockwise")
    assert result["results"][0]["text_output"] == "FLEISSNERGRILLEG"


def test_quadrant_shorthand():
    n, holes = M.parse_grille("3122")
    assert n == 4 and sorted(holes) == [(0, 1), (0, 2), (1, 2), (3, 3)]


def test_bad_grille_is_reported():
    assert _run(text="ABCDEFGHIJKLMNOP", grille="X.../X.../..../....")["status"] == "error"
    assert _run(text="ABCDEFGHIJKLMNOP", grille="XX../..../..../....")["status"] == "error"


@pytest.mark.parametrize("ciphertext, direction", [(WIKI_CLOCKWISE, "clockwise"), (WIKI_ANTICLOCKWISE, "counterclockwise")])
def test_wikipedia_ciphertexts_are_cracked(ciphertext, direction):
    result = _run(text=ciphertext)
    best = result["results"][0]
    assert best["text_output"] == WIKI_PLAIN
    assert best["parameters"]["direction"] == direction
    # la grille trouvée redonne le texte
    again = _run(text=ciphertext, grille=best["parameters"]["grille"], direction=direction)
    assert again["results"][0]["text_output"] == WIKI_PLAIN


@pytest.mark.parametrize("n", [4, 5, 6, 7, 10])
@pytest.mark.parametrize("clockwise", [True, False])
def test_round_trip(n, clockwise):
    rng = random.Random(n)
    holes = [orbit[rng.randrange(4)] for orbit in M.orbits(n)]
    if n % 2:
        holes.append((n // 2, n // 2))
    grille = M.grille_text(n, holes)
    direction = "clockwise" if clockwise else "counterclockwise"
    plain = "RENDEZVOUSAUPONTNORDAMINUITAVECLESDOCUMENTSETLACARTEDUTRESOR" * 2
    encoded = _run(text=plain, mode="encode", grille=grille, direction=direction)["results"][0]["text_output"]
    decoded = _run(text=encoded, grille=grille, direction=direction)["results"][0]["text_output"]
    assert decoded.startswith(plain)


def test_crack_small_grille():
    n, holes = M.parse_grille("2413")
    cipher = M.encrypt("THISISASECRETMSG", n, holes, True)
    assert _run(text=cipher)["results"][0]["text_output"] == "THISISASECRETMSG"


def test_cardan():
    text = "LE CHAT DORT\nIL FAIT BEAU\nSOUS LA PLUIE"
    mask = "X...X......./....X.X...../X..X....X..."
    assert _run(text=text, grille=mask, grille_type="cardan")["results"][0]["text_output"] == "LHATSSP"
