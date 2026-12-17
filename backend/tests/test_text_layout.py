"""Tests de gc_backend.plugins.code_solving.text_layout (lignes, paragraphes, mots, HTML)."""

from gc_backend.plugins.code_solving import (
    html_emphasis,
    html_to_text,
    line_words,
    looks_like_html,
    source_lines,
    source_paragraphs,
    word_letters,
)

LISTING = (
    "<p>Le <b>N</b>ord est <span style=\"color:red\">au</span> bout.</p>"
    "<p>Ligne deux<br>Ligne <b>tr<br>ois</b><br/>Ligne <i>quatre</i></p>"
    "<script>var x = 1;</script>"
    "<ul><li>un</li><li>deux</li></ul>"
)


def test_plain_text_is_left_untouched() -> None:
    assert not looks_like_html("a < b et c > d")
    assert html_to_text("ligne 1\nligne 2") == "ligne 1\nligne 2"
    assert html_emphasis("texte brut") == {}


def test_html_lines_and_paragraphs() -> None:
    assert html_to_text(LISTING) == "Le Nord est au bout.\n\nLigne deux\nLigne tr\nois\nLigne quatre\n\nun\ndeux"
    assert source_paragraphs(LISTING) == [
        ["Le Nord est au bout."],
        ["Ligne deux", "Ligne tr", "ois", "Ligne quatre"],
        ["un", "deux"],
    ]
    assert len(source_lines(LISTING)) == 7


def test_emphasis_survives_line_breaks_inside_bold() -> None:
    assert html_emphasis(LISTING) == {"bold": "N tr ois", "colored": "au", "italic": "quatre"}


def test_entities_are_decoded() -> None:
    assert html_to_text("<p>&Eacute;t&eacute;&nbsp;au&#32;nord</p>") == "Été au nord"


def test_words_and_letters() -> None:
    assert line_words("« L'arbre » — rendez-vous, 48°!") == ["L'arbre", "rendez-vous", "48"]
    assert line_words("l'arbre", split_apostrophes=True) == ["l", "arbre"]
    assert word_letters("rendez-vous") == "rendezvous"


def test_html_source_text_keeps_every_blank():
    from gc_backend.plugins.code_solving import html_source_text

    html = '<p class="a b">Un\t \n  texte</p><!-- caché\t--><br />&#9;fin&nbsp;&zwnj;<script>x = 1;</script>'
    assert html_source_text(html) == "Un\t \n  texte caché\t\tfin ‌"
    # Un retour à la ligne par <br> ou fin de bloc, pour les lectures « fin de ligne ».
    assert html_source_text("<p>ligne \t</p><p>suite</p>", line_breaks=True) == "ligne \t\nsuite\n"
    assert html_source_text("pas de balise  \t") == "pas de balise  \t"
