"""Malbolge : le langage de Ben Olmstead (1998) conçu pour être le plus difficile possible.

Interpréteur conforme à l'interpréteur de référence : mémoire ternaire de 59 049 mots,
registres a, c, d, opération « crazy », rotation, et chiffrement de chaque instruction après son
exécution (table xlat2). Le programme se lit aussi sous sa forme « normalisée » (lettres
``j i * p < / v o``). Une case hors de 33…126 sous le pointeur d'instruction fait boucler sans
fin l'interpréteur de référence : on s'arrête avec une erreur.

Génération : portage du générateur de GC Wizard (fenêtre de recherche de rotations et
d'opérations crazy sur les données lues 98 cases en arrière), fenêtre plafonnée à 60 au lieu de
700 : tout l'ASCII sort sous 30, et les caractères inatteignables échouent en moins d'une seconde
au lieu de plusieurs minutes. Chaque programme produit est exécuté par l'interpréteur pour vérifier
qu'il affiche bien le texte voulu.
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
# Codes d'instruction (m[c] + c) % 94 utilisés par le générateur.
OP_OUT, OP_ROT, OP_OPR, OP_NOP, OP_HALT = 5, 39, 62, 68, 81
# GC Wizard cherche jusqu'à 700 ; tout l'ASCII sort sous 30, et au-delà la recherche (cubique) dure
# des minutes pour rien : on échoue vite.
MAX_WINDOW = 60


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


# ─────────────────────────────────────────────────────────────────────────────
# Génération (portage du générateur de GC Wizard)
# ─────────────────────────────────────────────────────────────────────────────

class _Generator:
    def __init__(self) -> None:
        self.memory = [0] * MEMORY
        self.runtime = [0] * MEMORY      # valeurs que verra le registre d au moment de l'exécution
        self.last_a = 0

    def command(self, command: int, position: int) -> None:
        value = (command - position % 94 + 94) % 94
        if value < 33:
            value += 94
        self.memory[position] = value
        self.runtime[position] = ord(XLAT2[value - 33]) if position >= 98 else value

    def character(self, c: int, goal: int) -> int:
        """Écrit à partir de c les instructions qui mettent ``goal`` dans a ; renvoie leur nombre."""
        if self.last_a % 256 == goal:
            return 0
        window = 1
        while window <= MAX_WINDOW and window + c < MEMORY:
            rot = -1
            while rot < window:
                inner = rot + 1
                while inner < window:
                    a = self.last_a
                    for i in range(c, c + rot):
                        self.command(OP_NOP, i)
                    if rot >= 0:
                        self.command(OP_ROT, c + rot)
                        a = rotate_right(self.runtime[c + rot - 98])
                    for i in range(c + rot + 1, c + inner):
                        self.command(OP_NOP, i)
                    if inner < window - 1:
                        self.command(OP_OPR, c + inner)
                        a = crazy(a, self.runtime[c + inner - 98])
                        for i in range(c + inner + 1, c + window):
                            self.command(OP_NOP, i)
                    if rot < window - 1:
                        self.command(OP_OPR, c + window - 1)
                        a = crazy(a, self.runtime[c + window - 1 - 98])
                    if a % 256 == goal:
                        self.last_a = a
                        return window
                    inner += 1
                rot += 1
            window += 1
        return -1

    def generate(self, text: str) -> str:
        self.memory[0] = self.runtime[0] = 98          # « b » : saute en 98, d part de 1
        for i in range(1, 99):
            self.command(OP_NOP, i)
        c = 99
        for char in text:
            length = self.character(c, ord(char))
            if length < 0:
                raise MalbolgeError(f"le générateur ne sait pas produire « {char} » (code {ord(char)}) ; "
                                    "écrivez-le autrement (sans accent, « deg » pour « ° »…)")
            c += length
            if c > MEMORY - 2:
                raise MalbolgeError("texte trop long pour un programme Malbolge")
            self.command(OP_OUT, c)
            c += 1
        self.command(OP_HALT, c)
        return "".join(chr(v) for v in self.memory[:c + 1])


def generate(text: str) -> str:
    """Programme qui affiche ``text``.

    Tout l'ASCII et la plupart des minuscules accentuées (é è ê ç ô ù…) s'obtiennent ; « à », « ° »
    et les codes 154 à 226 environ ne sortent pas de la recherche (GC Wizard les exclut d'office).
    """
    unsupported = sorted({char for char in text if ord(char) > 255})
    if unsupported:
        raise MalbolgeError("caractères au-delà de 255, impossibles en Malbolge : " + " ".join(unsupported))
    return _Generator().generate(text)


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
                return self._encode(text, start)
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

    def _encode(self, text: str, start: float) -> Dict[str, Any]:
        program = generate(text)
        output, error, _ = run(program)
        if output != text or error:
            raise MalbolgeError("le programme généré ne redonne pas le texte (vérification échouée)")
        return self._ok_response([
            self._make_result(program, 1.0, {"mode": "encode", "output": "program"},
                              {"length": len(program), "verified": True}, result_id="result_program"),
            self._make_result(normalize(program), 1.0, {"mode": "encode", "output": "normalized"},
                              {"format": "forme normalisée (j i * p < / v o)"}, result_id="result_normalized"),
        ], f"Programme Malbolge de {len(program)} caractères, vérifié par l'interpréteur", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return MalbolgePlugin().execute(inputs)
