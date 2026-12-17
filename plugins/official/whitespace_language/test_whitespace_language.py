"""Tests du plugin whitespace_language."""

from plugins.testing import load_plugin_module

m = load_plugin_module(__file__)
PLUGIN = m.WhitespaceLanguagePlugin()

# Programmes repris des tests de GC Wizard (MIT), eux-mêmes issus de https://vii5ard.github.io/whitespace/
GCW = {
    'fibonacci_whitespace': 'Ask the user how\tmany  \t   \rfibonacci\tnumbers\rthey want from the sequence \t\t \t\t\t\t\rand\tprint\rthat many one number per line.\t\t\t \t\t\t\r\t\r     \t     \r\t\r     \t\t \t\t \t\r\t\r     \t\t    \t\r\t\r     \t\t \t\t\t \r\t\r     \t\t\t\t  \t\r\t\r     \t\t\t\t\t\t\r\t\r     \t     \r\t\r     \t \r\t\r\t\t    \r   \t\r \r \t\r \t   \t \t \r\t\r  \r  \t\r \r    \t\r \r\t\t\t \t      \t\r\t\t\t \r\t \r \t\r \t   \t \t \r\t\r     \t \r\t\t\t   \t\r\t  \t \r    \t \r \r\t\t\t \r\t\t\t \r\r \r\t\r\r  \t \r\r\r\r\r',
    'calc': "Ask the user to enter\ra list of numbers\tterminated by -1. \t \t\r\t\t    \t\rWhen they've finished, tell\t\t \t\t\t \rthem\twhat\tthe total is.  \t \r   \t\t\t \t  \r\t\t    \t\t\r   \t\t  \t \t\r\t\t    \t  \r   \t\t\t  \t \r\t\t    \t \t\r   \t     \r\t\t    \t\t \r   \t\t\t  \t\t\r\t\t    \t\t\t\r   \t\t \t\t\t\t\r\t\t    \t   \r   \t\t \t\t \t\r\t\t    \t  \t\r   \t\t  \t \t\r\t\t    \t \t \r   \t     \r\t\t    \t \t\t\r   \t\t \t\t\t \r\t\t    \t\t  \r   \t\t\t \t \t\r\t\t    \t\t \t\r   \t\t \t\t \t\r\t\t    \t\t\t \r   \t\t   \t \r\t\t    \t\t\t\t\r   \t\t  \t \t\r\t\t    \t    \r   \t\t\t  \t \r\t\t    \t   \t\r   \t\t\t  \t\t\r\t\t    \t  \t \r   \t \t\t  \r\t\t    \t  \t\t\r   \t     \r\t\t    \t \t  \r   \t\t\t \t  \r\t\t    \t \t \t\r   \t\t \t   \r\t\t    \t \t\t \r   \t\t  \t \t\r\t\t    \t \t\t\t\r   \t\t \t\t\t \r\t\t    \t\t   \r   \t     \r\t\t    \t\t  \t\r   \t \t\t \t\r\t\t    \t\t \t \r   \t\t   \t\r\t\t    \t\t \t\t\r   \t     \r\t\t    \t\t\t  \r   \t\t\t \t  \r\t\t    \t\t\t \t\r   \t\t \t\t\t\t\r\t\t    \t\t\t\t \r   \t     \r\t\t    \t\t\t\t\t\r   \t\t  \t\t \r\t\t    \t     \r   \t\t \t  \t\r\t\t    \t    \t\r   \t\t \t\t\t \r\t\t    \t   \t \r   \t\t \t  \t\r\t\t    \t   \t\t\r   \t\t\t  \t\t\r\t\t    \t  \t  \r   \t\t \t   \r\t\t    \t  \t \t\r    \r\t\t    \t \t \t \r   \t  \t\t\t \r\t\t    \t \t \t\t\r   \t\t\t \t \t\r\t\t    \t \t\t  \r   \t\t \t\t \t\r\t\t    \t \t\t \t\r   \t\t   \t \r\t\t    \t \t\t\t \r   \t\t  \t \t\r\t\t    \t \t\t\t\t\r   \t\t\t  \t \r\t\t    \t\t    \r   \t\t\t \t \r\t\t    \t\t   \t\r    \r\t\t    \t\t\t\t  \r   \t \t \t  \r\t\t    \t\t\t\t \t\r   \t\t \t\t\t\t\r\t\t    \t\t\t\t\t \r   \t\t\t \t  \r\t\t    \t\t\t\t\t\t\r   \t\t    \t\r\t\t    \t      \r   \t\t \t\t  \r\t\t    \t     \t\r   \t     \r\t\t    \t    \t \r   \t\t \t  \t\r\t\t    \t    \t\t\r   \t\t\t  \t\t\r\t\t    \t   \t  \r   \t     \r\t\t    \t   \t \t\r    \r\t\t     \r\r \t \t\t\t \t\t\t \t\t\t  \t  \t\t \t  \t \t\t\t \t   \t\t  \t \t\r\r \t \t\t \t\t\t  \t\t  \t \t \t\t\t \t\t\t \t\t \t\t   \t\t \t  \t \t\t \t\t\t  \t\t  \t \t\r   \t\t  \t  \r    \r\t\t \r   \t\t \t\t   \t\t \t\t\t\t \t\t \t\t\t\t \t\t\t    \r   \t \t \t \r\r \t \t\t\t \t\t\t \t\t\t  \t  \t\t \t  \t \t\t\t \t   \t\t  \t \t\r   \t\t  \t \t\r\t\r\t\t   \t\t  \t \t\r\t\t\t \r   \t\t\r\t  \t\r\t  \t\t\t     \t\t\t  \t  \t\t \t\t\t\t \t\t  \t\t\t \t\t  \t \t \t\t \t\t\t  \t\t  \t  \r   \t\t  \t  \r\t\t\t\t      \t\t  \t  \r \r\t\t\t \r \r \t\t \t\t   \t\t \t\t\t\t \t\t \t\t\t\t \t\t\t    \r\r   \t\t\t     \t\t\t  \t  \t\t \t\t\t\t \t\t  \t\t\t \t\t  \t \t \t\t \t\t\t  \t\t  \t  \r \r\r   \t\t\t\t  \r\r \t \t\t\t \t\t\t \t\t\t  \t  \t\t \t  \t \t\t\t \t   \t\t  \t \t\r   \t\t  \t  \r\t\t\t\t\r \t\r \t \t\t \t\t\t  \t\t  \t \t \t\t\t \t\t\t \t\t \t\t   \t\t \t  \t \t\t \t\t\t  \t\t  \t \t\r\r\r\r\r   \t\t    \t \t\t  \t   \t\t  \t  \r\t   \r\t\r\r   \t\t\t \t\t\t \t\t\t  \t  \t\t \t  \t \t\t\t \t   \t\t  \t \t\r \r \t\t\t \r \r\t  \t\t\t \t\t\t \t\t\t  \t  \t\t \t  \t \t\t\t \t   \t\t  \t \t \t \t\t\t\t\t \t\t  \t \t \t\t \t\t\t  \t\t  \t  \r\t\r     \t\r\t   \r \r \t\t\t \t\t\t \t\t\t  \t  \t\t \t  \t \t\t\t \t   \t\t  \t \t\r\r   \t\t\t \t\t\t \t\t\t  \t  \t\t \t  \t \t\t\t \t   \t\t  \t \t \t \t\t\t\t\t \t\t  \t \t \t\t \t\t\t  \t\t  \t  \r \r\r \r\r\r\t\r\r   \t\t\t  \t  \t\t  \t \t \t\t    \t \t\t  \t  \r \r  \r \t\r\t \t\t\t \r    \t \t \r\t  \t\r\t  \t\t\t  \t  \t\t  \t \t \t\t    \t \t\t  \t   \t \t\t\t\t\t \t\t  \t \t \t\t \t\t\t  \t\t  \t  \r \r\r   \t\r\t   \r \r \t\t\t  \t  \t\t  \t \t \t\t    \t \t\t  \t  \r\r   \t\t\t  \t  \t\t  \t \t \t\t    \t \t\t  \t   \t \t\t\t\t\t \t\t  \t \t \t\t \t\t\t  \t\t  \t  \r \r\r   \t\r\t       \r\t\t \r\t\r\r   \t\t \t\t\t  \t\t  \t \t \t\t\t \t\t\t \t\t \t\t   \t\t \t  \t \t\t \t\t\t  \t\t  \t \t\r   \t \t \r   \t\t \t\r\t\r  \t\r  \r\t\r",
    'helloWorldTextGerman': 'lllullltlltllluttlllltulllttlltltuttlllltlulllttlttlluttllllttulllttlttlluttllll\r tllulllttlttttuttlllltltullltlttlluttllllttlullltllllluttlllltttullltttltttuttll\r lltlllulllttlttttuttlllltlltullltttlltluttlllltltlulllttlttlluttlllltlttulllttll\r tlluttllllttllullltlllltuttllllttltulllttltuttlllltttlullltltluttllllttttullllut\r tllllluulllltulultttlulutlltlutullllltutlllululltuullltluuuu',
    'helloWorldTextEnglish': 'SSSLSSSTSSTSSSLTTSSSSTLSSSTTSSTSTLTTSSSSTSLSSSTTSTTSSLTTSSSSTTLSSSTTSTTSSLTTSSSS\rTSSLSSSTTSTTTTLTTSSSSTSTLSSSTSTTSSLTTSSSSTTSLSSSTSSSSSLTTSSSSTTTLSSSTTTSTTTLTTSS\rSSTSSSLSSSTTSTTTTLTTSSSSTSSTLSSSTTTSSTSLTTSSSSTSTSLSSSTTSTTSSLTTSSSSTSTTLSSSTTSS\rTSSLTTSSSSTTSSLSSSTSSSSTLTTSSSSTTSTLSSSTTSTLTTSSSSTTTSLSSSTSTSLTTSSSSTTTTLSSSSLT\rTSSSSSLLSSSSTLSLSTTTSLSLTSSTSLTLSSSSSTLTSSSLSLSSTLLSSSTSLLLL',
    'cat_program': 'ulllullltututlllltuttttullllltuutltuululuulltuuuu',
    'cat_program2': '[LF][Space][Space][Space][LF]\r[Space][Space][Space][Tab][LF]\r[Tab][LF][Tab][Space]\r[Space][Space][Space][Tab][LF] \r[Tab][Tab][Tab]\r[Tab][LF][Space][Space]\r[Space][Space][Space][Tab][LF]\r[LF][Tab][Space][Tab][LF]\r[LF][Space][LF][Space][LF]\r[LF][Space][Space][Tab][LF]\r[LF][LF][LF]',
    'truthMachine': 'lllulultutttttutlluulltullltutultulutuulllulllutultuuu',
    'helloWorld2': "ssslssstsstssslttsssstlsssttsststlttsssstslsssttsttsslttssssttlsssttsttsslttsssstsslsssttsttttlttsssststlssststtsslttssssttslssstssssslttsssstttlssstttstttlttsssstsssl'\r    'sssttsttttlttsssstsstlssstttsstslttsssststslsssttsttsslttsssststtlsssttsstsslttssssttsslssstssssslttssssttstlsssttsttttlttsssstttslsssttssttslttssssttttlssstssssslttsssstsssslssstttssttlt'\r    'tsssstssstlssstttsssslttsssstsstslsssttsssstlttsssstssttlsssttsssttlttsssststsslsssttsststlttsssstststlssstttssttlttsssststtslssstsssstlttsssststttlsssslttsssssllststttstttstttsstssttstss'\r    'tstttstsssttsststllststtstttssttsstststttstttsttsttsssttstsststtstttssttsststlllllsssttsssststtsstsssttsstssltsssltllssstttstttstttsstssttstsststttstsssttsststlslstttslsltsstttstttstttsst'\r    'ssttstsststttstsssttsststststttttsttsstststtstttssttsstssltlssssstltssslslstttstttstttsstssttstsststttstsssttsststllssstttstttstttsstssttstsststttstsssttsststststttttsttsstststtstttssttss'\r    'tsslsllsllltllssstttsstssttsstststtsssststtsstsslslsslstltstttslsssststsltsstltsstttsstssttsstststtsssststtsstssststttttsttsstststtstttssttsstsslsllssstltssslslstttsstssttsstststtsssststt'\r    'sstssllssstttsstssttsstststtsssststtsstssststttttsttsstststtstttssttsstsslsllssstltssssssslttsltllsssttstttssttsstststttstttsttsttsssttstsststtstttssttsststlssststslsssttstltlsstlsslt",
    'noProgram': '22 3 666 33 3 3 8 666 3 88 7 4 6 3 3 777 11 8 99 11 666 44 4 11 7 0 7 666 88 5 7 66 99 555 3 4 55 11 5 55 777 222 0 7 666 88 5 33 3 555 3 5 4 3 44 44 2 3 8 22 22 3 44 4 11 7',
}


