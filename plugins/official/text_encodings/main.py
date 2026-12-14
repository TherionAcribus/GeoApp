"""Encodages de texte : Base32, Base58, Base64, Ascii85, Base85, Z85, basE91,
encodage URL, entités HTML, points de code Unicode, quoted-printable et
uuencode.

En décodage, le format ``auto`` essaie tous les formats dont la syntaxe
correspond au texte et ne garde que les résultats lisibles (UTF-8 valide,
caractères imprimables). Un format choisi explicitement renvoie toujours son
résultat, en hexadécimal s'il n'est pas du texte.

Références : bibliothèque standard Python (``base64``, ``binascii``,
``quopri``, ``html``, ``urllib.parse``) ; Base58 alphabet Bitcoin ; Z85 selon
la spécification ZeroMQ (RFC 32/Z85) ; basE91 selon l'implémentation de
Joachim Henke.
"""

from __future__ import annotations

import base64
import binascii
import html
import quopri
import re
import time
import urllib.parse
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase


# ----------------------------------------------------------------------
# Base58 (alphabet Bitcoin)
# ----------------------------------------------------------------------
B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58_INDEX = {ch: i for i, ch in enumerate(B58_ALPHABET)}


def b58encode(data: bytes) -> str:
    number = int.from_bytes(data, "big")
    out = ""
    while number:
        number, remainder = divmod(number, 58)
        out = B58_ALPHABET[remainder] + out
    leading = len(data) - len(data.lstrip(b"\0"))
    return "1" * leading + out


def b58decode(text: str) -> bytes:
    text = text.strip()
    number = 0
    for ch in text:
        if ch not in _B58_INDEX:
            raise ValueError(f"Caractère hors de l'alphabet Base58 : {ch!r}")
        number = number * 58 + _B58_INDEX[ch]
    body = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    leading = len(text) - len(text.lstrip("1"))
    return b"\0" * leading + body


