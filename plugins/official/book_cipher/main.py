"""Chiffre de livre (chiffre bibliographique) : des références numériques
désignent des mots ou des lettres d'un texte source — souvent la description
de la géocache elle-même.

Références (``codes``) : groupes de nombres séparés par des espaces, virgules,
points-virgules ou retours à la ligne ; dans un groupe, les nombres sont
séparés par ``-``, ``.``, ``:`` ou ``/`` (``3-2``, ``12.4.1``).

Formats de référence :

=======================  ==================================================
``word``                 n-ième mot du texte
``letter``               n-ième lettre du texte
``line_word``            ligne, mot
``line_letter``          ligne, lettre de la ligne
``word_letter``          mot du texte, lettre du mot
``paragraph_word``       paragraphe, mot du paragraphe
``line_word_letter``     ligne, mot, lettre du mot
``paragraph_line_word``  paragraphe, ligne du paragraphe, mot
=======================  ==================================================

``auto`` déduit les formats possibles du nombre de nombres par référence et
les essaie tous. Une référence qui désigne un mot donne sa première lettre
(sortie « lettres ») ou le mot entier (sortie « mots »). Comptage à partir de
1 (option : à partir de 0). Une référence hors du texte donne ``?``.

Le texte source peut être du HTML : ses lignes et paragraphes sont
reconstruits (``code_solving/text_layout.py``).
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, parse_bool
    from gc_backend.plugins.code_solving import line_words, source_lines, source_paragraphs, word_letters
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, parse_bool
    from gc_backend.plugins.code_solving import line_words, source_lines, source_paragraphs, word_letters


# format: (libellé, nombre de nombres par référence, désigne un mot ?)
FORMATS: Dict[str, Tuple[str, int, bool]] = {
    "word": ("mot", 1, True),
    "letter": ("lettre", 1, False),
    "line_word": ("ligne-mot", 2, True),
    "line_letter": ("ligne-lettre", 2, False),
    "word_letter": ("mot-lettre", 2, False),
    "paragraph_word": ("paragraphe-mot", 2, True),
    "line_word_letter": ("ligne-mot-lettre", 3, False),
    "paragraph_line_word": ("paragraphe-ligne-mot", 3, True),
}
OUTPUTS = ("letters", "words")
_REFERENCE = re.compile(r"\d+(?:\s*[-.:/]\s*\d+)*")
MISSING = "?"
# Des mots désignés au hasard ressemblent quand même à de la langue : la sortie
# « mots » ne doit pas passer devant une vraie suite de lettres.
WORDS_OUTPUT_FACTOR = 0.8


def parse_references(codes: str) -> List[Tuple[int, ...]]:
    return [tuple(int(n) for n in re.findall(r"\d+", ref)) for ref in _REFERENCE.findall(codes)]


class Book:
    """Le texte source découpé en paragraphes, lignes, mots et lettres."""

    def __init__(self, source: str, split_apostrophes: bool = False, keep_empty_lines: bool = False) -> None:
        self.lines = [line_words(line, split_apostrophes) for line in source_lines(source, keep_empty=keep_empty_lines)]
        self.paragraphs = [
            [line_words(line, split_apostrophes) for line in paragraph] for paragraph in source_paragraphs(source)
        ]
        self.words = [w for line in self.lines for w in line]
        self.letters = "".join(word_letters(w) for w in self.words)

    @staticmethod
    def _pick(items: Sequence[Any], number: int, zero_based: bool) -> Optional[Any]:
        index = number if zero_based else number - 1
        return items[index] if 0 <= index < len(items) else None

    def resolve(self, fmt: str, ref: Tuple[int, ...], zero_based: bool) -> Optional[str]:
        """Mot ou lettre désigné par ``ref`` (None hors du texte)."""
        pick = lambda items, number: self._pick(items, number, zero_based)  # noqa: E731
        if fmt == "word":
            return pick(self.words, ref[0])
        if fmt == "letter":
            return pick(self.letters, ref[0])
        if fmt == "line_word":
            line = pick(self.lines, ref[0])
            return pick(line, ref[1]) if line is not None else None
        if fmt == "line_letter":
            line = pick(self.lines, ref[0])
            return pick("".join(word_letters(w) for w in line), ref[1]) if line is not None else None
        if fmt == "word_letter":
            word = pick(self.words, ref[0])
            return pick(word_letters(word), ref[1]) if word is not None else None
        if fmt == "paragraph_word":
            paragraph = pick(self.paragraphs, ref[0])
            return pick([w for line in paragraph for w in line], ref[1]) if paragraph is not None else None
        if fmt == "line_word_letter":
            line = pick(self.lines, ref[0])
            word = pick(line, ref[1]) if line is not None else None
            return pick(word_letters(word), ref[2]) if word is not None else None
        if fmt == "paragraph_line_word":
            paragraph = pick(self.paragraphs, ref[0])
            line = pick(paragraph, ref[1]) if paragraph is not None else None
            return pick(line, ref[2]) if line is not None else None
        raise ValueError(f"Format inconnu : {fmt}")


def decode(book: Book, fmt: str, references: List[Tuple[int, ...]], output: str, zero_based: bool) -> Tuple[str, int]:
    """(texte décodé, nombre de références hors du texte)."""
    is_word = FORMATS[fmt][2]
    pieces: List[str] = []
    missing = 0
    for ref in references:
        target = book.resolve(fmt, ref, zero_based)
        if target is None:
            missing += 1
            pieces.append(MISSING)
        elif is_word and output == "letters":
            letters = word_letters(target)
            pieces.append(letters[0] if letters else target[0])
        else:
            pieces.append(target)
    joiner = " " if is_word and output == "words" else ""
    return joiner.join(pieces), missing


class BookCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "book_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        codes = str(inputs.get("codes") or "").strip()
        source = str(inputs.get("source_text") or "")
        if not codes:
            return self._error_response("Indiquez les références (ex : 3-2 5-1 12-4).", start)
        if not source.strip():
            return self._error_response("Indiquez le texte source (le « livre »).", start)
        references = parse_references(codes)
        if not references:
            return self._error_response("Aucune référence numérique trouvée.", start)
        fmt = str(inputs.get("reference_format", "auto") or "auto").lower()
        output = str(inputs.get("output", "auto") or "auto").lower()
        if fmt != "auto" and fmt not in FORMATS:
            return self._error_response(f"Format de référence inconnu : {fmt}", start)
        if output != "auto" and output not in OUTPUTS:
            return self._error_response(f"Sortie inconnue : {output}", start)
        zero_based = parse_bool(inputs.get("zero_based", False), default=False)
        book = Book(
            source,
            split_apostrophes=parse_bool(inputs.get("split_apostrophes", False), default=False),
            keep_empty_lines=parse_bool(inputs.get("count_empty_lines", False), default=False),
        )
        if not book.words:
            return self._error_response("Le texte source ne contient aucun mot.", start)

        sizes = {len(ref) for ref in references}
        if fmt == "auto":
            if len(sizes) > 1:
                return self._error_response(
                    "Les références n'ont pas toutes le même nombre de nombres : choisissez le format.", start
                )
            size = sizes.pop()
            formats = [name for name, (_, count, _) in FORMATS.items() if count == size]
            if not formats:
                return self._error_response(f"Aucun format à {size} nombres par référence.", start)
        else:
            expected = FORMATS[fmt][1]
            if sizes != {expected}:
                return self._error_response(
                    f"Le format {FORMATS[fmt][0]} attend {expected} nombre(s) par référence.", start
                )
            formats = [fmt]

        context = inputs.get("context") or {}
        candidates = []
        for name in formats:
            outputs = [output] if output != "auto" else (["letters", "words"] if FORMATS[name][2] else ["letters"])
            for kind in outputs:
                if not FORMATS[name][2] and kind == "words":
                    kind = "letters"  # une référence à une lettre ne donne qu'une lettre
                text, missing = decode(book, name, references, kind, zero_based)
                score = self._score_full(text.replace(MISSING, ""), context=context, default=0.3)
                # Une référence hors du texte trahit en général un mauvais format.
                confidence = score * (1 - missing / len(references))
                if kind == "words":
                    confidence *= WORDS_OUTPUT_FACTOR
                candidates.append((confidence, missing, name, kind, text))
        candidates.sort(key=lambda item: (-item[1], item[0]), reverse=True)

        results = []
        for position, (confidence, missing, name, kind, text) in enumerate(candidates, 1):
            results.append(
                self._make_result(
                    text,
                    round(confidence, 4),
                    {"reference_format": name, "output": kind, "zero_based": zero_based},
                    {
                        "format_label": FORMATS[name][0],
                        "references": len(references),
                        "out_of_range": missing,
                        "lines": len(book.lines),
                        "paragraphs": len(book.paragraphs),
                        "words": len(book.words),
                    },
                    result_id=f"result_{position}",
                )
            )
        best = candidates[0]
        summary = f"Format le plus probable : {FORMATS[best[2]][0]}"
        if best[1]:
            summary += f" ({best[1]} référence(s) hors du texte)"
        return self._ok_response(results, summary, start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return BookCipherPlugin().execute(inputs)
