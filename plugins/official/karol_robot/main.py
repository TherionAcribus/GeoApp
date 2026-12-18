"""Robot Karol : le robot de l'enseignement de l'informatique en Allemagne dessine sur une grille.

Mots reconnus (sans tenir compte de la casse), en allemand (Robot Karol), en anglais (Karel the
Robot) ou en français :

- avancer : ``Schritt`` / ``move`` / ``etape``, éventuellement ``Schritt(5)`` ;
- tourner : ``LinksDrehen`` / ``turnleft`` / ``tournergauche``, ``RechtsDrehen`` / ``turnright`` /
  ``tournerdroit`` ;
- marque sous le robot : ``MarkeSetzen`` / ``putbeeper`` / ``marqueetablie`` ; l'effacer :
  ``MarkeLöschen`` / ``pickbeeper`` / ``marquesuppression`` ;
- brique devant le robot : ``Hinlegen`` / ``putbrick`` / ``allonger``, couleur facultative entre
  parenthèses ; l'enlever : ``Aufheben`` / ``pickbrick`` / ``ramasser`` ;
- ``Beenden`` / ``turnoff`` / ``finir`` arrête ; ``Warten`` et ``Ton`` ne font rien.

Le robot part en haut à gauche, tourné vers le sud. Le résultat est le dessin (█ pour une marque
ou une brique), et le texte lu quand le dessin utilise la police de GeoApp (celle de l'encodage).
Les mots inconnus sont ignorés et signalés.
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

try:
    from .karol_font import FONT, GLYPH_HEIGHT, SPACE_WIDTH
except ImportError:
    from karol_font import FONT, GLYPH_HEIGHT, SPACE_WIDTH  # type: ignore[no-redef]

MAX_STEPS = 1_000_000
MAX_CELLS = 2_000_000
LINE_GAP = 2                      # rangées vides entre deux lignes de texte
MOVE = {"schritt", "move", "etape"}
LEFT = {"linksdrehen", "turnleft", "tournergauche"}
RIGHT = {"rechtsdrehen", "turnright", "tournerdroit"}
PICK_BRICK = {"aufheben", "pickbrick", "ramasser"}
PUT_BRICK = {"hinlegen", "putbrick", "allonger"}
PICK_BEEPER = {"markeloeschen", "markelöschen", "pickbeeper", "marquesuppression"}
PUT_BEEPER = {"markesetzen", "putbeeper", "marqueetablie"}
HALT = {"beenden", "turnoff", "finir"}
NOTHING = {"warten", "attendre", "ton", "son"}
_TOKEN_RE = re.compile(r"([a-zäöüß]+)(?:\(([^)]*)\))?")
# Sud, est, nord, ouest : « tourner à gauche » fait avancer dans cette liste.
DIRECTIONS = [(0, 1), (1, 0), (0, -1), (-1, 0)]
WORDS = {
    "de": {"move": "Schritt", "left": "LinksDrehen", "right": "RechtsDrehen", "mark": "MarkeSetzen"},
    "en": {"move": "move", "left": "turnleft", "right": "turnright", "mark": "putbeeper"},
    "fr": {"move": "etape", "left": "tournergauche", "right": "tournerdroit", "mark": "marqueetablie"},
}


class KarolError(Exception):
    pass


def tokens(program: str) -> List[Tuple[str, Optional[str]]]:
    text = program.lower().replace("ö", "oe")
    # Les couleurs peuvent contenir des espaces (« light blue ») : on les recolle dans les parenthèses.
    text = re.sub(r"\(([^)]*)\)", lambda m: "(" + m.group(1).replace(" ", "") + ")", text)
    found = []
    for word in text.split():
        match = _TOKEN_RE.fullmatch(word.strip(".;,"))
        found.append((match.group(1), match.group(2)) if match else (word, None))
    return found


def run(program: str) -> Tuple[Dict[Tuple[int, int], str], List[str]]:
    """Cases dessinées ({(x, y): « marque » ou « brique »}) et mots inconnus."""
    x = y = 1
    direction = 0
    world: Dict[Tuple[int, int], str] = {}
    unknown: List[str] = []
    for steps, (word, argument) in enumerate(tokens(program), 1):
        if steps > MAX_STEPS:
            raise KarolError("programme trop long")
        dx, dy = DIRECTIONS[direction]
        if word in MOVE:
            count = int(argument) if argument and argument.isdigit() else 1
            x, y = x + dx * count, y + dy * count
            if abs(x) * abs(y) > MAX_CELLS:
                raise KarolError("le robot part trop loin")
        elif word in LEFT:
            direction = (direction + 1) % 4
        elif word in RIGHT:
            direction = (direction - 1) % 4
        elif word in PUT_BEEPER:
            world[(x, y)] = "marque"
        elif word in PICK_BEEPER:
            world.pop((x, y), None)
        elif word in PUT_BRICK:
            world[(x + dx, y + dy)] = "brique" + (f" {argument}" if argument else "")
        elif word in PICK_BRICK:
            world.pop((x + dx, y + dy), None)
        elif word in HALT:
            break
        elif word not in NOTHING:
            unknown.append(word)
    return world, unknown


def render(world: Dict[Tuple[int, int], str]) -> str:
    """Dessin rogné : █ pour une marque ou une brique, espace sinon."""
    if not world:
        return ""
    xs = [x for x, _ in world]
    ys = [y for _, y in world]
    return "\n".join("".join("█" if (x, y) in world else " " for x in range(min(xs), max(xs) + 1))
                     for y in range(min(ys), max(ys) + 1))


# ─────────────────────────────────────────────────────────────────────────────
# Écriture et lecture avec la police de GeoApp
# ─────────────────────────────────────────────────────────────────────────────

def layout(text: str) -> List[Tuple[int, int]]:
    """Cases à marquer pour écrire ``text`` (origine : la case de départ du robot)."""
    cells: List[Tuple[int, int]] = []
    top = 1
    for line in text.strip().upper().split("\n"):
        left = 1
        for char in line:
            if char == " ":
                left += SPACE_WIDTH + 1
                continue
            if char not in FONT:
                raise KarolError(f"« {char} » n'existe pas dans la police (A à Z, 0 à 9, . , : - ° ' /)")
            glyph = FONT[char]
            width = len(glyph[0])
            for col in range(width):
                for row in range(GLYPH_HEIGHT):
                    if glyph[row][col] == "#":
                        cells.append((left + col, top + row))
            left += width + 1
        top += GLYPH_HEIGHT + LINE_GAP
    return cells


def encode(text: str, language: str = "de") -> str:
    """Programme qui marque les cases du texte, colonne après colonne."""
    words = WORDS.get(language, WORDS["de"])
    out: List[str] = []
    x = y = 1
    direction = 0

    def turn_to(target: int) -> None:
        nonlocal direction
        while direction != target:
            if (direction + 1) % 4 == target:
                out.append(words["left"])
                direction = target
            else:
                out.append(words["right"])
                direction = (direction - 1) % 4

    def walk(count: int) -> None:
        if count == 1:
            out.append(words["move"])
        elif count > 1:
            out.append(f"{words['move']}({count})" if language != "en" else " ".join([words["move"]] * count))

    for cx, cy in layout(text):
        if cx != x:
            turn_to(1 if cx > x else 3)
            walk(abs(cx - x))
            x = cx
        if cy != y:
            turn_to(0 if cy > y else 2)
            walk(abs(cy - y))
            y = cy
        out.append(words["mark"])
    return " ".join(out)


def _shape(cells) -> frozenset:
    cells = list(cells)
    min_x, min_y = min(x for x, _ in cells), min(y for _, y in cells)
    return frozenset((x - min_x, y - min_y) for x, y in cells)


GLYPHS = {_shape((c, r) for r in range(GLYPH_HEIGHT) for c in range(len(rows[0])) if rows[r][c] == "#"): char
          for char, rows in FONT.items()}


def _groups(values: List[int]) -> List[List[int]]:
    groups: List[List[int]] = []
    for value in sorted(set(values)):
        if groups and value == groups[-1][-1] + 1:
            groups[-1].append(value)
        else:
            groups.append([value])
    return groups


def recognize(world: Dict[Tuple[int, int], str]) -> Optional[str]:
    """Texte écrit avec la police de GeoApp, ou None si une forme est inconnue."""
    cells = set(world)
    if not cells:
        return None
    lines = []
    for rows in _groups([y for _, y in cells]):
        band = {(x, y) for x, y in cells if rows[0] <= y <= rows[-1]}
        text, previous_end = "", None
        for columns in _groups([x for x, _ in band]):
            if previous_end is not None and columns[0] - previous_end > 2:
                text += " " * max(1, (columns[0] - previous_end - 2) // (SPACE_WIDTH + 1) or 1)
            char = GLYPHS.get(_shape((x, y) for x, y in band if columns[0] <= x <= columns[-1]))
            if char is None:
                return None
            text += char
            previous_end = columns[-1]
        lines.append(text)
    return "\n".join(lines)


class KarolRobotPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "karol_robot"
        self.version = "1.1.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "")
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        try:
            if mode == "encode":
                language = str(inputs.get("language", "de") or "de").lower()
                program = encode(text, language)
                return self._ok_response([self._make_result(program, 1.0, {"mode": "encode", "language": language},
                                                            {"language": language}, result_id="result_1")],
                                         "Texte dessiné par Robot Karol", start)
            world, unknown = run(text)
        except KarolError as exc:
            return self._error_response(f"Robot Karol : {exc}.", start)
        drawing = render(world)
        if not drawing:
            return self._error_response("Robot Karol : le programme ne dessine rien (aucune marque ni brique).", start)
        metadata: Dict[str, Any] = {"cells": len(world)}
        if unknown:
            metadata["unknown_words"] = sorted(set(unknown))[:20]
        results = []
        recognized = recognize(world)
        if recognized:
            results.append(self._make_result(recognized, 0.95, {"mode": "decode", "output": "text"},
                                             dict(metadata, form="texte reconnu (police de GeoApp)", drawing=drawing),
                                             result_id="result_text"))
        results.append(self._make_result(drawing, 0.6 if recognized else 0.8, {"mode": "decode", "output": "drawing"},
                                         dict(metadata, form="dessin (█ = marque ou brique)"),
                                         result_id="result_drawing"))
        summary = "Dessin de Robot Karol" + (f" : {recognized}" if recognized else " (à lire sur le dessin)")
        return self._ok_response(results, summary, start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return KarolRobotPlugin().execute(inputs)
