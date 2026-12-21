"""Vocabulaire des couleurs (français, anglais, allemand) et lecture d'une liste de couleurs.

Une liste comme « rouge, vert clair + noir ; 3×bleu, #FF8800, rayé jaune »
devient une suite de jetons : couleur (clé canonique), nombre de répétitions,
bande « rayée » (billard), liaison avec la couleur suivante (« + », « et »),
fin de groupe (« , », « ; », « / », retour à la ligne). Les codes
hexadécimaux et ``rgb(…)`` sont rapprochés de la couleur la plus proche de la
palette du système choisi.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# clé -> (nom affiché, RVB de référence, synonymes)
COLORS: Dict[str, Tuple[str, Tuple[int, int, int], Tuple[str, ...]]] = {
    "white": ("blanc", (255, 255, 255), ("blanc", "blanche", "white", "weiss", "weisse")),
    "black": ("noir", (0, 0, 0), ("noir", "noire", "black", "schwarz", "schwarze")),
    "red": ("rouge", (220, 20, 30), ("rouge", "red", "rot", "rote")),
    "orange": ("orange", (255, 140, 0), ("orange", "orangen")),
    "yellow": ("jaune", (255, 220, 0), ("jaune", "yellow", "gelb", "gelbe")),
    "green": ("vert", (0, 160, 60), ("vert", "verte", "green", "grun", "grune")),
    "light_green": ("vert clair", (130, 220, 80), ("vert clair", "vert pomme", "light green", "lightgreen", "hellgrun")),
    "dark_green": ("vert foncé", (0, 90, 30), ("vert fonce", "vert sapin", "dark green", "darkgreen", "dunkelgrun")),
    "blue": ("bleu", (0, 70, 200), ("bleu", "bleue", "blue", "blau", "blaue")),
    "violet": ("violet", (130, 40, 160), ("violet", "violette", "purple", "violett", "lila", "mauve", "pourpre")),
    "magenta": ("rose / magenta", (230, 40, 160), ("magenta", "rose", "pink", "rosa", "fuchsia")),
    "brown": ("marron", (130, 70, 20), ("marron", "brun", "brune", "brown", "braun", "bordeaux", "maroon")),
    "grey": ("gris", (128, 128, 128), ("gris", "grise", "grey", "gray", "grau")),
    "gold": ("or", (212, 175, 55), ("or", "dore", "doree", "gold", "golden")),
    "silver": ("argent", (192, 192, 192), ("argent", "argente", "argentee", "silver", "silber")),
    "cyan": ("cyan", (0, 200, 200), ("cyan", "turquoise", "turkis")),
    "red_orange": ("rouge orangé", (240, 80, 20), ("rouge orange", "rouge orangee", "red orange", "rotorange")),
    "yellow_orange": ("jaune orangé", (255, 180, 0), ("jaune orange", "jaune orangee", "yellow orange", "gelborange")),
    "yellow_green": ("jaune-vert", (170, 210, 40), ("jaune vert", "vert jaune", "yellow green", "gelbgrun")),
    "blue_green": ("bleu-vert", (0, 150, 140), ("bleu vert", "vert bleu", "blue green", "blaugrun")),
    "blue_violet": ("bleu-violet", (90, 50, 190), ("bleu violet", "blue violet", "blauviolett")),
    "red_violet": ("rouge-violet", (190, 30, 110), ("rouge violet", "red violet", "rotviolett")),
}

STRIPE_WORDS = {"raye", "rayee", "rayes", "rayees", "stripe", "striped", "stripes", "halb", "halbe", "demi", "demie"}
SOLID_WORDS = {"plein", "pleine", "solid", "voll", "volle", "uni", "unie"}
JOIN_WORDS = {"+", "et", "and", "und", "&"}
FILLER_WORDS = {"de", "en", "la", "le", "boule", "ball", "kugel", "bande", "band", "ring", "x", "×", "fois"}


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).replace("ß", "ss")


_PHRASES: Dict[Tuple[str, ...], str] = {}
for _key, (_name, _rgb, _synonyms) in COLORS.items():
    for _synonym in _synonyms:
        _PHRASES[tuple(re.split(r"[\s-]+", _synonym))] = _key
_MAX_PHRASE = max(len(p) for p in _PHRASES)


@dataclass
class Token:
    color: str
    count: int = 1
    stripe: bool = False
    joined: bool = False  # lié à la couleur suivante (« + », « et »)
    group_end: bool = False
    source: str = ""  # texte d'origine (nom ou code hexadécimal)


def _hex_rgb(value: str) -> Tuple[int, int, int]:
    value = value.lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def nearest(rgb: Tuple[int, int, int], palette: Iterable[str]) -> str:
    def distance(key: str) -> float:
        r, g, b = COLORS[key][1]
        dr, dg, db = rgb[0] - r, rgb[1] - g, rgb[2] - b
        return 2 * dr * dr + 4 * dg * dg + 3 * db * db  # pondération perceptive simple

    return min(palette, key=distance)


_LEX = re.compile(
    r"(?P<hex>#[0-9a-f]{6}\b|#[0-9a-f]{3}\b)"
    r"|(?P<rgb>rgb\s*\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*\))"
    r"|(?P<count>\d+)\s*[x×*]?|[x×*]\s*(?P<count2>\d+)"
    r"|(?P<sep>[,;/|\n]+)"
    r"|(?P<join>\+|&)"
    r"|(?P<word>[a-z]+)"
)


def tokenize(text: str, palette: Sequence[str]) -> Tuple[List[Token], List[str]]:
    """Jetons de couleur ; renvoie aussi les mots non reconnus."""
    normalized = normalize(text)
    raw: List[Tuple[str, str]] = []
    for match in _LEX.finditer(normalized):
        kind = match.lastgroup
        value = match.group(kind)
        if kind == "count2":
            kind = "count"
        raw.append((kind, value))
    tokens: List[Token] = []
    unknown: List[str] = []
    pending_count: Optional[int] = None
    pending_stripe: Optional[bool] = None
    i = 0
    while i < len(raw):
        kind, value = raw[i]
        if kind == "sep":
            if tokens:
                tokens[-1].group_end = True
            i += 1
            continue
        if kind == "join" or (kind == "word" and value in JOIN_WORDS):
            if tokens:
                tokens[-1].joined = True
            i += 1
            continue
        if kind == "count":
            number = int(value)
            if tokens and pending_count is None and i > 0 and raw[i - 1][0] in {"word", "hex", "rgb"} and not tokens[-1].group_end:
                tokens[-1].count = number  # « rouge 3 », « rouge x3 »
            else:
                pending_count = number  # « 3 rouge »
            i += 1
            continue
        if kind in {"hex", "rgb"}:
            rgb = _hex_rgb(value) if kind == "hex" else tuple(int(n) for n in re.findall(r"\d+", value))
            tokens.append(Token(nearest(rgb, palette), source=value))  # type: ignore[arg-type]
        else:
            words = [w for _, w in raw[i:i + _MAX_PHRASE]]
            matched = None
            for length in range(min(_MAX_PHRASE, len(words)), 0, -1):
                chunk = raw[i:i + length]
                if any(k != "word" for k, _ in chunk):
                    continue
                key = _PHRASES.get(tuple(w for _, w in chunk))
                if key:
                    matched = (key, length)
                    break
            if matched is None:
                if value in STRIPE_WORDS:
                    pending_stripe = True
                    if tokens and not tokens[-1].group_end and raw[i - 1][0] == "word" and pending_count is None:
                        tokens[-1].stripe = True  # « jaune rayé »
                        pending_stripe = None
                elif value in SOLID_WORDS:
                    pending_stripe = False
                elif value not in FILLER_WORDS:
                    unknown.append(value)
                i += 1
                continue
            key, length = matched
            tokens.append(Token(key, source=" ".join(w for _, w in raw[i:i + length])))
            i += length
        if pending_count is not None:
            tokens[-1].count = pending_count
            pending_count = None
        if pending_stripe is not None:
            tokens[-1].stripe = pending_stripe
            pending_stripe = None
    if tokens:
        tokens[-1].group_end = True
    return tokens, unknown


__all__ = ["COLORS", "Token", "nearest", "normalize", "tokenize"]
