"""Beatnik : chaque mot vaut son score au Scrabble, et ce score est l'instruction.

Sémantique de l'interpréteur de référence (BEATNIK.c, Esoteric File Archive ; page Beatnik
d'esolangs.org, « Beatnik at face value ») : un mot est tout ce qui est séparé par des blancs
(« & » compte, pour 0) ; seules les lettres comptent.

==  ==========================================================================
5   empile la valeur du mot suivant
6   dépile        7  additionne      8  lit un caractère   9  affiche un caractère
10  soustrait (deuxième dépilé − premier)   11  échange   12  duplique
13  dépile ; si 0, saute en avant de n+1 mots (n = valeur du mot suivant)
14  idem si non nul   15  dépile ; si 0, recule de n mots   16  idem si non nul
17  fin ; toute autre valeur : rien
==  ==========================================================================

Les valeurs sont prises modulo 256 (pile d'octets). GC Wizard et l'interpréteur Python de Cat's Eye
coupent les mots aux apostrophes, oublient les mots sans lettre et sautent un mot plus loin : le
programme « alphabet » de la page Beatnik (écrit « at face value ») échoue alors, alors que cette
lecture fait tourner tous les exemples de la page et ceux du dépôt Cat's Eye.

Tables de valeurs : Scrabble anglais (celui du langage), français et allemand (pour les
énigmes écrites dans ces langues). Génération : de vraies phrases, chaque mot pris dans la liste
des mots courants de la langue pour sa valeur.
"""

from __future__ import annotations

import json
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

SCRABBLE: Dict[str, Dict[str, int]] = {
    "en": dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (1, 3, 3, 2, 1, 4, 2, 4, 1, 8, 5, 1, 3, 1, 1, 3, 10, 1, 1, 1, 1, 4, 4, 8, 4, 10))),
    "fr": dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (1, 3, 3, 2, 1, 4, 2, 4, 1, 8, 10, 1, 2, 1, 1, 3, 8, 1, 1, 1, 1, 4, 10, 10, 10, 10))),
    "de": {**dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (1, 3, 4, 1, 1, 4, 2, 2, 1, 6, 4, 2, 3, 1, 2, 4, 10, 1, 1, 1, 1, 6, 3, 8, 10, 3))),
           "Ä": 6, "Ö": 8, "Ü": 6},
}
LABELS = {"en": "Scrabble anglais", "fr": "Scrabble français", "de": "Scrabble allemand"}
MAX_STEPS = 1_000_000
MAX_OUTPUT = 100_000
WORDS_DIR = Path(__file__).resolve().parents[3] / "backend" / "gc_backend" / "plugins" / "scoring" / "resources" / "common_words"


class BeatnikError(Exception):
    pass


def word_value(word: str, table: Dict[str, int]) -> int:
    total = 0
    for char in word.upper():
        if char in table:
            total += table[char]
            continue
        base = unicodedata.normalize("NFD", char)[0]   # é -> E (le Scrabble n'a pas d'accents)
        total += table.get(base, 0)
    return total


def program_values(text: str, table: Dict[str, int]) -> List[int]:
    tokens = text.split()
    if tokens and all(token.lstrip("-").isdigit() for token in tokens):
        return [int(token) for token in tokens]          # forme numérique (comme GC Wizard)
    return [word_value(token, table) for token in tokens]


