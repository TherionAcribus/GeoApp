"""Tests du plugin route_transposition : exemple de l'ACA, routes, cassage."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

RouteTranspositionPlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)


def _run(**inputs):
    return RouteTranspositionPlugin().execute(inputs)


def test_aca_example():
    """Écrit en diagonales alternées, relevé en spirale horaire (fiche ACA)."""
    write, read = ("snake_diagonal", "tl"), ("spiral_cw", "tl")
    assert M.encrypt("THEREAREMANYROUTES", 6, 3, write, read) == "THARYRESTUAMREEENO"
    result = _run(text="THARY RESTU AMREE ENO.", rows=6, cols=3, write_route=write[0], write_corner=write[1],
                  read_route=read[0], read_corner=read[1])
    assert result["results"][0]["text_output"] == "THEREAREMANYROUTES"


@pytest.mark.parametrize("route", sorted(M.ROUTES))
@pytest.mark.parametrize("corner", sorted(M.CORNERS))
def test_every_route_visits_every_cell_once(route, corner):
    cells = M.route_cells(route, corner, 4, 5)
    assert sorted(cells) == [(r, c) for r in range(4) for c in range(5)]


def test_route_starts_and_ends():
    assert M.route_cells("spiral_cw", "tr", 3, 4)[:4] == [(0, 3), (1, 3), (2, 3), (2, 2)]
    assert M.route_cells("spiral_ccw", "tl", 3, 4)[:3] == [(0, 0), (1, 0), (2, 0)]
    assert M.route_cells("spiral_cw_out", "tl", 3, 4)[-1] == (0, 0)
    assert M.route_cells("snake_rows", "br", 2, 3) == [(1, 2), (1, 1), (1, 0), (0, 0), (0, 1), (0, 2)]


def test_encode_pads_the_block():
    result = _run(text="ABCDEFG", mode="encode", rows=2, cols=4, write_route="rows", read_route="cols")
    assert result["results"][0]["text_output"] == "AEBFC GDX"


def test_crack():
    plain = "LACACHESETROUVEAUPIEDDUGRANDCHENEPRESDELAFONTAINEDUVILLAGEXX"
    cipher = M.encrypt(plain, 6, 10, ("snake_rows", "br"), ("spiral_ccw_out", "tr"))
    result = _run(text=cipher)
    assert result["results"][0]["text_output"] == plain


def test_prime_length_cannot_be_cracked():
    assert _run(text="ABCDEFGHIJKLM")["status"] == "error"
