"""Tests du plugin piet : images produites par le générateur de GeoApp."""

import io

from PIL import Image

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
piet = load_plugin_module(__file__)


def jpeg(data, quality=80):
    image = Image.open(io.BytesIO(data)).convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def test_generated_text_round_trip():
    for text in ("Hi", "N 48° 51.123 E 002° 17.456", "Rendez-vous au vieux chêne € !"):
        output, error, meta = piet.run_image(piet.generate(text))
        assert (output, error) == (text, None)
        assert meta["codel_size"] == 10


def test_other_commands():
    # Lire un nombre, le dupliquer, multiplier, l'afficher : le carré de la saisie.
    square = piet.program_image([("in_number", 0), ("duplicate", 0), ("multiply", 0), ("out_number", 0)])
    assert piet.run_image(square, "12")[0] == "144"
    assert "attend une saisie" in piet.run_image(square, "")[1]
    # Lire un caractère et l'afficher deux fois ; comparer ; roll.
    echo = piet.program_image([("in_char", 0), ("duplicate", 0), ("out_char", 0), ("out_char", 0)])
    assert piet.run_image(echo, "Z")[0] == "ZZ"
    greater = piet.program_image([("push", 5), ("push", 3), ("greater", 0), ("out_number", 0)])
    assert piet.run_image(greater)[0] == "1"
    roll = piet.program_image([("push", 1), ("push", 2), ("push", 3), ("push", 3), ("push", 1), ("roll", 0),
                               ("out_number", 0), ("out_number", 0), ("out_number", 0)])
    assert piet.run_image(roll)[0] == "213"


def test_jpeg_copies_like_geocaching_com():
    """geocaching.com convertit les images en JPEG : couleurs bruitées, codels à deviner."""
    for text in ("Bonjour", "N 47° 12.345"):
        output, _, meta = piet.run_image(jpeg(piet.generate(text, codel=12)))
        assert meta["codel_size"] == 12 and output == text
    # Codels trop petits pour le JPEG : la taille se donne à la main.
    output, _, _ = piet.run_image(jpeg(piet.generate("OK", codel=4), quality=95), codel_size=4)
    assert output == "OK"


def test_semantics():
    interpreter = piet.Interpreter([[(0, 0)]])
    interpreter.stack = [7, 0]
    interpreter.command("divide", 1)              # division par zéro : ignorée
    assert interpreter.stack == [7, 0]
    interpreter.stack = [1, 2, 3, 3, 1]           # roll : profondeur 3, 1 tour
    interpreter.command("roll", 1)
    assert interpreter.stack == [3, 1, 2]
    interpreter.stack = [-7, 3]
    interpreter.command("mod", 1)                 # le reste prend le signe du diviseur
    assert interpreter.stack == [2]


def test_plugin_encode_decode_and_errors():
    encoded = Plugin().execute({"mode": "encode", "text": "Hello"})
    assert encoded["status"] == "ok" and encoded["results"][0]["text_output"].startswith("data:image/png;base64,")
    result = Plugin().execute({"image_bytes": piet.generate("Hello world!")})
    assert result["status"] == "ok" and result["results"][0]["text_output"] == "Hello world!"
    assert Plugin().execute({})["status"] == "error"
    assert Plugin().execute({"image_bytes": b"pas une image"})["status"] == "error"