def run(values: List[int], user_input: str = "", max_steps: int = MAX_STEPS) -> Tuple[str, Optional[str], int]:
    stack: List[int] = []
    out: List[str] = []
    input_pos = 0
    pc = 0
    steps = 0

    def pop() -> int:
        if not stack:
            raise BeatnikError("pile vide")
        return stack.pop()

    def argument() -> int:
        if pc + 1 >= len(values):
            raise BeatnikError("instruction sans mot d'argument en fin de programme")
        return values[pc + 1]

    try:
        while 0 <= pc < len(values):
            steps += 1
            if steps > max_steps:
                raise BeatnikError(f"arrêté après {max_steps} instructions (boucle infinie ?)")
            op = values[pc]
            if op == 5:
                stack.append(argument() % 256)
                pc += 2
            elif op == 6:
                pop(); pc += 1
            elif op == 7:
                stack.append((pop() + pop()) % 256); pc += 1
            elif op == 8:
                if input_pos >= len(user_input):
                    raise BeatnikError("le programme attend une saisie")
                stack.append(ord(user_input[input_pos])); input_pos += 1; pc += 1
            elif op == 9:
                value = pop()
                if not 0 <= value < 0x110000:
                    raise BeatnikError(f"valeur {value} impossible à afficher")
                out.append(chr(value)); pc += 1
                if len(out) > MAX_OUTPUT:
                    raise BeatnikError("sortie trop longue")
            elif op == 10:
                a = pop(); stack.append((pop() - a) % 256); pc += 1
            elif op == 11:
                a, b = pop(), pop(); stack.extend((a, b)); pc += 1
            elif op == 12:
                a = pop(); stack.extend((a, a)); pc += 1
            elif op in (13, 14, 15, 16):
                n = argument()
                value = pop()
                jump = (value == 0) if op in (13, 15) else (value != 0)
                if not jump:
                    pc += 2
                elif op in (13, 14):
                    pc = pc + 1 + n              # n+1 mots après l'instruction
                else:
                    pc = pc - n                  # n mots avant l'instruction
            elif op == 17:
                return "".join(out), None, steps
            else:
                pc += 1
    except BeatnikError as exc:
        return "".join(out), str(exc), steps
    return "".join(out), None, steps


# ─────────────────────────────────────────────────────────────────────────────
# Génération de vraies phrases
# ─────────────────────────────────────────────────────────────────────────────

_WORDS_CACHE: Dict[str, Dict[int, List[str]]] = {}


def words_by_value(language: str) -> Dict[int, List[str]]:
    if language not in _WORDS_CACHE:
        table = SCRABBLE[language]
        words = json.loads((WORDS_DIR / f"common_words.{language}.json").read_text(encoding="utf-8"))
        by_value: Dict[int, List[str]] = {}
        for word in words:
            if len(word) < 2 or not word.isalpha():
                continue
            by_value.setdefault(word_value(word, table), []).append(word)
        _WORDS_CACHE[language] = by_value
    return _WORDS_CACHE[language]


def decompositions(values: List[int]) -> Dict[int, List[int]]:
    """Pour chaque octet, la plus courte somme de valeurs disponibles (les plus grosses d'abord)."""
    best: Dict[int, List[int]] = {0: []}
    for target in range(1, 256):
        options = [best[target - v] + [v] for v in values if v <= target and (target - v) in best]
        if options:
            best[target] = min(options, key=lambda parts: (len(parts), -max(parts)))
    return best


def assemble(text: str, values: Optional[List[int]] = None, fallback: Optional[List[int]] = None) -> List[int]:
    """Programme en valeurs : empiler le texte à l'envers, afficher, s'arrêter.

    ``values`` : valeurs préférées (bien fournies en mots) ; ``fallback`` : toutes celles qui ont
    au moins un mot, pour les codes que les premières n'atteignent pas.
    """
    sums = decompositions(sorted(values or range(1, 41), reverse=True))
    if fallback:
        for code, parts in decompositions(sorted(fallback, reverse=True)).items():
            sums.setdefault(code, parts)
    program: List[int] = []
    for char in reversed(text):
        code = ord(char)
        if code > 255:
            raise BeatnikError(f"« {char} » dépasse 255 : la pile de Beatnik ne garde que des octets")
        if code not in sums:
            raise BeatnikError(f"« {char} » ne s'obtient pas avec les mots disponibles")
        parts = sorted(sums[code], reverse=True)
        program += [5, parts[0]]
        for part in parts[1:]:
            program += [5, part, 7]
    return program + [9] * len(text) + [17]


