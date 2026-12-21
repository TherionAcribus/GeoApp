"""Tests du plugin qr_code_detector (image déposée, data URL, contrat de sortie)."""

from __future__ import annotations

import base64
import io

import pytest
from PIL import Image, ImageOps

from plugins.testing import load_plugin_class, load_plugin_module

zxingcpp = pytest.importorskip("zxingcpp")

QRCodeDetectorPlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)
COORDS = "N 48° 51.234 E 002° 21.456"


def _png(fmt, text: str, invert: bool = False) -> bytes:
    image = zxingcpp.write_barcode_to_image(zxingcpp.create_barcode(text, fmt), scale=3)
    height, width = image.shape[:2]
    gray = Image.frombuffer("L", (width, height), bytes(memoryview(image)), "raw", "L", 0, 1).copy()
    gray = ImageOps.expand(gray, border=30, fill=255)
    if invert:
        gray = ImageOps.invert(gray)
    buffer = io.BytesIO()
    gray.save(buffer, "PNG")
    return buffer.getvalue()


def _run(**inputs):
    return QRCodeDetectorPlugin().execute(inputs)


def test_type_codes_stay_compatible_with_the_listing() -> None:
    # le listing compare barcode_type à QRCODE pour distinguer QR et codes-barres
    assert MODULE.barcode_type_code("QR Code") == "QRCODE"
    assert MODULE.barcode_type_code("EAN-13") == "EAN13"
    assert MODULE.barcode_type_code("Data Matrix") == "DATAMATRIX"
    assert MODULE.barcode_type_code("Code 128") == "CODE128"


def test_uploaded_qr_code_with_coordinates() -> None:
    upload = base64.b64encode(_png(zxingcpp.BarcodeFormat.QRCode, COORDS)).decode()
    result = _run(image_file=upload, image_filename="final.png")
    assert result["status"] == "success"
    assert result["images_analyzed"] == 1
    finding = result["results"][0]
    assert finding["text_output"] == COORDS
    assert finding["barcode_type"] == "QRCODE"
    assert "final.png" in finding["description"]
    assert result["qr_codes"][0]["data"] == COORDS  # lu par l'interface (qr_payload)


def test_inverted_code128_as_data_url() -> None:
    data_url = "data:image/png;base64," + base64.b64encode(
        _png(zxingcpp.BarcodeFormat.Code128, "LE TRESOR", invert=True)
    ).decode()
    result = _run(image_url=data_url)
    assert result["qr_codes"][0]["data"] == "LE TRESOR"
    assert result["qr_codes"][0]["type"] == "CODE128"
    assert result["qr_codes"][0]["variant"] == "inversion"
    assert result["results"][0]["image_url"] == data_url


def test_fast_effort_skips_reworked_variants() -> None:
    upload = base64.b64encode(_png(zxingcpp.BarcodeFormat.Code128, "LE TRESOR", invert=True)).decode()
    assert _run(image_file=upload, effort="fast")["qr_codes"] == []


def test_errors() -> None:
    assert _run()["status"] == "error"
    assert _run(image_file="pas du base64 !")["status"] == "error"
    blank = io.BytesIO()
    Image.new("L", (200, 200), 255).save(blank, "PNG")
    empty = _run(image_file=base64.b64encode(blank.getvalue()).decode())
    assert empty["status"] == "success" and empty["qr_codes"] == []
    assert "Aucun" in empty["summary"]
