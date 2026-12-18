"""Whitespace : interpréteur et générateur du langage ésotérique Whitespace.

Un programme Whitespace n'est écrit qu'avec des espaces, des tabulations et des retours à la
ligne ; tout autre caractère est un commentaire. On peut donc le cacher dans les blancs d'un
texte ordinaire ou d'une description de géocache.

Spécification suivie : Whitespace 0.3 (Edwin Brady et Chris Morris), celle de l'interpréteur
de référence en Haskell — division et modulo arrondis vers le bas (signe du diviseur), nombres
entiers sans limite de taille. GC Wizard porte le même jeu d'instructions.

Formes reconnues au décodage (automatiquement, ou choisies) :
- les vrais blancs (le HTML d'une description est d'abord ramené à son texte source :
  balises retirées, entités comme ``&#9;`` décodées, blancs conservés) ;
- les lettres S T L (Space, Tab, Line feed ; N est accepté pour L), comme GC Wizard ;
- les lettres allemandes L T U (Leerzeichen, Tabulator, Umbruch), comme GC Wizard ;
- les crochets [Space] [Tab] [LF] ;
- les symboles ␣ · → ⇥ ↵ ¶ ⏎ des éditeurs qui rendent les blancs visibles, et ␠ ␉ ␊ (esolangs.org).

Dans une description, les blancs de mise en page se mêlent au programme : le mode
automatique essaie le texte entier puis chaque bloc de blancs contenant des tabulations, et
classe les exécutions.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving import html_source_text
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving import html_source_text

MAX_STEPS = 2_000_000
MAX_OUTPUT = 100_000
MAX_RESULTS = 5
MIN_BLOCK_TABS = 4
MIN_BLOCK_LENGTH = 12
MAX_LEADING_SKIP = 80
MIN_PROGRAM_TRANSITIONS = 4
SHIFTED_MAX_STEPS = 100_000  # essais décalés : un vrai programme affiche vite, le bruit boucle

LETTERS = {" ": "S", "\t": "T", "\n": "L"}
NOTATION_LABELS = {
    "whitespace": "blancs (espaces, tabulations, retours à la ligne)",
    "letters": "lettres S T L",
    "letters_de": "lettres allemandes L T U",
    "brackets": "crochets [Space] [Tab] [LF]",
    "symbols": "symboles ␣ → ↵",
}


class WhitespaceError(Exception):
    """Programme mal formé ou erreur d'exécution."""


# ─────────────────────────────────────────────────────────────────────────────
# Lecture des différentes écritures d'un programme
# ─────────────────────────────────────────────────────────────────────────────

def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


_BRACKET_RE = re.compile(
    r"\[\s*(space|spc|sp|s|tab|t|lf|linefeed|line feed|newline|nl|enter|cr|l|n)\s*\]",
    re.IGNORECASE,
)
_BRACKET_MAP = {"space": " ", "spc": " ", "sp": " ", "s": " ", "tab": "\t", "t": "\t"}
_SYMBOLS = {"␣": " ", "·": " ", "•": " ", "→": "\t", "⇥": "\t", "↹": "\t",
            "↵": "\n", "¶": "\n", "⏎": "\n", "↲": "\n",
            "␠": " ", "␉": "\t", "␊": "\n"}   # symboles Unicode des caractères de contrôle (esolangs.org)


def from_brackets(text: str) -> str:
    return "".join(_BRACKET_MAP.get(m.group(1).lower(), "\n") for m in _BRACKET_RE.finditer(text))


def from_symbols(text: str) -> str:
    return "".join(_SYMBOLS[char] for char in text if char in _SYMBOLS)


def from_letters(text: str, german: bool) -> str:
    mapping = {"L": " ", "T": "\t", "U": "\n"} if german else {"S": " ", "T": "\t", "L": "\n", "N": "\n"}
    return "".join(mapping[char] for char in text.upper() if char in mapping)


def detect_notation(text: str) -> List[str]:
    """Écritures plausibles d'un programme, la plus probable d'abord."""
    if len(_BRACKET_RE.findall(text)) >= 4:
        return ["brackets"]
    visible = [char for char in text if not char.isspace()]
    if len(visible) >= 4 and all(char in _SYMBOLS for char in visible):
        return ["symbols"]
    letters = "".join(char for char in visible if char.isalpha()).upper()
    if len(letters) >= 8 and "T" in letters and len(letters) >= 0.9 * len(visible):
        alphabet = set(letters)
        if alphabet <= set("STLN"):
            if alphabet <= set("TL"):
                return ["letters", "letters_de"]
            return ["letters"]
        if alphabet <= set("LTU"):
            return ["letters_de"]
    return ["whitespace"]


