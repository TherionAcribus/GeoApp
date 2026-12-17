"""Signaux de stéganographie de texte dans l'analyse d'une description."""

from gc_backend.blueprints.plugins.listing import _extract_hidden_content_signals
from gc_backend.services.hidden_content_service import extract_hidden_content_signals
from gc_backend.services.text_stego_signals import (
    detect_text_stego_signals,
    has_hidden_invisible_message,
    invisible_summary,
)

ZWSP, ZWNJ, WJ, BOM = "​", "‌", "⁠", "﻿"
# « Hi » par Steganographr.
STEGANOGRAPHR = BOM + "‌​​‌​​​" + WJ + "‌‌​‌​​‌" + BOM
# Programme Whitespace qui affiche « A » puis s'arrête, répété (blancs alternés).
WHITESPACE_PROGRAM = ("   \t     \t\n\t\n  " * 12) + "\n\n\n"


def _both(html):
    return (extract_hidden_content_signals(html)["signals"], _extract_hidden_content_signals(html)["signals"])


def test_invisible_message_detected_in_both_copies():
    html = "<p>B" + STEGANOGRAPHR + "onne chasse !</p>"
    for signals in _both(html):
        assert any("invisible Unicode characters" in s and "text_steganography" in s for s in signals)


def test_whitespace_program_and_snow_detected():
    html = "<p>Programme :</p>\n<pre>" + WHITESPACE_PROGRAM + "</pre>"
    assert any("whitespace_language" in s for s in detect_text_stego_signals(html))
    snow = "Il était une fois\t  \t \nune cache\t \t   \ndans les bois.\n"
    assert any("SNOW" in s for s in detect_text_stego_signals(snow))
    # Collé dans un éditeur visuel : une ligne par paragraphe.
    snow_html = "".join(f"<p>{line}</p>" for line in snow.split("\n") if line)
    assert any("SNOW" in s for s in detect_text_stego_signals(snow_html))


def test_ordinary_description_has_no_signal():
    html = (
        "<p>Bienvenue ! La cache est près de l’église.  Bonne chasse.​</p>\n"
        "\t\t<div>\n\t\t\t<p>Indentation par tabulations</p>\n\t\t</div>\n"
        "<p>Famille : 👨‍👩‍👧 ❤️</p>\n"
    )
    assert detect_text_stego_signals(html) == []
    for signals in _both(html):
        assert not any("try " in s for s in signals)


def test_invisible_summary_ignores_emoji_and_flags():
    assert invisible_summary("👨‍👩 ❤️")["count"] == 0
    scotland = "\U0001F3F4" + "".join(chr(0xE0000 + ord(c)) for c in "gbsct") + "\U000E007F"
    assert not has_hidden_invisible_message(scotland)
    smuggled = "Texte" + "".join(chr(0xE0000 + ord(c)) for c in "N 47 12.345")
    assert has_hidden_invisible_message(smuggled)
    assert not has_hidden_invisible_message("a" + ZWSP + "b" + ZWSP + "c")
