"""Tests du lecteur de codes-barres partagé (gc_backend.services.barcode_reader).

Les images sont générées par zxing-cpp puis dégradées comme dans les images
de géocaches : code inversé, penché, petit, flou, PNG transparent, GIF animé.
"""

from __future__ import annotations

import io

import pytest
from PIL import Image, ImageFilter, ImageOps

zxingcpp = pytest.importorskip("zxingcpp")

from gc_backend.services import barcode_reader  # noqa: E402
from gc_backend.services.barcode_reader import read_barcodes, read_barcodes_from_bytes  # noqa: E402

F = zxingcpp.BarcodeFormat
COORDS = "N 48 51.234 E 002 21.456"


def render(fmt, text: str, scale: int = 3, pad: int = 40) -> Image.Image:
    image = zxingcpp.write_barcode_to_image(zxingcpp.create_barcode(text, fmt), scale=scale)
    height, width = image.shape[:2]
    gray = Image.frombuffer("L", (width, height), bytes(memoryview(image)), "raw", "L", 0, 1).copy()
    return ImageOps.expand(gray, border=pad, fill=255)


def texts(image: Image.Image, **kwargs) -> list:
    return [code.text for code in read_barcodes(image, **kwargs)]


@pytest.mark.parametrize("fmt, text, name", [
    (F.EAN13, "4006381333931", "EAN-13"),
    (F.EAN8, "96385074", "EAN-8"),
    (F.Code39, "N48 51 234", "Code 39"),
    (F.Code93, "E002 21 456", "Code 93"),
    (F.Code128, COORDS, "Code 128"),
    (F.ITF, "48512340022145", "ITF"),
    (F.Codabar, "A48512340B", "Codabar"),
    (F.QRCode, COORDS, "QR Code"),
    (F.DataMatrix, COORDS, "Data Matrix"),
    (F.Aztec, COORDS, "Aztec"),
    (F.PDF417, COORDS, "PDF417"),
])
def test_formats(fmt, text, name) -> None:
    codes = read_barcodes(render(fmt, text))
    assert [c.text for c in codes] == [text]
    assert codes[0].format == name
    assert codes[0].engine == "zxing-cpp"
    assert codes[0].kind == ("matrix" if fmt in (F.QRCode, F.DataMatrix, F.Aztec, F.PDF417) else "linear")


def test_upc_a_is_also_given_without_leading_zero() -> None:
    code = read_barcodes(render(F.UPCA, "036000291452"))[0]
    assert code.text in {"036000291452", "0036000291452"}
    if code.text.startswith("00"):
        assert code.details["upc_a"] == "036000291452"


def test_inverted_linear_code_needs_the_inversion_variant() -> None:
    inverted = ImageOps.invert(render(F.Code128, COORDS))
    assert texts(inverted, effort="fast") == []  # ni zxing ni zbar ne lisent un code linéaire inversé
    codes = read_barcodes(inverted)
    assert [c.text for c in codes] == [COORDS] and codes[0].variant == "inversion"


def test_tilted_linear_code_needs_a_rotation() -> None:
    tilted = render(F.Code128, COORDS).rotate(35, resample=Image.BICUBIC, expand=True, fillcolor=255)
    codes = read_barcodes(tilted)
    assert [c.text for c in codes] == [COORDS]


def test_blurred_and_small_codes() -> None:
    assert texts(render(F.Code128, COORDS).filter(ImageFilter.GaussianBlur(1.6))) == [COORDS]
    assert texts(render(F.EAN13, "4006381333931", scale=1, pad=8)) == ["4006381333931"]


def test_transparent_png_is_composited_on_white() -> None:
    code = render(F.QRCode, COORDS)
    rgba = Image.new("RGBA", code.size, (0, 0, 0, 0))
    rgba.putalpha(ImageOps.invert(code))  # modules noirs opaques, fond transparent (noir sous l'alpha)
    buffer = io.BytesIO()
    rgba.save(buffer, "PNG")
    assert [c.text for c in read_barcodes_from_bytes(buffer.getvalue())] == [COORDS]


def test_animated_gif_frames() -> None:
    first = render(F.QRCode, "PREMIERE IMAGE").convert("P")
    second = render(F.QRCode, "SECONDE IMAGE").resize(first.size).convert("P")
    buffer = io.BytesIO()
    first.save(buffer, "GIF", save_all=True, append_images=[second], duration=200, loop=0)
    codes = read_barcodes_from_bytes(buffer.getvalue())
    assert {(c.text, c.frame) for c in codes} == {("PREMIERE IMAGE", 0), ("SECONDE IMAGE", 1)}


def test_two_codes_in_one_image_are_both_read() -> None:
    left, right = render(F.QRCode, "GAUCHE"), render(F.Code128, "DROITE")
    canvas = Image.new("L", (left.width + right.width, max(left.height, right.height)), 255)
    canvas.paste(left, (0, 0))
    canvas.paste(right, (left.width, 0))
    assert sorted(texts(canvas)) == ["DROITE", "GAUCHE"]


def test_blank_image_and_variants_budget() -> None:
    assert texts(Image.new("L", (300, 200), 255)) == []
    names = [name for name, _ in barcode_reader.variants(Image.new("L", (100, 100), 255))]
    assert names[0] == "inversion" and "agrandie x3" in names and names[-1].startswith("rotation")
