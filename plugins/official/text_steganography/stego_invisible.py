"""Caractères invisibles : inventaire et lecture des schémas de stéganographie Unicode.

Schémas reconnus (vérifiés sur le code source de chaque outil) :

- **Steganographr** (neatnik.net) : chaque octet du message en binaire sans zéros de tête,
  U+200B = 0, U+200C = 1, U+2060 entre deux octets, le tout encadré de U+FEFF ;
- **Unicode Steganography with Zero-Width Characters** (330k.github.io) : chaque unité UTF-16
  écrite en base k avec les k caractères cochés, rangés par point de code, sur
  ``ceil(log 65536 / log k)`` chiffres (mode « binaire » : chaque octet sur
  ``ceil(log 256 / log k)`` chiffres). Défaut : U+200C U+200D U+202C U+FEFF ;
- **zwsp-steg** (offdev) : même principe, U+200B…U+200D (base 3, 11 chiffres) ou
  U+200B…U+200F (base 5, 7 chiffres) ;
- **zero-width-lib** (yuanfux) : chaque point de code en base 5 de longueur variable,
  U+200E U+200F U+200C U+200D U+FEFF = 0 à 4, U+200B entre deux caractères ;
- **StegCloak** (KuroLabs) : U+200C U+200D U+2061…U+2064, message compressé (LZUTF8),
  inversé bit à bit, chiffré en AES-256-CTR si un mot de passe a servi ;
- **étiquettes Unicode** (U+E0020…U+E007E = ASCII décalé de 0xE0000, « ASCII smuggling ») ;
- **sélecteurs de variante** accrochés à un caractère (U+FE00…U+FE0F = octets 0 à 15,
  U+E0100…U+E01EF = octets 16 à 255), le procédé de Paul Butler (2025) ;
- lectures génériques quand l'outil est inconnu : base k à largeur fixe (toutes les
  correspondances chiffre ↔ caractère pour k <= 5), binaire avec séparateur, lettres
  marquées par un caractère invisible.
"""

from __future__ import annotations

import hashlib
import hmac as _hmac
import itertools
import math
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# ─────────────────────────────────────────────────────────────────────────────
# Inventaire
# ─────────────────────────────────────────────────────────────────────────────

_INVISIBLE_RANGES = (
    (0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x17B4, 0x17B5),
    (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x2064), (0x2066, 0x206F),
    (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0),
    (0x1D173, 0x1D17A), (0xE0000, 0xE007F), (0xE0100, 0xE01EF),
)
_EXTRA_NAMES = {0xFEFF: "ZERO WIDTH NO-BREAK SPACE", 0x180E: "MONGOLIAN VOWEL SEPARATOR"}


def is_invisible(char: str) -> bool:
    cp = ord(char)
    return any(low <= cp <= high for low, high in _INVISIBLE_RANGES)


def is_tag(cp: int) -> bool:
    return 0xE0000 <= cp <= 0xE007F


def is_variation_selector(cp: int) -> bool:
    return 0xFE00 <= cp <= 0xFE0F or 0xE0100 <= cp <= 0xE01EF


def char_name(cp: int) -> str:
    if cp in _EXTRA_NAMES:
        return _EXTRA_NAMES[cp]
    try:
        return unicodedata.name(chr(cp))
    except ValueError:
        return "?"


def code_label(cp: int) -> str:
    return f"U+{cp:04X}"


def _is_pictographic(char: str) -> bool:
    if not char:
        return False
    cp = ord(char)
    return cp >= 0x1F000 or 0x2600 <= cp <= 0x27BF or 0x2300 <= cp <= 0x23FF or 0x2B00 <= cp <= 0x2BFF


@dataclass
class Inventory:
    """Caractères invisibles d'un texte, sans ceux qu'un émoji emploie normalement."""

    chars: List[Tuple[int, str]] = field(default_factory=list)   # (index dans le texte, caractère)
    ignored_emoji: int = 0

    @property
    def counts(self) -> Dict[int, int]:
        counts: Dict[int, int] = {}
        for _, char in self.chars:
            counts[ord(char)] = counts.get(ord(char), 0) + 1
        return counts

    def stream(self, predicate=None) -> str:
        return "".join(char for _, char in self.chars if predicate is None or predicate(ord(char)))

    def describe(self, limit: int = 8) -> str:
        parts = [f"{code_label(cp)} {char_name(cp).lower()} ×{count}"
                 for cp, count in sorted(self.counts.items(), key=lambda item: -item[1])]
        text = ", ".join(parts[:limit])
        if len(parts) > limit:
            text += f", … ({len(parts) - limit} autres)"
        return text


