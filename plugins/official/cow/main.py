"""COW : langage ésotérique « meuh » de Sean Heber (2003), douze instructions en moo.

Spécification : page COW d'esolangs.org et interpréteur d'origine (cow.cpp). Les instructions
sont lues au fil du texte (tout le reste est du commentaire) :

====  ==  ======================================================================
moo    0  revient au MOO correspondant (en sautant l'instruction juste avant)
mOo    1  case mémoire précédente
moO    2  case mémoire suivante
mOO    3  exécute l'instruction dont le code est dans la case (3 = boucle infinie, interdit)
Moo    4  case nulle : lit un caractère ; sinon affiche le caractère de la case
MOo    5  décrémente la case
MoO    6  incrémente la case
MOO    7  case nulle : saute l'instruction suivante puis va après le moo correspondant
OOO    8  met la case à 0
MMM    9  registre vide : y copie la case ; sinon le recopie dans la case et le vide
OOM   10  affiche la case comme un nombre
oom   11  lit un nombre dans la case
====  ==  ======================================================================

Encodage : le texte est d'abord écrit en Brainfuck (interpréteur du plugin ``brainfuck``), puis
traduit ; une paire neutre « MoO MOo » accompagne chaque MOO et chaque moo, pour que le saut
d'une instruction autour des boucles ne fausse pas les boucles imbriquées.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

INSTRUCTIONS = ("moo", "mOo", "moO", "mOO", "Moo", "MOo", "MoO", "MOO", "OOO", "MMM", "OOM", "oom")
CODES = {name: code for code, name in enumerate(INSTRUCTIONS)}
_TOKEN_RE = re.compile("|".join(INSTRUCTIONS))
MAX_STEPS = 5_000_000
MAX_OUTPUT = 100_000
FROM_BRAINFUCK = {">": "moO", "<": "mOo", "+": "MoO", "-": "MOo", ".": "Moo", ",": "Moo",
                  "[": "MOO MoO MOo", "]": "MoO MOo moo"}


class CowError(Exception):
    pass


def parse(text: str) -> List[int]:
    return [CODES[match.group(0)] for match in _TOKEN_RE.finditer(text)]


def run(program: List[int], user_input: str = "", max_steps: int = MAX_STEPS) -> Tuple[str, Optional[str], int]:
    """Exécute le programme ; renvoie (sortie, erreur éventuelle, nombre d'instructions)."""
    memory: Dict[int, int] = {}
    pointer = 0
    register: Optional[int] = None
    out: List[str] = []
    input_pos = 0
    pc = 0
    steps = 0
    length = len(program)

    def matching_moo(position: int) -> int:
        level = 1
        position += 1                       # l'instruction suivant MOO n'est pas examinée
        while True:
            position += 1
            if position >= length:
                raise CowError("MOO sans moo correspondant")
            if program[position] == 7:
                level += 1
            elif program[position] == 0:
                level -= 1
                if level == 0:
                    return position

    def matching_moo_back(position: int) -> int:
        level = 1
        position -= 1                       # l'instruction précédant moo n'est pas examinée
        while True:
            position -= 1
            if position < 0:
                raise CowError("moo sans MOO correspondant")
            if program[position] == 0:
                level += 1
            elif program[position] == 7:
                level -= 1
                if level == 0:
                    return position

    def execute(code: int, position: int) -> int:
        """Exécute une instruction ; renvoie la position de la suivante."""
        nonlocal pointer, register, input_pos
        value = memory.get(pointer, 0)
        if code == 0:
            return matching_moo_back(position)
        if code == 1:
            pointer -= 1
        elif code == 2:
            pointer += 1
        elif code == 3:
            if value == 3 or not 0 <= value <= 11:
                raise CowError(f"mOO : code {value} impossible à exécuter")
            return execute(value, position)
        elif code == 4:
            if value == 0:
                if input_pos < len(user_input):
                    memory[pointer] = ord(user_input[input_pos])
                    input_pos += 1
                else:
                    raise CowError("le programme attend une saisie")
            else:
                out.append(chr(value % 256))   # putchar() de l'interpréteur d'origine : un octet
        elif code == 5:
            memory[pointer] = value - 1
        elif code == 6:
            memory[pointer] = value + 1
        elif code == 7:
            if value == 0:
                return matching_moo(position) + 1
        elif code == 8:
            memory[pointer] = 0
        elif code == 9:
            if register is None:
                register = value
            else:
                memory[pointer] = register
                register = None
        elif code == 10:
            out.append(f"{value}\n")
        elif code == 11:
            match = re.compile(r"\s*(-?\d+)\n?").match(user_input, input_pos)
            if not match:
                raise CowError("le programme attend un nombre en saisie")
            memory[pointer] = int(match.group(1))
            input_pos = match.end()
        return position + 1

    error = None
    try:
        while pc < length:
            steps += 1
            if steps > max_steps:
                raise CowError(f"arrêté après {max_steps} instructions (boucle infinie ?)")
            if len(out) > MAX_OUTPUT:
                raise CowError("sortie trop longue")
            pc = execute(program[pc], pc)
    except CowError as exc:
        error = str(exc)
    return "".join(out), error, steps


def _load_brainfuck():
    path = Path(__file__).resolve().parents[1] / "brainfuck" / "main.py"
    spec = importlib.util.spec_from_file_location("brainfuck_for_cow", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Impossible de charger le plugin Brainfuck")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.BrainfuckPlugin()


def from_brainfuck(program: str) -> str:
    return " ".join(FROM_BRAINFUCK[op] for op in program if op in FROM_BRAINFUCK)


class CowPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "cow"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "")
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        if mode == "encode":
            program = _load_brainfuck().encode_text(text)
            code = from_brainfuck(program)
            result = self._make_result(code, 1.0, {"mode": "encode"}, {"brainfuck_program": program},
                                       result_id="result_1")
            return self._ok_response([result], "Texte écrit en COW", start)
        if mode != "decode":
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)
        program = parse(text)
        if len(program) < 2:
            return self._error_response("Aucun programme COW : il faut des instructions moo, MoO, Moo, OOO…", start)
        output, error, steps = run(program, str(inputs.get("program_input", "") or ""))
        if not output:
            return self._error_response(f"Le programme COW n'affiche rien{f' ({error})' if error else ''}.", start)
        metadata: Dict[str, Any] = {"instructions": len(program), "steps": steps}
        if error:
            metadata["error"] = error
        confidence = 0.9 if not error else 0.6
        result = self._make_result(output, confidence, {"mode": "decode"}, metadata, result_id="result_1")
        summary = "Programme COW exécuté" + (f" — arrêt : {error}" if error else "")
        return self._ok_response([result], summary, start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return CowPlugin().execute(inputs)
