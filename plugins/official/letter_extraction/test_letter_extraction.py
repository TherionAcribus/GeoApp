from __future__ import annotations

from plugins.testing import load_plugin_class

LetterExtractionPlugin = load_plugin_class(__file__)

POEM = """Nous marchions sous les arbres,
Oubliant la pluie du matin,
Rêvant d'un trésor caché,
Dans le creux d'un vieux chemin."""


def _run(**inputs):
    return LetterExtractionPlugin().execute(inputs)


def _output(**inputs) -> str:
    result = _run(**inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]["text_output"]


def test_acrostic_and_telestich() -> None:
    assert _output(text=POEM, method="first_letter_line") == "NORD"
    assert _output(text=POEM, method="last_letter_line") == "snén"
    assert _output(text=POEM, method="first_word_line") == "Nous Oubliant Rêvant Dans"


def test_word_methods() -> None:
    text = "Sous Un Dolmen, quand Rien ne bouge"
    assert _output(text=text, method="first_letter_word") == "SUDqRnb"
    assert _output(text=text, method="last_letter_word") == "snndnee"
    assert _output(text=text, method="nth_letter_word", n=2) == "onouieo"
    assert _output(text=text, method="nth_letter_word", n=-2) == "uUeneng"  # avant-dernière lettre


def test_word_rules_keep_elisions_and_hyphens_unless_asked() -> None:
    text = "L'est rendez-vous ici"
    assert _output(text=text, method="first_letter_word") == "Lri"
    assert _output(text=text, method="first_letter_word", split_apostrophes=True) == "Leri"
    assert _output(text=text, method="first_letter_word", min_word_length=4) == "Lr"


def test_staircase_and_every_nth_letter() -> None:
    assert _output(text="Est aussi ruse puis", method="staircase") == "Euss"
    assert _output(text="ABCDEFGHIJ", method="every_nth_letter", n=3) == "ADGJ"
    assert _output(text="ABCDEFGHIJ", method="every_nth_letter", n=3, offset=2) == "BEH"


def test_hidden_capitals_skip_sentence_starts() -> None:
    text = "Le cheMin longe le bOis. Il fauT suivre la Rivière."
    assert _output(text=text, method="uppercase") == "MOTR"


def test_word_lengths_hide_coordinates() -> None:
    # 4 8 5 1 2 3 4 : « Nord » « quarante »…
    text = "Nord quarante trois. A le bel ours"
    assert _output(text=text, method="word_lengths") == "4851234"
    assert _output(text="Extraordinaire", method="word_lengths") == "4"  # 14 lettres -> 4
    assert _output(text="Extraordinaire mot", method="word_lengths", ten_as_zero=False) == "14 3"


def test_html_description_lines_and_emphasis() -> None:
    html = (
        "<p>Nous marchions sous les arbres,<br>Oubliant la pluie du matin,<br>"
        "Rêvant d'un trésor caché,<br>Dans le creux d'un vieux chemin.</p>"
        "<p>Le <b>N</b>ord est loin, l'<b>E</b>st est <span style='color:#f00'>proche</span>.</p>"
    )
    assert _output(text=html, method="first_letter_line").startswith("NORD")
    assert _output(text=html, method="bold") == "N E"
    assert _output(text=html, method="colored") == "proche"


def test_auto_ranks_the_acrostic_first() -> None:
    result = _run(text=POEM)

    assert result["status"] == "ok"
    methods = [r["parameters"]["method"] for r in result["results"]]
    assert "first_letter_line" in methods
    assert len(result["results"]) <= 12
    assert len({r["text_output"] for r in result["results"]}) == len(result["results"])  # sans doublon


def test_errors() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="abc", method="magie")["status"] == "error"
    assert _run(text="plain text", method="bold")["status"] == "error"  # pas de HTML
    assert _run(text="abc", method="every_nth_letter", n=0)["status"] == "error"
