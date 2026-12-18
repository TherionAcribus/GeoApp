"""Robot Karol : le robot de l'enseignement de l'informatique en Allemagne dessine sur une grille.

Mots du langage (allemand, anglais ou français, comme dans GC Wizard) :

- avancer : ``Schritt`` / ``move`` / ``etape``, éventuellement ``Schritt(5)`` ;
- tourner : ``LinksDrehen`` / ``turnleft`` / ``tournergauche``, ``RechtsDrehen`` / ``turnright`` /
  ``tournerdroit`` ;
- marque sous le robot : ``MarkeSetzen`` / ``putbeeper`` / ``marqueetablie`` (et l'effacer :
  ``MarkeLöschen`` / ``pickbeeper`` / ``marquesuppression``) ;
- brique devant le robot : ``Hinlegen`` / ``putbrick`` / ``allonger``, avec une couleur facultative
  (``Hinlegen(rot)``, ``putbrick(light red)``, ``allonger(rouge clair)``), et ``Aufheben`` /
  ``pickbrick`` / ``ramasser`` pour l'enlever ;
- ``Beenden`` / ``turnoff`` / ``finir`` arrête ; ``Warten`` et ``Ton`` ne font rien.

Le robot part en haut à gauche, tourné vers le sud. Le résultat est le dessin : rendu lisible
(█ pour les marques et les briques), rendu brut de GC Wizard (« # » vide, « 9 » marque, chiffre ou
lettre de couleur pour une brique), et le texte reconnu quand le dessin utilise la police de GC
Wizard (c'est elle qui sert à l'encodage). Un mot inconnu efface la case du robot, comme dans GC
Wizard.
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
    from .karol_font import FONT
except ImportError:
    from karol_font import FONT  # type: ignore[no-redef]

MAX_STEPS = 1_000_000
MAX_CELLS = 2_000_000
EMPTY, BEEPER, BRICK = "#", "9", "8"
MOVE = {"schritt", "move", "etape"}
LEFT = {"linksdrehen", "turnleft", "tournergauche"}
RIGHT = {"rechtsdrehen", "turnright", "tournerdroit"}
PICK_BRICK = {"aufheben", "pickbrick", "ramasser"}
PUT_BRICK = {"hinlegen", "putbrick", "allonger"}
PICK_BEEPER = {"markeloeschen", "markelöschen", "pickbeeper", "marquesuppression"}
PUT_BEEPER = {"markesetzen", "putbeeper", "marqueetablie"}
HALT = {"beenden", "turnoff", "finir"}
NOTHING = {"warten", "attendre", "ton", "son"}
COLORS = {
    "weiss": "0", "weiß": "0", "schwarz": "1", "hellrot": "2", "hellgelb": "3", "hellgruen": "4", "hellgrün": "4",
    "hellcyan": "5", "hellblau": "6", "hellmagenta": "7", "rot": "8", "gelb": "9", "gruen": "A", "grün": "A",
    "cyan": "B", "blau": "C", "magenta": "D", "dunkelrot": "E", "dunkelgelb": "F", "dunkelgruen": "G",
    "dunkelgrün": "G", "dunkelcyan": "H", "dunkelblau": "I", "dunkelmagenta": "J", "orange": "K",
    "hellorange": "L", "dunkelorange": "M", "braun": "N", "dunkelbraun": "O",
    "white": "0", "black": "1", "lightred": "2", "lightyellow": "3", "lightgreen": "4", "lightcyan": "5",
    "lightblue": "6", "lightmagenta": "7", "red": "8", "yellow": "9", "green": "A", "blue": "C",
    "darkred": "E", "darkyellow": "F", "darkgreen": "G", "darkgren": "G", "darkcyan": "H", "darkblue": "I",
    "darkmagenta": "J", "darkorange": "L", "lightorange": "M", "brown": "N", "darkbrown": "O",
    "blanc": "0", "noir": "1", "rougeclair": "2", "jauneclair": "3", "vertclair": "4", "cyanclair": "5",
    "bleuclair": "6", "magentaclair": "7", "rouge": "8", "jaune": "9", "vert": "A", "bleu": "C",
    "rougefonce": "E", "jaunefonce": "F", "vertfonce": "G", "cyanfonce": "H", "bleufonce": "I",
    "magentafonce": "J", "orangeclair": "L", "orangefonce": "M", "brun": "N", "brunfonce": "O",
}
_MOVE_RE = re.compile(r"(schritt|move|etape)(?:\((\d+)\))?")
_BRICK_RE = re.compile(r"(hinlegen|putbrick|allonger)(?:\(([^)]*)\))?")
# Sud, est, nord, ouest dans le sens de « tourner à gauche » (le robot part vers le sud).
DIRECTIONS = [(0, 1), (1, 0), (0, -1), (-1, 0)]


class KarolError(Exception):
    pass


def normalize(program: str) -> List[str]:
    text = program.lower()
    for old, new in (("light ", "light"), ("dark ", "dark"), (" clair", "clair"), (" fonc", "fonc"), ("é", "e")):
        text = text.replace(old, new)
    text = text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    return text.split(" ")


def run(program: str) -> Tuple[Dict[Tuple[int, int], str], int, int]:
    """Exécute le programme ; renvoie les cases dessinées et la plus grande abscisse et ordonnée."""
    x = y = 1
    direction = 0
    max_x = max_y = 1
    world: Dict[Tuple[int, int], str] = {}
    steps = 0
    for token in normalize(program):
        steps += 1
        if steps > MAX_STEPS:
            raise KarolError("programme trop long")
        dx, dy = DIRECTIONS[direction]
        move = _MOVE_RE.search(token)
        brick = _BRICK_RE.search(token)
        if move:
            count = int(move.group(2)) if move.group(2) else 1
            x, y = x + dx * count, y + dy * count
            max_x, max_y = max(max_x, x), max(max_y, y)
        elif brick:
            world[(x + dx, y + dy)] = COLORS.get((brick.group(2) or "").replace(" ", ""), BRICK)
        elif token in LEFT:
            direction = (direction + 1) % 4
        elif token in RIGHT:
            direction = (direction - 1) % 4
        elif token in PICK_BRICK:
            world[(x + dx, y + dy)] = EMPTY
        elif token in PICK_BEEPER:
            world[(x, y)] = EMPTY
        elif token in PUT_BEEPER:
            world[(x, y)] = BEEPER
        elif token in HALT:
            break
        elif token in NOTHING:
            pass
        else:
            world[(x, y)] = EMPTY      # mot inconnu (ou espace doublée) : GC Wizard efface la case
        if (max_x + 2) * (max_y + 2) > MAX_CELLS:
            raise KarolError("dessin trop grand")
    return world, max_x, max_y


def render_gcwizard(world: Dict[Tuple[int, int], str], max_x: int, max_y: int) -> str:
    """Rendu de GC Wizard : bord de « # », « 9 » pour une marque, code couleur pour une brique."""
    width, height = max_x + 2, max_y + 2
    lines = ["##".ljust(width + 2, "#")]
    for row in range(1, height + 1):
        lines.append("##" + "".join(world.get((col, row), EMPTY) for col in range(1, width + 1)))
    return "\n".join(lines)


