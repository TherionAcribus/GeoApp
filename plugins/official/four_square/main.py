"""Chiffre Four-square (Félix Delastelle, 1902) : quatre carrés 5×5. Les
carrés en haut à gauche et en bas à droite sont l'alphabet normal ; ceux en
haut à droite (clé 1) et en bas à gauche (clé 2) sont des carrés à clé.

Chiffrer une paire (a, b) : a dans le carré en haut à gauche, b dans celui en
bas à droite ; la 1re lettre chiffrée est dans le carré en haut à droite (ligne
de a, colonne de b), la 2e dans celui en bas à gauche (ligne de b, colonne de
a). Déchiffrer est la même règle du rectangle, dans l'autre sens.

Référence (Wikipédia, Q supprimé) : clés EXAMPLE et KEYWORD,
« help me obi wan kenobi » -> « FYGMKYHOBXMFKKKIMD ».
"""

from __future__ import annotations

import time
from typing import Any, Dict, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving.digraph_text import DigraphText
    from gc_backend.plugins.code_solving.polybius_square import ALPHABET_MODES, KeyedSquare, normalize_letter
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving.digraph_text import DigraphText
    from gc_backend.plugins.code_solving.polybius_square import ALPHABET_MODES, KeyedSquare, normalize_letter


class FourSquare:
    def __init__(self, key1: str, key2: str, mode: str) -> None:
        self.plain = KeyedSquare("", mode)
        self.upper_right = KeyedSquare(key1, mode)
        self.lower_left = KeyedSquare(key2, mode)

    def encrypt_pair(self, a: str, b: str) -> Tuple[str, str]:
        ra, ca = self.plain.position[a]
        rb, cb = self.plain.position[b]
        return self.upper_right.at(ra, cb), self.lower_left.at(rb, ca)

    def decrypt_pair(self, x: str, y: str) -> Tuple[str, str]:
        rx, cx = self.upper_right.position[x]
        ry, cy = self.lower_left.position[y]
        return self.plain.at(rx, cy), self.plain.at(ry, cx)


class FourSquarePlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "four_square"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        if mode not in {"decode", "encode"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)
        key1 = str(inputs.get("key1") or "")
        key2 = str(inputs.get("key2") or "")
        if not key1.strip() or not key2.strip():
            return self._error_response("Indiquez les deux clés (carré en haut à droite et en bas à gauche).", start)
        alphabet_mode = str(inputs.get("alphabet_mode", "I=J") or "I=J")
        if alphabet_mode not in ALPHABET_MODES:
            return self._error_response(f"Alphabet inconnu : {alphabet_mode}", start)
        filler = normalize_letter(str(inputs.get("filler") or "X")[:1], alphabet_mode) or "X"

        cipher = FourSquare(key1, key2, alphabet_mode)
        source = DigraphText(text, alphabet_mode)
        if not source.letters:
            return self._error_response("Aucune lettre à traiter.", start)
        function = cipher.encrypt_pair if mode == "encode" else cipher.decrypt_pair
        output, padding = source.transform(function, filler)
        metadata: Dict[str, Any] = {
            "alphabet_mode": alphabet_mode,
            "square_upper_right": cipher.upper_right.rows(),
            "square_lower_left": cipher.lower_left.rows(),
            "padding_added": padding,
        }
        if source.dropped:
            metadata["warning"] = f"{source.dropped} lettre(s) Q retirée(s) : l'alphabet choisi n'a pas de Q."
        confidence = 1.0 if mode == "encode" else self._score_full(output, context=inputs.get("context") or {}, default=0.5)
        result = self._make_result(
            output, confidence, {"mode": mode, "key1": key1, "key2": key2, "alphabet_mode": alphabet_mode}, metadata
        )
        return self._ok_response([result], "Chiffrement Four-square" if mode == "encode" else "Déchiffrement Four-square", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return FourSquarePlugin().execute(inputs)
