"""Chiffre XOR : chaque octet du message est combiné par OU exclusif avec
l'octet correspondant d'une clé répétée.

- Décoder : les octets chiffrés sont lus en hexadécimal, décimal, binaire,
  Base64 ou texte (``auto`` reconnaît le format). Avec une clé, le résultat
  est affiché en texte s'il est lisible, sinon en hexadécimal. **Sans clé**,
  les 255 clés d'un octet sont essayées et les résultats lisibles classés par
  vraisemblance linguistique.
- Encoder : le texte (UTF-8) est combiné avec la clé et rendu dans le format
  de sortie choisi.

La clé est du texte (``GEO``), de l'hexadécimal (``0x2A``, ``2A 1F``) ou des
nombres décimaux (``42``, ``42 13``) selon ``key_format``.
"""

from __future__ import annotations

import base64
import binascii
import re
import time
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase


INPUT_FORMATS = ("auto", "hex", "decimal", "binary", "base64", "text")
OUTPUT_FORMATS = ("hex", "decimal", "binary", "base64")
KEY_FORMATS = ("text", "hex", "decimal")
MIN_PRINTABLE_RATIO = 0.95
MAX_BRUTEFORCE_RESULTS = 10


def xor_bytes(data: bytes, key: bytes) -> bytes:
    if not key:
        raise ValueError("Clé vide")
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


# ----------------------------------------------------------------------
# Lecture des octets
# ----------------------------------------------------------------------
def parse_hex(text: str) -> bytes:
    cleaned = re.sub(r"0x|\\x|[\s,;:]", "", text, flags=re.IGNORECASE)
    if not cleaned or not re.fullmatch(r"[0-9A-Fa-f]+", cleaned) or len(cleaned) % 2:
        raise ValueError("Hexadécimal attendu (nombre pair de chiffres 0-9 A-F)")
    return bytes.fromhex(cleaned)


def parse_decimal(text: str) -> bytes:
    numbers = re.findall(r"\d+", text)
    if not numbers or re.search(r"[^\d\s,;:.\-]", text):
        raise ValueError("Nombres décimaux attendus")
    values = [int(n) for n in numbers]
    if any(v > 255 for v in values):
        raise ValueError("Valeur décimale supérieure à 255")
    return bytes(values)


def parse_binary(text: str) -> bytes:
    cleaned = re.sub(r"[\s,;:]", "", text)
    if not cleaned or not re.fullmatch(r"[01]+", cleaned) or len(cleaned) % 8:
        raise ValueError("Binaire attendu (groupes de 8 bits)")
    return bytes(int(cleaned[i:i + 8], 2) for i in range(0, len(cleaned), 8))


def parse_base64(text: str) -> bytes:
    cleaned = re.sub(r"\s+", "", text)
    return base64.b64decode(cleaned + "=" * (-len(cleaned) % 4), validate=True)


_PARSERS = {
    "hex": parse_hex,
    "decimal": parse_decimal,
    "binary": parse_binary,
    "base64": parse_base64,
    "text": lambda text: text.encode("utf-8"),
}


def detect_input_format(text: str) -> str:
    """Format le plus probable des octets chiffrés."""
    compact = re.sub(r"[\s,;:]", "", text)
    if compact and re.fullmatch(r"[01]+", compact) and len(compact) % 8 == 0 and len(compact) >= 8:
        return "binary"
    tokens = re.split(r"[\s,;:]+", text.strip())
    if re.search(r"0x|\\x", text, re.IGNORECASE):
        return "hex"
    if len(tokens) > 1 and all(re.fullmatch(r"\d{1,3}", t) and int(t) <= 255 for t in tokens) and any(
        len(t) != 2 for t in tokens
    ):
        return "decimal"  # groupes de 1 à 3 chiffres, pas tous de 2 : décimal plutôt qu'hexadécimal
    if compact and re.fullmatch(r"[0-9A-Fa-f]+", compact) and len(compact) % 2 == 0:
        return "hex"
    if compact and re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", compact) and len(compact) % 4 == 0 and len(compact) >= 8:
        return "base64"
    return "text"


def parse_key(raw: str, key_format: str) -> bytes:
    if key_format == "text":
        return raw.encode("utf-8")
    if key_format == "hex":
        return parse_hex(raw)
    if key_format == "decimal":
        return parse_decimal(raw)
    raise ValueError(f"Format de clé inconnu : {key_format}")


def format_bytes(data: bytes, output_format: str) -> str:
    if output_format == "hex":
        return data.hex(" ").upper()
    if output_format == "decimal":
        return " ".join(str(b) for b in data)
    if output_format == "binary":
        return " ".join(f"{b:08b}" for b in data)
    if output_format == "base64":
        return base64.b64encode(data).decode("ascii")
    raise ValueError(f"Format de sortie inconnu : {output_format}")


