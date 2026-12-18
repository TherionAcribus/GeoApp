"""Tests du plugin deadfish (exemples de la page Deadfish d'esolangs.org)."""

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
df = load_plugin_module(__file__)

# « Hello, world! » en codes ASCII (page Deadfish d'esolangs.org).
WIKI_HELLO = (
    "iiisdsiiiiiiiioiiiiiiiiiiiiiiiiiiiiiiiiiiiiioiiiiiiiooiiio"
    "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddoddddddddddddo"
    "dddddddddddddddddddddsddoddddddddoiiioddddddoddddddddo"
    "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddo"
)


def run(text, **inputs):
    inputs["text"] = text
    return Plugin().execute(inputs)


def test_wiki_hello_world():
    values, _ = df.run(WIKI_HELLO, "deadfish")
    assert values == [ord(c) for c in "Hello, world!"]
    assert run(WIKI_HELLO)["results"][0]["text_output"] == "Hello, world!"


def test_specification_edge_cases():
    # −1 et 256 redeviennent 0 ; 16² = 256 -> 0 ; d sous zéro -> 0.
    assert df.run("do", "deadfish")[0] == [0]
    assert df.run("iiiissso", "deadfish")[0] == [0]
    assert df.run("iissso", "deadfish")[0] == [0]
    assert df.run("iisso", "deadfish")[0] == [16]
    assert df.run("iiiiio h iio", "deadfish")[0] == [5]          # h arrête
    assert df.run("xxkkc", "xkcd")[0] == [16]                    # XKCD Random Number : « iiso » = 4
    assert run("xxkc")["results"][-1]["text_output"] == "4"


def test_round_trip_and_shortest_paths():
    text = "N 48° 51.123"
    for result in run(text, mode="encode")["results"]:
        assert run(result["text_output"])["results"][0]["text_output"] == text
    # Plus court chemin : 0 -> 100 = iiisiiis… on vérifie seulement qu'il atteint la cible.
    assert df.run(df.encode("d") , "deadfish")[0] == [100]
    assert len(df.encode("A")) < 25                              # bien plus court que 65 « i »


def test_numbers_and_errors():
    results = run("iiiiiiiiioiiio")["results"]                    # 9 et 12 : pas du texte
    assert results[0]["text_output"] == "9 12"
    assert run("Bonjour à tous, voici la cache.")["status"] == "error"