def to_code(text: str, notation: str) -> str:
    if notation == "brackets":
        return from_brackets(text)
    if notation == "symbols":
        return from_symbols(text)
    if notation in ("letters", "letters_de"):
        return from_letters(text, notation == "letters_de")
    return "".join(char for char in normalize_newlines(text) if char in " \t\n")


def whitespace_blocks(text: str) -> List[str]:
    """Blocs de blancs contenant des tabulations : un programme collé d'un seul tenant."""
    text = normalize_newlines(text)
    blocks = []
    for match in re.finditer(r"[ \t\n]+", text):
        block = match.group(0)
        if block.count("\t") >= MIN_BLOCK_TABS and len(block) >= MIN_BLOCK_LENGTH:
            blocks.append(block)
    return blocks


def to_letters(code: str) -> str:
    return "".join(LETTERS[char] for char in code)


# ─────────────────────────────────────────────────────────────────────────────
# Analyse syntaxique
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Instruction:
    op: str
    arg: Any = None
    pos: int = 0


# (préfixe IMP + commande) -> (nom, type de paramètre : None, "num" ou "label")
_COMMANDS: Dict[str, Tuple[str, Optional[str]]] = {
    "SS": ("push", "num"),
    "SLS": ("dup", None),
    "SLT": ("swap", None),
    "SLL": ("drop", None),
    "STS": ("copy", "num"),
    "STL": ("slide", "num"),
    "TSSS": ("add", None),
    "TSST": ("sub", None),
    "TSSL": ("mul", None),
    "TSTS": ("div", None),
    "TSTT": ("mod", None),
    "TTS": ("store", None),
    "TTT": ("retrieve", None),
    "LSS": ("label", "label"),
    "LST": ("call", "label"),
    "LSL": ("jump", "label"),
    "LTS": ("jz", "label"),
    "LTT": ("jn", "label"),
    "LTL": ("ret", None),
    "LLL": ("end", None),
    "TLSS": ("outchar", None),
    "TLST": ("outnum", None),
    "TLTS": ("readchar", None),
    "TLTT": ("readnum", None),
}
_PREFIXES = {key[:n] for key in _COMMANDS for n in range(1, len(key))}


def parse(code: str) -> Tuple[List[Instruction], Optional[str]]:
    """Découpe le programme en instructions.

    Renvoie les instructions lues et, le cas échéant, l'erreur qui a arrêté la lecture : un
    programme tronqué (blancs de fin rognés) reste exécutable jusqu'à cet endroit.
    """
    letters = to_letters(code)
    instructions: List[Instruction] = []
    pos = 0
    length = len(letters)
    while pos < length:
        start = pos
        key = ""
        while pos < length:
            key += letters[pos]
            pos += 1
            if key in _COMMANDS:
                break
            if key not in _PREFIXES:
                return instructions, f"instruction inconnue {key} à la position {start}"
        if key not in _COMMANDS:
            return instructions, f"instruction incomplète {key} en fin de programme"
        name, param = _COMMANDS[key]
        arg: Any = None
        if param:
            end = letters.find("L", pos)
            if end < 0:
                return instructions, f"paramètre de {name} sans fin de ligne (position {start})"
            raw = letters[pos:end]
            pos = end + 1
            arg = _number(raw) if param == "num" else raw
        instructions.append(Instruction(name, arg, start))
    return instructions, None


def _number(raw: str) -> int:
    """Signe (S = +, T = −) puis chiffres binaires (S = 0, T = 1)."""
    if len(raw) <= 1:
        return 0
    value = int(raw[1:].replace("S", "0").replace("T", "1"), 2)
    return -value if raw[0] == "T" else value


def encode_number(value: int) -> str:
    sign = "\t" if value < 0 else " "
    bits = bin(abs(value))[2:] if value else ""
    return sign + bits.replace("0", " ").replace("1", "\t") + "\n"


