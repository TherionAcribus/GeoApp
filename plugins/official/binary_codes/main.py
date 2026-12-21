"""Codages binaires : codes décimaux (BCD et cousins), EBCDIC, IEEE 754.

- **décimal** : chaque chiffre écrit avec 4 à 10 bits (BCD 8421, excédent-3,
  Aiken, Gray, 5421, 7421, 5311, 8 4 -2 -1, Johnson, 2 parmi 5,
  biquinaires, code de somme, 1 parmi 10). En automatique, tous les codes dont
  la largeur convient sont essayés ; ceux qui détectent les erreurs (poids
  fixe) passent devant quand tous les mots sont valides.
- **EBCDIC** : octets (hexadécimal, binaire ou décimal) lus dans une page de
  code EBCDIC (273 Allemagne/Autriche, 037 États-Unis, 500 international,
  1140 États-Unis avec €, 297 France si disponible).
- **IEEE 754** : nombre à virgule flottante <-> écriture hexadécimale ou
  binaire en demi (16 bits), simple (32 bits) ou double précision (64 bits).
"""

from __future__ import annotations

import codecs
import math
import re
import struct
import time
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

try:
    from .decimal_codes import CODES, decode as decode_decimal, encode as encode_decimal  # type: ignore[import-not-found]
except ImportError:
    from decimal_codes import CODES, decode as decode_decimal, encode as encode_decimal  # type: ignore[no-redef]

EBCDIC_PAGES = {
    "cp273": "EBCDIC 273 (Allemagne, Autriche)",
    "cp297": "EBCDIC 297 (France)",
    "cp500": "EBCDIC 500 (international)",
    "cp037": "EBCDIC 037 (États-Unis, Canada)",
    "cp1140": "EBCDIC 1140 (États-Unis, avec €)",
}
AVAILABLE_PAGES = {}
for _page, _label in EBCDIC_PAGES.items():
    try:
        codecs.lookup(_page)
        AVAILABLE_PAGES[_page] = _label
    except LookupError:
        pass

PRECISIONS = {16: (">e", "demi"), 32: (">f", "simple"), 64: (">d", "double")}
EXPONENT_BITS = {16: 5, 32: 8, 64: 11}


# ----------------------------------------------------------------------
# Octets
# ----------------------------------------------------------------------
def parse_bytes(text: str) -> bytes:
    """Hexadécimal (« C2 85 », « C285 », « 0xC2 »), octets binaires ou nombres décimaux 0-255."""
    stripped = text.strip()
    if not stripped:
        raise ValueError("Aucun octet fourni.")
    tokens = [t for t in re.split(r"[\s,;:]+", re.sub(r"0[xX]", "", stripped)) if t]
    if all(re.fullmatch(r"[01]{8}", t) for t in tokens) or re.fullmatch(r"[01]+", "".join(tokens)) and len("".join(tokens)) % 8 == 0 and len(tokens) == 1:
        bits = "".join(tokens)
        return bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))
    if all(re.fullmatch(r"[0-9A-Fa-f]{2}", t) for t in tokens) or (
        len(tokens) == 1 and re.fullmatch(r"(?:[0-9A-Fa-f]{2})+", tokens[0])
    ):
        return bytes.fromhex("".join(tokens))
    if all(re.fullmatch(r"\d{1,3}", t) and int(t) <= 255 for t in tokens):
        return bytes(int(t) for t in tokens)
    raise ValueError("Octets attendus : hexadécimal (C2 85 89), binaire (11000010) ou décimal (194 133).")


# ----------------------------------------------------------------------
# IEEE 754
# ----------------------------------------------------------------------
def split_float_bits(bits: str, width: int) -> str:
    exponent = EXPONENT_BITS[width]
    return f"{bits[0]} {bits[1:1 + exponent]} {bits[1 + exponent:]}"


def float_to_ieee(value: float, width: int) -> Tuple[str, str, bool]:
    """(hexadécimal, binaire signe|exposant|mantisse, valeur exacte ?)."""
    fmt = PRECISIONS[width][0]
    try:
        packed = struct.pack(fmt, value)
    except OverflowError:
        packed = struct.pack(fmt, math.copysign(math.inf, value))
    bits = "".join(f"{byte:08b}" for byte in packed)
    exact = struct.unpack(fmt, packed)[0] == value or (math.isnan(value) and math.isnan(struct.unpack(fmt, packed)[0]))
    return packed.hex().upper(), split_float_bits(bits, width), exact


