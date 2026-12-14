"""Ook! (David Morgan-Mar), sa forme courte et Blub : des dérivés de
Brainfuck où chaque commande s'écrit avec deux mots ``Ook.``, ``Ook?`` ou
``Ook!`` (``Blub.``… pour Blub, simple ponctuation pour la forme courte).

Seule la ponctuation compte : le texte est réduit à sa suite de ``.``, ``?``
et ``!``, lue par paires, traduite en Brainfuck puis exécutée par
l'interpréteur du plugin ``brainfuck``.

Table (esolangs.org) :

=========  =========  ===========================
Ook        Brainfuck  rôle
=========  =========  ===========================
``. ?``    ``>``      cellule suivante
``? .``    ``<``      cellule précédente
``. .``    ``+``      incrémente
``! !``    ``-``      décrémente
``! .``    ``.``      affiche
``. !``    ``,``      lit
``! ?``    ``[``      début de boucle
``? !``    ``]``      fin de boucle
``? ?``    (aucune)   instruction vide
=========  =========  ===========================

La forme courte (ponctuation seule) n'est pas sur esolangs.org mais circule
en géocaching (dCode « Short Ook ») : même table, sans les mots.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase


PAIR_TO_BF = {
    ".?": ">",
    "?.": "<",
    "..": "+",
    "!!": "-",
    "!.": ".",
    ".!": ",",
    "!?": "[",
    "?!": "]",
}
BF_TO_PAIR = {bf: pair for pair, bf in PAIR_TO_BF.items()}
STYLES = ("ook", "short", "blub")
_WORD = re.compile(r"\b(ook|blub)\s*([.?!])", re.IGNORECASE)
_STRICT_CHARS = re.compile(r"^(?:\s|(?:ook|blub)?[.?!])*$", re.IGNORECASE)


def ook_to_brainfuck(text: str, strict: bool = False) -> Tuple[str, Dict[str, Any]]:
    """Traduit un programme Ook!/Ook court/Blub en Brainfuck ; renvoie (programme, métadonnées)."""
    if strict and not _STRICT_CHARS.match(text):
        raise ValueError("Le mode strict n'accepte que des mots Ook/Blub suivis de . ? ! (ou la forme courte)")
    words = _WORD.findall(text)
    if words:
        style = "blub" if words[0][0].lower() == "blub" else "ook"
        marks = [mark for _, mark in words]
    else:
        style = "short"
        marks = re.findall(r"[.?!]", text)
    warnings: List[str] = []
    if len(marks) % 2:
        warnings.append("Nombre impair de signes : le dernier est ignoré.")
        marks = marks[:-1]
    commands: List[str] = []
    no_ops = 0
    for i in range(0, len(marks), 2):
        pair = marks[i] + marks[i + 1]
        if pair in PAIR_TO_BF:
            commands.append(PAIR_TO_BF[pair])
        else:  # « ? ? » : instruction vide d'Ook!
            no_ops += 1
    return "".join(commands), {"style": style, "commands": len(commands), "no_ops": no_ops, "warnings": warnings}


def brainfuck_to_ook(program: str, style: str = "ook") -> str:
    pairs = [BF_TO_PAIR[c] for c in program if c in BF_TO_PAIR]
    if style == "short":
        return "".join(pairs)
    word = "Blub" if style == "blub" else "Ook"
    return " ".join(f"{word}{pair[0]} {word}{pair[1]}" for pair in pairs)


class OokPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "ook"
        self.version = "1.0.0"
        self.brainfuck = self._load_brainfuck_plugin()

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        strict = str(inputs.get("strict", "smooth") or "smooth").lower() == "strict"
        try:
            if mode in {"decode", "detect"}:
                return self._decode(text, inputs, strict, start)
            if mode == "encode":
                style = str(inputs.get("style", "ook") or "ook").lower()
                if style not in STYLES:
                    raise ValueError(f"Style inconnu : {style} (choix : {', '.join(STYLES)})")
                program = self.brainfuck.encode_text(text)
                output = brainfuck_to_ook(program, style)
                result = self._make_result(
                    output, 1.0, {"mode": "encode", "style": style}, {"brainfuck_program": program}
                )
                return self._ok_response([result], f"Encodage {style} réussi", start)
        except ValueError as exc:
            return self._error_response(str(exc), start)
        return self._error_response(f"Mode '{mode}' non pris en charge.", start)

    def _decode(self, text: str, inputs: Dict[str, Any], strict: bool, start: float) -> Dict[str, Any]:
        program, meta = ook_to_brainfuck(text, strict=strict)
        if not program:
            return self._error_response("Aucune commande Ook trouvée", start)
        if str(inputs.get("output_format", "text") or "text").lower() == "brainfuck":
            result = self._make_result(program, 1.0, {"mode": "decode", "output_format": "brainfuck"}, meta)
            return self._ok_response([result], "Traduction en Brainfuck", start)
        output, runtime = self.brainfuck.run_program(program, input_stream=str(inputs.get("input_stream", "") or ""))
        if not output:
            return self._error_response("Le programme s'exécute mais n'affiche rien.", start)
        metadata = {**meta, **runtime, "brainfuck_program": program}
        result = self._make_result(output, 0.95, {"mode": "decode", "style": meta["style"]}, metadata)
        return self._ok_response([result], f"Programme {meta['style']} exécuté ({meta['commands']} commandes)", start)

    def _load_brainfuck_plugin(self):
        brainfuck_path = Path(__file__).resolve().parents[1] / "brainfuck" / "main.py"
        spec = importlib.util.spec_from_file_location("brainfuck_for_ook", brainfuck_path)
        if spec is None or spec.loader is None:
            raise RuntimeError("Impossible de charger le plugin Brainfuck")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module.BrainfuckPlugin()


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return OokPlugin().execute(inputs)
