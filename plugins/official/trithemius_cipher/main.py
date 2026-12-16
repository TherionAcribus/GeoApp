"""Chiffre de Trithémius (Polygraphia, 1508) : décalage progressif. La 1re
lettre est décalée de 0, la 2e de 1, la 3e de 2… (un Vigenère de clé
ABCDEFGHIJKLMNOPQRSTUVWXYZ).

Généralisation : décalage de départ et pas réglables (décalage de la lettre
n = départ + pas x n). Le décalage avance sur les lettres seulement, ou sur
tous les caractères (espaces et ponctuation compris), selon les outils.

Exemple : « GEOCACHE » -> « GFQFEHNL ».

Sans réglage au déchiffrement : les 26 x 25 combinaisons (départ, pas non
nul) sont essayées, avec les deux façons d'avancer, et classées sur les
quadrigrammes.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Tuple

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

MAX_RESULTS = 10
MIN_LETTERS = 6
ADVANCE_MODES = ("letters", "all")


def trithemius(text: str, start: int, step: int, encode: bool, advance: str = "letters") -> str:
    """Chiffre ou déchiffre ; casse et ponctuation conservées."""
    out: List[str] = []
    counter = 0
    sign = 1 if encode else -1
    for ch in remove_diacritics(text):
        upper = ch.upper()
        is_letter = len(upper) == 1 and "A" <= upper <= "Z"
        if is_letter:
            shift = (start + step * counter) % 26
            letter = chr(65 + (ord(upper) - 65 + sign * shift) % 26)
            out.append(letter.lower() if ch.islower() else letter)
        else:
            out.append(ch)
        if is_letter or advance == "all":
            counter += 1
    return "".join(out)


def parse_shift(raw: Any, allow_letter: bool) -> Optional[int]:
    """Nombre (signé) ou lettre (A = 0) ; None si vide. ValueError si illisible."""
    value = str(raw if raw is not None else "").strip()
    if not value or value.lower() == "auto":
        return None
    if allow_letter and len(value) == 1 and value.isalpha():
        return ord(value.upper()) - 65
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"Valeur illisible : « {value} » (un nombre{' ou une lettre' if allow_letter else ''}).") from None


class TrithemiusCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "trithemius_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        begin = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", begin)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        if mode not in {"decode", "encode"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", begin)
        advance_choice = str(inputs.get("advance_on_all", "auto") or "auto").lower()
        if advance_choice not in ("auto",) + ADVANCE_MODES:
            return self._error_response(f"Avance inconnue : {advance_choice} (auto, letters ou all).", begin)
        try:
            start = parse_shift(inputs.get("start"), allow_letter=True)
            step = parse_shift(inputs.get("step"), allow_letter=False)
        except ValueError as exc:
            return self._error_response(str(exc), begin)
        context = inputs.get("context") if isinstance(inputs.get("context"), dict) else {}

        if mode == "decode" and (start is None or step is None):
            try:
                return self._search(text, start, step, advance_choice, inputs, context, begin)
            except ValueError as exc:
                return self._error_response(str(exc), begin)
        start = 0 if start is None else start
        step = 1 if step is None else step
        advance = "letters" if advance_choice == "auto" else advance_choice
        output = trithemius(text, start, step, encode=(mode == "encode"), advance=advance)
        confidence = 1.0 if mode == "encode" else self._score_full(output, context=context, default=0.5)
        result = self._make_result(output, confidence, {"mode": mode, "start": start % 26, "step": step, "advance_on_all": advance})
        return self._ok_response([result], "Chiffrement Trithémius" if mode == "encode" else "Déchiffrement Trithémius", begin)

    def _search(self, text, start, step, advance_choice, inputs, context, begin) -> Dict[str, Any]:
        letters = sum(1 for ch in remove_diacritics(text) if "A" <= ch.upper() <= "Z")
        if letters < MIN_LETTERS:
            raise ValueError(f"Texte trop court pour essayer toutes les combinaisons ({letters} lettres, minimum {MIN_LETTERS}).")
        models = [m for m in (language_model(lang) for lang in resolve_languages(inputs.get("language"))) if m is not None]
        if not models:
            raise ValueError("Aucun modèle de langue disponible.")
        starts = range(26) if start is None else [start % 26]
        steps = [s for s in range(1, 26)] if step is None else [step]
        advances = ADVANCE_MODES if advance_choice == "auto" else (advance_choice,)
        has_gaps = any(not ("A" <= ch.upper() <= "Z") for ch in text.strip())
        if not has_gaps:
            advances = ("letters",)  # sans espace ni ponctuation, les deux façons sont identiques

        scored: Dict[str, Tuple[float, str, Dict[str, Any]]] = {}
        for advance in advances:
            for s in starts:
                for p in steps:
                    output = trithemius(text, s, p, encode=False, advance=advance)
                    values = [ord(ch) - 65 for ch in output.upper() if "A" <= ch <= "Z"]
                    value, lang = max((m.quadgram_mean(values), m.lang) for m in models)
                    if output not in scored or value > scored[output][0]:
                        scored[output] = (value, lang, {"start": s, "step": p if p <= 13 else p - 26, "advance_on_all": advance})
        ranked = sorted(scored.items(), key=lambda item: item[1][0], reverse=True)[:MAX_RESULTS]
        results = []
        ceiling = 1.0
        for position, (output, (value, lang, params)) in enumerate(ranked, 1):
            metadata = {
                "language": lang,
                "quadgram_mean_logp": round(value, 3),
                "combinations_tried": len(starts) * len(steps) * len(advances),
                "shift_of_letter_n": f"{params['start']} + {params['step']} x n",
            }
            if letters < 20:
                metadata["warnings"] = ["Texte court : plusieurs réglages restent plausibles, comparez les propositions."]
            # Classement sur l'objectif du balayage (le score complet départage mal des
            # quasi-ex aequo de texte court) : la confiance ne remonte jamais.
            ceiling = min(ceiling, self._score_full(output, context=context, default=fitness_from_logp(value)))
            results.append(
                self._make_result(
                    output,
                    ceiling,
                    {"mode": "decode", **params},
                    metadata,
                    result_id=f"result_{position}",
                )
            )
        best = ranked[0][1][2]
        summary = f"Réglage le plus probable : départ {best['start']}, pas {best['step']}"
        return self._ok_response(results, summary, begin)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return TrithemiusCipherPlugin().execute(inputs)
