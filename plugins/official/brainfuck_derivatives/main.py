"""Variantes « triviales » de Brainfuck : les huit instructions écrites avec d'autres signes.

Table reprise de GC Wizard et vérifiée sur esolangs.org (page « Trivial brainfuck
substitution » et pages de chaque langage). Écarts tranchés par la page du langage :

- **GERMAN** : LINKS = ``<``, RECHTS = ``>``, EINGABE = ``,`` (lecture), AUSGABE = ``.`` (sortie).
  GC Wizard inverse les deux paires ; on suit la page du langage ;
- **PewLang** : pEW = ``.`` (sortie), PEw = ``,`` (lecture) d'après la page et son exemple ; GC Wizard
  et la table commune les inversent ;
- GERMAN et PewLang existent aussi avec la table de GC Wizard, pour relire une énigme fabriquée
  avec lui ;
- **Ternary** (``.`` = 20, ``,`` = 21) et **Fluffle Puff** (``+`` = pf, ``-`` = bl) : la table
  commune du wiki se trompe, GC Wizard et la page du langage concordent ;
- **ScreamCode** (FUCK / F*CK, WHAT?! / WHAT?) et **UwU** (¯w¯ / -w-) : les deux écritures sont lues.

Lecture : le texte est découpé en instructions de la variante (la plus longue d'abord, le reste
est du commentaire), traduit en Brainfuck puis exécuté par l'interpréteur du plugin
``brainfuck``. Sans variante choisie, toutes sont essayées ; on garde celles qui couvrent
presque tout le texte et dont le programme s'exécute, classées sur le texte affiché.
"""

from __future__ import annotations

import importlib.util
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

BF = "><+-.,[]"
MIN_COVERAGE = 0.9
# Beaucoup de programmes (les « Hello World » les plus courts) vont à gauche de la case de départ :
# on démarre plus loin sur le ruban, ce qui revient à un ruban ouvert des deux côtés.
LEFT_MARGIN = 1000
MAX_RESULTS = 5


@dataclass
class Dialect:
    key: str
    title: str
    tokens: Sequence[str]                     # > < + - . , [ ]
    case_sensitive: bool = False
    aliases: Dict[str, str] = field(default_factory=dict)   # autre écriture -> instruction Brainfuck
    ignore: str = ""                          # signes sans valeur (séparateurs du langage)
    leading_one: bool = False                 # Binaryfuck : un « 1 » de tête garde les zéros du nombre

    def table(self) -> Dict[str, str]:
        table = {token: BF[index] for index, token in enumerate(self.tokens)}
        table.update(self.aliases)
        if not self.case_sensitive:
            table = {token.lower(): op for token, op in table.items()}
        return table

    @property
    def delimiter(self) -> str:
        if any(" " in token for token in self.tokens):
            return "\n"
        return "" if all(len(token) == 1 for token in self.tokens) else " "