def inventory(text: str) -> Inventory:
    result = Inventory()
    length = len(text)
    index = 0
    while index < length:
        char = text[index]
        if not is_invisible(char):
            index += 1
            continue
        cp = ord(char)
        prev_char = text[index - 1] if index else ""
        next_char = text[index + 1] if index + 1 < length else ""
        # Émojis : sélecteur de présentation isolé, liant entre deux pictogrammes.
        if cp in (0xFE0E, 0xFE0F) and prev_char and not is_variation_selector(ord(prev_char)) \
                and not (next_char and is_variation_selector(ord(next_char))):
            result.ignored_emoji += 1
            index += 1
            continue
        if cp == 0x200D and _is_pictographic(prev_char.replace("️", "")) and _is_pictographic(next_char):
            result.ignored_emoji += 1
            index += 1
            continue
        if cp == 0x200D and prev_char == "️" and _is_pictographic(next_char):
            result.ignored_emoji += 1
            index += 1
            continue
        result.chars.append((index, char))
        index += 1
    return result


def visible_text(text: str) -> str:
    """Le texte sans ses caractères invisibles (le message de couverture)."""
    return "".join(char for char in text if not is_invisible(char))


def reveal(text: str, limit: int = 600) -> str:
    """Le texte avec chaque caractère invisible rendu par ⟨200B⟩ (pour l'inventaire)."""
    out = "".join(f"⟨{ord(char):04X}⟩" if is_invisible(char) else char for char in text)
    return out if len(out) <= limit else out[:limit] + " …"


# ─────────────────────────────────────────────────────────────────────────────
# Conversions
# ─────────────────────────────────────────────────────────────────────────────

def bytes_to_text(data: bytes) -> Tuple[Optional[str], str]:
    """Octets -> texte : UTF-8 d'abord, Windows-1252 en repli (Steganographr ne recode pas)."""
    try:
        return data.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252"), "Windows-1252"
    except UnicodeDecodeError:
        return None, ""


def utf16_units_to_text(units: Sequence[int]) -> Optional[str]:
    try:
        return b"".join(unit.to_bytes(2, "big") for unit in units).decode("utf-16-be")
    except (UnicodeDecodeError, OverflowError):
        return None


def printable_ratio(text: str) -> float:
    if not text:
        return 0.0
    good = sum(1 for char in text if char.isprintable() or char in "\n\r\t")
    return good / len(text)


_PLAIN_EXTRA = set("àâäáãåçéèêëíìîïñóòôöõúùûüýÿœæßÀÂÄÁÃÅÇÉÈÊËÍÌÎÏÑÓÒÔÖÕÚÙÛÜÝŸŒÆ°€’‘“”«»…–—")


def latin_ratio(text: str) -> float:
    """Part des caractères « ordinaires » : ASCII imprimable, lettres accentuées, ° € guillemets.

    Sert à écarter les lectures devinées qui ne donnent que des symboles rares : un message de
    géocache est attendu en alphabet latin.
    """
    if not text:
        return 0.0
    plain = sum(1 for char in text if 0x20 <= ord(char) < 0x7F or char in "\n\t" or char in _PLAIN_EXTRA)
    return plain / len(text)


def code_length(radix: int, values: int) -> int:
    """Largeur des groupes de 330k : ``Math.ceil(Math.log(values) / Math.log(radix))``."""
    return math.ceil(math.log(values) / math.log(radix))


# ─────────────────────────────────────────────────────────────────────────────
# Candidats
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Candidate:
    text: str
    method: str            # clé courte
    label: str             # description lisible
    structure: float       # confiance due à la forme (0..1), avant le score de langue
    details: Dict[str, object] = field(default_factory=dict)


STEGANOGRAPHR = {0x200B: 0, 0x200C: 1}
K330_DEFAULT = (0x200C, 0x200D, 0x202C, 0xFEFF)
K330_CHOICES = (0x200B, 0x200C, 0x200D, 0x200E, 0x202A, 0x202C, 0x202D, 0x2062, 0x2063, 0xFEFF)
ZWSP_STEG = ((0x200B, 0x200C, 0x200D), (0x200B, 0x200C, 0x200D, 0x200E, 0x200F))
ZERO_WIDTH_LIB = (0x200E, 0x200F, 0x200C, 0x200D, 0xFEFF)   # chiffres 0 à 4, U+200B sépare
STEGCLOAK = (0x200C, 0x200D, 0x2061, 0x2062, 0x2063, 0x2064)


