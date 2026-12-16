"""Chiffre autoclave (Autokey, Blaise de Vigenère, 1586) : la clé est une
amorce (« QUEENLY »), suivie du texte clair lui-même. La i-ème lettre est
chiffrée avec la lettre ``i`` de cette clé courante, sur le tableau de
Vigenère (C = P + K), de Beaufort (C = K - P) ou de Beaufort allemand
(C = P - K).

Variante : la suite de la clé est le texte chiffré (autoclave sur le
chiffré) ; elle est bien plus faible, l'amorce ne protège que ses L
premières lettres.

Référence (Wikipédia) : amorce QUEENLY, « attack at dawn » -> « QNXEPVYTWTWP ».

Sans amorce : cassage par le moteur partagé ``periodic_cracker`` — chaque
colonne (lettres i, i+L, i+2L…) découle en chaîne d'une seule lettre de
l'amorce, ce qui ramène le problème à celui d'un Vigenère.
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List

try:
    from gc_backend.plugins.base import CipherPluginBase, parse_bool, remove_diacritics
    from gc_backend.plugins.code_solving.periodic_cracker import (
        BEAUFORT,
        BEAUFORT_GERMAN,
        DEFAULT_BUDGET_SECONDS,
        DEFAULT_MAX_KEY_LENGTH,
        VIGENERE,
        CrackReport,
        PeriodicCipher,
        autokey_cipher,
        crack_periodic,
        resolve_languages,
    )
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, parse_bool, remove_diacritics
    from gc_backend.plugins.code_solving.periodic_cracker import (
        BEAUFORT,
        BEAUFORT_GERMAN,
        DEFAULT_BUDGET_SECONDS,
        DEFAULT_MAX_KEY_LENGTH,
        VIGENERE,
        CrackReport,
        PeriodicCipher,
        autokey_cipher,
        crack_periodic,
        resolve_languages,
    )

CRACK_MAX_RESULTS = 10
# Autoclave sur le clair : déchiffrement en chaîne plus lent qu'un Vigenère, budget doublé.
CRACK_BUDGET_SECONDS = 8.0
VARIANTS = {"vigenere": VIGENERE, "beaufort": BEAUFORT, "beaufort_german": BEAUFORT_GERMAN}
FORMULAS = {"vigenere": "C = P + K", "beaufort": "C = K - P", "beaufort_german": "C = P - K"}
SOURCES = ("plaintext", "ciphertext")


def autokey(text: str, primer: str, variant: str = "vigenere", source: str = "plaintext", encode: bool = False) -> str:
    """Chiffre ou déchiffre ; casse et ponctuation conservées."""
    base = VARIANTS[variant]
    key = [ord(ch) - 65 for ch in remove_diacritics(primer).upper() if "A" <= ch <= "Z"]
    if not key:
        raise ValueError("L'amorce doit contenir au moins une lettre A-Z.")
    plain: List[int] = []
    cipher: List[int] = []
    out: List[str] = []
    for ch in remove_diacritics(text):
        upper = ch.upper()
        if not (len(upper) == 1 and "A" <= upper <= "Z"):
            out.append(ch)
            continue
        i = len(plain)
        running = plain if source == "plaintext" else cipher
        k = key[i] if i < len(key) else running[i - len(key)]
        value = ord(upper) - 65
        # Déchiffrer : P = ts*C + ks*K ; chiffrer : C = ts*(P - ks*K) (ts = ±1).
        if encode:
            p, c = value, (base.text_sign * (value - base.key_sign * k)) % 26
        else:
            c, p = value, (base.text_sign * value + base.key_sign * k) % 26
        plain.append(p)
        cipher.append(c)
        letter = chr(65 + (c if encode else p))
        out.append(letter.lower() if ch.islower() else letter)
    return "".join(out)


def split_keys(raw: Any) -> List[str]:
    if not raw:
        return []
    items = raw if isinstance(raw, list) else re.split(r"[;,\n\r]+", str(raw))
    return [str(item).strip() for item in items if str(item).strip()]


class AutokeyCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "autokey_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        if mode not in {"decode", "encode", "crack"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)
        variant = str(inputs.get("variant", "vigenere") or "vigenere").lower()
        if variant not in VARIANTS:
            return self._error_response(f"Tableau inconnu : {variant} ({', '.join(VARIANTS)}).", start)
        source = str(inputs.get("source", "plaintext") or "plaintext").lower()
        if source not in SOURCES:
            return self._error_response(f"Suite de clé inconnue : {source} (plaintext ou ciphertext).", start)
        primer = str(inputs.get("key") or "").strip()
        context = inputs.get("context") if isinstance(inputs.get("context"), dict) else {}
        parameters = {"variant": variant, "source": source}

        if mode == "crack" or (mode == "decode" and not any("A" <= ch <= "Z" for ch in remove_diacritics(primer).upper())):
            try:
                return self._crack(text, inputs, variant, source, context, start)
            except ValueError as exc:
                return self._error_response(str(exc), start)
        try:
            output = autokey(text, primer, variant, source, encode=(mode == "encode"))
        except ValueError as exc:
            return self._error_response(str(exc), start)
        confidence = 1.0 if mode == "encode" else self._score_full(output, context=context, default=0.5)
        result = self._make_result(
            output, confidence, {"mode": mode, "key": primer.upper(), **parameters}, {"formula": FORMULAS[variant]}
        )
        return self._ok_response([result], "Chiffrement autoclave" if mode == "encode" else "Déchiffrement autoclave", start)

    def crack(self, text: str, variant: str = "vigenere", source: str = "plaintext", **options: Any) -> CrackReport:
        # Sur le chiffré, la suite du texte ne dépend pas de l'amorce : le budget normal suffit.
        options.setdefault("budget", CRACK_BUDGET_SECONDS if source == "plaintext" else DEFAULT_BUDGET_SECONDS)
        cipher: PeriodicCipher = autokey_cipher(VARIANTS[variant], source)
        return crack_periodic(
            remove_diacritics(text), cipher, lambda key: autokey(text, key, variant, source), **options
        )

    def _crack(self, text, inputs, variant, source, context, start) -> Dict[str, Any]:
        try:
            max_key_length = int(inputs.get("max_key_length") or DEFAULT_MAX_KEY_LENGTH)
        except (TypeError, ValueError):
            max_key_length = DEFAULT_MAX_KEY_LENGTH
        seed = inputs.get("seed")
        report = self.crack(
            text,
            variant,
            source,
            languages=resolve_languages(inputs.get("language")),
            max_key_length=max(1, min(40, max_key_length)),
            use_dictionary=parse_bool(inputs.get("use_dictionary", True), default=True),
            extra_keys=split_keys(inputs.get("candidate_keys")),
            seed=int(seed) if seed not in (None, "") else None,
        )
        results = []
        for position, candidate in enumerate(report.candidates[:CRACK_MAX_RESULTS], 1):
            metadata = report.metadata(candidate)
            metadata["formula"] = FORMULAS[variant]
            if source == "ciphertext":
                # Au-delà de l'amorce, la clé est le chiffré : la suite du texte est
                # sûre, mais chaque lettre d'amorce ne fixe qu'une lettre du clair.
                metadata["warnings"] = [
                    f"Autoclave sur le chiffré : seules les {len(candidate.key)} premières lettres dépendent "
                    "de l'amorce ; leur lecture reste incertaine (comparez les propositions), la suite est sûre."
                ]
            results.append(
                self._make_result(
                    candidate.text,
                    self._score_full(candidate.text, context=context, default=candidate.fitness),
                    {"mode": "decode", "key": candidate.key, "variant": variant, "source": source, "language": candidate.lang},
                    metadata,
                    result_id=f"result_{position}",
                )
            )
        if not results:
            return self._error_response("Aucune amorce trouvée", start)
        best = report.candidates[0]
        return self._ok_response(results, f"Amorce la plus probable : {best.key} ({best.lang}, {best.method})", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return AutokeyCipherPlugin().execute(inputs)