DIALECTS: List[Dialect] = [
    Dialect("brainfuck", "Brainfuck", list(BF)),
    Dialect("reversefuck", "ReverseF**k", ["<", ">", "-", "+", ",", ".", "]", "["]),
    Dialect("ook", "Ook!", ["Ook. Ook?", "Ook? Ook.", "Ook. Ook.", "Ook! Ook!", "Ook! Ook.", "Ook. Ook!", "Ook! Ook?", "Ook? Ook!"]),
    Dialect("blub", "Blub", ["Blub. Blub?", "Blub? Blub.", "Blub. Blub.", "Blub! Blub!", "Blub! Blub.", "Blub. Blub!", "Blub! Blub?", "Blub? Blub!"]),
    Dialect("nak", "Nak", ["Nak. Nak?", "Nak? Nak.", "Nak. Nak.", "Nak! Nak!", "Nak! Nak.", "Nak. Nak!", "Nak! Nak?", "Nak? Nak!"]),
    Dialect("short_ook", "Ook! court", [".?", "?.", "..", "!!", "!.", ".!", "!?", "?!"]),
    Dialect("pikalang", "PikaLang", ["pipi", "pichu", "pi", "ka", "pikachu", "pikapi", "pika", "chu"]),
    Dialect("hohoho", "HoHoHo!", ["HoHoho", "hoHoHo", "HoHoHo", "hohoho", "hoHoho", "HohoHo", "Hohoho", "hohoHo"],
            case_sensitive=True, ignore="!"),
    Dialect("alphuck", "Alph**k", ["a", "c", "e", "i", "j", "o", "p", "s"]),
    Dialect("fuckbees", "f**kbeEs", ["f", "u", "c", "k", "b", "e", "E", "s"], case_sensitive=True),
    Dialect("gibmerol", "GibMeRol", ["G", "i", "b", "M", "e", "R", "o", "l"], case_sensitive=True),
    Dialect("wepmlrio", "wepmlrIo", ["r", "l", "p", "m", "o", "I", "w", "e"], case_sensitive=True),
    Dialect("htpf", "HTPF", [">", "<", "=", "/", '"', "#", "&", ";"]),
    Dialect("binaryfuck", "BinaryFuck", ["010", "011", "000", "001", "100", "101", "110", "111"], leading_one=True),
    Dialect("ternary", "Ternary", ["01", "00", "11", "10", "20", "21", "02", "12"]),
    Dialect("triplet", "Triplet", ["001", "100", "111", "000", "010", "101", "110", "011"]),
    Dialect("morsefuck", "MorseF**k", [".--", "--.", "..-", "-..", "-.-", ".-.", "---", "..."]),
    Dialect("kenny", "Kenny Speak", ["mmp", "mmm", "mpp", "pmm", "fmm", "fpm", "mmf", "mpf"]),
    Dialect("aaa", "AAA", ["aAaA", "AAaa", "AAAA", "AaAa", "aaaa", "aAaa", "aaAA", "aaaA"], case_sensitive=True),
    Dialect("pewlang", "PewLang", ["pew", "Pew", "pEw", "peW", "pEW", "PEw", "PeW", "PEW"], case_sensitive=True),
    Dialect("pewlang_gcwizard", "PewLang (table de GC Wizard)",
            ["pew", "Pew", "pEw", "peW", "PEw", "pEW", "PeW", "PEW"], case_sensitive=True),
    Dialect("roadrunner", "Roadrunner", ["meeP", "Meep", "mEEp", "MeeP", "MEEP", "meep", "mEEP", "MEEp"], case_sensitive=True),
    Dialect("zzz", "ZZZ", ["zz", "-zz", "z", "-z", "zzz", "-zzz", "z+z", "z-z"]),
    Dialect("uwu", "UwU", ["OwO", "°w°", "UwU", "QwQ", "@w@", ">w<", "~w~", "¯w¯"], aliases={"-w-": "]"}),
    Dialect("screamcode", "ScreamCode", ["AAAH", "AAAAGH", "FUCK", "SHIT", "!!!!!!", "WHAT?!", "OW", "OWIE"],
            aliases={"F*CK": "+", "WHAT?": ","}),
    Dialect("fluffle_puff", "Fluffle Puff", ["b", "t", "pf", "bl", "!", "?", "*gasp*", "*pomf*"]),
    Dialect("nagawooski", "Nagawooski", ["na", "ga", "woo", "ski", "an", "ag", "oow", "iks"]),
    Dialect("btjzxg", "Btjzxgquartfrqifjlv", ["f", "rqi", "qua", "rtf", "lv", "j", "btj", "zxg"]),
    Dialect("colonoscopy", "Colonoscopy", [";};", ";{;", ";;};", ";;{;", ";;;};", ";;;{;", "{{;", "}};"]),
    Dialect("bangfuck", "!!F**k", ["!!!!!#", "!!!!!!#", "!!!!!!!#", "!!!!!!!!#", "!!!!!!!!!!#", "!!!!!!!!!#",
                                   "!!!!!!!!!!!#", "!!!!!!!!!!!!#"]),
    Dialect("psscript", "P***sScript", ["8=D", "8==D", "8===D", "8====D", "8=====D", "8======D", "8=======D", "8========D"]),
    Dialect("konfuck", "K-on F**k", ["うんうんうん", "うんうんたん", "うんたんうん", "うんたんたん", "たんうんうん", "たんうんたん",
                                      "たんたんうん", "たんたんたん"]),
    Dialect("german", "GERMAN", ["RECHTS", "LINKS", "ADDITION", "SUBTRAKTION", "AUSGABE", "EINGABE",
                                 "SCHLEIFENANFANG", "SCHLEIFENENDE"]),
    # Énigmes fabriquées avec GC Wizard, qui inverse gauche/droite et entrée/sortie.
    Dialect("german_gcwizard", "GERMAN (table de GC Wizard)",
            ["LINKS", "RECHTS", "ADDITION", "SUBTRAKTION", "EINGABE", "AUSGABE", "SCHLEIFENANFANG", "SCHLEIFENENDE"]),
    Dialect("mierda", "Mierda", ["Derecha", "Izquierda", "Mas", "Menos", "Decir", "Leer", "Iniciar Bucle", "Terminar Bucle"]),
    Dialect("omam", "Omam", ["hold your horses now", "sleep until the sun goes down", "through the woods we ran",
                             "deep into the mountain sound", "don't listen to a word i say", "the screams all sound the same",
                             "though the truth may vary", "this ship will carry"]),
    Dialect("revolution9", "Revolution 9", ["It's alright", "turn me on, dead man", "Number 9", "if you become naked",
                                            "The Beatles", "Paul is dead", "Revolution 1", "Revolution 9"]),
    Dialect("detailedfuck", "DetailedF**k", [
        "MOVE THE MEMORY POINTER ONE CELL TO THE RIGHT",
        "MOVE THE MEMORY POINTER ONE CELL TO THE LEFT",
        "INCREMENT THE CELL UNDER THE MEMORY POINTER BY ONE",
        "DECREMENT THE CELL UNDER THE MEMORY POINTER BY ONE",
        "PRINT THE CELL UNDER THE MEMORY POINTER'S VALUE AS AN ASCII CHARACTER",
        "REPLACE THE CELL UNDER THE MEMORY POINTER'S VALUE WITH THE ASCII CHARACTER CODE OF USER INPUT",
        "IF THE CELL UNDER THE MEMORY POINTER'S VALUE IS ZERO INSTEAD OF READING THE NEXT COMMAND IN THE PROGRAM "
        "JUMP TO THE CORRESPONDING COMMAND EQUIVALENT TO THE ] COMMAND IN BRAINFUCK",
        "IF THE CELL UNDER THE MEMORY POINTER'S VALUE IS NOT ZERO INSTEAD OF READING THE NEXT COMMAND IN THE PROGRAM "
        "JUMP TO THE CORRESPONDING COMMAND EQUIVALENT TO THE [ COMMAND IN BRAINFUCK",
    ]),
]
DIALECTS_BY_KEY = {dialect.key: dialect for dialect in DIALECTS}


