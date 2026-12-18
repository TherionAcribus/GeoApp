"""Befunge-93 : langage en deux dimensions de Chris Pressey (1993).

Le pointeur d'instruction parcourt une grille torique de 80 × 25 cases (agrandie si le programme
est plus grand) ; chaque case est une instruction :

- ``0``…``9`` empilent un chiffre ; ``+ - * / %`` (b op a, division tronquée, division par 0 = 0) ;
  ``!`` non logique ; `````` b > a ;
- ``> < ^ v`` directions, ``?`` direction au hasard, ``_`` (0 : droite, sinon gauche),
  ``|`` (0 : bas, sinon haut), ``#`` saute la case suivante, ``@`` fin ;
- ``"`` mode chaîne (chaque case lue est empilée) ; ``:`` duplique, ``\\`` échange, ``$`` jette ;
- ``.`` affiche un nombre suivi d'une espace, ``,`` affiche un caractère ;
- ``g`` / ``p`` lisent et écrivent la grille (programmes qui se modifient) ;
- ``&`` lit un nombre, ``~`` lit un caractère (−1 en fin de saisie).

Dépiler une pile vide donne 0. Génération : le texte est empilé à l'envers (mode chaîne, ou calcul
pour ``"`` et les caractères non imprimables) puis affiché par la boucle classique ``>:#,_@`` ;
les lignes vont alternativement vers la droite et vers la gauche pour tenir en 80 colonnes.
"""

from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

WIDTH, HEIGHT = 80, 25
MAX_STEPS = 2_000_000
MAX_OUTPUT = 100_000
ROW_CONTENT = 70          # cases de contenu par ligne générée (+ flèches et boucle d'affichage < 80)
DIRECTIONS = {">": (1, 0), "<": (-1, 0), "^": (0, -1), "v": (0, 1)}


class BefungeError(Exception):
    pass


def _trunc_div(b: int, a: int) -> int:
    quotient = abs(b) // abs(a)
    return quotient if (b >= 0) == (a > 0) else -quotient


def load(program: str) -> List[List[int]]:
    lines = program.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    width = max([WIDTH] + [len(line) for line in lines])
    height = max(HEIGHT, len(lines))
    grid = [[32] * width for _ in range(height)]
    for y, line in enumerate(lines):
        for x, char in enumerate(line):
            grid[y][x] = ord(char)
    return grid


def run(program: str, user_input: str = "", max_steps: int = MAX_STEPS,
        seed: int = 0) -> Tuple[str, Optional[str], int]:
    grid = load(program)
    height, width = len(grid), len(grid[0])
    rng = random.Random(seed)
    stack: List[int] = []
    out: List[str] = []
    x = y = 0
    dx, dy = 1, 0
    string_mode = False
    input_pos = 0
    steps = 0
    error = None

    def pop() -> int:
        return stack.pop() if stack else 0

    def read_number() -> int:
        nonlocal input_pos
        while input_pos < len(user_input) and not (user_input[input_pos].isdigit() or user_input[input_pos] == "-"):
            input_pos += 1
        start = input_pos
        if input_pos < len(user_input) and user_input[input_pos] == "-":
            input_pos += 1
        while input_pos < len(user_input) and user_input[input_pos].isdigit():
            input_pos += 1
        digits = user_input[start:input_pos]
        if digits in ("", "-"):
            raise BefungeError("le programme attend un nombre en saisie")
        return int(digits)

    try:
        while True:
            steps += 1
            if steps > max_steps:
                raise BefungeError(f"arrêté après {max_steps} instructions (boucle infinie ?)")
            cell = grid[y][x]
            char = chr(cell) if 0 <= cell < 0x110000 else ""
            if string_mode:
                if char == '"':
                    string_mode = False
                else:
                    stack.append(cell)
            elif char in DIRECTIONS:
                dx, dy = DIRECTIONS[char]
            elif char.isdigit() and len(char) == 1 and "0" <= char <= "9":
                stack.append(cell - 48)
            elif char == "+":
                a, b = pop(), pop(); stack.append(b + a)
            elif char == "-":
                a, b = pop(), pop(); stack.append(b - a)
            elif char == "*":
                a, b = pop(), pop(); stack.append(b * a)
            elif char == "/":
                a, b = pop(), pop(); stack.append(_trunc_div(b, a) if a else 0)
            elif char == "%":
                a, b = pop(), pop(); stack.append(b - _trunc_div(b, a) * a if a else 0)
            elif char == "!":
                stack.append(0 if pop() else 1)
            elif char == "`":
                a, b = pop(), pop(); stack.append(1 if b > a else 0)
            elif char == "?":
                dx, dy = rng.choice(list(DIRECTIONS.values()))
            elif char == "_":
                dx, dy = (1, 0) if pop() == 0 else (-1, 0)
            elif char == "|":
                dx, dy = (0, 1) if pop() == 0 else (0, -1)
            elif char == '"':
                string_mode = True
            elif char == ":":
                value = pop(); stack.extend((value, value))
            elif char == "\\":
                a, b = pop(), pop(); stack.extend((a, b))
            elif char == "$":
                pop()
            elif char == ".":
                out.append(f"{pop()} ")
            elif char == ",":
                value = pop()
                out.append(chr(value % 0x110000) if value >= 0 else "?")
            elif char == "#":
                x, y = (x + dx) % width, (y + dy) % height
            elif char == "g":
                gy, gx = pop(), pop()
                stack.append(grid[gy][gx] if 0 <= gy < height and 0 <= gx < width else 0)
            elif char == "p":
                py, px, value = pop(), pop(), pop()
                if 0 <= py < height and 0 <= px < width:
                    grid[py][px] = value
            elif char == "&":
                stack.append(read_number())
            elif char == "~":
                if input_pos < len(user_input):
                    stack.append(ord(user_input[input_pos]))
                    input_pos += 1
                else:
                    stack.append(-1)
            elif char == "@":
                break
            if len(out) > MAX_OUTPUT:
                raise BefungeError("sortie trop longue")
            x, y = (x + dx) % width, (y + dy) % height
    except BefungeError as exc:
        error = str(exc)
    return "".join(out), error, steps


