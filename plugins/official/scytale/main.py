"""Scytale (Sparte) : une bande enroulée autour d'un bâton. Le message est écrit
le long du bâton, en lignes ; déroulée, la bande se lit colonne par colonne.
Le « diamètre » est le nombre de lettres par tour (le nombre de lignes).

Référence (Wikipédia) : 4 lettres par tour,
« I am hurt very badly help » -> « IRYYATBHMVAEHEDLURLP ».

Quand la dernière ligne est incomplète, les colonnes de droite ont une lettre
de moins (option au chiffrement : compléter avec une lettre de remplissage).

Sans diamètre au déchiffrement : tous les diamètres sont essayés, dans les
deux sens de lecture (bande lue par colonnes, ou écrite par colonnes et lue
par lignes, la convention de certains outils), et classés sur la langue.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, remove_diacritics
    from gc_backend.plugins.code_solving.periodic_cracker import resolve_languages
    from gc_backend.plugins.scoring.language_model import fitness_from_logp, language_model
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, remove_diacritics
    from gc_backend.plugins.code_solving.periodic_cracker import resolve_languages
    from gc_backend.plugins.scoring.language_model import fitness_from_logp, language_model

MIN_SYMBOLS = 6
MAX_RESULTS = 10
SEGMENT_WEIGHT = 0.2  # comme columnar_transposition : départage les quasi-ex aequo
CHARACTER_MODES = ("letters_digits", "all")
DIRECTIONS = {
    "columns": "bande lue par colonnes (Wikipédia)",
    "rows": "bande écrite par colonnes, lue par lignes",
}


def _width(n: int, turns: int) -> int:
    return max(1, -(-n // turns))


def wrap(symbols: Sequence[str], turns: int) -> List[str]:
    """Chiffre : écrit en lignes de ``ceil(n / tours)`` lettres, relit par colonnes."""
    width = _width(len(symbols), turns)
    return [ch for column in range(width) for ch in symbols[column::width]]


def unwrap(symbols: Sequence[str], turns: int) -> List[str]:
    """Déchiffre ``wrap`` : chaque colonne est un tronçon contigu du chiffré."""
    n = len(symbols)
    width = _width(n, turns)
    plain: List[str] = [""] * n
    offset = 0
    for column in range(width):
        length = len(range(column, n, width))
        plain[column::width] = symbols[offset:offset + length]
        offset += length
    return plain


def split_symbols(text: str, characters: str) -> List[str]:
    normalized = remove_diacritics(text)
    if characters == "all":
        return [ch for ch in normalized if ch not in "\r\n"]
    return [ch for ch in normalized if ch.isalnum()]


def _int(raw: Any) -> Optional[int]:
    value = str(raw if raw is not None else "").strip()
    if not value or value.lower() == "auto":
        return None
    return int(value)


class ScytalePlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "scytale"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        if mode not in {"decode", "encode"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)
        characters = str(inputs.get("characters", "letters_digits") or "letters_digits").lower()
        if characters not in CHARACTER_MODES:
            return self._error_response(f"Choix de caractères inconnu : {characters}.", start)
        direction = str(inputs.get("direction", "columns") or "columns").lower()
        if direction not in DIRECTIONS:
            return self._error_response(f"Sens de lecture inconnu : {direction} (columns ou rows).", start)
        try:
            turns = _int(inputs.get("turns"))
        except ValueError:
            return self._error_response("Le nombre de lettres par tour doit être un nombre.", start)
        if turns is not None and turns < 1:
            return self._error_response("Le nombre de lettres par tour doit être au moins 1.", start)
        symbols = split_symbols(text, characters)
        if not symbols:
            return self._error_response("Aucun caractère à transposer.", start)
        context = inputs.get("context") if isinstance(inputs.get("context"), dict) else {}

        if turns is None:
            if mode == "encode":
                return self._error_response("Indiquez le nombre de lettres par tour pour chiffrer.", start)
            return self._search(symbols, inputs, context, start)

        padding = 0
        if mode == "encode":
            filler = [ch for ch in remove_diacritics(str(inputs.get("filler") or "")) if not ch.isspace()]
            symbols = list(symbols)
            if filler and len(symbols) % turns:
                padding = turns * _width(len(symbols), turns) - len(symbols)
                symbols += [filler[i % len(filler)] for i in range(padding)]
            output = wrap(symbols, turns) if direction == "columns" else unwrap(symbols, turns)
        else:
            output = unwrap(symbols, turns) if direction == "columns" else wrap(symbols, turns)
        result_text = "".join(output)
        confidence = 1.0 if mode == "encode" else self._score_full(result_text, context=context, default=0.5)
        metadata: Dict[str, Any] = {
            "grid": f"{turns} lignes de {_width(len(symbols), turns)} lettres",
            "direction": DIRECTIONS[direction],
        }
        if padding:
            metadata["padding_added"] = padding
        result = self._make_result(result_text, confidence, {"mode": mode, "turns": turns, "direction": direction}, metadata)
        return self._ok_response([result], "Chiffrement scytale" if mode == "encode" else "Déchiffrement scytale", start)

    def _search(self, symbols: Sequence[str], inputs: Dict[str, Any], context: Dict[str, Any], start: float) -> Dict[str, Any]:
        if len(symbols) < MIN_SYMBOLS:
            return self._error_response(
                f"Texte trop court pour essayer tous les diamètres ({len(symbols)} caractères, minimum {MIN_SYMBOLS}).", start
            )
        try:
            models = [m for m in (language_model(lang) for lang in resolve_languages(inputs.get("language"))) if m is not None]
        except ValueError as exc:
            return self._error_response(str(exc), start)
        n = len(symbols)
        scored: Dict[str, Tuple[float, float, str, int, str]] = {}
        for turns in range(2, n):
            if _width(n, turns) < 2:
                break
            for direction, function in (("columns", unwrap), ("rows", wrap)):
                output = "".join(function(symbols, turns))
                if output in scored:
                    continue
                letters = [ord(ch) - 65 for ch in output.upper() if "A" <= ch <= "Z"]
                quadgrams, model = max(((m.quadgram_mean(letters), m) for m in models), key=lambda item: item[0])
                segment = model.segment_cost("".join(chr(97 + v) for v in letters))
                scored[output] = (quadgrams - SEGMENT_WEIGHT * segment, quadgrams, model.lang, turns, direction)
        ranked = sorted(scored.items(), key=lambda item: item[1][0], reverse=True)[:MAX_RESULTS]
        results = []
        ceiling = 1.0
        for output, (_, quadgrams, lang, turns, direction) in ranked:
            # Classement sur la langue : la confiance ne remonte jamais.
            ceiling = min(ceiling, self._score_full(output, context=context, default=fitness_from_logp(quadgrams)))
            results.append(
                self._make_result(
                    output,
                    ceiling,
                    {"mode": "decode", "turns": turns, "direction": direction},
                    {
                        "grid": f"{turns} lignes de {_width(n, turns)} lettres",
                        "direction": DIRECTIONS[direction],
                        "language": lang,
                        "quadgram_mean_logp": round(quadgrams, 3),
                    },
                    result_id=f"result_{len(results) + 1}",
                )
            )
        if not results:
            return self._error_response("Aucun diamètre possible.", start)
        best = results[0]["parameters"]
        return self._ok_response(results, f"Diamètre le plus probable : {best['turns']} lettres par tour", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return ScytalePlugin().execute(inputs)
