"""Lettres cachées dans un texte : acrostiches et extractions régulières.

Méthodes :

- ``first_letter_word`` / ``last_letter_word`` / ``nth_letter_word`` :
  première, dernière ou n-ième lettre de chaque mot (``n`` négatif : depuis la
  fin du mot) ;
- ``first_letter_line`` (acrostiche) / ``last_letter_line`` (téléstiche) /
  ``first_word_line`` : sur chaque ligne non vide ;
- ``staircase`` : 1re lettre du 1er mot, 2e du 2e, 3e du 3e… ;
- ``every_nth_letter`` : une lettre sur ``n`` à partir de ``offset`` ;
- ``uppercase`` : les majuscules qui ne commencent pas une phrase ;
- ``word_lengths`` : longueur de chaque mot, en chiffres (10 lettres = 0) —
  fréquent pour cacher des coordonnées ;
- ``bold`` / ``italic`` / ``underline`` / ``colored`` : les passages mis en
  valeur, quand le texte est du HTML (description d'une géocache) ;
- ``auto`` : toutes les méthodes applicables, classées par vraisemblance.

Le texte peut être du HTML : les lignes sont reconstruites à partir des
``<br>`` et des ``<p>`` (``code_solving/text_layout.py``).
"""

from __future__ import annotations

import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, parse_bool
    from gc_backend.plugins.code_solving import html_emphasis, line_words, source_lines, word_letters
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, parse_bool
    from gc_backend.plugins.code_solving import html_emphasis, line_words, source_lines, word_letters


LABELS = {
    "first_letter_word": "Première lettre de chaque mot",
    "last_letter_word": "Dernière lettre de chaque mot",
    "nth_letter_word": "N-ième lettre de chaque mot",
    "first_letter_line": "Première lettre de chaque ligne (acrostiche)",
    "last_letter_line": "Dernière lettre de chaque ligne (téléstiche)",
    "first_word_line": "Premier mot de chaque ligne",
    "staircase": "En escalier (1re lettre du 1er mot, 2e du 2e…)",
    "every_nth_letter": "Une lettre sur N",
    "uppercase": "Majuscules hors début de phrase",
    "word_lengths": "Longueur de chaque mot (10 lettres = 0)",
    "bold": "Passages en gras",
    "italic": "Passages en italique",
    "underline": "Passages soulignés",
    "colored": "Passages en couleur",
}
EMPHASIS_METHODS = ("bold", "italic", "underline", "colored")
AUTO_NTH = (2, 3)  # n-ième lettre de chaque mot essayée en auto
AUTO_EVERY = (2, 3, 4, 5)  # une lettre sur n essayée en auto (à partir de la 1re)
MAX_AUTO_RESULTS = 12
MIN_AUTO_OUTPUT = 3  # en dessous, une extraction automatique n'apprend rien
# Des mots recopiés du texte ressemblent toujours à de la langue : en auto, ils
# ne doivent pas passer devant une vraie suite de lettres cachées.
COPIED_WORDS_FACTOR = 0.8
COPIED_WORDS_METHODS = {"first_word_line"}


class _Source:
    def __init__(self, text: str, min_word_length: int, split_apostrophes: bool) -> None:
        self.raw = text
        self.lines = source_lines(text)
        self.line_words = [
            [w for w in line_words(line, split_apostrophes) if len(word_letters(w)) >= min_word_length]
            for line in self.lines
        ]
        self.words = [w for words in self.line_words for w in words]
        self.letters = "".join(word_letters(w) for w in self.words)


def _nth(word: str, n: int) -> str:
    letters = word_letters(word)
    index = n - 1 if n > 0 else n
    return letters[index] if -len(letters) <= index < len(letters) else ""


def _uppercase_inside(text: str) -> str:
    """Majuscules sauf celle qui ouvre une phrase (début de texte ou après . ! ? :)."""
    out = []
    sentence_start = True
    for ch in text:
        if ch.isalpha():
            if ch.isupper() and not sentence_start:
                out.append(ch)
            sentence_start = False
        elif ch in ".!?:\n":
            sentence_start = True
    return "".join(out)