def decode_tags(text: str) -> Optional[Candidate]:
    tags = [ord(char) - 0xE0000 for char in text if is_tag(ord(char))]
    message = "".join(chr(value) for value in tags if 0x20 <= value <= 0x7E)
    if not message:
        return None
    flag = "\U0001F3F4" in text and all(char.isalnum() for char in message) and len(message) <= 7
    return Candidate(
        message, "unicode_tags", "étiquettes Unicode (U+E0020…U+E007E, ASCII décalé)",
        0.5 if flag else 0.95,
        {"chars": len(tags), "note": "séquence de drapeau régional possible" if flag else ""},
    )


def decode_variation_selectors(text: str) -> Optional[Candidate]:
    runs: List[List[int]] = []
    current: List[int] = []
    for char in text + "\0":
        cp = ord(char)
        if is_variation_selector(cp):
            current.append(cp)
            continue
        if len(current) >= 2 or (current and current[0] >= 0xE0100):
            runs.append(current)
        current = []
    if not runs:
        return None
    data = bytes((cp - 0xFE00) if cp < 0xFE10 else (cp - 0xE0100 + 16) for run in runs for cp in run)
    message, encoding = bytes_to_text(data)
    if not message:
        return None
    return Candidate(message, "variation_selectors",
                     "sélecteurs de variante (U+FE00…U+FE0F, U+E0100…U+E01EF : un octet chacun)",
                     0.95, {"bytes": len(data), "runs": len(runs), "encoding": encoding})


def decode_separated_binary(stream: str, zero: int, one: int, separator: int,
                            wrapper: Optional[int] = None) -> Optional[Tuple[str, bytes, str]]:
    """Groupes binaires de longueur variable séparés par ``separator`` (un octet ou un caractère)."""
    allowed = {zero, one, separator} | ({wrapper} if wrapper else set())
    if any(ord(char) not in allowed for char in stream):
        return None
    if wrapper:
        stream = stream.replace(chr(wrapper), "")
    groups = [group for group in stream.split(chr(separator))]
    if not groups or any(not group for group in groups):
        return None
    values = [int("".join("1" if ord(char) == one else "0" for char in group), 2) for group in groups]
    if all(value < 256 for value in values):
        data = bytes(values)
        message, encoding = bytes_to_text(data)
        if message is None:
            return None
        return message, data, encoding
    try:
        return "".join(chr(value) for value in values), b"", "points de code"
    except (ValueError, OverflowError):
        return None


def decode_steganographr(stream: str) -> Optional[Candidate]:
    # Le message est entre deux U+FEFF : les U+200B égarés ailleurs dans la page n'en font pas partie.
    first = stream.find("﻿")
    second = stream.find("﻿", first + 1) if first >= 0 else -1
    if second > first + 1:
        stream = stream[first:second + 1]
    present = {ord(char) for char in stream}
    if not present <= {0x200B, 0x200C, 0x2060, 0xFEFF} or not present & {0x200B, 0x200C}:
        return None
    if 0x2060 not in present and 0xFEFF not in present:
        return None
    decoded = decode_separated_binary(stream, 0x200B, 0x200C, 0x2060, 0xFEFF)
    if not decoded:
        return None
    message, _data, encoding = decoded
    exact = 0xFEFF in present and stream.startswith("﻿") and stream.endswith("﻿")
    return Candidate(message, "steganographr",
                     "Steganographr (U+200B = 0, U+200C = 1, U+2060 entre les octets)",
                     0.97 if exact else 0.85, {"encoding": encoding})


def decode_zero_width_lib(stream: str) -> Optional[Candidate]:
    digits = {cp: index for index, cp in enumerate(ZERO_WIDTH_LIB)}
    present = {ord(char) for char in stream}
    if 0x200B not in present or not present - {0x200B} or not present <= set(digits) | {0x200B}:
        return None
    values = []
    for group in stream.split("​"):
        if not group:
            return None
        value = 0
        for char in group:
            value = value * 5 + digits[ord(char)]
        values.append(value)
    try:
        message = "".join(chr(value) for value in values)
    except (ValueError, OverflowError):
        return None
    return Candidate(message, "zero_width_lib",
                     "zero-width-lib (base 5 : U+200E U+200F U+200C U+200D U+FEFF, U+200B sépare)", 0.93)