def render_blocks(world: Dict[Tuple[int, int], str], max_x: int, max_y: int) -> str:
    """Rendu lisible, rogné au dessin : █ pour une marque ou une brique, espace sinon."""
    filled = [(x, y) for (x, y), value in world.items() if value != EMPTY]
    if not filled:
        return ""
    xs = [x for x, _ in filled]
    ys = [y for _, y in filled]
    return "\n".join("".join("█" if world.get((x, y), EMPTY) != EMPTY else " "
                             for x in range(min(xs), max(xs) + 1))
                     for y in range(min(ys), max(ys) + 1))


# ─────────────────────────────────────────────────────────────────────────────
# Reconnaissance du texte (police de GC Wizard)
# ─────────────────────────────────────────────────────────────────────────────

def _shape(cells) -> frozenset:
    """Forme cadrée sur son coin haut gauche."""
    cells = list(cells)
    min_x, min_y = min(x for x, _ in cells), min(y for _, y in cells)
    return frozenset((x - min_x, y - min_y) for x, y in cells)


_GLYPHS: Optional[Dict[frozenset, str]] = None


def glyphs() -> Dict[frozenset, str]:
    """Forme de chaque caractère de la police (la virgule et le point se distinguent par leur forme)."""
    global _GLYPHS
    if _GLYPHS is None:
        _GLYPHS = {}
        for char, program in FONT.items():
            # Forme de GC Wizard (espaces doublées qui effacent une case) et forme sans ce défaut.
            for variant in (program, " ".join(program.split())):
                world, _, _ = run(variant)
                cells = [cell for cell, value in world.items() if value != EMPTY]
                if cells:
                    _GLYPHS.setdefault(_shape(cells), char)
    return _GLYPHS