def extract(source: _Source, method: str, n: int = 2, offset: int = 1, ten_as_zero: bool = True) -> str:
    if method == "first_letter_word":
        return "".join(_nth(w, 1) for w in source.words)
    if method == "last_letter_word":
        return "".join(_nth(w, -1) for w in source.words)
    if method == "nth_letter_word":
        if n == 0:
            raise ValueError("N vaut au moins 1 (ou une valeur négative pour compter depuis la fin)")
        return "".join(_nth(w, n) for w in source.words)
    if method == "first_letter_line":
        return "".join(_nth(words[0], 1) for words in source.line_words if words)
    if method == "last_letter_line":
        return "".join(_nth(words[-1], -1) for words in source.line_words if words)
    if method == "first_word_line":
        return " ".join(words[0] for words in source.line_words if words)
    if method == "staircase":
        return "".join(_nth(w, i) for i, w in enumerate(source.words, 1))
    if method == "every_nth_letter":
        if n < 1 or offset < 1:
            raise ValueError("N et le départ doivent valoir au moins 1")
        return source.letters[offset - 1::n]
    if method == "uppercase":
        return _uppercase_inside("\n".join(source.lines))
    if method == "word_lengths":
        lengths = [len(word_letters(w)) for w in source.words]
        if ten_as_zero:
            return "".join(str(length % 10) for length in lengths)
        return " ".join(str(length) for length in lengths)
    if method in EMPHASIS_METHODS:
        return html_emphasis(source.raw).get(method, "")
    raise ValueError(f"Méthode inconnue : {method}")


class LetterExtractionPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "letter_extraction"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        if mode not in {"decode", "detect"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)
        method = str(inputs.get("method", "auto") or "auto").lower()
        if method != "auto" and method not in LABELS:
            return self._error_response(f"Méthode inconnue : {method}", start)
        try:
            n = self._int(inputs.get("n"), 2)
            offset = self._int(inputs.get("offset"), 1)
            min_word_length = max(1, self._int(inputs.get("min_word_length"), 1))
        except (TypeError, ValueError):
            return self._error_response("N, le départ et la longueur minimale doivent être des nombres.", start)
        ten_as_zero = parse_bool(inputs.get("ten_as_zero", True), default=True)
        source = _Source(text, min_word_length, parse_bool(inputs.get("split_apostrophes", False), default=False))
        if not source.words:
            return self._error_response("Aucun mot dans le texte.", start)
        context = inputs.get("context") or {}

        if method != "auto":
            try:
                output = extract(source, method, n, offset, ten_as_zero)
            except ValueError as exc:
                return self._error_response(str(exc), start)
            if not output:
                return self._error_response(f"{LABELS[method]} : rien à extraire.", start)
            result = self._make_result(
                output,
                self._score_full(output, context=context, default=0.5),
                {"mode": "decode", "method": method, "n": n, "offset": offset},
                self._metadata(source, method),
            )
            return self._ok_response([result], LABELS[method], start)

        # Auto : toutes les méthodes applicables, classées par vraisemblance.
        plans: List[Tuple[str, Dict[str, int]]] = [
            ("first_letter_word", {}), ("last_letter_word", {}),
            *[("nth_letter_word", {"n": k}) for k in AUTO_NTH],
            ("staircase", {}),
            *[("every_nth_letter", {"n": k, "offset": 1}) for k in AUTO_EVERY],
            ("word_lengths", {}),
            *[(m, {}) for m in EMPHASIS_METHODS],
        ]
        if len(source.lines) >= 3:
            plans[2:2] = [("first_letter_line", {}), ("last_letter_line", {}), ("first_word_line", {})]
        if not "\n".join(source.lines).isupper():
            plans.append(("uppercase", {}))
        seen: Dict[str, bool] = {}
        scored = []
        for name, params in plans:
            output = extract(source, name, params.get("n", 2), params.get("offset", 1), ten_as_zero)
            if len(output.replace(" ", "")) < MIN_AUTO_OUTPUT or output in seen:
                continue
            seen[output] = True
            score = self._score_full(output, context=context, default=0.1)
            if name in COPIED_WORDS_METHODS:
                score *= COPIED_WORDS_FACTOR
            scored.append((score, name, params, output))
        if not scored:
            return self._error_response("Aucune extraction ne donne au moins 3 caractères.", start)
        scored.sort(key=lambda item: item[0], reverse=True)
        limit = 1 if mode == "detect" else MAX_AUTO_RESULTS
        results = []
        for position, (score, name, params, output) in enumerate(scored[:limit], 1):
            label = LABELS[name] + (f" (N = {params['n']})" if "n" in params else "")
            results.append(
                self._make_result(
                    output,
                    score,
                    {"mode": "decode", "method": name, **params},
                    {**self._metadata(source, name), "label": label},
                    result_id=f"result_{position}",
                )
            )
        return self._ok_response(results, f"{len(results)} extraction(s), la plus probable : {results[0]['metadata']['label']}", start)

    @staticmethod
    def _int(value: Any, default: int) -> int:
        """Entier saisi ; ``default`` seulement si le champ est vide (0 reste 0)."""
        return default if value is None or str(value).strip() == "" else int(value)

    @staticmethod
    def _metadata(source: _Source, method: str) -> Dict[str, Any]:
        return {"label": LABELS[method], "words": len(source.words), "lines": len(source.lines), "letters": len(source.letters)}


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return LetterExtractionPlugin().execute(inputs)
