"""Tests du plugin karol_robot (programmes et police propres à GeoApp)."""

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
karol = load_plugin_module(__file__)


def run(text, **inputs):
    inputs["text"] = text
    return Plugin().execute(inputs)


def test_robot_moves_and_draws():
    # Départ en haut à gauche, tourné vers le sud : trois marques vers le bas puis deux vers l'est = un « L ».
    program = ("MarkeSetzen Schritt MarkeSetzen Schritt MarkeSetzen LinksDrehen "
               "Schritt MarkeSetzen Schritt MarkeSetzen")
    world, unknown = karol.run(program)
    assert not unknown
    assert karol.render(world) == "█  \n█  \n███"
    # Schritt(n), brique devant le robot, couleur, effacement, arrêt.
    world, _ = karol.run("Schritt(2) Hinlegen(rot) RechtsDrehen MarkeSetzen MarkeLöschen Beenden MarkeSetzen")
    assert world == {(1, 4): "brique rot"}
    assert karol.run("putbrick(light blue)")[0] == {(1, 2): "brique lightblue"}
    world, _ = karol.run("putbrick(light blue) putbeeper pickbrick")
    assert world == {(1, 1): "marque"}


def test_unknown_words_are_reported():
    result = run("MarkeSetzen Hüpfen Schritt MarkeSetzen")
    assert result["status"] == "ok"
    assert result["results"][-1]["metadata"]["unknown_words"] == ["hüpfen"]


def test_round_trip_in_three_languages():
    text = "N 48° 51.123\nE 002° 17.456\nRENDEZ-VOUS: AU PONT, ABCDEFGHIJKLMNOPQRSTUVWXYZ 0123456789 '/"
    for language, word in (("de", "MarkeSetzen"), ("en", "putbeeper"), ("fr", "marqueetablie")):
        program = run(text, mode="encode", language=language)["results"][0]["text_output"]
        assert word in program
        result = run(program)
        assert result["results"][0]["text_output"] == text, language


def test_font_glyphs_are_distinct_and_errors():
    assert len(karol.GLYPHS) == len(karol.FONT)
    assert run("ç", mode="encode")["status"] == "error"
    assert run("Bonjour tout le monde")["status"] == "error"
