"""Tests du plugin whitespace_language."""

from plugins.testing import load_plugin_module

m = load_plugin_module(__file__)
PLUGIN = m.WhitespaceLanguagePlugin()

# Programmes de la page Whitespace d'esolangs.org (domaine public), écrits avec ␠ ␉ ␊.
ESOLANGS_CAT = '␊␠␠␠␊␠␠␠␉␊␉␊␉␠␠␠␠␉␊␉␉␉␉␊␠␠␠␠␠␉␊␉␉␉␊␉␠␉␊␊␠␊␠␊␊␠␠␉␊␊␊␊'
ESOLANGS_HELLO = '␠␠␠␉␠␠␉␠␠␠␊␉␊␠␠␠␠␠␉␉␠␠␉␠␉␊␉␊␠␠␠␠␠␉␉␠␉␉␠␠␊␉␊␠␠␠␠␠␉␉␠␉␉␠␠␊␉␊␠␠␠␠␠␉␉␠␉␉␉␉␊␉␊␠␠␠␠␠␉␠␉␉␠␠␊␉␊␠␠␠␠␠␉␠␠␠␠␠␊␉␊␠␠␠␠␠␉␉␉␠␉␉␉␊␉␊␠␠␠␠␠␉␉␠␉␉␉␉␊␉␊␠␠␠␠␠␉␉␉␠␠␉␠␊␉␊␠␠␠␠␠␉␉␠␉␉␠␠␊␉␊␠␠␠␠␠␉␉␠␠␉␠␠␊␉␊␠␠␊␊␊'
ESOLANGS_TRUTH = '␠␠␠␊␠␊␠␉␊␉␉␉␉␉␊␉␠␠␊␊␠␠␉␊␠␠␠␉␊␉␊␠␉␊␠␊␉␊␊␠␠␠␊␠␠␠␊␉␊␠␉␊␊␊'


def run(text, **inputs):
    inputs["text"] = text
    return PLUGIN.execute(inputs)


def first(text, **inputs):
    result = run(text, **inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]


def test_esolangs_programs():
    """Exemples de la page Whitespace d'esolangs.org, écrits avec les symboles ␠ ␉ ␊."""
    assert first(ESOLANGS_HELLO)["text_output"] == "Hello, world"
    assert first(ESOLANGS_CAT, program_input="otto")["text_output"] == "otto"
    assert first(ESOLANGS_TRUTH, program_input="0")["text_output"] == "0"
    assert first(ESOLANGS_TRUTH, program_input="1")["text_output"].startswith("1111")
    raw = ESOLANGS_HELLO.translate(str.maketrans({"␠": " ", "␉": "\t", "␊": "\n"}))
    assert first("Programme : " + raw + " fin.")["text_output"] == "Hello, world"


def test_notations_detected():
    code = m.generate("Hi")
    letters = m.to_letters(code)
    german = letters.translate(str.maketrans("SL", "LU"))
    brackets = letters.replace("S", "[Space]").replace("T", "[Tab]").replace("L", "[LF]")
    symbols = letters.replace("S", "␣").replace("T", "→").replace("L", "↵")
    for text, notation in ((" ".join(letters), "letters"), (german.lower(), "letters_de"),
                           (brackets, "brackets"), (symbols, "symbols")):
        result = first(text)
        assert result["text_output"] == "Hi" and result["metadata"]["notation"] == m.NOTATION_LABELS[notation]


def test_not_a_program():
    assert run("22 3 666 33 3 3 8 666 3 88 7 4 6")["status"] == "error"
    assert run("Une phrase ordinaire, sans tabulation.")["status"] == "error"


def test_round_trip_and_letters():
    message = "N 48° 51.123 E 002° 17.456\nFin !"
    encoded = run(message, mode="encode")
    assert encoded["status"] == "ok"
    code, letters = (r["text_output"] for r in encoded["results"])
    assert set(code) <= set(" \t\n")
    assert first(code)["text_output"] == message
    assert first(letters)["text_output"] == message


def test_program_hidden_in_html_description():
    """Le programme est collé dans la description, au milieu de la mise en page HTML."""
    code = m.generate("N 47 12.345")
    html = (
        '<p class="intro">Bienvenue sur cette cache !</p>\n'
        "<p>Le code est caché ici :</p>\n<pre>" + code + "</pre>\n"
        '<p style="color: red">Bonne chance.</p>\n'
    )
    result = first(html)
    assert result["text_output"] == "N 47 12.345"
    # Les entités HTML de blancs comptent aussi.
    entities = code.replace("\t", "&#9;").replace("\n", "<br />&#10;")
    assert first("<div>" + entities + "</div>")["text_output"] == "N 47 12.345"


def test_truncated_program_still_runs():
    """Les blancs de fin rognés (instruction de fin perdue) n'empêchent pas la lecture."""
    code = m.generate("OK")[:-3]
    result = first(code)
    assert result["text_output"] == "OK"
    assert result["metadata"]["finished"] is False


def test_semantics():
    def program(*parts):
        return "".join(parts) + "\n\n\n"

    push = lambda n: "  " + m.encode_number(n)
    outnum = "\t\n \t"
    # Division et modulo arrondis vers le bas, comme Haskell : -7 div 2 = -4, -7 mod 2 = 1.
    assert first(program(push(-7), push(2), "\t \t ", outnum))["text_output"] == "-4"
    assert first(program(push(-7), push(2), "\t \t\t", outnum))["text_output"] == "1"
    # copy 1 : copie le deuxième élément ; slide 1 : retire un élément sous le sommet.
    assert first(program(push(5), push(9), " \t " + m.encode_number(1), outnum, outnum, outnum))["text_output"] == "595"
    assert first(program(push(5), push(9), " \t\n" + m.encode_number(1), outnum))["text_output"] == "9"
    # Tas : stocker puis relire.
    assert first(program(push(3), push(42), "\t\t ", push(3), "\t\t\t", outnum))["text_output"] == "42"
    # Erreur d'exécution : division par zéro, sortie partielle conservée.
    result = first(program(push(1), outnum, push(1), push(0), "\t \t "))
    assert result["text_output"] == "1"
    assert "division par zéro" in result["metadata"]["error"]


def test_input_needed_and_listing():
    result = first(ESOLANGS_CAT)
    assert "input_needed" in result["metadata"]
    listing = first(m.generate("A"), output_format="listing")["text_output"]
    assert "push 65" in listing and "outchar" in listing and "end" in listing
    letters = first(m.generate("A"), output_format="letters")["text_output"]
    assert letters.replace("\n", "") == m.to_letters(m.generate("A"))


def test_layout_blanks_glued_before_the_program():
    """Les blancs de mise en page devant <pre> se collent au programme une fois la balise retirée."""
    code = m.generate("N 48° 51.123")
    for html in ("<div>\n  <pre>" + code + "</pre>\n</div>",
                 "<p>Texte</p>\r\n\t\t<p style=\"x\">\r\n   " + code + "</p>\r\n"):
        result = first(html)
        assert result["text_output"] == "N 48° 51.123"