def ieee_to_float(raw: str) -> Tuple[float, int]:
    compact = re.sub(r"[\s_]", "", raw)
    compact = re.sub(r"^0[xX]", "", compact)
    if re.fullmatch(r"[01]{16}|[01]{32}|[01]{64}", compact):
        width = len(compact)
        data = int(compact, 2).to_bytes(width // 8, "big")
    elif re.fullmatch(r"[0-9A-Fa-f]{4}|[0-9A-Fa-f]{8}|[0-9A-Fa-f]{16}", compact):
        width = len(compact) * 4
        data = bytes.fromhex(compact)
    else:
        raise ValueError(f"« {raw} » : 4, 8 ou 16 chiffres hexadécimaux, ou 16, 32 ou 64 bits attendus.")
    return struct.unpack(PRECISIONS[width][0], data)[0], width


def format_float(value: float, width: int) -> str:
    if math.isnan(value) or math.isinf(value):
        return str(value)
    digits = {16: 5, 32: 9, 64: 17}[width]
    text = f"{value:.{digits}g}"
    # forme courte qui redonne la même valeur dans cette précision
    for precision in range(1, digits + 1):
        candidate = f"{value:.{precision}g}"
        if struct.unpack(PRECISIONS[width][0], struct.pack(PRECISIONS[width][0], float(candidate)))[0] == value:
            text = candidate
            break
    return text


class BinaryCodesPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "binary_codes"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        family = str(inputs.get("family", "decimal") or "decimal").lower()
        if mode not in {"decode", "encode", "detect"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)
        encode = mode == "encode"
        try:
            if family == "decimal":
                return self._decimal(text, str(inputs.get("code", "auto") or "auto").lower(), encode, start)
            if family == "ebcdic":
                return self._ebcdic(text, str(inputs.get("codepage", "auto") or "auto").lower(), encode, start)
            if family == "ieee754":
                return self._ieee(text, str(inputs.get("precision", "auto") or "auto").lower(), encode, start)
        except ValueError as exc:
            return self._error_response(str(exc), start)
        return self._error_response(f"Famille inconnue : {family} (decimal, ebcdic, ieee754)", start)

    # ------------------------------------------------------------------
    def _decimal(self, text: str, choice: str, encode: bool, start: float) -> Dict[str, Any]:
        if choice != "auto" and choice not in CODES:
            raise ValueError(f"Code inconnu : {choice}")
        if encode:
            code = CODES["8421" if choice == "auto" else choice]
            result = self._make_result(encode_decimal(code, text), 1.0, {"mode": "encode", "code": code.key},
                                       {"description": code.label})
            return self._ok_response([result], code.label, start)
        codes = list(CODES.values()) if choice == "auto" else [CODES[choice]]
        found = []
        for rank, code in enumerate(codes):
            decoded = decode_decimal(code, text)
            if decoded is None:
                continue
            digits, invalid, alternate = decoded
            if choice == "auto" and invalid:
                continue
            words = len(digits)
            if code.error_detecting and not invalid:
                confidence = 0.9
            elif not invalid:
                confidence = 0.7 - 0.02 * rank - (0.1 if alternate else 0.0)
            else:
                confidence = max(0.1, 0.5 - invalid / max(1, words))
            notes = []
            if alternate:
                notes.append(f"{alternate} mot(s) écrits autrement que dans la table (décodés par les poids)")
            if invalid:
                notes.append(f"{invalid} mot(s) invalide(s) (?)")
            if code.note:
                notes.append(code.note)
            found.append((confidence, code, digits, notes))
        if not found:
            raise ValueError("Aucun code décimal ne lit ces bits (largeurs 4, 5, 7, 9 ou 10 bits par chiffre).")
        found.sort(key=lambda item: item[0], reverse=True)
        results = [
            self._make_result(digits, round(conf, 3), {"mode": "decode", "code": code.key},
                              {"description": code.label, "bits_per_digit": code.width, "notes": notes},
                              result_id=f"result_{i}")
            for i, (conf, code, digits, notes) in enumerate(found, 1)
        ]
        best = found[0]
        summary = f"{best[1].label} : {best[2]}"
        if len(found) > 1:
            summary += f" ({len(found)} codes possibles)"
        return self._ok_response(results, summary, start)

    def _ebcdic(self, text: str, choice: str, encode: bool, start: float) -> Dict[str, Any]:
        if choice != "auto" and choice not in AVAILABLE_PAGES:
            raise ValueError(f"Page de code indisponible : {choice} (choix : {', '.join(AVAILABLE_PAGES)})")
        pages = list(AVAILABLE_PAGES) if choice == "auto" else [choice]
        if encode:
            page = "cp273" if choice == "auto" else choice
            data = text.encode(page, errors="replace")
            result = self._make_result(data.hex(" ").upper(), 1.0, {"mode": "encode", "codepage": page},
                                       {"description": AVAILABLE_PAGES[page]})
            return self._ok_response([result], AVAILABLE_PAGES[page], start)
        data = parse_bytes(text)
        seen: Dict[str, List[str]] = {}
        for page in pages:
            seen.setdefault(data.decode(page, errors="replace"), []).append(page)
        results = []
        for index, (decoded, group) in enumerate(seen.items(), 1):
            printable = sum(1 for c in decoded if c.isprintable() and c != "�") / max(1, len(decoded))
            confidence = round(0.4 + 0.5 * printable * (0.6 + 0.4 * self._score_fast(decoded, 0.5)), 3)
            results.append(self._make_result(
                decoded, confidence, {"mode": "decode", "codepage": group[0]},
                {"description": " = ".join(AVAILABLE_PAGES[p] for p in group), "bytes": len(data)},
                result_id=f"result_{index}",
            ))
        results.sort(key=lambda r: r["confidence"], reverse=True)
        return self._ok_response(results, f"EBCDIC ({len(data)} octets) : {results[0]['text_output'][:80]}", start)

    def _ieee(self, text: str, choice: str, encode: bool, start: float) -> Dict[str, Any]:
        if choice != "auto" and choice not in {"16", "32", "64"}:
            raise ValueError("Précision : auto, 16, 32 ou 64")
        if encode:
            numbers = [t.replace(",", ".") for t in re.split(r"[\s;]+", text.strip()) if t]
            widths = (64, 32, 16) if choice == "auto" else (int(choice),)
            results = []
            for width in widths:
                hexes, bins, inexact = [], [], []
                for token in numbers:
                    try:
                        value = float(token)
                    except ValueError:
                        raise ValueError(f"Nombre illisible : {token}") from None
                    hexa, binary, exact = float_to_ieee(value, width)
                    hexes.append(hexa)
                    bins.append(binary)
                    if not exact:
                        inexact.append(token)
                metadata = {"description": f"IEEE 754 {PRECISIONS[width][1]} précision ({width} bits)",
                            "binary": bins}
                if inexact:
                    metadata["notes"] = [f"Arrondi en {width} bits : {', '.join(inexact)}"]
                results.append(self._make_result(" ".join(hexes), 1.0, {"mode": "encode", "precision": width},
                                                 metadata, result_id=f"result_{len(results) + 1}"))
            return self._ok_response(results, f"IEEE 754 : {results[0]['text_output']}", start)
        chunks = [c for c in re.split(r"[;,\n]+|\s{2,}", text.strip()) if c.strip()]
        if len(chunks) == 1:  # « 40490FDB 400921FB54442D11 » : un nombre par mot s'ils ont une longueur valide
            words = text.split()
            if len(words) > 1 and all(len(re.sub(r"^0[xX]", "", w)) in (4, 8, 16) for w in words):
                chunks = words
        values = []
        for chunk in chunks:
            value, width = ieee_to_float(chunk)
            if choice != "auto" and int(choice) != width:
                raise ValueError(f"« {chunk} » fait {width} bits, pas {choice}.")
            values.append((format_float(value, width), width, chunk.strip()))
        output = " ".join(v for v, _, _ in values)
        result = self._make_result(output, 0.95, {"mode": "decode", "precision": "/".join(sorted({str(w) for _, w, _ in values}))},
                                   {"description": "IEEE 754", "values": [
                                       {"input": raw, "bits": width, "value": value} for value, width, raw in values]})
        return self._ok_response([result], f"IEEE 754 : {output[:80]}", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return BinaryCodesPlugin().execute(inputs)
