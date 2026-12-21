"""Tests du plugin numeral_systems : lectures de référence et allers-retours."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

NumeralSystemsPlugin = load_plugin_class(__file__)
N = load_plugin_module(__file__, "numerals.py")
MAIN = load_plugin_module(__file__)


def _decode(text: str, **inputs) -> str:
    result = NumeralSystemsPlugin().execute({"text": text, **inputs})
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]["text_output"]


def _encode(text: str, system: str) -> str:
    return NumeralSystemsPlugin().execute({"text": text, "mode": "encode", "system": system})["results"][0]["text_output"]


@pytest.mark.parametrize("text, expected", [
    ("N ४८° ५१.२३४ E ००२° २१.४५६", "N 48° 51.234 E 002° 21.456"),  # devanagari, zéros gardés
    ("N ٤٨° ٥١٫٢٣٤", "N 48° 51.234"),  # indo-arabe, séparateur décimal arabe
    ("۱۴۰۳", "1403"),  # persan
    ("二千零二十四年", "2024年"),
    ("〇三五 et 二〇二四", "035 et 2024"),
    ("壹佰贰拾叁 / 廿三 / 一億五千万", "123 / 23 / 150000000"),
    ("ה׳תשפ״ד", "5784"),  # année hébraïque
    ("Année ͵αϡπδʹ, chapitre ιʹ, ΣΤʹ", "Année 1984, chapitre 10, 6"),
    ("፲፪፻፴፬ et ፻፼ et ፻፳፫፼", "1234 et 1000000 et 1230000"),
    ("𓆼𓆼𓆼𓆼𓍢𓍢𓍢𓍢𓍢𓍢𓎆𓎆𓏺𓏺", "4622"),  # Karnak
    ("௨௲௩௱௪௰௫", "2345"),
    ("삼천오백 미터", "3500 미터"),
    ("҂з҃флг", "7533"),
    ("𝍩𝍡〇𝍤 / 〡〢〇〥", "1205 / 1205"),
    ("𐄢𐄡𐄗𐄊", "1984"),
])
def test_reference_readings(text, expected) -> None:
    assert _decode(text) == expected


def test_explicit_alphabets_without_marks() -> None:
    assert _decode("ՌՋՁԴ", system="armenian") == "1984"
    assert _decode("αβγ", system="greek") == "6"
    assert _decode("תשפד", system="hebrew") == "784"
    # en automatique, des lettres sans signe de nombre restent du texte
    result = NumeralSystemsPlugin().execute({"text": "Ceci est un texte normal αβγ תשפד"})
    assert result["status"] == "error"


def test_hebrew_finals_and_ambiguous_thousands() -> None:
    assert _decode("ך׳", system="hebrew") == "20"
    assert _decode("ך׳", system="hebrew", hebrew_high_finals=True) == "500"
    assert N.parse_hebrew("ג׳") == 3


@pytest.mark.parametrize("system", sorted(MAIN.ENCODERS))
def test_round_trip_every_encoder(system) -> None:
    sample = "N 48 51.234" if not system.startswith("digits:") else "N 048 51.234"
    encoded = _encode(sample, system)
    assert encoded != sample
    decoded = _decode(encoded, system=system.split(":")[0] if system not in {"financial", "japanese"} else "chinese")
    expected = sample if system.startswith("digits:") else "N 48 51.234"
    assert decoded == expected


@pytest.mark.parametrize("number", [1, 10, 15, 16, 20, 110, 1005, 20010, 10000, 123456, 48851234])
def test_cjk_and_korean_numbers(number) -> None:
    for style in ("chinese", "financial", "japanese"):
        assert N.parse_multiplicative(N.encode_cjk(number, style), N.CJK_DIGITS, N.CJK_SMALL, N.CJK_LARGE) == number
    assert N.parse_multiplicative(N.encode_cjk(number, "korean"), N.KOREAN_DIGITS, N.KOREAN_SMALL, N.KOREAN_LARGE) == number


def test_known_writings() -> None:
    assert N.encode_cjk(2024) == "二千零二十四"
    assert N.encode_cjk(10000, "korean") == "만"
    assert N.encode_ethiopic(1000000) == "፻፼"
    assert N.encode_greek(1984) == "͵αϡπδʹ"  # signe numéral grec (keraia U+0374)
    assert N.encode_hebrew(15) == "ט״ו" and N.encode_hebrew(16) == "ט״ז"
    assert N.encode_hebrew(5784) == "ה׳תשפ״ד"
    assert N.encode_cyrillic(13) == "г҃і"


def test_errors() -> None:
    assert NumeralSystemsPlugin().execute({"text": "rien ici"})["status"] == "error"
    assert NumeralSystemsPlugin().execute({"text": "5", "mode": "encode", "system": "klingon"})["status"] == "error"