# ----------------------------------------------------------------------
# Z85 (ZeroMQ) : même arithmétique que le Base85 RFC 1924, autre alphabet
# ----------------------------------------------------------------------
_Z85_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ.-:+=^!/*?&<>()[]{}@%$#"
_B85_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;<=>?@^_`{|}~"
_Z85_TO_B85 = str.maketrans(_Z85_ALPHABET, _B85_ALPHABET)
_B85_TO_Z85 = str.maketrans(_B85_ALPHABET, _Z85_ALPHABET)


def z85encode(data: bytes) -> str:
    if len(data) % 4:
        raise ValueError("Z85 encode des blocs de 4 octets : longueur multiple de 4 requise")
    return base64.b85encode(data).decode("ascii").translate(_B85_TO_Z85)


def z85decode(text: str) -> bytes:
    text = re.sub(r"\s+", "", text)
    if len(text) % 5:
        raise ValueError("Z85 : longueur multiple de 5 requise")
    if any(ch not in _Z85_ALPHABET for ch in text):
        raise ValueError("Caractère hors de l'alphabet Z85")
    return base64.b85decode(text.translate(_Z85_TO_B85))


# ----------------------------------------------------------------------
# basE91 (Joachim Henke)
# ----------------------------------------------------------------------
B91_ALPHABET = (
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    "!#$%&()*+,./:;<=>?@[]^_`{|}~\""
)
_B91_INDEX = {ch: i for i, ch in enumerate(B91_ALPHABET)}


def b91encode(data: bytes) -> str:
    bits = 0
    count = 0
    out: List[str] = []
    for byte in data:
        bits |= byte << count
        count += 8
        if count > 13:
            value = bits & 8191
            if value > 88:
                bits >>= 13
                count -= 13
            else:
                value = bits & 16383
                bits >>= 14
                count -= 14
            out.append(B91_ALPHABET[value % 91] + B91_ALPHABET[value // 91])
    if count:
        out.append(B91_ALPHABET[bits % 91])
        if count > 7 or bits > 90:
            out.append(B91_ALPHABET[bits // 91])
    return "".join(out)


def b91decode(text: str) -> bytes:
    value = -1
    bits = 0
    count = 0
    out = bytearray()
    for ch in text:
        if ch.isspace():
            continue
        if ch not in _B91_INDEX:
            raise ValueError(f"Caractère hors de l'alphabet basE91 : {ch!r}")
        if value < 0:
            value = _B91_INDEX[ch]
            continue
        value += _B91_INDEX[ch] * 91
        bits |= value << count
        count += 13 if (value & 8191) > 88 else 14
        while True:
            out.append(bits & 255)
            bits >>= 8
            count -= 8
            if count <= 7:
                break
        value = -1
    if value >= 0:
        out.append((bits | value << count) & 255)
    return bytes(out)


# ----------------------------------------------------------------------
# Autres formats
# ----------------------------------------------------------------------
def _pad(text: str, block: int) -> str:
    return text + "=" * (-len(text) % block)


def b32decode(text: str) -> bytes:
    return base64.b32decode(_pad(re.sub(r"\s+", "", text).upper(), 8))


def b32hexdecode(text: str) -> bytes:
    return base64.b32hexdecode(_pad(re.sub(r"\s+", "", text).upper(), 8))


def b64decode(text: str) -> bytes:
    compact = re.sub(r"\s+", "", text)
    if "-" in compact or "_" in compact:
        return base64.urlsafe_b64decode(_pad(compact, 4))
    return base64.b64decode(_pad(compact, 4), validate=True)


def a85decode(text: str) -> bytes:
    compact = text.strip()
    adobe = compact.startswith("<~") and compact.endswith("~>")
    return base64.a85decode(compact, adobe=adobe, ignorechars=b" \t\n\r\v")


def a85encode(data: bytes) -> str:
    return base64.a85encode(data, adobe=True).decode("ascii")


def b85decode(text: str) -> bytes:
    return base64.b85decode(re.sub(r"\s+", "", text))


_UNICODE_TOKEN = re.compile(r"U\+([0-9A-Fa-f]{2,6})|\\u\{([0-9A-Fa-f]{1,6})\}|\\U([0-9A-Fa-f]{8})|\\u([0-9A-Fa-f]{4})|\\x([0-9A-Fa-f]{2})")


def unicode_decode(text: str) -> str:
    """Remplace U+0041, \\u0041, \\u{1F600}, \\U0001F600 et \\x41 par leurs caractères.

    Les espaces qui séparent seulement deux codes sont retirés (``U+0048 U+0069`` -> ``Hi``).
    """
    if not _UNICODE_TOKEN.search(text):
        raise ValueError("Aucun point de code Unicode (U+XXXX, \\uXXXX, \\xXX) trouvé")
    collapsed = re.sub(r"(?<=[0-9A-Fa-f}])[ \t,;]+(?=U\+|\\[uUx])", "", text)

    def replace(match: re.Match) -> str:
        code = next(group for group in match.groups() if group)
        return chr(int(code, 16))

    return _UNICODE_TOKEN.sub(replace, collapsed)


def unicode_encode(text: str) -> str:
    return " ".join(f"U+{ord(ch):04X}" for ch in text)


def url_decode(text: str) -> str:
    if not re.search(r"%[0-9A-Fa-f]{2}", text):
        raise ValueError("Aucune séquence %XX trouvée")
    return urllib.parse.unquote(text, errors="strict")


def html_decode(text: str) -> str:
    if not re.search(r"&(#\d+|#[xX][0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]*);", text):
        raise ValueError("Aucune entité HTML (&...;) trouvée")
    return html.unescape(text)


def html_encode(text: str) -> str:
    return "".join(f"&#{ord(ch)};" for ch in text)


def qp_decode(text: str) -> bytes:
    if not re.search(r"=[0-9A-Fa-f]{2}|=\r?\n", text):
        raise ValueError("Aucune séquence quoted-printable (=XX) trouvée")
    return quopri.decodestring(text.encode("ascii"))


def qp_encode(data: bytes) -> str:
    return quopri.encodestring(data).decode("ascii")


def uu_decode(text: str) -> bytes:
    lines = [line.rstrip("\r") for line in text.strip().splitlines()]
    if lines and lines[0].startswith("begin "):
        lines = lines[1:]
    out = bytearray()
    for line in lines:
        if line in ("end", "`", ""):
            continue
        out += binascii.a2b_uu(line)
    if not out:
        raise ValueError("Aucune ligne uuencode")
    return bytes(out)


def uu_encode(data: bytes) -> str:
    lines = ["begin 644 geoapp.txt"]
    for i in range(0, len(data), 45):
        lines.append(binascii.b2a_uu(data[i:i + 45]).decode("ascii").rstrip("\n"))
    lines += ["`", "end"]
    return "\n".join(lines)


# ----------------------------------------------------------------------
# Catalogue
# ----------------------------------------------------------------------
_TextToBytes = Callable[[str], Any]  # renvoie bytes ou str
_BytesToText = Callable[[bytes], str]

# nom: (libellé, décodeur, encodeur, motif de syntaxe pour l'auto-détection ou None)
FORMATS: Dict[str, Tuple[str, _TextToBytes, _BytesToText, Optional[re.Pattern]]] = {
    "base64": ("Base64", b64decode, lambda d: base64.b64encode(d).decode("ascii"),
               re.compile(r"^[A-Za-z0-9+/\-_\s]+={0,2}\s*$")),
    "base32": ("Base32 (RFC 4648)", b32decode, lambda d: base64.b32encode(d).decode("ascii"),
               re.compile(r"^[A-Z2-7\s]+=*\s*$")),
    "base32hex": ("Base32hex", b32hexdecode, lambda d: base64.b32hexencode(d).decode("ascii"),
                  re.compile(r"^[0-9A-V\s]+=*\s*$")),
    "base58": ("Base58 (Bitcoin)", b58decode, b58encode,
               re.compile(r"^[1-9A-HJ-NP-Za-km-z]+$")),
    "ascii85": ("Ascii85 (Adobe)", a85decode, a85encode,
                re.compile(r"^\s*(<~)?[!-uz\s]+(~>)?\s*$")),
    "base85": ("Base85 (RFC 1924)", b85decode, lambda d: base64.b85encode(d).decode("ascii"),
               re.compile(r"^[0-9A-Za-z!#$%&()*+\-;<=>?@^_`{|}~\s]+$")),
    "z85": ("Z85 (ZeroMQ)", z85decode, z85encode,
            re.compile(r"^[0-9A-Za-z.\-:+=^!/*?&<>()\[\]{}@%$#\s]+$")),
    "base91": ("basE91", b91decode, b91encode,
               re.compile(r"^[A-Za-z0-9!#$%&()*+,./:;<=>?@\[\]^_`{|}~\"\s]+$")),
    "url": ("Encodage URL (%XX)", url_decode, lambda d: urllib.parse.quote(d.decode("utf-8"), safe=""), None),
    "html": ("Entités HTML", html_decode, lambda d: html_encode(d.decode("utf-8")), None),
    "unicode": ("Points de code Unicode", unicode_decode, lambda d: unicode_encode(d.decode("utf-8")), None),
    "quoted_printable": ("Quoted-printable", qp_decode, qp_encode, None),
    "uuencode": ("uuencode", uu_decode, uu_encode, re.compile(r"^\s*begin [0-7]{3} ", re.MULTILINE)),
}
# En auto, un format dont la syntaxe est très permissive ne compte qu'un peu.
FORMAT_SPECIFICITY = {
    "url": 1.0, "html": 1.0, "unicode": 1.0, "quoted_printable": 0.9, "uuencode": 1.0,
    "base64": 0.8, "base32": 0.9, "base32hex": 0.6, "base58": 0.7, "ascii85": 0.6,
    "base85": 0.5, "z85": 0.5, "base91": 0.4,
}
MIN_AUTO_LENGTH = 4
# Formats à syntaxe permissive : presque n'importe quel mot les « respecte ».
PERMISSIVE_FORMATS = {"base58", "ascii85", "base85", "z85", "base91"}
MIN_AUTO_LENGTH_PERMISSIVE = 8
MIN_PRINTABLE_RATIO = 0.95
# En auto, le résultat doit ressembler à du texte : lettres latines (accents
# compris), chiffres, espaces et ponctuation courante.
MIN_TEXT_LIKE_RATIO = 0.85
_TEXT_LIKE = re.compile(r"[A-Za-z0-9À-ſ\s.,;:!?'\"()\[\]°/+\-*=%&#@_]")


def _as_text(decoded: Any) -> Tuple[Optional[str], bytes]:
    """(texte UTF-8 ou None, octets)."""
    if isinstance(decoded, str):
        return decoded, decoded.encode("utf-8")
    try:
        return decoded.decode("utf-8"), decoded
    except UnicodeDecodeError:
        return None, decoded


def _text_like_ratio(text: str) -> float:
    if not text:
        return 0.0
    return len(_TEXT_LIKE.findall(text)) / len(text)


def _printable_ratio(text: str) -> float:
    if not text:
        return 0.0
    good = sum(1 for ch in text if ch.isprintable() or ch in "\n\r\t")
    return good / len(text)


class TextEncodingsPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "text_encodings"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        fmt = str(inputs.get("format", "auto") or "auto").lower()
        if fmt != "auto" and fmt not in FORMATS:
            return self._error_response(f"Format inconnu : {fmt} (choix : auto, {', '.join(FORMATS)}).", start)
        if mode == "encode":
            return self._encode(text, fmt, start)
        if mode in {"decode", "detect"}:
            if fmt == "auto":
                return self._decode_auto(text, mode, start)
            return self._decode_one(text, fmt, start)
        return self._error_response(f"Mode '{mode}' non pris en charge.", start)

    def _encode(self, text: str, fmt: str, start: float) -> Dict[str, Any]:
        if fmt == "auto":
            return self._error_response("Choisissez le format d'encodage.", start)
        label, _, encoder, _ = FORMATS[fmt]
        try:
            output = encoder(text.encode("utf-8"))
        except ValueError as exc:
            return self._error_response(f"{label} : {exc}", start)
        result = self._make_result(output, 1.0, {"mode": "encode", "format": fmt}, {"format_label": label})
        return self._ok_response([result], f"Encodage {label} réussi", start)

    def _decode_one(self, text: str, fmt: str, start: float) -> Dict[str, Any]:
        label, decoder, _, _ = FORMATS[fmt]
        try:
            decoded = decoder(text)
        except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
            return self._error_response(f"Décodage {label} impossible : {exc}", start)
        as_text, raw = _as_text(decoded)
        metadata: Dict[str, Any] = {"format_label": label, "bytes": len(raw), "hex": raw.hex(" ")[:600]}
        if as_text is None or _printable_ratio(as_text) < MIN_PRINTABLE_RATIO:
            metadata["warning"] = "Le résultat n'est pas du texte lisible : affiché en hexadécimal."
            output, confidence = raw.hex(" "), 0.2
        else:
            output, confidence = as_text, 0.6
        result = self._make_result(output, confidence, {"mode": "decode", "format": fmt}, metadata)
        return self._ok_response([result], f"Décodage {label}", start)

    def _decode_auto(self, text: str, mode: str, start: float) -> Dict[str, Any]:
        stripped = text.strip()
        candidates: List[Tuple[float, str, str, Dict[str, Any]]] = []
        seen_outputs = set()
        for fmt, (label, decoder, _, syntax) in FORMATS.items():
            if syntax is not None and not syntax.search(stripped):
                continue
            compact_length = len(re.sub(r"\s+", "", stripped))
            minimum = MIN_AUTO_LENGTH_PERMISSIVE if fmt in PERMISSIVE_FORMATS else MIN_AUTO_LENGTH
            if syntax is not None and compact_length < minimum:
                continue
            try:
                decoded = decoder(stripped if syntax is not None else text)
            except Exception:  # syntaxe proche mais invalide : ce format ne s'applique pas
                continue
            as_text, raw = _as_text(decoded)
            if not as_text or as_text == text or as_text.strip() == stripped:
                continue
            ratio = _printable_ratio(as_text)
            if ratio < MIN_PRINTABLE_RATIO or _text_like_ratio(as_text) < MIN_TEXT_LIKE_RATIO:
                continue
            if as_text in seen_outputs:
                continue
            seen_outputs.add(as_text)
            confidence = round(0.7 * ratio * FORMAT_SPECIFICITY.get(fmt, 0.5), 3)
            candidates.append((confidence, fmt, as_text, {"format_label": label, "bytes": len(raw)}))
        if not candidates:
            return self._error_response("Aucun encodage reconnu ne donne un texte lisible.", start)
        candidates.sort(key=lambda item: item[0], reverse=True)
        if mode == "detect":
            candidates = candidates[:1]
        results = [
            self._make_result(output, confidence, {"mode": "decode", "format": fmt}, metadata, result_id=f"result_{i}")
            for i, (confidence, fmt, output, metadata) in enumerate(candidates, 1)
        ]
        labels = ", ".join(c[3]["format_label"] for c in candidates)
        return self._ok_response(results, f"{len(results)} décodage(s) lisible(s) : {labels}", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return TextEncodingsPlugin().execute(inputs)
