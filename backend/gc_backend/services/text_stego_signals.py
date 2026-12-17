"""Indices de stéganographie de texte dans une description de géocache.

Repère, sans rien décoder, ce que les plugins ``text_steganography`` et
``whitespace_language`` savent lire :

- des caractères invisibles en nombre (espaces sans chasse, étiquettes Unicode, sélecteurs
  de variante…) ;
- un bloc de blancs où espaces et tabulations alternent (programme Whitespace) ;
- des lignes terminées par un mélange d'espaces et de tabulations (SNOW).

Seuils calés sur 2 120 descriptions réelles : aucune n'en déclenche un. Les descriptions
contiennent seulement quelques U+200B laissés par des copier-coller, et leurs blancs de mise
en page n'alternent jamais espace et tabulation.
"""

from __future__ import annotations

import re
from typing import Dict, List

from ..plugins.code_solving import html_source_text

INVISIBLE_MIN_CHARS = 30
INVISIBLE_MIN_MIXED = 8          # avec au moins deux sortes de caractères
WHITESPACE_MIN_TRANSITIONS = 20  # alternances espace <-> tabulation dans un même bloc
WHITESPACE_MIN_NEWLINES = 3
SNOW_MIN_LINES = 2

_INVISIBLE_RANGES = (
    (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x2064), (0x2066, 0x206F), (0x034F, 0x034F),
    (0x180E, 0x180E), (0xFE00, 0xFE0D), (0xFEFF, 0xFEFF), (0xE0000, 0xE007F), (0xE0100, 0xE01EF),
)


def _invisible(cp: int) -> bool:
    return any(low <= cp <= high for low, high in _INVISIBLE_RANGES)


def invisible_summary(text: str) -> Dict[str, object]:
    """Nombre de caractères invisibles, sortes distinctes, présence d'étiquettes ou de sélecteurs.

    Le liant U+200D et les sélecteurs U+FE0E/U+FE0F des émojis ne comptent pas ; les étiquettes
    d'un drapeau régional (🏴 + quelques étiquettes) non plus.
    """
    counts: Dict[int, int] = {}
    for char in text or "":
        cp = ord(char)
        if cp == 0x200D or not _invisible(cp):
            continue
        counts[cp] = counts.get(cp, 0) + 1
    tags = sum(count for cp, count in counts.items() if 0xE0000 <= cp <= 0xE007F)
    if tags and "\U0001F3F4" in (text or "") and tags <= 7:
        counts = {cp: count for cp, count in counts.items() if not 0xE0000 <= cp <= 0xE007F}
    special = any(0xE0000 <= cp <= 0xE007F or 0xFE00 <= cp <= 0xFE0D or cp >= 0xE0100 for cp in counts)
    return {"count": sum(counts.values()), "kinds": len(counts), "tags_or_selectors": special}


def has_hidden_invisible_message(text: str) -> bool:
    summary = invisible_summary(text)
    count = int(summary["count"])
    return bool(summary["tags_or_selectors"]) or count >= INVISIBLE_MIN_CHARS or (
        int(summary["kinds"]) >= 2 and count >= INVISIBLE_MIN_MIXED
    )


def whitespace_program_blocks(text: str) -> int:
    """Nombre maximal d'alternances espace / tabulation dans un bloc de blancs."""
    best = 0
    for match in re.finditer(r"[ \t\r\n]+", text or ""):
        block = match.group(0)
        if block.count("\n") < WHITESPACE_MIN_NEWLINES:
            continue
        transitions = sum(1 for a, b in zip(block, block[1:]) if {a, b} == {" ", "\t"})
        best = max(best, transitions)
    return best


def snow_lines(text: str) -> int:
    """Lignes de texte terminées par des espaces ET des tabulations."""
    count = 0
    for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        tail = line[len(line.rstrip(" \t")):]
        if line.strip() and " " in tail and "\t" in tail:
            count += 1
    return count


def detect_text_stego_signals(description_html: str) -> List[str]:
    """Signaux (en anglais, comme les autres signaux de contenu caché) pour une description HTML."""
    raw = description_html or ""
    if not raw:
        return []
    signals: List[str] = []
    text = html_source_text(raw)
    if has_hidden_invisible_message(text):
        count = invisible_summary(text)["count"]
        signals.append(f"{count} invisible Unicode characters (zero-width / tags): try text_steganography")
    transitions = whitespace_program_blocks(text)
    if transitions >= WHITESPACE_MIN_TRANSITIONS:
        signals.append("Block of interleaved spaces and tabs (Whitespace program?): try whitespace_language")
    lines = snow_lines(html_source_text(raw, line_breaks=True))
    if lines >= SNOW_MIN_LINES:
        signals.append(f"{lines} lines end with spaces and tabs (SNOW steganography?): try text_steganography")
    return signals
