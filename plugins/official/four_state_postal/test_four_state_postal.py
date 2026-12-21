"""Tests du plugin four_state_postal.

Vecteurs officiels :
- USPS-B-3200 rév. H, annexe C (exemples 1 à 4) et annexe G (pIMb, rIMb),
  plus le guide « IMb Technical Resource Guide » ;
- Australia Post « Customer Barcoding Technical Specifications » (diagrammes
  1, 6 à 10 : DPID 39549554, 96184209, 54516251 en 37, 52 et 67 barres) ;
- RM4SCC : jeux de test de zint (BX11LT1A -> contrôle I, W1J0TR01).
"""

from __future__ import annotations

import base64
import io

import pytest
from PIL import Image, ImageDraw, ImageFilter

from plugins.testing import load_plugin_class, load_plugin_module

FourStatePostalPlugin = load_plugin_class(__file__)
SYM = load_plugin_module(__file__, "symbologies.py")
MAIN = load_plugin_module(__file__)

TRACKING = "01234567094987654321"
IMB_VECTORS = [  # (suivi, routage, barres) — USPS-B-3200 annexe C et guide technique
    (TRACKING, "", "ATTFATTDTTADTAATTDTDTATTDAFDDFADFDFTFFFFFTATFAAAATDFFTDAADFTFDTDT"),
    (TRACKING, "01234", "DTTAFADDTTFTDTFTFDTDDADADAFADFATDDFTAAAFDTTADFAAATDFDTDFADDDTDFFT"),
    (TRACKING, "012345678", "ADFTTAFDTTTTFATTADTAAATFTFTATDAAAFDDADATATDTDTTDFDTDATADADTDFFTFA"),
    (TRACKING, "01234567891", "AADTFFDFTDADTAADAATFDTDDAAADDTDTTDAFADADDDTFFFDDTTTADFAAADFTDAADA"),
    ("00040123456200800001", "987654321", "ADTTTATTTFTDFADTDTFTAATATADDDDFTTDTDFFDFTTATAFFDDADDTFFADFDFTTTAD"),
    ("94009200010591500025", "220828101", "FADTDFAFTTTDAFTDFFTAFFAFTDFAFAAFDDDFADDFDADTADDDTTDDFTFTFDADDADDF"),
]


def _run(**inputs):
    return FourStatePostalPlugin().execute(inputs)


@pytest.mark.parametrize("tracking, routing, bars", IMB_VECTORS)
def test_intelligent_mail_vectors(tracking, routing, bars) -> None:
    assert SYM.encode_imb(tracking, routing) == bars
    decoded = SYM.decode_imb(bars)
    assert decoded.valid
    assert decoded.fields["routing"] == routing
    assert decoded.text.replace(" ", "").startswith(tracking)


def test_intelligent_mail_crc_and_specification_typos() -> None:
    assert SYM.imb_crc11(int("016907B2A24ABC16A2E5C004B1", 16)) == 0x751
    # Annexe G : la chaîne rIMb imprimée a perdu sa 65e barre (un « A »).
    printed = "FAAATFFDFDDFFDADDDATFFDADDAADFAAFFAFAATDFDDDTDATADATDTADDTDFAAAA"
    assert SYM.encode_imb("93270998103105000123", "220828101") == printed + "A"
    # Une barre changée : le CRC le voit.
    bars = IMB_VECTORS[0][2]
    damaged = ("F" if bars[10] != "F" else "T") + bars[11:]
    result = SYM.decode_imb(bars[:10] + damaged)
    assert result is None or not result.valid


def test_australia_post_vectors() -> None:
    values = SYM.encode_auspost("39549554").translate(str.maketrans("FADT", "0123"))
    assert values == "13" + "010110301211301212113312101311322" + "13"  # diagramme 10
    assert SYM.decode_auspost(SYM.encode_auspost("96184209")).fields["parity"] == "32 57 38 54"  # diagramme 1
    for printed, fcc in (
        ("1301011211120120021201303030220222213", "11"),
        ("1312301211120120021201333333333333333310031000312313", "59"),
        ("1320021211120120021201000001002300301302333333333333313133002021313", "62"),
    ):
        decoded = SYM.decode_auspost(printed.translate(str.maketrans("0123", "FADT")))
        assert decoded.valid and decoded.fields["fcc"] == fcc and decoded.fields["dpid"] == "54516251"
    assert decoded.fields["customer_c"] == "ABC123"