def _normalize_spaces(text: str) -> str:
    return " ".join(text.replace("’", "'").split())


@dataclass
class Translation:
    program: str
    coverage: float      # part du texte (hors blancs) reconnue comme instructions
    tokens: int


def translate(text: str, dialect: Dialect) -> Translation:
    """Découpe le texte en instructions de la variante (la plus longue d'abord)."""
    source = _normalize_spaces(text)
    if dialect.leading_one:
        digits = source.replace(" ", "")
        if set(digits) <= {"0", "1"} and len(digits) % 3 == 1 and digits.startswith("1"):
            source = digits[1:]
    for char in dialect.ignore:
        source = source.replace(char, " ")
    compare = source if dialect.case_sensitive else source.lower()
    table = dialect.table()
    tokens = sorted(table, key=len, reverse=True)
    by_first: Dict[str, List[str]] = {}
    for token in tokens:
        by_first.setdefault(token[0], []).append(token)
    program: List[str] = []
    matched = 0
    position = 0
    length = len(compare)
    while position < length:
        for token in by_first.get(compare[position], ()):
            if compare.startswith(token, position):
                program.append(table[token])
                matched += len(token.replace(" ", ""))
                position += len(token)
                break
        else:
            position += 1
    meaningful = len(source.replace(" ", ""))
    return Translation("".join(program), matched / meaningful if meaningful else 0.0, len(program))


