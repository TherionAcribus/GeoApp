"""Tests du plugin chef : recette officielle « Hello World Souffle » et cas de GC Wizard
(dont des recettes de géocaches, en anglais et en allemand)."""

import json
from pathlib import Path

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
chef = load_plugin_module(__file__)
VECTORS = json.loads((Path(__file__).parent / "chef_test_vectors.json").read_text(encoding="utf-8"))["cases"]

HELLO_SOUFFLE = """Hello World Souffle.

This recipe prints the immortal words "Hello world!", in a basically brute force way. It also makes a lot of food for one person.

Ingredients.
72 g haricot beans
101 eggs
108 g lard
111 cups oil
32 zucchinis
119 ml water
114 g red salmon
100 g dijon mustard
33 potatoes

Method.
Put potatoes into the mixing bowl. Put dijon mustard into the mixing bowl. Put lard into the mixing bowl. Put red salmon into the mixing bowl. Put oil into the mixing bowl. Put water into the mixing bowl. Put zucchinis into the mixing bowl. Put oil into the mixing bowl. Put lard into the mixing bowl. Put lard into the mixing bowl. Put eggs into the mixing bowl. Put haricot beans into the mixing bowl. Liquefy contents of the mixing bowl. Pour contents of the mixing bowl into the baking dish.

Serves 1.
"""


def run(text, **inputs):
    inputs["text"] = text
    return Plugin().execute(inputs)


def test_official_hello_world_souffle():
    assert run(HELLO_SOUFFLE)["results"][0]["text_output"] == "Hello world!"


def test_gc_wizard_vectors():
    failures = []
    for case in VECTORS:
        meal, error, _ = chef.run(case["recipe"], case["input"])
        if "".join(meal) != case["expected"]:
            failures.append((case["name"], case["expected"][:40], "".join(meal)[:40], error))
    assert not failures, failures
    assert len(VECTORS) >= 70


def test_geocache_recipes():
    by_name = {case["name"]: case for case in VECTORS}
    for name in ("GC6HRCE", "GC8WY5TCorrect", "GCAHATY", "GC82M59"):
        case = by_name[name]
        result = run(case["recipe"], program_input=case["input"])
        assert result["results"][0]["text_output"] == case["expected"], name


def test_sous_chef_works_on_copies():
    """La spécification : une sous-recette reçoit des copies, ses changements n'atteignent pas le chef."""
    recipe = ("Copies.\n\nIngredients.\n5 g salt\n0 g air\n\nMethod.\nPut air into the mixing bowl.\n"
              "Serve with sauce.\nPour contents of the mixing bowl into the baking dish.\n\nServes 1.\n\n"
              "Sauce.\n\nIngredients.\n1 g harissa\n\nMethod.\nAdd harissa into the mixing bowl.\n")
    assert chef.run(recipe)[0] == ["10"]      # sommet : 1 (copie modifiée), dessous : 0 (original intact)


def test_verbs_and_generator():
    assert chef.same_verb("stir", "stirred", False) and chef.same_verb("carry", "carried", False)
    assert chef.same_verb("shake", "shaken", False) and not chef.same_verb("bake", "cooked", False)
    text = "N 48° 51.123 E 002° 17.456 !"
    result = run(text, mode="encode")
    assert result["status"] == "ok"
    assert run(result["results"][0]["text_output"])["results"][0]["text_output"] == text


def test_errors():
    assert run("Pas une recette.")["status"] == "error"
    broken = HELLO_SOUFFLE.replace("Put lard into the mixing bowl.", "Juggle lard wildly into space.", 1)
    assert run(broken)["status"] == "error"
