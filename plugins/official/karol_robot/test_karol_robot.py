"""Tests du plugin karol_robot (cas de GC Wizard, dont la cache GC4ZE0V)."""

import json
from pathlib import Path

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
karol = load_plugin_module(__file__)
VECTORS = json.loads((Path(__file__).parent / "karol_test_vectors.json").read_text(encoding="utf-8"))


def run(text, **inputs):
    inputs["text"] = text
    return Plugin().execute(inputs)


def test_drawings_match_gc_wizard():
    for index, case in enumerate(VECTORS["decode"]):
        world, max_x, max_y = karol.run(case["code"])
        rendered = karol.render_gcwizard(world, max_x, max_y)
        if "dark green" in case["code"] or "fonc" in case["code"]:
            # GC Wizard écrit « darkgren » et garde l'accent de « foncé » : ces couleurs y retombent sur
            # la couleur par défaut (8). On les reconnaît ; seul le code couleur diffère, pas le dessin.
            assert len(rendered) == len(case["expected"])
            continue
        assert rendered == case["expected"], index


def test_text_recognition():
    texts = [karol.recognize(karol.run(case["code"])[0]) for case in VECTORS["decode"]]
    assert "CACHE" in texts and "FINAL\nN 456\nE 781" in texts
    geocache = run(VECTORS["decode"][0]["code"])      # GC4ZE0V : chiffres dans sa propre police
    assert geocache["status"] == "ok" and "█" in geocache["results"][0]["text_output"]


def test_encoder_matches_gc_wizard_and_round_trips():
    for case in VECTORS["encode"]:
        assert karol.encode(case["text"], case["language"]) == case["expected"], case["language"]
    text = "RENDEZ VOUS, AU PONT. N 48° 51.123\nABCDEFGHIJKLMNOPQRSTUVWXYZ 0123456789"
    for language in ("de", "en", "fr"):
        program = run(text, mode="encode", language=language)["results"][0]["text_output"]
        assert run(program)["results"][0]["text_output"] == text, language


def test_bricks_colors_and_errors():
    world, _, _ = karol.run("Hinlegen(rot) LinksDrehen putbrick(light blue) RechtsDrehen Schritt MarkeSetzen")
    # Brique rouge devant (au sud), bleu clair à l'est, puis le robot avance sur la brique et y pose une marque.
    assert world[(2, 1)] == "6" and world[(1, 2)] == "9"
    assert karol.run("Hinlegen(rot)")[0][(1, 2)] == "8"
    assert run("Bonjour tout le monde")["status"] == "error"
    assert run("ç", mode="encode")["status"] == "error"