def decode_fixed_radix(stream: str, alphabet: Sequence[int], width: int,
                       unit: str) -> Optional[str]:
    """Groupes de ``width`` chiffres en base ``len(alphabet)`` ; unit = "utf16" ou "byte"."""
    if len(stream) % width:
        return None
    index = {cp: digit for digit, cp in enumerate(alphabet)}
    radix = len(alphabet)
    try:
        digits = [index[ord(char)] for char in stream]
    except KeyError:
        return None
    values = []
    for start in range(0, len(digits), width):
        value = 0
        for digit in digits[start:start + width]:
            value = value * radix + digit
        values.append(value)
    if unit == "byte":
        if any(value > 255 for value in values):
            return None
        message, _ = bytes_to_text(bytes(values))
        return message
    if any(value > 0xFFFF for value in values):
        return None
    return utf16_units_to_text(values)


def _radix_label(alphabet: Sequence[int]) -> str:
    return " ".join(code_label(cp) for cp in alphabet)


def fixed_radix_candidates(stream: str) -> List[Candidate]:
    present = sorted({ord(char) for char in stream})
    if len(present) < 2 or len(stream) < 8:
        return []
    alphabets: List[Tuple[Tuple[int, ...], str, float]] = []
    if set(present) <= set(K330_DEFAULT):
        alphabets.append((K330_DEFAULT, "330k Unicode Steganography (caractères par défaut)", 0.95))
    for mode in ZWSP_STEG:
        if set(present) <= set(mode):
            alphabets.append((mode, f"zwsp-steg (base {len(mode)})", 0.93))
    if set(present) <= set(K330_CHOICES):
        alphabets.append((tuple(present), "330k Unicode Steganography (caractères cochés)", 0.9))
    if len(present) <= 5:
        for perm in itertools.permutations(present):
            alphabets.append((perm, "base fixe, correspondance essayée", 0.7))
    else:
        alphabets.append((tuple(present), "base fixe, caractères dans l'ordre des points de code", 0.7))
    seen: set = set()
    found: List[Candidate] = []
    for alphabet, label, structure in alphabets:
        radix = len(alphabet)
        widths = [(code_length(radix, 65536), "utf16"), (code_length(radix, 256), "byte")]
        if radix == 2:
            widths.append((7, "byte"))
        for width, unit in widths:
            key = (alphabet, width, unit)
            if key in seen:
                continue
            seen.add(key)
            message = decode_fixed_radix(stream, alphabet, width, unit)
            if not message or printable_ratio(message) < 0.95:
                continue
            if structure < 0.8 and latin_ratio(message) < 0.8:
                continue  # correspondance devinée : un message en alphabet latin est attendu
            what = "unités UTF-16" if unit == "utf16" else "octets"
            found.append(Candidate(
                message, "fixed_radix",
                f"{label} : base {radix}, {width} chiffres par {what[:-1]}",
                structure if unit == "utf16" or "330k" not in label else structure - 0.03,
                {"alphabet": _radix_label(alphabet), "width": width, "unit": what},
            ))
    return found


def separator_candidates(stream: str) -> List[Candidate]:
    """Trois caractères : un séparateur et deux chiffres binaires (Steganographr généralisé)."""
    present = sorted({ord(char) for char in stream})
    if len(present) != 3:
        return []
    found = []
    for separator in present:
        others = [cp for cp in present if cp != separator]
        for zero, one in (others, others[::-1]):
            decoded = decode_separated_binary(stream, zero, one, separator)
            if not decoded or printable_ratio(decoded[0]) < 0.95 or latin_ratio(decoded[0]) < 0.8:
                continue
            found.append(Candidate(
                decoded[0], "separated_binary",
                f"binaire séparé : {code_label(zero)} = 0, {code_label(one)} = 1, {code_label(separator)} sépare",
                0.75, {"encoding": decoded[2]},
            ))
    return found