def run(text, **inputs):
    inputs["text"] = text
    return PLUGIN.execute(inputs)


def first(text, **inputs):
    result = run(text, **inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]


def test_gc_wizard_programs():
    """Les programmes de référence donnent la sortie attendue par GC Wizard."""
    cases = [
        ("fibonacci_whitespace", "5", "How many? 1\n1\n2\n3\n5\n8\n13\n"),
        ("calc", "5 3 -1\n", "Enter some numbers, then -1 to finish\r\nNumber:Number:Number:Total is 8\r\n"),
        ("helloWorldTextGerman", "", "Hello, world!\r\n"),
        ("helloWorldTextEnglish", "", "Hello, world!\r\n"),
        ("helloWorld2", "", "Hello, world of spaces!\r\n"),
        ("cat_program", "Test", "Test"),
        ("cat_program2", "otto", "otto"),
        ("truthMachine", "0", "0"),
    ]
    for name, user_input, expected in cases:
        assert first(GCW[name], program_input=user_input)["text_output"] == expected, name


def test_notations_detected():
    assert first(GCW["helloWorldTextGerman"])["metadata"]["notation"] == m.NOTATION_LABELS["letters_de"]
    assert first(GCW["helloWorldTextEnglish"])["metadata"]["notation"] == m.NOTATION_LABELS["letters"]
    assert first(GCW["cat_program2"], program_input="x")["metadata"]["notation"] == m.NOTATION_LABELS["brackets"]
    symbols = m.to_letters(m.generate("Hi")).replace("S", "␣").replace("T", "→").replace("L", "↵")
    assert first(symbols)["text_output"] == "Hi"


def test_not_a_program():
    assert run(GCW["noProgram"])["status"] == "error"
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
    result = first(GCW["cat_program"])
    assert "input_needed" in result["metadata"] or result["text_output"] == ""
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
