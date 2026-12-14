"""Plugin Gronsfeld Cipher pour MysterAI.

Le chiffre de Gronsfeld est une variante de Vigenère utilisant une clé numérique.
Chaque lettre est décalée selon le chiffre correspondant (0-9) de la clé.

Sans clé (``decode`` sans clé, ou mode ``crack``), le texte est cassé avec le
moteur partagé ``gc_backend/plugins/code_solving/periodic_cracker.py`` :
analyse statistique par longueur de clé et essai exhaustif des clés de 1 à 4
chiffres (années, codes…).
"""

from __future__ import annotations

import re
import string
import time
from typing import Any, Dict, List

try:
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving.periodic_cracker import (
        DEFAULT_MAX_KEY_LENGTH,
        GRONSFELD,
        crack_periodic,
        resolve_languages,
    )
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving.periodic_cracker import (
        DEFAULT_MAX_KEY_LENGTH,
        GRONSFELD,
        crack_periodic,
        resolve_languages,
    )

CRACK_MAX_RESULTS = 10


class GronsfeldCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "gronsfeld_cipher"
        self.version = "1.1.0"
        self._alphabet = string.ascii_uppercase

    @staticmethod
    def _clean_key(key: str) -> str:
        return "".join(c for c in key if c.isdigit())

    def _key_digits(self, key: str) -> List[int]:
        cleaned = self._clean_key(key)
        if not cleaned:
            raise ValueError("La clé doit contenir au moins un chiffre (0-9)")
        return [int(c) for c in cleaned]

    def _validate_text_strict(self, text: str) -> None:
        for ch in text:
            if ch.upper() in self._alphabet:
                continue
            if ch in " \t\r\n.:;,_-'\"!?":
                continue
            raise ValueError(f"Caractère non autorisé en mode strict: {repr(ch)}")

    def encode(self, text: str, key: str, strict: str = "smooth") -> str:
        if strict == "strict":
            self._validate_text_strict(text)

        digits = self._key_digits(key)
        out: List[str] = []
        key_index = 0

        for ch in text:
            up = ch.upper()
            if up in self._alphabet:
                shift = digits[key_index % len(digits)]
                pos = ord(up) - ord("A")
                out.append(chr((pos + shift) % 26 + ord("A")))
                key_index += 1
            else:
                out.append(ch)

        return "".join(out)

    def decode(self, text: str, key: str, strict: str = "smooth") -> str:
        if strict == "strict":
            self._validate_text_strict(text)

        digits = self._key_digits(key)
        out: List[str] = []
        key_index = 0

        for ch in text:
            up = ch.upper()
            if up in self._alphabet:
                shift = digits[key_index % len(digits)]
                pos = ord(up) - ord("A")
                out.append(chr((pos - shift) % 26 + ord("A")))
                key_index += 1
            else:
                out.append(ch)

        return "".join(out)

    def crack(self, text: str, **options: Any):
        """Cassage sans clé (voir ``crack_periodic`` pour les options) ; renvoie un CrackReport."""
        return crack_periodic(text, GRONSFELD, lambda key: self.decode(text, key), **options)

    def _crack_response(self, text: str, inputs: Dict[str, Any], start_time: float) -> Dict[str, Any]:
        try:
            max_key_length = int(inputs.get("max_key_length") or DEFAULT_MAX_KEY_LENGTH)
        except (TypeError, ValueError):
            max_key_length = DEFAULT_MAX_KEY_LENGTH
        seed = inputs.get("seed")
        candidate_keys = [k for k in re.split(r"[;,\s]+", str(inputs.get("candidate_keys") or "")) if k]
        report = self.crack(
            text,
            languages=resolve_languages(inputs.get("language")),
            max_key_length=max(1, min(40, max_key_length)),
            extra_keys=candidate_keys,
            seed=int(seed) if seed not in (None, "") else None,
        )
        context = inputs.get("context", {})
        context = context if isinstance(context, dict) else {}
        limit = min(CRACK_MAX_RESULTS, max(1, int(inputs.get("max_results", 10) or 10)))
        results: List[Dict[str, Any]] = []
        for position, candidate in enumerate(report.candidates[:limit], 1):
            results.append(
                {
                    "id": f"result_{position}",
                    "text_output": candidate.text,
                    "confidence": self._score_full(candidate.text, context=context, default=candidate.fitness),
                    "parameters": {"mode": "decode", "key": candidate.key, "language": candidate.lang},
                    "metadata": report.metadata(candidate),
                }
            )
        best = report.candidates[0] if report.candidates else None
        return {
            "status": "ok" if results else "error",
            "summary": (
                f"Clé la plus probable : {best.key} ({best.lang}, {best.method})" if best else "Aucune clé trouvée"
            ),
            "results": results,
            "plugin_info": self._get_plugin_info(start_time),
        }

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start_time = time.time()

        mode = str(inputs.get("mode", "decode")).lower()
        text = inputs.get("text", "")
        key = inputs.get("key", "")
        strict = str(inputs.get("strict", "smooth")).lower()

        if not isinstance(text, str) or text == "":
            return self._error_response("Aucun texte fourni", start_time)
        if strict not in {"strict", "smooth"}:
            return self._error_response(f"Mode strict invalide: {strict}", start_time)
        if mode == "crack" or (mode == "decode" and not self._clean_key(str(key or ""))):
            try:
                if strict == "strict":
                    self._validate_text_strict(text)
                return self._crack_response(text, inputs, start_time)
            except ValueError as exc:
                return self._error_response(str(exc), start_time)
        if not isinstance(key, str) or key == "":
            return self._error_response("Aucune clé fournie", start_time)

        try:
            if mode == "encode":
                output = self.encode(text, key, strict=strict)
                confidence = 1.0
                summary = "Encodage Gronsfeld réussi"
            elif mode == "decode":
                output = self.decode(text, key, strict=strict)
                confidence = 0.5
                summary = "Décodage Gronsfeld réussi"
            else:
                return self._error_response(f"Mode inconnu: {mode}", start_time)

            return {
                "status": "ok",
                "summary": summary,
                "results": [
                    {
                        "id": "result_1",
                        "text_output": output,
                        "confidence": confidence,
                        "parameters": {"mode": mode, "key": key, "strict": strict},
                        "metadata": {"processed_chars": len(text)},
                    }
                ],
                "plugin_info": self._get_plugin_info(start_time),
            }

        except Exception as e:
            return self._error_response(str(e), start_time)

def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return GronsfeldCipherPlugin().execute(inputs)