def to_dialect(program: str, dialect: Dialect) -> str:
    mapping = {BF[index]: token for index, token in enumerate(dialect.tokens)}
    if dialect.key == "hohoho":   # « HoHoho! HoHoHo! … » comme GC Wizard
        return " ".join(mapping[op] + "!" for op in program if op in mapping)
    return dialect.delimiter.join(mapping[op] for op in program if op in mapping)


def _load_brainfuck():
    path = Path(__file__).resolve().parents[1] / "brainfuck" / "main.py"
    spec = importlib.util.spec_from_file_location("brainfuck_for_derivatives", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Impossible de charger le plugin Brainfuck")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.BrainfuckPlugin()


def _printable_ratio(text: str) -> float:
    if not text:
        return 0.0
    return sum(1 for char in text if char.isprintable() or char in "\n\r\t") / len(text)


class BrainfuckDerivativesPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "brainfuck_derivatives"
        self.version = "1.0.0"
        self.brainfuck = _load_brainfuck()

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "")
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        variant = str(inputs.get("variant", "auto") or "auto").lower()
        if variant != "auto" and variant not in DIALECTS_BY_KEY:
            return self._error_response(f"Variante inconnue : {variant}.", start)
        try:
            if mode == "encode":
                return self._encode(text, variant, start)
            if mode != "decode":
                return self._error_response(f"Mode '{mode}' non pris en charge.", start)
            return self._decode(text, variant, inputs, start)
        except ValueError as exc:
            return self._error_response(str(exc), start)

    def _run(self, program: str, user_input: str) -> Tuple[Optional[str], str]:
        try:
            output, _ = self.brainfuck.run_program(">" * LEFT_MARGIN + program, user_input,
                                                   max_steps=2_000_000 + LEFT_MARGIN, allow_tape_growth=True)
            return output, ""
        except ValueError as exc:
            return None, str(exc)

    def _decode(self, text: str, variant: str, inputs: Dict[str, Any], start: float) -> Dict[str, Any]:
        user_input = str(inputs.get("program_input", "") or "")
        dialects = DIALECTS if variant == "auto" else [DIALECTS_BY_KEY[variant]]
        found = []
        errors = []
        for dialect in dialects:
            translation = translate(text, dialect)
            if translation.tokens < 3 or "." not in translation.program:
                continue
            if variant == "auto" and translation.coverage < MIN_COVERAGE:
                continue
            output, error = self._run(translation.program, user_input)
            if output is None:
                errors.append(f"{dialect.title} : {error}")
                continue
            if not output.strip():
                continue
            ratio = _printable_ratio(output)
            language = self._score_full(output[:2000], default=0.5)
            rank = translation.coverage * ratio * (0.6 + 0.4 * language)
            found.append((rank, dialect, translation, output))
        if not found:
            detail = f" ({errors[0]})" if errors else ""
            raise ValueError("Aucune variante de Brainfuck ne donne de programme qui affiche quelque chose" + detail + ".")
        found.sort(key=lambda item: -item[0])
        results = []
        for index, (rank, dialect, translation, output) in enumerate(found[:MAX_RESULTS], 1):
            results.append(self._make_result(
                output, round(min(1.0, rank), 3), {"mode": "decode", "variant": dialect.key},
                {"variant": dialect.title, "coverage": round(translation.coverage, 3),
                 "instructions": translation.tokens, "brainfuck_program": translation.program[:2000]},
                result_id=f"result_{index}",
            ))
        return self._ok_response(results, f"Programme {found[0][1].title} exécuté", start)

    def _encode(self, text: str, variant: str, start: float) -> Dict[str, Any]:
        dialect = DIALECTS_BY_KEY["ook" if variant == "auto" else variant]
        program = self.brainfuck.encode_text(text)
        code = to_dialect(program, dialect)
        result = self._make_result(code, 1.0, {"mode": "encode", "variant": dialect.key},
                                   {"variant": dialect.title, "brainfuck_program": program}, result_id="result_1")
        return self._ok_response([result], f"Texte écrit en {dialect.title}", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return BrainfuckDerivativesPlugin().execute(inputs)