# ─────────────────────────────────────────────────────────────────────────────
# Génération
# ─────────────────────────────────────────────────────────────────────────────

def number_cells(n: int) -> str:
    """Instructions qui empilent l'entier positif n (chiffres de 0 à 9 seulement)."""
    if n <= 9:
        return str(n)
    quotient, rest = divmod(n, 9)
    return number_cells(quotient) + "9*" + (f"{rest}+" if rest else "")


def push_groups(text: str) -> List[str]:
    """Groupes d'instructions (jamais coupés) qui empilent le texte à l'envers."""
    groups: List[str] = []
    run_chars = ""
    for char in reversed(text):
        if 32 <= ord(char) <= 126 and char != '"':
            run_chars += char
            if len(run_chars) == ROW_CONTENT - 2:
                groups.append('"' + run_chars + '"')
                run_chars = ""
            continue
        if run_chars:
            groups.append('"' + run_chars + '"')
            run_chars = ""
        groups.append(number_cells(ord(char)))
    if run_chars:
        groups.append('"' + run_chars + '"')
    return groups


def generate(text: str) -> str:
    rows: List[List[str]] = [[]]
    for group in push_groups(text):
        if len(group) > ROW_CONTENT:
            raise BefungeError("caractère impossible à écrire en une ligne")
        if sum(len(g) for g in rows[-1]) + len(group) > ROW_CONTENT:
            rows.append([])
        rows[-1].append(group)
    lines = []
    for index, row in enumerate(rows):
        content = "".join(row).ljust(ROW_CONTENT)
        if index % 2 == 0:
            lines.append(">" + content + "v")          # vers la droite, descend au bout
        else:
            lines.append("v" + content[::-1] + "<")    # vers la gauche (lu à l'envers), descend au début
    loop = ">:#,_@"
    lines.append((" " * (ROW_CONTENT + 1) + loop) if len(rows) % 2 == 1 else loop)
    return "\n".join(line.rstrip() for line in lines)


class BefungePlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "befunge"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "")
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        try:
            if mode == "encode":
                program = generate(text)
                output, error, _ = run(program)
                if output != text or error:
                    raise BefungeError("le programme généré ne redonne pas le texte (vérification échouée)")
                lines = program.split("\n")
                metadata = {"rows": len(lines), "columns": max(len(line) for line in lines), "verified": True}
                if len(lines) > HEIGHT:
                    metadata["note"] = f"{len(lines)} lignes : plus que les 25 de Befunge-93 strict"
                return self._ok_response([self._make_result(program, 1.0, {"mode": "encode"}, metadata,
                                                            result_id="result_1")],
                                         f"Programme Befunge-93 de {len(lines)} ligne(s), vérifié", start)
            if mode != "decode":
                return self._error_response(f"Mode '{mode}' non pris en charge.", start)
            output, error, steps = run(text.strip("\n"), str(inputs.get("program_input", "") or ""))
            if not output:
                raise BefungeError("le programme n'affiche rien" + (f" ({error})" if error else ""))
            metadata: Dict[str, Any] = {"steps": steps}
            if error:
                metadata["error"] = error
            result = self._make_result(output, 0.9 if not error else 0.6, {"mode": "decode"}, metadata,
                                       result_id="result_1")
            return self._ok_response([result], "Programme Befunge exécuté" + (f" — arrêt : {error}" if error else ""), start)
        except BefungeError as exc:
            return self._error_response(f"Befunge : {exc}.", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return BefungePlugin().execute(inputs)
