"""Tests du plugin befunge (exemples de la page Befunge d'esolangs.org)."""

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
bf = load_plugin_module(__file__)

WIKI = {
    "hello_loop": (">              v\nv\"Hello World!\"<\n>:v\n^,_@", "", "Hello World!"),
    "hello_short": ("\"!dlroW olleH\">:#,_@", "", "Hello World!"),
    "hello_numbers": ("89*,52*5*2*1+,92*6*,92*6*,52*1+52**1+,48*,52*8*7+,52*1+52**1+,52*1+52**4+,v\n"
                      "v                                                                         <\n"
                      ">52*52**8+,52*52**,48*1+,@", "", "Hello World!"),
    "hello_branches": ("?0|0\n0 0  @,,,,,,,,,,,,,_\n_0_\"!dlroW ,olleH\"0|\n0                  1", "", "Hello, World!"),
    "cat": ("~:1+!#@_,", "abc", "abc"),
    "truth_machine": ("&#::_.@#", "0", "0 "),
    "factorial": ("&>:1-:v v *_$.@ \n ^    _$>\\:^", "5", "120 "),
    "sieve": ("2>:3g\" \"-!v\\  g30          <\n |!`\"O\":+1_:.:03p>03g+:\"O\"`|\n"
              " @               ^  p3\\\" \":<\n2 2345678901234567890123456789012345678901234567890"
              "12345678901234567890123456789",
              "", "2 3 5 7 11 13 17 19 23 29 31 37 41 43 47 53 59 61 67 71 73 79 "),
}


def run(text, **inputs):
    inputs["text"] = text
    return Plugin().execute(inputs)


def test_wiki_programs():
    for name, (program, user_input, expected) in WIKI.items():
        assert bf.run(program, user_input)[:2] == (expected, None), name


def test_plugin_decode_and_infinite_loop():
    assert run(WIKI["factorial"][0], program_input="6")["results"][0]["text_output"] == "720 "
    looping = bf.run("1.>", max_steps=1000)
    assert looping[0].startswith("1 1 1 ") and "arrêté" in looping[1]   # la grille est torique


def test_semantics():
    assert bf.run("7 2/.@")[0] == "3 " and bf.run("7- 2/.@")[0] == "-3 "      # division tronquée
    assert bf.run("10/.@")[0] == "0 "                                          # division par zéro -> 0
    assert bf.run("3 4`.@")[0] == "0 " and bf.run("4 3`.@")[0] == "1 "
    assert bf.run("$$:..@")[0] == "0 0 "                                       # pile vide -> 0
    assert bf.run("\"A\"00p00g,@")[0] == "A"                                   # p écrit la case, g la relit


def test_generator_round_trip_and_layout():
    for text in ("Hello", 'Il a dit "oui" !\nN 48° 51.123 E 002° 17.456', "x" * 500):
        result = run(text, mode="encode")
        assert result["status"] == "ok"
        program = result["results"][0]["text_output"]
        assert max(len(line) for line in program.split("\n")) <= 80
        assert run(program)["results"][0]["text_output"] == text
    assert bf.number_cells(10) == "19*1+" and bf.number_cells(81) == "99*"


def test_errors():
    assert run("@")["status"] == "error"
