"""Malbolge : le langage de Ben Olmstead (1998) conçu pour être le plus difficile possible.

Interpréteur conforme à la spécification et à l'interpréteur de référence : mémoire ternaire de
59 049 mots, registres a, c, d, opération « crazy », rotation, et chiffrement de chaque instruction
après son exécution (table xlat2). Le programme se lit aussi sous sa forme « normalisée » (lettres
``j i * p < / v o``). Une case hors de 33…126 sous le pointeur d'instruction fait boucler sans fin
l'interpréteur de référence : on s'arrête avec une erreur.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

XLAT1 = "+b(29e*j1VMEKLyC})8&m#~W>qxdRp0wkrUo[D7,XTcA\"lI.v%{gJh4G\\-=O@5`_3i<?Z';FNQuY]szf$!BS/|t:Pn6^Ha"
XLAT2 = "5z]&gqtyfr$(we4{WP)H-Zn,[%\\3dL+Q;>U!pJS72FhOA1CB6v^=I_0/8|jsb9m<.TVac`uY*MK'X~xDl}REokN:#?G\"i@"
VALID = "ji*p</vo"
MEMORY = 59049
MAX_STEPS = 10_000_000
MAX_OUTPUT = 100_000
EOF_VALUE = 59048
P9 = (1, 9, 81, 729, 6561)
CRAZY = (
    (4, 3, 3, 1, 0, 0, 1, 0, 0), (4, 3, 5, 1, 0, 2, 1, 0, 2), (5, 5, 4, 2, 2, 1, 2, 2, 1),
    (4, 3, 3, 1, 0, 0, 7, 6, 6), (4, 3, 5, 1, 0, 2, 7, 6, 8), (5, 5, 4, 2, 2, 1, 8, 8, 7),
    (7, 6, 6, 7, 6, 6, 4, 3, 3), (7, 6, 8, 7, 6, 8, 4, 3, 5), (8, 8, 7, 8, 8, 7, 5, 5, 4),
)


class MalbolgeError(Exception):
    pass


def crazy(x: int, y: int) -> int:
    """Opération « crazy » de Malbolge, chiffre ternaire par chiffre ternaire (par paires)."""
    return sum(CRAZY[(y // p) % 9][(x // p) % 9] * p for p in P9)


def rotate_right(n: int) -> int:
    return n // 3 + (n % 3) * 19683


def is_normalized(program: str) -> bool:
    stripped = "".join(program.split())
    return bool(stripped) and all(char in VALID for char in stripped)


def denormalize(program: str) -> str:
    """Forme normalisée (j i * p < / v o) -> programme Malbolge."""
    stripped = "".join(program.split())
    return "".join(chr((XLAT1.index(op) - position) % 94 + 33) for position, op in enumerate(stripped))


def normalize(program: str) -> str:
    stripped = "".join(program.split())
    return "".join(XLAT1[(ord(char) - 33 + position) % 94] for position, char in enumerate(stripped))


def load(program: str) -> List[int]:
    if is_normalized(program):
        program = denormalize(program)
    memory = [0] * MEMORY
    position = 0
    for char in program:
        if char.isspace():
            continue
        code = ord(char)
        if 32 < code < 127 and XLAT1[(code - 33 + position) % 94] not in VALID:
            raise MalbolgeError(f"caractère « {char} » invalide en position {position}")
        if position >= MEMORY:
            raise MalbolgeError("programme trop long")
        memory[position] = code
        position += 1
    if position < 2:
        raise MalbolgeError("programme trop court (au moins deux caractères)")
    for index in range(position, MEMORY):
        memory[index] = crazy(memory[index - 1], memory[index - 2])
    return memory


def run(program: str, user_input: str = "", max_steps: int = MAX_STEPS) -> Tuple[str, Optional[str], int]:
    """Exécute un programme ; renvoie (sortie, erreur éventuelle, instructions exécutées)."""
    memory = load(program)
    a = c = d = 0
    out: List[str] = []
    input_pos = 0
    steps = 0
    error = None
    while True:
        steps += 1
        if steps > max_steps:
            error = f"arrêté après {max_steps} instructions"
            break
        value = memory[c]
        if not 33 <= value <= 126:
            error = f"instruction invalide ({value}) en {c} : l'interpréteur de référence bouclerait sans fin"
            break
        op = XLAT1[(value - 33 + c) % 94]
        if op == "j":
            d = memory[d]
        elif op == "i":
            c = memory[d]
        elif op == "*":
            a = memory[d] = rotate_right(memory[d])
        elif op == "p":
            a = memory[d] = crazy(a, memory[d])
        elif op == "<":
            out.append(chr(a % 256))
            if len(out) > MAX_OUTPUT:
                error = "sortie trop longue"
                break
        elif op == "/":
            if input_pos < len(user_input):
                a = ord(user_input[input_pos])
                input_pos += 1
            else:
                a = EOF_VALUE
        elif op == "v":
            break
        value = memory[c]
        if 33 <= value <= 126:
            memory[c] = ord(XLAT2[value - 33])
        c = 0 if c == MEMORY - 1 else c + 1
        d = 0 if d == MEMORY - 1 else d + 1
    return "".join(out), error, steps


class MalbolgePlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "malbolge"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "")
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        try:
            if mode == "encode":
                return self._error_response("Malbolge : la génération de programmes n'est pas proposée.", start)
            if mode != "decode":
                return self._error_response(f"Mode '{mode}' non pris en charge.", start)
            return self._decode(text, inputs, start)
        except MalbolgeError as exc:
            return self._error_response(f"Malbolge : {exc}.", start)

    def _decode(self, text: str, inputs: Dict[str, Any], start: float) -> Dict[str, Any]:
        program = text.strip()
        output, error, steps = run(program, str(inputs.get("program_input", "") or ""))
        if not output:
            raise MalbolgeError("le programme n'affiche rien" + (f" ({error})" if error else ""))
        metadata: Dict[str, Any] = {"steps": steps, "normalized": normalize(program if not is_normalized(program)
                                                                             else denormalize(program))[:2000]}
        if error:
            metadata["error"] = error
        result = self._make_result(output, 0.95 if not error else 0.6, {"mode": "decode"}, metadata,
                                   result_id="result_1")
        return self._ok_response([result], "Programme Malbolge exécuté" + (f" — arrêt : {error}" if error else ""), start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return MalbolgePlugin().execute(inputs)
