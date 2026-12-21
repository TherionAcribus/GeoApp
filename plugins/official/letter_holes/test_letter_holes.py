"""Tests du plugin letter_holes : convention, options de police, sorties."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

LetterHolesPlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)


def _run(**inputs):
    return LetterHolesPlugin().execute(inputs)


@pytest.mark.parametrize("chars, expected", [
    ("ABCDEFGHIJKLMNOPQRSTUVWXYZ", 8),  # A B(2) D O P Q R
    ("abcdefghijklmnopqrstuvwxyz", 8),  # a b d e g o p q
    ("0123456789", 6),  # 0 4 6 8(2) 9
])
def test_alphabets(chars, expected):
    assert sum(M.holes(c) for c in chars) == expected


def test_accents_and_ligatures():
    assert [M.holes(c) for c in "ÀéôŒæ"] == [1, 1, 1, 1, 2]


def test_font_options():
    assert M.holes("4", four_open=True) == 0
    assert M.holes("g", double_g=True) == 2
    assert M.holes("&") == 0 and M.holes("&", symbols=True) == 2


def test_words_total_and_letters():
    result = _run(text="Quarante huit degrés")
    assert [r["text_output"] for r in result["results"]] == ["4 0 4", "8", "10101001 0000 111010"]
    assert result["results"][0]["metadata"]["total"] == 8


def test_case_option():
    assert _run(text="Bébé", case="upper")["results"][0]["text_output"] == "4"  # B E B E
    assert _run(text="Bébé", case="lower")["results"][0]["text_output"] == "4"  # b é b é


def test_output_choice_puts_total_first():
    assert _run(text="BOB ET ODE", output="total")["results"][0]["text_output"] == "7"


def test_symbols_join_words_only_when_counted():
    assert _run(text="A&B")["results"][0]["text_output"] == "1 2"
    assert _run(text="A&B", count_symbols=True)["results"][0]["text_output"] == "5"


def test_empty_text():
    assert _run(text="  !! ")["status"] == "error"
