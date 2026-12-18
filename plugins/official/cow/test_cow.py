"""Tests du plugin cow (exemples de la page COW d'esolangs.org)."""

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
cow = load_plugin_module(__file__)

COW_SAMPLES = ['MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO Moo MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO Moo MoO MoO MoO MoO MoO MoO MoO Moo Moo MoO MoO MoO Moo OOO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO Moo MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO Moo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo MOo Moo MOo MOo MOo MOo MOo MOo MOo MOo Moo MoO MoO MoO Moo MOo MOo MOo MOo MOo MOo Moo MOo MOo MOo MOo MOo MOo MOo MOo Moo OOO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO MoO Moo', 'MoO MoO MoO MoO MoO MoO MoO MoO MOO moO MoO MoO MoO MoO MoO moO MoO MoO MoO MoO moO MoO MoO MoO MoO moO MoO MoO MoO MoO MoO MoO MoO MoO MoO moO MoO MoO MoO MoO mOo mOo mOo mOo mOo MOo moo moO moO moO moO Moo moO MOO mOo MoO moO MOo moo mOo MOo MOo MOo Moo MoO MoO MoO MoO MoO MoO MoO Moo Moo MoO MoO MoO Moo MMM mOo mOo mOo MoO MoO MoO MoO Moo moO Moo MOO moO moO MOo mOo mOo MOo moo moO moO MoO MoO MoO MoO MoO MoO MoO MoO Moo MMM MMM Moo MoO MoO MoO Moo MMM MOo MOo MOo Moo MOo MOo MOo MOo MOo MOo MOo MOo Moo mOo MoO Moo', 'MoO moO MoO mOo MOO OOM MMM moO moO MMM mOo mOo moO MMM mOo MMM moO moO MOO MOo mOo MoO moO moo mOo mOo moo']


def run(text, **inputs):
    inputs["text"] = text
    return Plugin().execute(inputs)


def test_wiki_samples():
    # Le premier exemple du wiki écrit l'espace avec la valeur 160 (44 + 116), d'où l'insécable.
    assert run(COW_SAMPLES[0])["results"][0]["text_output"] == "Hello,\u00a0world!"
    assert run(COW_SAMPLES[1])["results"][0]["text_output"] == "Hello, World!"   # boucles et registre
    # Fibonacci ne s'arrête jamais : sortie partielle et arrêt signalé.
    fibonacci = cow.run(cow.parse(COW_SAMPLES[2]), max_steps=20_000)
    assert fibonacci[0].startswith("1\n1\n2\n3\n5\n8\n13\n21\n") and "arrêté" in fibonacci[1]


def test_round_trip_and_nested_loops():
    for text in ("Hello, World!", "N 48° 51.123 E 002° 17.456"):
        code = run(text, mode="encode")["results"][0]["text_output"]
        assert run(code)["results"][0]["text_output"] == text
    # Boucles imbriquées collées : la paire neutre « MoO MOo » protège du saut d'une instruction.
    assert cow.from_brainfuck("[[-]]") == "MOO MoO MOo MOO MoO MOo MOo MoO MOo moo MoO MOo moo"
    nested = cow.from_brainfuck("++++++++[>++++++++[>+>+<<-]<-]>>+.>.")
    assert run(nested)["results"][0]["text_output"] == "A@"


def test_instructions():
    # OOM affiche un nombre ; MMM copie puis colle ; oom lit un nombre ; Moo lit un caractère sur case nulle.
    assert cow.run(cow.parse("MoO MoO MoO MMM moO MMM OOM"))[0] == "3\n"
    assert cow.run(cow.parse("oom OOM"), "42\n")[0] == "42\n"
    assert cow.run(cow.parse("Moo Moo"), "Z")[0] == "Z"
    # mOO exécute le code de la case (6 = MoO) ; le code 3 est interdit.
    assert cow.run(cow.parse("MoO MoO MoO MoO MoO MoO mOO OOM"))[0] == "7\n"
    assert "impossible" in cow.run(cow.parse("MoO MoO MoO mOO"))[1]
    # Commentaires ignorés.
    assert cow.run(cow.parse("La vache dit MoO MoO puis OOM."))[0] == "2\n"


def test_errors():
    assert run("Pas une vache ici.")["status"] == "error"
    assert run("MOO MoO")["status"] == "error"
