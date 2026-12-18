"""Deadfish : quatre instructions sur un seul accumulateur.

Spécification (esolangs.org) : ``i`` incrémente, ``d`` décrémente, ``s`` élève au carré,
``o`` affiche la valeur **comme un nombre** ; ``h`` arrête (facultatif). Après chaque
instruction, la valeur est remise à 0 si elle vaut −1 ou 256 (comportement de l'interpréteur
d'origine). Variante XKCD : ``x`` = i, ``d`` = d, ``k`` = s, ``c`` = o.

Deadfish n'affiche que des nombres ; les énigmes s'en servent souvent pour des codes ASCII : le
résultat donne les nombres et, s'ils sont tous imprimables, le texte correspondant. GC Wizard ne
descend pas sous 0 et n'applique pas la règle du 256, mais ses programmes générés n'y arrivent
jamais : ils se lisent pareil.

Encodage : pour chaque caractère, le plus court chemin (recherche en largeur sur 0…255) depuis la
valeur courante.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

VARIANTS = {
    "deadfish": {"i": "i", "d": "d", "s": "s", "o": "o", "h": "h"},
    "xkcd": {"x": "i", "d": "d", "k": "s", "c": "o"},
}
LABELS = {"deadfish": "Deadfish (i d s o)", "xkcd": "Deadfish XKCD (x d k c)"}
MAX_OUTPUTS = 100_000


def normalize(value: int) -> int:
    return 0 if value in (-1, 256) else value


def run(text: str, variant: str) -> Tuple[List[int], int]:
    """Valeurs affichées et nombre d'instructions reconnues."""
    table = VARIANTS[variant]
    value = 0
    outputs: List[int] = []
    count = 0
    for char in text.lower():
        op = table.get(char)
        if op is None:
            continue
        count += 1
        if op == "h":
            break
        if op == "i":
            value = normalize(value + 1)
        elif op == "d":
            value = normalize(value - 1)
        elif op == "s":
            value = normalize(value * value)
        else:
            outputs.append(value)
            if len(outputs) > MAX_OUTPUTS:
                break
    return outputs, count


def as_text(values: List[int]) -> Optional[str]:
    if values and all(32 <= v < 0x110000 or v in (9, 10, 13) for v in values):
        text = "".join(chr(v) for v in values)
        if all(char.isprintable() or char in "\t\n\r" for char in text):
            return text
    return None


def _shortest_paths(start: int) -> Dict[int, str]:
    """Plus court programme (i, d, s) de ``start`` vers chaque valeur de 0 à 255."""
    paths = {start: ""}
    queue = deque([start])
    while queue:
        value = queue.popleft()
        for op, nxt in (("i", normalize(value + 1)), ("d", normalize(value - 1)), ("s", normalize(value * value))):
            if 0 <= nxt <= 255 and nxt not in paths:
                paths[nxt] = paths[value] + op
                queue.append(nxt)
    return paths


def encode(text: str) -> str:
    value = 0
    parts = []
    for char in text:
        target = ord(char)
        if target > 255:
            raise ValueError(f"« {char} » ({target}) dépasse 255 : Deadfish ne l'atteint pas simplement.")
        parts.append(_shortest_paths(value)[target] + "o")
        value = target
    return "".join(parts)


class DeadfishPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "deadfish"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "")
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        try:
            if mode == "encode":
                code = encode(text)
                xkcd = code.translate(str.maketrans("iso", "xkc"))
                return self._ok_response([
                    self._make_result(code, 1.0, {"mode": "encode", "variant": "deadfish"},
                                      {"variant": LABELS["deadfish"]}, result_id="result_deadfish"),
                    self._make_result(xkcd, 1.0, {"mode": "encode", "variant": "xkcd"},
                                      {"variant": LABELS["xkcd"]}, result_id="result_xkcd"),
                ], f"Texte écrit en Deadfish ({len(code)} instructions)", start)
            if mode != "decode":
                return self._error_response(f"Mode '{mode}' non pris en charge.", start)
            return self._decode(text, str(inputs.get("variant", "auto") or "auto").lower(), start)
        except ValueError as exc:
            return self._error_response(str(exc), start)

    def _decode(self, text: str, variant: str, start: float) -> Dict[str, Any]:
        if variant != "auto" and variant not in VARIANTS:
            raise ValueError(f"Variante inconnue : {variant} (auto, deadfish, xkcd).")
        visible = [char for char in text.lower() if not char.isspace()]
        results = []
        for name in (VARIANTS if variant == "auto" else [variant]):
            values, count = run(text, name)
            coverage = count / len(visible) if visible else 0.0
            if not values or (variant == "auto" and coverage < 0.9):
                continue
            meta = {"variant": LABELS[name], "values": values[:500], "coverage": round(coverage, 3)}
            decoded = as_text(values)
            if decoded is not None:
                language = self._score_full(decoded[:2000], default=0.5)
                results.append(self._make_result(decoded, round(0.6 + 0.4 * language, 3),
                                                 {"mode": "decode", "variant": name, "output": "text"},
                                                 dict(meta, form="valeurs lues comme codes de caractères"),
                                                 result_id=f"result_{len(results) + 1}"))
            results.append(self._make_result(" ".join(map(str, values)), 0.5 if decoded else 0.8,
                                             {"mode": "decode", "variant": name, "output": "numbers"},
                                             dict(meta, form="valeurs affichées (Deadfish n'affiche que des nombres)"),
                                             result_id=f"result_{len(results) + 1}"))
        if not results:
            raise ValueError("Aucun programme Deadfish : il faut des instructions i d s o (ou x d k c) et au moins un « o ».")
        results.sort(key=lambda r: -r["confidence"])
        return self._ok_response(results, f"Programme {results[0]['metadata']['variant']} exécuté", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return DeadfishPlugin().execute(inputs)