def disassemble(instructions: List[Instruction], limit: int = 400) -> str:
    lines = []
    for instruction in instructions[:limit]:
        if instruction.op == "label":
            lines.append(f"{instruction.arg or 'ε'}:")
            continue
        text = f"    {instruction.op}"
        if instruction.arg is not None:
            arg = instruction.arg
            if instruction.op == "push" and isinstance(arg, int) and 32 <= arg < 127:
                text += f" {arg}  ; '{chr(arg)}'"
            else:
                text += f" {arg if arg != '' else 'ε'}"
        lines.append(text)
    if len(instructions) > limit:
        lines.append(f"… ({len(instructions) - limit} instructions de plus)")
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# Exécution
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Run:
    output: str = ""
    finished: bool = False     # instruction de fin atteinte
    error: Optional[str] = None
    input_needed: bool = False
    steps: int = 0
    notes: List[str] = field(default_factory=list)


def execute_program(instructions: List[Instruction], user_input: str = "",
                    max_steps: int = MAX_STEPS) -> Run:
    run = Run()
    labels: Dict[str, int] = {}
    for index, instruction in enumerate(instructions):
        if instruction.op == "label":
            if instruction.arg in labels:
                run.notes.append(f"étiquette {instruction.arg or 'ε'} définie deux fois : la première compte")
            else:
                labels[instruction.arg] = index
    stack: List[int] = []
    heap: Dict[int, int] = {}
    calls: List[int] = []
    out: List[str] = []
    out_len = 0
    input_pos = 0
    pc = 0

    def pop() -> int:
        if not stack:
            raise WhitespaceError("pile vide")
        return stack.pop()

    def target(label: str) -> int:
        if label not in labels:
            raise WhitespaceError(f"étiquette {label or 'ε'} inconnue")
        return labels[label]

    try:
        while pc < len(instructions):
            run.steps += 1
            if run.steps > max_steps:
                raise WhitespaceError(f"arrêté après {max_steps} instructions (boucle infinie ?)")
            ins = instructions[pc]
            op = ins.op
            pc += 1
            if op == "push":
                stack.append(ins.arg)
            elif op == "dup":
                value = pop()
                stack.extend((value, value))
            elif op == "swap":
                a, b = pop(), pop()
                stack.extend((a, b))
            elif op == "drop":
                pop()
            elif op == "copy":
                n = ins.arg
                if n < 0 or n >= len(stack):
                    raise WhitespaceError(f"copie de l'élément {n} hors de la pile")
                stack.append(stack[-1 - n])
            elif op == "slide":
                top = pop()
                n = ins.arg
                if n < 0 or n > len(stack):
                    n = len(stack)
                if n:
                    del stack[-n:]
                stack.append(top)
            elif op in ("add", "sub", "mul", "div", "mod"):
                a, b = pop(), pop()
                if op == "add":
                    stack.append(b + a)
                elif op == "sub":
                    stack.append(b - a)
                elif op == "mul":
                    stack.append(b * a)
                else:
                    if a == 0:
                        raise WhitespaceError("division par zéro")
                    stack.append(b // a if op == "div" else b % a)
            elif op == "store":
                value, address = pop(), pop()
                heap[address] = value
            elif op == "retrieve":
                stack.append(heap.get(pop(), 0))
            elif op == "label":
                pass
            elif op == "call":
                calls.append(pc)
                pc = target(ins.arg)
            elif op == "jump":
                pc = target(ins.arg)
            elif op == "jz":
                if pop() == 0:
                    pc = target(ins.arg)
            elif op == "jn":
                if pop() < 0:
                    pc = target(ins.arg)
            elif op == "ret":
                if not calls:
                    raise WhitespaceError("retour de sous-programme sans appel")
                pc = calls.pop()
            elif op == "end":
                run.finished = True
                break
            elif op in ("outchar", "outnum"):
                value = pop()
                if op == "outchar":
                    if not 0 <= value <= 0x10FFFF:
                        raise WhitespaceError(f"caractère {value} impossible à afficher")
                    piece = chr(value)
                else:
                    piece = str(value)
                out.append(piece)
                out_len += len(piece)
                if out_len > MAX_OUTPUT:
                    raise WhitespaceError(f"sortie arrêtée après {MAX_OUTPUT} caractères")
            elif op == "readchar":
                if input_pos >= len(user_input):
                    run.input_needed = True
                    break
                heap[pop()] = ord(user_input[input_pos])
                input_pos += 1
            elif op == "readnum":
                # Un nombre par ligne d'après la spécification ; on accepte aussi des nombres
                # séparés par des espaces (« 5 3 -1 »), comme GC Wizard.
                while input_pos < len(user_input) and user_input[input_pos] in " \t":
                    input_pos += 1
                if input_pos >= len(user_input):
                    run.input_needed = True
                    break
                match = re.compile(r"[^ \t\n]*").match(user_input, input_pos)
                raw = match.group(0)
                input_pos = match.end() + 1
                try:
                    number = int(raw)
                except ValueError:
                    raise WhitespaceError(f"nombre attendu en saisie, reçu « {raw} »")
                heap[pop()] = number
        else:
            run.notes.append("le programme s'arrête sans instruction de fin")
    except WhitespaceError as exc:
        run.error = str(exc)
    run.output = "".join(out)
    return run


# ─────────────────────────────────────────────────────────────────────────────
# Génération
# ─────────────────────────────────────────────────────────────────────────────

def generate(text: str) -> str:
    """Programme qui affiche le texte : empiler chaque caractère puis l'afficher."""
    parts = []
    for char in text:
        parts.append("  " + encode_number(ord(char)) + "\t\n  ")
    parts.append("\n\n\n")
    return "".join(parts)


def letters_layout(code: str) -> str:
    """Lettres S T L, une ligne par caractère affiché (lisible et relisible)."""
    letters = to_letters(code)
    return letters.replace("TLSS", "TLSS\n").rstrip("\n")


# ─────────────────────────────────────────────────────────────────────────────
# Plugin
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Attempt:
    code: str
    notation: str
    source: str
    instructions: List[Instruction]
    parse_error: Optional[str]
    run: Run
    rank: float = 0.0


def _looks_like_program(code: str) -> bool:
    """Espaces et tabulations qui alternent : un programme, pas de l'indentation HTML.

    Sert à réserver les essais de décalage (coûteux) aux blocs qui le méritent.
    """
    transitions = 0
    for a, b in zip(code, code[1:]):
        if a != b and a in " \t" and b in " \t":
            transitions += 1
            if transitions >= MIN_PROGRAM_TRANSITIONS:
                return True
    return False


def _printable_ratio(text: str) -> float:
    if not text:
        return 0.0
    good = sum(1 for char in text if char.isprintable() or char in "\n\t")
    return good / len(text)


class WhitespaceLanguagePlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "whitespace_language"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "")
        if not text:
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        try:
            if mode == "encode":
                return self._encode(text, start)
            if mode != "decode":
                return self._error_response(f"Mode '{mode}' non pris en charge.", start)
            return self._decode(text, inputs, start)
        except ValueError as exc:
            return self._error_response(str(exc), start)

    # ------------------------------------------------------------------
    def _candidates(self, text: str, notation: str) -> List[Tuple[str, str, str]]:
        """(code, écriture, origine) à exécuter."""
        source = html_source_text(text)
        notations = detect_notation(source) if notation == "auto" else [notation]
        candidates: List[Tuple[str, str, str]] = []
        for name in notations:
            code = to_code(source, name)
            if code:
                candidates.append((code, name, "texte entier"))
            if name == "whitespace":
                blocks = whitespace_blocks(source)
                for index, block in enumerate(blocks, 1):
                    candidates.append((block, name, f"bloc de blancs n° {index}/{len(blocks)}"))
        unique: Dict[str, Tuple[str, str, str]] = {}
        for candidate in candidates:
            unique.setdefault(candidate[0], candidate)
        return list(unique.values())

    def _decode(self, text: str, inputs: Dict[str, Any], start: float) -> Dict[str, Any]:
        notation = str(inputs.get("input_format", "auto") or "auto").lower()
        if notation != "auto" and notation not in NOTATION_LABELS:
            raise ValueError(f"Écriture inconnue : {notation}.")
        output_format = str(inputs.get("output_format", "text") or "text").lower()
        user_input = normalize_newlines(str(inputs.get("program_input", "") or ""))
        candidates = self._candidates(text, notation)
        if not candidates:
            raise ValueError(
                "Aucun programme Whitespace : le texte ne contient ni tabulation ni retour à la ligne, "
                "ni lettres S T L, ni crochets [Space] [Tab] [LF]."
            )
        attempts: List[Attempt] = []
        for code, name, origin in candidates:
            attempt = self._attempt(code, name, origin, user_input)
            if name == "whitespace" and not self._clean(attempt) and _looks_like_program(code):
                # Les blancs de mise en page qui précèdent une balise se collent au programme
                # une fois la balise retirée : on les saute.
                for offset in range(1, min(MAX_LEADING_SKIP, len(code)) + 1):
                    shifted = self._attempt(code[offset:], name,
                                            f"{origin}, {offset} blanc(s) de mise en page sautés", user_input,
                                            SHIFTED_MAX_STEPS)
                    if self._clean(shifted):
                        attempt = shifted
                        break
            attempts.append(attempt)
        attempts.sort(key=lambda item: -item.rank)
        useful = [
            a for a in attempts
            if a.run.output
            or (a.run.input_needed and not a.parse_error)
            or (output_format != "text" and a.instructions)
        ]
        if not useful:
            best = attempts[0]
            reason = best.parse_error or best.run.error or "le programme n'affiche rien"
            raise ValueError(f"Aucun programme Whitespace exécutable ({reason}).")
        results = []
        for index, attempt in enumerate(useful[:MAX_RESULTS], 1):
            results.append(self._result(attempt, output_format, index))
        best = useful[0]
        summary = f"Whitespace ({NOTATION_LABELS[best.notation]}, {best.source})"
        if best.run.error:
            summary += f" — arrêt : {best.run.error}"
        elif best.run.input_needed:
            summary += " — le programme attend une saisie"
        return self._ok_response(results, summary, start)

    def _attempt(self, code: str, notation: str, origin: str, user_input: str,
                 max_steps: int = MAX_STEPS) -> Attempt:
        instructions, parse_error = parse(code)
        if not instructions:
            return Attempt(code, notation, origin, instructions, parse_error, Run(error=parse_error))
        attempt = Attempt(code, notation, origin, instructions, parse_error,
                          execute_program(instructions, user_input, max_steps))
        attempt.rank = self._rank(attempt)
        return attempt

    @staticmethod
    def _clean(attempt: Attempt) -> bool:
        """Exécution propre : fin atteinte, sortie lisible, aucune erreur."""
        run = attempt.run
        return (run.finished and not run.error and bool(run.output)
                and _printable_ratio(run.output) == 1.0)

    def _rank(self, attempt: Attempt) -> float:
        run = attempt.run
        if not run.output:
            if run.input_needed and not attempt.parse_error:
                return 0.3
            return 0.1 if run.finished else 0.0
        ratio = _printable_ratio(run.output)
        rank = 0.3 + 0.4 * ratio
        if ratio == 1.0:
            rank += 0.1
        if run.finished:
            rank += 0.2
        if run.error or attempt.parse_error:
            rank -= 0.2
        if attempt.source == "texte entier":
            rank += 0.05
        return rank

    def _result(self, attempt: Attempt, output_format: str, index: int) -> Dict[str, Any]:
        run = attempt.run
        if output_format == "letters":
            text_output = letters_layout(attempt.code)
        elif output_format == "listing":
            text_output = disassemble(attempt.instructions)
        else:
            text_output = run.output
        confidence = max(0.05, min(1.0, attempt.rank))
        if output_format == "text" and run.output:
            confidence = round(min(1.0, confidence * (0.6 + 0.4 * self._score_full(run.output[:2000], default=0.5))), 3)
        metadata: Dict[str, Any] = {
            "notation": NOTATION_LABELS[attempt.notation],
            "source": attempt.source,
            "instructions": len(attempt.instructions),
            "steps": run.steps,
            "finished": run.finished,
        }
        if run.error:
            metadata["error"] = run.error
        if attempt.parse_error:
            metadata["parse_error"] = attempt.parse_error
        if run.input_needed:
            metadata["input_needed"] = "le programme attend une saisie : remplissez le champ « Saisie »"
        if run.notes:
            metadata["notes"] = run.notes
        if output_format == "text":
            metadata["program_letters"] = to_letters(attempt.code)[:2000]
        params = {"mode": "decode", "input_format": attempt.notation, "output_format": output_format}
        return self._make_result(text_output, round(confidence, 3), params, metadata,
                                 result_id=f"result_{index}")

    def _encode(self, text: str, start: float) -> Dict[str, Any]:
        code = generate(normalize_newlines(text))
        results = [
            self._make_result(code, 1.0, {"mode": "encode", "output": "whitespace"},
                              {"format": "programme en vrais blancs (invisible)", "length": len(code)},
                              result_id="result_whitespace"),
            self._make_result(letters_layout(code), 1.0, {"mode": "encode", "output": "letters"},
                              {"format": "lettres S T L (S = espace, T = tabulation, L = retour à la ligne)"},
                              result_id="result_letters"),
        ]
        return self._ok_response(results, f"Programme Whitespace de {len(code)} blancs généré", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return WhitespaceLanguagePlugin().execute(inputs)
