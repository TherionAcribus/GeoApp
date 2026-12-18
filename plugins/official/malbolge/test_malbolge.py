"""Tests du plugin malbolge (programmes de Wikipédia et de l'Esoteric File Archive)."""

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
mb = load_plugin_module(__file__)

# Wikipédia (article Malbolge, programme de Kamila Szewczyk).
HELLO = r'''(=<`#9]~6ZY327Uv4-QsqpMn&+Ij"'E%e{Ab~w=_:]Kw%o44Uqp0/Q?xNvL:`H%c#DD2^WV>gY;dts76qKJImZkj'''
# Esoteric File Archive : src/answer.mal (mtve) affiche 42.
ANSWER = "'&%$#\"!76543210/43,P0).'&%I6"


def run(text, **inputs):
    inputs["text"] = text
    return Plugin().execute(inputs)


def test_reference_programs():
    assert mb.run(HELLO)[:2] == ("Hello, world.", None)
    assert mb.run(ANSWER)[0] == "42"
    assert run(HELLO)["results"][0]["text_output"] == "Hello, world."
    # Forme normalisée (j i * p < / v o) relue telle quelle.
    normalized = mb.normalize(HELLO)
    assert set(normalized) <= set("ji*p</vo") and mb.denormalize(normalized) == HELLO
    assert run(normalized)["results"][0]["text_output"] == "Hello, world."


def test_crazy_and_rotation():
    # crazy(0, 0) = 1111111111 en base 3 = 29524 ; rotation : le dernier trit passe devant.
    assert mb.crazy(0, 0) == 29524
    assert mb.rotate_right(1) == 19683 and mb.rotate_right(3) == 1


def test_generator_round_trip():
    text = "".join(chr(i) for i in range(32, 127)) + "\nRendez-vous au vieux chêne : N 48 51.123"
    result = run(text, mode="encode")
    assert result["status"] == "ok"
    program = result["results"][0]["text_output"]
    assert mb.run(program)[0] == text
    assert run(result["results"][1]["text_output"])["results"][0]["text_output"] == text


def test_errors():
    assert run("Bonjour")["status"] == "error"                       # caractères invalides
    assert "°" in run("48°", mode="encode")["summary"]                # inatteignable : échec rapide
    assert run("x" * 1, mode="decode")["status"] == "error"
