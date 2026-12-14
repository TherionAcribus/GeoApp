"""Variantes ROT : ROT5 (chiffres), ROT13 (lettres), ROT18 (lettres + chiffres)
et ROT47 (tous les caractères ASCII imprimables de ``!`` à ``~``).

Toutes sont des involutions : appliquer deux fois la même variante redonne
le texte, donc encoder et décoder sont la même opération. En décodage, la
variante ``all`` produit une proposition par variante qui modifie le texte.
"""

from __future__ import annotations

import string
import time
from typing import Any, Callable, Dict, List

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase


def _rotate_table(alphabet: str, shift: int) -> Dict[int, str]:
    return {ord(ch): alphabet[(i + shift) % len(alphabet)] for i, ch in enumerate(alphabet)}


_ROT5 = _rotate_table(string.digits, 5)
_ROT13 = {**_rotate_table(string.ascii_uppercase, 13), **_rotate_table(string.ascii_lowercase, 13)}
_ROT18 = {**_ROT13, **_ROT5}
_ROT47 = _rotate_table("".join(chr(c) for c in range(33, 127)), 47)

VARIANTS: Dict[str, Dict[int, str]] = {"rot13": _ROT13, "rot5": _ROT5, "rot18": _ROT18, "rot47": _ROT47}
DESCRIPTIONS = {
    "rot5": "ROT5 : chiffres décalés de 5 (0↔5, 1↔6…)",
    "rot13": "ROT13 : lettres décalées de 13",
    "rot18": "ROT18 : ROT13 sur les lettres + ROT5 sur les chiffres",
    "rot47": "ROT47 : caractères ASCII 33-126 décalés de 47",
}


class RotCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "rot_cipher"
        self.version = "1.0.0"

    @staticmethod
    def rotate(text: str, variant: str) -> str:
        return text.translate(VARIANTS[variant])

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text:
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        if mode not in {"decode", "encode", "detect"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)
        variant = str(inputs.get("variant", "all") or "all").lower()
        if variant != "all" and variant not in VARIANTS:
            return self._error_response(
                f"Variante inconnue : {variant} (choix : all, {', '.join(VARIANTS)}).", start
            )

        variants: List[str] = list(VARIANTS) if variant == "all" else [variant]
        results = []
        for name in variants:
            output = self.rotate(text, name)
            if output == text:
                continue  # rien à décaler pour cette variante (ex. ROT5 sans chiffre)
            results.append(
                self._make_result(
                    text_output=output,
                    confidence=1.0 if mode == "encode" else 0.5,
                    parameters={"mode": mode, "variant": name},
                    metadata={"description": DESCRIPTIONS[name]},
                    result_id=f"result_{len(results) + 1}",
                )
            )
        if not results:
            return self._error_response("Aucun caractère concerné par les variantes ROT choisies.", start)
        summary = f"{len(results)} variante(s) ROT appliquée(s)" if len(results) > 1 else DESCRIPTIONS[variants[0]]
        return self._ok_response(results, summary, start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return RotCipherPlugin().execute(inputs)