def test_rm4scc_vectors_from_zint() -> None:
    def bars(top: str, bottom: str) -> str:
        return "".join(SYM.bar(top[i] == "1", bottom[i] == "1") for i in range(0, len(top), 2))

    bx = bars(
        "100010001010100000000010100000101010000010100010000000101000100010100000101",
        "001010000010000010001000100010001010000010101000000010001010001000000010101",
    )
    assert SYM.encode_rm4scc("BX11LT1A") == bx
    decoded = SYM.decode_rm4scc(bx)
    assert decoded.text == "BX11LT1A" and decoded.fields["check"] == "I" and decoded.valid
    w1 = bars(
        "101010000000001010100000100000101010001000100010000000101000001010101000001",
        "000010100000100010001000100000101010100000100000100000101000100010001010001",
    )
    assert SYM.decode_rm4scc(w1).text == "W1J0TR01"


def test_text_notations_and_auto_detection() -> None:
    glyphs = MAIN.render_bars(IMB_VECTORS[1][2], "glyphs")
    assert _run(text=glyphs)["results"][0]["parameters"]["symbology"] == "imb"
    digits = "1301011030121130121211331210131132213"  # notation Australia Post 0-3
    best = _run(text=digits)["results"][0]
    assert best["parameters"]["symbology"] == "auspost" and best["text_output"] == "11 39549554"
    upside_down = SYM.flip(SYM.encode_rm4scc("GEOCACHE"))
    result = _run(text=upside_down)["results"][0]
    assert result["text_output"] == "GEOCACHE" and "envers" in " ".join(result["metadata"]["notes"])


def test_encode_round_trips() -> None:
    for symbology, text, expected in (
        ("rm4scc", "sw1a 1aa", "SW1A1AA"),
        ("kix", "1234AB12", "1234AB12"),
        ("auspost", "12345678", "11 12345678"),
        ("imb", f"{TRACKING} 01234", None),
    ):
        bars = _run(text=text, mode="encode", symbology=symbology)["results"][0]["text_output"]
        decoded = _run(text=bars, symbology=symbology)["results"][0]
        assert decoded["text_output"] == (expected or decoded["text_output"])
        assert decoded["metadata"]["valid_check"]


def _image(bars: str, unit=4, gap=4, heights=(14, 10, 14), rotate=0, blur=0.0, caption=False) -> str:
    ascender, tracker, descender = heights
    top_margin = 50 if caption else 20
    canvas = Image.new("L", (len(bars) * (unit + gap) + 40, ascender + tracker + descender + top_margin + 20), 255)
    draw = ImageDraw.Draw(canvas)
    if caption:
        draw.text((20, 8), "11 96184209 32 57 38 54", fill=0)
    for index, letter in enumerate(bars):
        x = 20 + index * (unit + gap)
        top = top_margin if letter in "FA" else top_margin + ascender
        bottom = top_margin + ascender + tracker + (descender if letter in "FD" else 0)
        draw.rectangle([x, top, x + unit - 1, bottom - 1], fill=0)
    if rotate:
        canvas = canvas.rotate(rotate, expand=True, fillcolor=255)
    if blur:
        canvas = canvas.filter(ImageFilter.GaussianBlur(blur))
    buffer = io.BytesIO()
    canvas.save(buffer, "PNG")
    return base64.b64encode(buffer.getvalue()).decode()


@pytest.mark.parametrize("options", [
    {}, {"rotate": 180}, {"rotate": 90}, {"blur": 0.8}, {"caption": True},
    {"unit": 2, "gap": 2, "heights": (6, 4, 6)},
])
@pytest.mark.parametrize("bars, expected", [
    (SYM.encode_rm4scc("BX11LT1A"), "BX11LT1A"),
    (SYM.encode_auspost("96184209"), "11 96184209"),
    (SYM.encode_imb(TRACKING, "01234567891"), None),
])
def test_images(bars, expected, options) -> None:
    result = _run(image_file=_image(bars, **options))
    assert result["status"] == "ok", result["summary"]
    best = result["results"][0]
    assert best["metadata"]["valid_check"] and best["metadata"]["source"] == "image"
    if expected:
        assert best["text_output"] == expected


def test_kix_image_with_caption_and_both_reading_directions() -> None:
    bars = SYM.encode_rm4scc("1234AB", kix=True)
    assert _run(image_file=_image(bars, caption=True))["results"][0]["text_output"] == "1234AB"
    # Sans contrôle, les deux sens de lecture sont plausibles : les deux sont proposés.
    outputs = [r["text_output"] for r in _run(image_file=_image(bars, rotate=180))["results"]]
    assert "1234AB" in outputs


def test_errors() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="FADTX?")["status"] == "error"
    assert _run(text="FFFFFFFFFFF")["status"] == "error"
    assert _run(text="12", mode="encode", symbology="auspost")["status"] == "error"
