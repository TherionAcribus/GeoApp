"""Chiffre de Porta (Giovan Battista della Porta, 1563) : polyalphabétique
réciproque à 13 alphabets. Chaque lettre de clé désigne une paire (A/B, C/D…
Y/Z) ; l'alphabet de la paire n°k échange la 1re moitié de l'alphabet (A-M)
avec la 2de (N-Z) décalée de k :

    A/B : A<->N, B<->O … M<->Z
    C/D : A<->O, B<->P … L<->Z, M<->N

Chiffrer et déchiffrer sont la même opération. Une lettre n'est jamais
chiffrée par une lettre de la même moitié de l'alphabet.

Référence (practicalcryptography.com) : clé FORTIFICATION,
« defend the east wall of the castle » -> « SYNNJSCVRNRLAHUTUKUCVRYRLANY ».

Sans clé : cassage par le moteur partagé ``periodic_cracker`` (statistique
des colonnes, mots courants essayés comme clé, recherche itérée).
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List

try:
    from gc_backend.plugins.base import CipherPluginBase, parse_bool, remove_diacritics
    from gc_backend.plugins.code_solving.periodic_cracker import (
        DEFAULT_MAX_KEY_LENGTH,
        PORTA,
        CrackReport,
        crack_periodic,
        resolve_languages,
    )
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, parse_bool, remove_diacritics
    from gc_backend.plugins.code_solving.periodic_cracker import (
        DEFAULT_MAX_KEY_LENGTH,
        PORTA,
        CrackReport,
        crack_periodic,
        resolve_languages,
    )

CRACK_MAX_RESULTS = 10


def porta(text: str, key: str) -> str:
    """Chiffre ou déchiffre (réciproque) ; casse et ponctuation conservées."""
    values = PORTA.key_from_text(remove_diacritics(key))
    if not values:
        raise ValueError("La clé doit contenir au moins une lettre A-Z.")
    out: List[str] = []
    index = 0
    for ch in remove_diacritics(text):
        upper = ch.upper()
        if len(upper) == 1 and "A" <= upper <= "Z":
            letter = chr(65 + PORTA.tables[values[index % len(values)]][ord(upper) - 65])
            out.append(letter.lower() if ch.islower() else letter)
            index += 1
        else:
            out.append(ch)
    return "".join(out)


def split_keys(raw: Any) -> List[str]:
    if not raw:
        return []
    items = raw if isinstance(raw, list) else re.split(r"[;,\n\r]+", str(raw))
    return [str(item).strip() for item in items if str(item).strip()]


class PortaCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "porta_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        if mode not in {"decode", "encode", "crack"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)
        key = str(inputs.get("key") or "").strip()
        context = inputs.get("context") if isinstance(inputs.get("context"), dict) else {}

        if mode == "crack" or (mode == "decode" and not PORTA.key_from_text(remove_diacritics(key))):
            try:
                return self._crack(text, inputs, context, start)
            except ValueError as exc:
                return self._error_response(str(exc), start)
        try:
            output = porta(text, key)
        except ValueError as exc:
            return self._error_response(str(exc), start)
        confidence = 1.0 if mode == "encode" else self._score_full(output, context=context, default=0.5)
        result = self._make_result(output, confidence, {"mode": mode, "key": key.upper()}, {"key_pairs": self._pairs(key)})
        return self._ok_response([result], "Chiffrement Porta" if mode == "encode" else "Déchiffrement Porta", start)

    @staticmethod
    def _pairs(key: str) -> str:
        """Paires désignées par la clé (« F » -> « EF ») : deux clés aux mêmes paires sont équivalentes."""
        return " ".join("AB CD EF GH IJ KL MN OP QR ST UV WX YZ".split()[v] for v in PORTA.key_from_text(remove_diacritics(key)))

    def crack(self, text: str, **options: Any) -> CrackReport:
        return crack_periodic(remove_diacritics(text), PORTA, lambda key: porta(text, key), **options)

    def _crack(self, text: str, inputs: Dict[str, Any], context: Dict[str, Any], start: float) -> Dict[str, Any]:
        try:
            max_key_length = int(inputs.get("max_key_length") or DEFAULT_MAX_KEY_LENGTH)
        except (TypeError, ValueError):
            max_key_length = DEFAULT_MAX_KEY_LENGTH
        seed = inputs.get("seed")
        report = self.crack(
            text,
            languages=resolve_languages(inputs.get("language")),
            max_key_length=max(1, min(40, max_key_length)),
            use_dictionary=parse_bool(inputs.get("use_dictionary", True), default=True),
            extra_keys=split_keys(inputs.get("candidate_keys")),
            seed=int(seed) if seed not in (None, "") else None,
        )
        results = []
        for position, candidate in enumerate(report.candidates[:CRACK_MAX_RESULTS], 1):
            metadata = report.metadata(candidate)
            metadata["key_pairs"] = self._pairs(candidate.key)
            results.append(
                self._make_result(
                    candidate.text,
                    self._score_full(candidate.text, context=context, default=candidate.fitness),
                    {"mode": "decode", "key": candidate.key, "language": candidate.lang},
                    metadata,
                    result_id=f"result_{position}",
                )
            )
        if not results:
            return self._error_response("Aucune clé trouvée", start)
        best = report.candidates[0]
        return self._ok_response(results, f"Clé la plus probable : {best.key} ({best.lang}, {best.method})", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return PortaCipherPlugin().execute(inputs)
