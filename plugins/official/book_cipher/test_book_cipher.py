from __future__ import annotations

from plugins.testing import load_plugin_class, load_plugin_module

BookCipherPlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)

# Lignes numérotées pour suivre les tests :
# 1 : Bienvenue sur cette cache du vieux moulin.
# 2 : Le meunier y cachait autrefois ses économies,
#     (ligne vide : nouveau paragraphe)
# 3 : sous une pierre plate, au nord de la roue.
# 4 : Suivez le ruisseau jusqu'à l'ancien pont.
BOOK = """Bienvenue sur cette cache du vieux moulin.
Le meunier y cachait autrefois ses économies,

sous une pierre plate, au nord de la roue.
Suivez le ruisseau jusqu'à l'ancien pont."""


def _run(**inputs):
    return BookCipherPlugin().execute({"source_text": BOOK, **inputs})


def _best(**inputs):
    result = _run(**inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]


def test_reference_parsing() -> None:
    assert MODULE.parse_references("3-2 5-1, 12.4.1; 7 / 2\n8:3") == [(3, 2), (5, 1), (12, 4, 1), (7, 2), (8, 3)]


def test_line_word_letters_and_words() -> None:
    # 3-6 « nord » (sous une pierre plate au nord), 4-1 « Suivez », 2-1 « Le »
    assert _best(codes="3-6 4-1 2-1", reference_format="line_word", output="words")["text_output"] == "nord Suivez Le"
    assert _best(codes="3-6 4-1 2-1", reference_format="line_word", output="letters")["text_output"] == "nSL"


def test_word_and_letter_counts_across_the_text() -> None:
    assert _best(codes="7 1", reference_format="word", output="words")["text_output"] == "moulin Bienvenue"
    assert _best(codes="1 2 3", reference_format="letter")["text_output"] == "Bie"


def test_word_letter_and_line_word_letter() -> None:
    assert _best(codes="7-2 7-3", reference_format="word_letter")["text_output"] == "ou"
    # ligne 2, mot 7 « économies », lettre 1 : « é » (accents conservés)
    assert _best(codes="2-7-1", reference_format="line_word_letter")["text_output"] == "é"


def test_paragraphs() -> None:
    # Paragraphe 2 = lignes 3 et 4 ; mot 1 « sous », ligne 2 mot 3 « ruisseau ».
    assert _best(codes="2-1", reference_format="paragraph_word", output="words")["text_output"] == "sous"
    assert _best(codes="2.2.3", reference_format="paragraph_line_word", output="words")["text_output"] == "ruisseau"


def test_zero_based_and_out_of_range() -> None:
    assert _best(codes="0-0", reference_format="line_word", output="words", zero_based=True)["text_output"] == "Bienvenue"
    best = _best(codes="1-1 99-1", reference_format="line_word", output="words")
    assert best["text_output"] == "Bienvenue ?"
    assert best["metadata"]["out_of_range"] == 1


def test_auto_tries_every_compatible_format_and_prefers_in_range_ones() -> None:
    result = _run(codes="3-7 4-1 2-1")

    formats = {(r["parameters"]["reference_format"], r["parameters"]["output"]) for r in result["results"]}
    assert ("line_word", "words") in formats and ("word_letter", "letters") in formats
    assert result["results"][0]["metadata"]["out_of_range"] == 0


def test_html_source_lines() -> None:
    html = "<p>Bienvenue sur cette cache<br>Le <b>meunier</b> dort</p><p>Au nord du pont</p>"
    best = _best(codes="2-2 3-2", source_text=html, reference_format="line_word", output="words")
    assert best["text_output"] == "meunier nord"


def test_errors() -> None:
    assert _run(codes="")["status"] == "error"
    assert _run(codes="1-2", source_text="")["status"] == "error"
    assert _run(codes="abc")["status"] == "error"
    assert _run(codes="1-2 3")["status"] == "error"  # tailles mélangées en auto
    assert _run(codes="1-2", reference_format="word")["status"] == "error"  # 2 nombres pour « mot »