def _groups(values: List[int]) -> List[List[int]]:
    groups: List[List[int]] = []
    for value in sorted(set(values)):
        if groups and value == groups[-1][-1] + 1:
            groups[-1].append(value)
        else:
            groups.append([value])
    return groups


def recognize(world: Dict[Tuple[int, int], str]) -> Optional[str]:
    """Texte dessiné avec la police de GC Wizard, ou None si une forme est inconnue.

    Les lignes de texte sont séparées par des rangées vides, les caractères par des colonnes vides ;
    un écart de plus de 4 colonnes est une espace (le caractère espace fait 7 colonnes).
    """
    cells = {cell for cell, value in world.items() if value != EMPTY}
    if not cells:
        return None
    known = glyphs()
    lines_out = []
    for rows in _groups([y for _, y in cells]):
        band = {(x, y) for x, y in cells if rows[0] <= y <= rows[-1]}
        text, previous_end = "", None
        groups = _groups([x for x, _ in band])
        index = 0
        while index < len(groups):
            start = groups[index][0]
            if previous_end is not None and start - previous_end > 4:
                text += " " * max(1, (start - previous_end + 2) // 7)
            char, end = None, groups[index][-1]
            # Un caractère peut se couper en morceaux séparés d'une colonne (le « H » de GC Wizard).
            for span in range(1, 3):
                if index + span > len(groups):
                    break
                last = groups[index + span - 1]
                if span > 1 and last[0] - groups[index + span - 2][-1] > 2:
                    break
                char = known.get(_shape((x, y) for x, y in band if start <= x <= last[-1]))
                if char is not None:
                    end = last[-1]
                    index += span
                    break
            if char is None:
                return None
            text += char
            previous_end = end
        lines_out.append(text)
    return "\n".join(lines_out)


# ─────────────────────────────────────────────────────────────────────────────
# Écriture (police de GC Wizard)
# ─────────────────────────────────────────────────────────────────────────────

TRANSLATIONS = {
    "en": (("schritt", "move"), ("linksdrehen", "turnleft"), ("rechtsdrehen", "turnright"), ("markesetzen", "putbeeper")),
    "fr": (("schritt", "etape"), ("linksdrehen", "tournergauche"), ("rechtsdrehen", "tournerdroit"),
           ("markesetzen", "marqueetablie")),
}


def encode(text: str, language: str = "de") -> str:
    parts = []
    for line in text.strip().upper().split("\n"):
        width = 0
        for char in line:
            if char not in FONT:
                raise KarolError(f"« {char} » n'existe pas dans la police (A à Z, 0 à 9, °, point, virgule, espace)")
            parts.append(FONT[char])
            width += 3 if char == "." else 5 if char in "I1°" else 7
        parts.append(f"rechtsdrehen schritt({width}) linksdrehen schritt(9)")
    program = " ".join(parts)
    for old, new in TRANSLATIONS.get(language, ()):
        program = program.replace(old, new)
    if language == "en":   # pas de « move(n) » en anglais : on répète
        program = re.sub(r"move\((\d+)\)", lambda m: " ".join(["move"] * int(m.group(1))), program)
    return program


class KarolRobotPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "karol_robot"
        self.version = "1.0.0"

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
            world, max_x, max_y = run(text)
        except KarolError as exc:
            return self._error_response(f"Robot Karol : {exc}.", start)
        drawing = render_blocks(world, max_x, max_y)
        if not drawing:
            return self._error_response("Robot Karol : le programme ne dessine rien (aucune marque ni brique).", start)
        results = []
        recognized = recognize(world)
        if recognized:
            results.append(self._make_result(recognized, 0.95, {"mode": "decode", "output": "text"},
                                             {"form": "texte reconnu (police de GC Wizard)", "drawing": drawing},
                                             result_id="result_text"))
        results.append(self._make_result(drawing, 0.8 if not recognized else 0.6, {"mode": "decode", "output": "drawing"},
                                         {"form": "dessin (█ = marque ou brique)",
                                          "gcwizard": render_gcwizard(world, max_x, max_y)},
                                         result_id="result_drawing"))
        summary = "Dessin de Robot Karol" + (f" : {recognized}" if recognized else " (à lire sur le dessin)")
        return self._ok_response(results, summary, start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return KarolRobotPlugin().execute(inputs)