def readable_text(data: bytes) -> Optional[str]:
    """Texte UTF-8 (ou Latin-1) lisible, sinon None."""
    for encoding in ("utf-8", "latin-1"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if text and sum(ch.isprintable() or ch in "\n\r\t" for ch in text) / len(text) >= MIN_PRINTABLE_RATIO:
            return text
    return None


class XorCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "xor_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        key_raw = str(inputs.get("key", "") or "")
        key_format = str(inputs.get("key_format", "text") or "text").lower()
        try:
            key = parse_key(key_raw, key_format) if key_raw else b""
            if mode == "encode":
                return self._encode(text, key, inputs, start)
            if mode in {"decode", "detect"}:
                return self._decode(text, key, inputs, mode, start)
        except (ValueError, binascii.Error) as exc:
            return self._error_response(str(exc), start)
        return self._error_response(f"Mode '{mode}' non pris en charge.", start)

    def _encode(self, text: str, key: bytes, inputs: Dict[str, Any], start: float) -> Dict[str, Any]:
        if not key:
            return self._error_response("L'encodage demande une clé.", start)
        output_format = str(inputs.get("output_format", "hex") or "hex").lower()
        output = format_bytes(xor_bytes(text.encode("utf-8"), key), output_format)
        result = self._make_result(
            output, 1.0, {"mode": "encode", "key": inputs.get("key"), "output_format": output_format}, {"key_bytes": key.hex(" ")}
        )
        return self._ok_response([result], "Encodage XOR réussi", start)

    def _decode(self, text: str, key: bytes, inputs: Dict[str, Any], mode: str, start: float) -> Dict[str, Any]:
        input_format = str(inputs.get("input_format", "auto") or "auto").lower()
        if input_format not in INPUT_FORMATS:
            raise ValueError(f"Format d'entrée inconnu : {input_format}")
        detected = detect_input_format(text) if input_format == "auto" else input_format
        data = _PARSERS[detected](text)
        base_meta = {"input_format": detected, "bytes": len(data)}

        if key:
            plain = xor_bytes(data, key)
            as_text = readable_text(plain)
            metadata = {**base_meta, "key_bytes": key.hex(" "), "hex": plain.hex(" ")[:600]}
            if as_text is None:
                metadata["warning"] = "Le résultat n'est pas du texte lisible : affiché en hexadécimal."
            result = self._make_result(
                as_text if as_text is not None else plain.hex(" ").upper(),
                0.5 if as_text is not None else 0.1,
                {"mode": "decode", "key": inputs.get("key"), "input_format": detected},
                metadata,
            )
            return self._ok_response([result], f"Décodage XOR ({detected})", start)

        # Sans clé : les 255 clés d'un octet, résultats lisibles classés. Sur du
        # texte ordinaire reconnu automatiquement, ce serait du bruit (XOR 0x20
        # inverse simplement la casse) : il faut des octets ou un choix explicite.
        if detected == "text" and input_format == "auto":
            return self._error_response(
                "Texte ordinaire : sans clé, le XOR attend des octets (hexadécimal, décimal, binaire, Base64). "
                "Choisissez le format « texte » pour forcer l'essai.",
                start,
            )
        candidates: List[Tuple[float, int, str]] = []
        for value in range(1, 256):
            as_text = readable_text(xor_bytes(data, bytes([value])))
            if as_text is not None and as_text.strip():
                candidates.append((self._score_fast(as_text, default=0.3), value, as_text))
        if not candidates:
            return self._error_response(
                "Aucune clé d'un octet ne donne un texte lisible : la clé est sans doute plus longue.", start
            )
        candidates.sort(key=lambda item: item[0], reverse=True)
        limit = 1 if mode == "detect" else MAX_BRUTEFORCE_RESULTS
        results = []
        for position, (_, value, as_text) in enumerate(candidates[:limit], 1):
            results.append(
                self._make_result(
                    as_text,
                    self._score_full(as_text, context=inputs.get("context") or {}, default=0.3),
                    {"mode": "decode", "key": f"0x{value:02X}", "key_format": "hex", "input_format": detected},
                    {**base_meta, "key_decimal": value, "key_char": chr(value) if 32 < value < 127 else None},
                    result_id=f"result_{position}",
                )
            )
        best_key = results[0]["parameters"]["key"]
        return self._ok_response(
            results, f"Clé d'un octet la plus probable : {best_key} ({len(candidates)} clé(s) lisible(s))", start
        )


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return XorCipherPlugin().execute(inputs)