def marked_letters(text: str, inv: Inventory) -> List[Candidate]:
    """Lettres juste avant (ou après) un caractère invisible : le message est dans le texte visible."""
    if not inv.chars:
        return []
    runs: List[Tuple[int, int]] = []
    for index, _ in inv.chars:
        if runs and runs[-1][1] == index - 1:
            runs[-1] = (runs[-1][0], index)
        else:
            runs.append((index, index))
    if len(runs) < 3 or any(end - start >= 3 for start, end in runs):
        return []
    found = []
    for side, label in (("before", "lettre juste avant"), ("after", "lettre juste après")):
        letters = []
        for start, end in runs:
            position = start - 1 if side == "before" else end + 1
            while 0 <= position < len(text) and is_invisible(text[position]):
                position += -1 if side == "before" else 1
            if 0 <= position < len(text) and not text[position].isspace():
                letters.append(text[position])
        if len(letters) >= 3:
            found.append(Candidate("".join(letters), "marked_letters",
                                   f"lettres marquées : {label} chaque caractère invisible", 0.6,
                                   {"marks": len(runs)}))
    return found


# ─────────────────────────────────────────────────────────────────────────────
# StegCloak
# ─────────────────────────────────────────────────────────────────────────────

class StegCloakError(Exception):
    pass


def lzutf8_decompress(data: bytes) -> bytes:
    """Décompression LZUTF8 (format de lzutf8.js, utilisé par StegCloak)."""
    out = bytearray()
    position = 0
    length = len(data)
    while position < length:
        value = data[position]
        if value >> 6 != 3:
            out.append(value)
            position += 1
            continue
        kind = value >> 5   # 6 : pointeur sur 2 octets, 7 : sur 3 octets
        if position + 1 >= length or (kind == 7 and position + 2 >= length):
            out.extend(data[position:])
            break
        if data[position + 1] >> 7 == 1:
            out.append(value)   # octet de tête UTF-8, pas un pointeur
            position += 1
            continue
        match_length = value & 31
        if kind == 6:
            distance = data[position + 1]
            position += 2
        else:
            distance = (data[position + 1] << 8) | data[position + 2]
            position += 3
        start = len(out) - distance
        if start < 0 or distance == 0:
            raise StegCloakError("pointeur LZUTF8 hors des données")
        for offset in range(match_length):
            out.append(out[start + offset])
    return bytes(out)


def _stegcloak_payload(stream: str) -> Tuple[bytes, bool, bool]:
    zwc = [chr(cp) for cp in STEGCLOAK]
    table = [zwc[0] + zwc[1], zwc[0] + zwc[2], zwc[0] + zwc[3], zwc[1] + zwc[2], zwc[1] + zwc[3], zwc[2] + zwc[3]]
    if len(stream) < 3 or stream[0] not in zwc:
        raise StegCloakError("flux StegCloak trop court")
    first, second = table[zwc.index(stream[0])]
    body = stream[1:].replace(zwc[5], second + second).replace(zwc[4], first + first)
    flag = zwc.index(body[0]) if body and body[0] in zwc else -1
    if flag not in (0, 1, 2):
        raise StegCloakError("indicateur de chiffrement StegCloak illisible")
    encrypt, integrity = flag in (0, 1), flag == 0
    bits = "".join(format(zwc.index(char), "02b") for char in body[1:] if zwc.index(char) < 4)
    data = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits) - len(bits) % 8, 8))
    return data, encrypt, integrity


def decode_stegcloak(stream: str, password: str = "") -> Optional[Candidate]:
    present = {ord(char) for char in stream}
    if not present or not present <= set(STEGCLOAK) or not present & {0x2061, 0x2062, 0x2063, 0x2064}:
        return None
    try:
        data, encrypt, integrity = _stegcloak_payload(stream)
        mode = "chiffré" + (" avec contrôle d'intégrité" if integrity else "") if encrypt else "non chiffré"
        if encrypt:
            if not password:
                return Candidate("", "stegcloak", f"StegCloak ({mode}) : mot de passe nécessaire", 0.9,
                                 {"encrypted": True, "needs_password": True})
            data = _stegcloak_decrypt(data, password, integrity)
        compressed = bytes(~byte & 0xFF for byte in data)
        message = lzutf8_decompress(compressed).decode("utf-8")
    except (StegCloakError, UnicodeDecodeError, ValueError) as exc:
        return Candidate("", "stegcloak", f"StegCloak : lecture impossible ({exc})", 0.5,
                         {"error": str(exc)})
    return Candidate(message, "stegcloak", f"StegCloak ({mode})", 0.97, {"encrypted": encrypt})


