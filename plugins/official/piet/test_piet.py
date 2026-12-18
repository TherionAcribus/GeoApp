"""Tests du plugin piet (images de test de GC Wizard, voir test_images/README.md)."""

import io
from pathlib import Path

from PIL import Image

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
piet = load_plugin_module(__file__)
IMAGES = Path(__file__).parent / "test_images"

EXPECTED = {
    "piet_hello_world.png": ("", "Hello world!"),
    "piet_nhello.gif": ("", "hello world!\n"),
    "piet_nprime.gif": ("7", "Y\n"),
    "piet_loop.gif": ("", "10\n9\n8\n7\n6\n5\n4\n3\n2\n1\n"),
    "piet_alpha_filled.png": ("", "abcdefghijklmnopqrstuvwxyz"),
    "piet_coords.png": ("", "N 51 01.129 E 013 48.625"),
    "piet_tetris.png": ("", "Tetris"),
    "piet_fizzbuzz.png": ("", "1\n2\nFizz\n4\nBuzz\nFizz\n7\n8\nFizz\nBuzz\n11\nFizz\n13\n14\nFizzBuzz\n16"),
}


def data(name):
    return (IMAGES / name).read_bytes()


def jpeg(name, factor, quality=80):
    image = Image.open(io.BytesIO(data(name))).convert("RGB")
    image = image.resize((image.width * factor, image.height * factor), Image.NEAREST)
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def test_reference_images():
    for name, (user_input, expected) in EXPECTED.items():
        output, error, _ = piet.run_image(data(name), user_input)
        assert output.startswith(expected), name
    assert piet.run_image(data("piet_nprime.gif"), "6")[0] == "N\n"


def test_jpeg_copies_like_geocaching_com():
    """geocaching.com convertit les images en JPEG : couleurs bruitées, codels à deviner."""
    for name in ("piet_hello_world.png", "piet_tetris.png", "piet_alpha_filled.png", "piet_fizzbuzz.png"):
        user_input, expected = EXPECTED[name]
        output, _, meta = piet.run_image(jpeg(name, 12), user_input)
        assert meta["codel_size"] == 12 and output.startswith(expected), name
    # Codels trop petits pour le JPEG : la taille peut être donnée à la main.
    output, _, meta = piet.run_image(jpeg("piet_loop.gif", 2), "", codel_size=20)
    assert output == EXPECTED["piet_loop.gif"][1]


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


def test_plugin_with_explicit_bytes_and_errors():
    result = Plugin().execute({"image_bytes": data("piet_hello_world.png")})
    assert result["status"] == "ok" and result["results"][0]["text_output"] == "Hello world!"
    assert Plugin().execute({})["status"] == "error"
    assert Plugin().execute({"image_bytes": b"pas une image"})["status"] == "error"