def available_values(language: str, min_words: int = 1) -> List[int]:
    """Valeurs (1 à 60) pour lesquelles la langue a au moins ``min_words`` mots courants."""
    return [value for value, words in words_by_value(language).items() if 1 <= value <= 60 and len(words) >= min_words]


def generate(text: str, language: str) -> str:
    by_value = words_by_value(language)
    counters: Dict[int, int] = {}
    words = []
    for value in assemble(text, available_values(language, 5), available_values(language)):
        candidates = by_value.get(value)
        if not candidates:
            raise BeatnikError(f"aucun mot courant de valeur {value} dans cette langue")
        index = counters.get(value, 0)
        words.append(candidates[index % min(len(candidates), 40)])
        counters[value] = index + 1
    lines = [" ".join(words[i:i + 10]) for i in range(0, len(words), 10)]
    return "\n".join(line[:1].upper() + line[1:] + "." for line in lines)


class BeatnikPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "beatnik"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "")
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        language = str(inputs.get("scrabble", "auto") or "auto").lower()
        if language != "auto" and language not in SCRABBLE:
            return self._error_response(f"Table inconnue : {language} (auto, en, fr, de).", start)
        try:
            if mode == "encode":
                return self._encode(text, "en" if language == "auto" else language, start)
            if mode != "decode":
                return self._error_response(f"Mode '{mode}' non pris en charge.", start)
            return self._decode(text, language, str(inputs.get("program_input", "") or ""), start)
        except BeatnikError as exc:
            return self._error_response(f"Beatnik : {exc}.", start)

    def _decode(self, text: str, language: str, user_input: str, start: float) -> Dict[str, Any]:
        results = []
        errors = []
        for name in (SCRABBLE if language == "auto" else [language]):
            values = program_values(text, SCRABBLE[name])
            output, error, steps = run(values, user_input)
            if not output:
                errors.append(f"{LABELS[name]} : {error or 'rien affiché'}")
                continue
            printable = sum(1 for c in output if c.isprintable() or c in "\n\t") / len(output)
            rank = printable * (0.55 + 0.45 * self._score_full(output[:2000], default=0.5)) * (0.7 if error else 1.0)
            metadata: Dict[str, Any] = {"scrabble": LABELS[name], "steps": steps, "values": values[:300]}
            if error:
                metadata["error"] = error
            results.append(self._make_result(output, round(rank, 3), {"mode": "decode", "scrabble": name},
                                             metadata, result_id=f"result_{name}"))
        if not results:
            raise BeatnikError("le programme n'affiche rien (" + " ; ".join(errors) + ")")
        unique = {}
        for result in sorted(results, key=lambda r: -r["confidence"]):
            unique.setdefault(result["text_output"], result)
        results = list(unique.values())
        return self._ok_response(results, f"Programme Beatnik exécuté ({results[0]['metadata']['scrabble']})", start)

    def _encode(self, text: str, language: str, start: float) -> Dict[str, Any]:
        program = generate(text, language)
        output, error, _ = run(program_values(program, SCRABBLE[language]))
        if output != text or error:
            raise BeatnikError("le programme généré ne redonne pas le texte (vérification échouée)")
        numeric = " ".join(map(str, assemble(text, available_values(language, 5), available_values(language))))
        return self._ok_response([
            self._make_result(program, 1.0, {"mode": "encode", "scrabble": language},
                              {"scrabble": LABELS[language], "verified": True}, result_id="result_words"),
            self._make_result(numeric, 1.0, {"mode": "encode", "output": "numbers"},
                              {"format": "valeurs des mots (forme numérique de GC Wizard)"}, result_id="result_numbers"),
        ], f"Texte écrit en Beatnik ({LABELS[language]}), vérifié par l'interpréteur", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return BeatnikPlugin().execute(inputs)