def _stegcloak_decrypt(data: bytes, password: str, integrity: bool) -> bytes:
    try:
        from Cryptodome.Cipher import AES  # pycryptodomex
    except ImportError:  # pragma: no cover - dépend de l'environnement
        try:
            from Crypto.Cipher import AES  # pycryptodome
        except ImportError:
            raise StegCloakError("bibliothèque AES (pycryptodomex) absente")
    salt = data[:8]
    if integrity:
        mac, payload = data[8:40], data[40:]
    else:
        mac, payload = b"", data[8:]
    material = hashlib.pbkdf2_hmac("sha512", password.encode("utf-8"), salt, 10000, 48)
    iv, key = material[:16], material[16:]
    plain = AES.new(key, AES.MODE_CTR, nonce=b"", initial_value=iv).decrypt(payload)
    if integrity and not _hmac.compare_digest(_hmac.new(key, plain, hashlib.sha256).digest(), mac):
        raise StegCloakError("mot de passe faux (contrôle d'intégrité HMAC)")
    return plain


# ─────────────────────────────────────────────────────────────────────────────
# Lecture complète
# ─────────────────────────────────────────────────────────────────────────────

def candidates(text: str, password: str = "") -> Tuple[Inventory, List[Candidate]]:
    inv = inventory(text)
    found: List[Candidate] = []
    for decoder in (decode_tags, decode_variation_selectors):
        candidate = decoder(text)
        if candidate:
            found.append(candidate)
    stream = inv.stream(lambda cp: not is_tag(cp) and not is_variation_selector(cp))
    if stream:
        for decoder in (decode_steganographr, decode_zero_width_lib):
            candidate = decoder(stream)
            if candidate:
                found.append(candidate)
        candidate = decode_stegcloak(stream, password)
        if candidate:
            found.append(candidate)
        else:
            for variant in denoised_streams(stream):
                found.extend(fixed_radix_candidates(variant))
                found.extend(separator_candidates(variant))
    found.extend(marked_letters(text, inv))
    return inv, found


def denoised_streams(stream: str) -> List[str]:
    """Le flux, puis le flux sans les sortes de caractères très rares.

    Une description contient souvent quelques U+200B laissés par un copier-coller ; mêlés à un
    message réparti dans le texte (330k), ils décalent toute la lecture.
    """
    variants = [stream]
    if len(stream) >= 24:
        counts: Dict[str, int] = {}
        for char in stream:
            counts[char] = counts.get(char, 0) + 1
        limit = max(3, len(stream) // 50)
        rare = {char for char, count in counts.items() if count <= limit}
        if rare and len(rare) < len(counts) - 1:
            variants.append("".join(char for char in stream if char not in rare))
    return variants


# ─────────────────────────────────────────────────────────────────────────────
# Écriture
# ─────────────────────────────────────────────────────────────────────────────

def insert_after_first_char(cover: str, hidden: str) -> str:
    if not cover:
        return hidden
    return cover[0] + hidden + cover[1:]


def encode_steganographr(message: str) -> str:
    groups = [format(byte, "b").replace("0", "​").replace("1", "‌") for byte in message.encode("utf-8")]
    return "﻿" + "⁠".join(groups) + "﻿"


def encode_330k(message: str, alphabet: Sequence[int] = K330_DEFAULT) -> str:
    radix = len(alphabet)
    width = code_length(radix, 65536)
    out = []
    for unit_index in range(0, len(message.encode("utf-16-be")), 2):
        unit = int.from_bytes(message.encode("utf-16-be")[unit_index:unit_index + 2], "big")
        digits = []
        for _ in range(width):
            unit, digit = divmod(unit, radix)
            digits.append(chr(alphabet[digit]))
        out.append("".join(reversed(digits)))
    return "".join(out)


def encode_tags(message: str) -> str:
    if any(not 0x20 <= ord(char) <= 0x7E for char in message):
        raise ValueError("Les étiquettes Unicode ne portent que l'ASCII imprimable (pas d'accents).")
    return "".join(chr(0xE0000 + ord(char)) for char in message)


def encode_variation_selectors(message: str) -> str:
    return "".join(chr(0xFE00 + byte) if byte < 16 else chr(0xE0100 + byte - 16) for byte in message.encode("utf-8"))


def iter_hidden(text: str) -> Iterable[str]:
    return (char for char in text if is_invisible(char))
