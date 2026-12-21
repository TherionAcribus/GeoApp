"""Plugin : chiffres modernes à clé connue — AES, DES, 3DES, Blowfish, RC4.

Décodage : le chiffré (base64 ou hexadécimal) et la clé suffisent ; ce qui
n'est pas précisé est essayé, et seuls les textes lisibles sont gardés :
- algorithme : AES, DES, 3DES, Blowfish, RC4 ;
- mode : ECB, CBC, CFB (128 et 8 bits), OFB, CTR ;
- IV : celui donné, sinon des zéros, ou le premier bloc du chiffré ;
- clé : texte, hexadécimal ou base64, ajustée à la taille de l'algorithme
  (complétée par des zéros, tronquée, ou hachée en SHA-256 / MD5) ;
- format OpenSSL / CryptoJS (« Salted__ », base64 « U2FsdGVkX1… ») : la clé
  est une phrase de passe, la clé et l'IV sont dérivés du sel (EVP_BytesToKey
  MD5 de CryptoJS et d'OpenSSL ≤ 1.0, SHA-256 d'OpenSSL 1.1, PBKDF2 d'OpenSSL
  -pbkdf2).

Encodage : algorithme, mode et clé choisis ; sans IV, un IV aléatoire est
placé en tête du chiffré. Avec une phrase de passe (OpenSSL / CryptoJS), le
résultat se déchiffre avec CryptoJS.AES.decrypt ou openssl enc -d.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

try:
    from Cryptodome.Cipher import AES, DES, DES3, Blowfish
except ImportError:  # pragma: no cover - selon l'installation
    from Crypto.Cipher import AES, DES, DES3, Blowfish  # type: ignore[no-redef]


@dataclass(frozen=True)
class Algorithm:
    name: str
    label: str
    module: Any  # None pour RC4
    block: int
    key_sizes: Tuple[int, ...]


ALGORITHMS: Dict[str, Algorithm] = {
    "aes": Algorithm("aes", "AES", AES, 16, (16, 24, 32)),
    "des": Algorithm("des", "DES", DES, 8, (8,)),
    "3des": Algorithm("3des", "Triple DES", DES3, 8, (24, 16)),
    "blowfish": Algorithm("blowfish", "Blowfish", Blowfish, 8, tuple(range(4, 57))),
    "rc4": Algorithm("rc4", "RC4", None, 1, tuple(range(1, 257))),
}
MODES = ("ecb", "cbc", "cfb", "cfb8", "ofb", "ctr")
SALTED = b"Salted__"
MAX_RESULTS = 8
MIN_PRINTABLE = 0.92
MIN_PRINTABLE_SHORT = 1.0


# ----------------------------------------------------------------------
# RC4 (toutes longueurs de clé, sans limite basse)
# ----------------------------------------------------------------------
def rc4(key: bytes, data: bytes, drop: int = 0) -> bytes:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256
        s[i], s[j] = s[j], s[i]
    i = j = 0
    out = bytearray()
    for k in range(drop + len(data)):
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        if k >= drop:
            out.append(data[k - drop] ^ s[(s[i] + s[j]) % 256])
    return bytes(out)


# ----------------------------------------------------------------------
# Lecture des entrées
# ----------------------------------------------------------------------
def parse_bytes(raw: str, fmt: str = "auto") -> List[Tuple[bytes, str]]:
    """Lectures possibles d'un champ : [(octets, format)]."""
    raw = str(raw or "").strip()
    if not raw:
        return []
    out: List[Tuple[bytes, str]] = []
    compact = re.sub(r"\s", "", raw)
    if fmt in ("auto", "hex"):
        hex_text = re.sub(r"^0x", "", compact.replace(":", "").replace("-", ""), flags=re.I)
        if re.fullmatch(r"[0-9a-fA-F]+", hex_text) and len(hex_text) % 2 == 0:
            out.append((bytes.fromhex(hex_text), "hex"))
    if fmt in ("auto", "base64"):
        b64 = compact.replace("-", "+").replace("_", "/")
        if re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", b64):
            try:
                out.append((base64.b64decode(b64 + "=" * (-len(b64) % 4), validate=True), "base64"))
            except (binascii.Error, ValueError):
                pass
    if fmt in ("auto", "text") and (fmt == "text" or not out):
        out.append((raw.encode("utf-8"), "texte"))
    return out


def key_readings(raw: str, fmt: str) -> List[Tuple[bytes, str]]:
    """Lectures de la clé : en automatique le texte d'abord, puis l'hexadécimal et le base64."""
    raw = str(raw or "")
    if not raw:
        return []
    if fmt == "text":
        return [(raw.encode("utf-8"), "texte")]
    if fmt in ("hex", "base64"):
        return parse_bytes(raw, fmt)
    readings = [(raw.encode("utf-8"), "texte")]
    for value, label in parse_bytes(raw.strip(), "auto"):
        if label != "texte" and value not in [v for v, _ in readings]:
            readings.append((value, label))
    return readings


def fitted_keys(key: bytes, algorithm: Algorithm, derivation: str) -> List[Tuple[bytes, str]]:
    """Clés de la bonne taille tirées d'une clé brute, avec la façon de l'ajuster."""
    sizes = algorithm.key_sizes
    out: List[Tuple[bytes, str]] = []

    def add(value: bytes, how: str) -> None:
        if len(value) in sizes and value not in [v for v, _ in out]:
            out.append((value, how))

    if derivation in ("auto", "raw"):
        add(key, "telle quelle")
    if derivation in ("auto", "zero_pad"):
        for size in sizes:
            if len(key) < size:
                add(key + b"\0" * (size - len(key)), f"complétée par des zéros à {size} octets")
                break
    if derivation in ("auto", "truncate"):
        for size in sorted(sizes, reverse=True):
            if len(key) > size:
                add(key[:size], f"tronquée à {size} octets")
                break
    if derivation in ("auto", "sha256"):
        digest = hashlib.sha256(key).digest()
        for size in sorted(sizes, reverse=True):
            if size <= 32:
                add(digest[:size], f"SHA-256 de la clé ({size} octets)")
                break
    if derivation in ("auto", "md5"):
        digest = hashlib.md5(key).digest()
        for size in sorted(sizes, reverse=True):
            if size <= 16:
                add(digest[:size], f"MD5 de la clé ({size} octets)")
                break
    return out


# ----------------------------------------------------------------------
# OpenSSL / CryptoJS
# ----------------------------------------------------------------------
OPENSSL_CIPHERS = (  # (algorithme, taille de clé, mode)
    ("aes", 32, "cbc"), ("aes", 16, "cbc"), ("aes", 24, "cbc"), ("aes", 32, "ctr"), ("aes", 16, "ctr"),
    ("3des", 24, "cbc"), ("des", 8, "cbc"), ("blowfish", 16, "cbc"),
)
OPENSSL_KDFS = ("openssl_md5", "openssl_sha256", "openssl_pbkdf2")
KDF_LABELS = {"openssl_md5": "EVP_BytesToKey MD5 (CryptoJS, OpenSSL ≤ 1.0)",
              "openssl_sha256": "EVP_BytesToKey SHA-256 (OpenSSL 1.1)",
              "openssl_pbkdf2": "PBKDF2-SHA256, 10 000 tours (openssl -pbkdf2)"}


def evp_bytes_to_key(password: bytes, salt: bytes, size: int, hash_name: str) -> bytes:
    out, block = b"", b""
    while len(out) < size:
        block = hashlib.new(hash_name, block + password + salt).digest()
        out += block
    return out[:size]


def derive(password: bytes, salt: bytes, key_size: int, iv_size: int, kdf: str) -> Tuple[bytes, bytes]:
    if kdf == "openssl_pbkdf2":
        material = hashlib.pbkdf2_hmac("sha256", password, salt, 10000, key_size + iv_size)
    else:
        material = evp_bytes_to_key(password, salt, key_size + iv_size, "md5" if kdf == "openssl_md5" else "sha256")
    return material[:key_size], material[key_size:key_size + iv_size]


# ----------------------------------------------------------------------
# Chiffrement par blocs
# ----------------------------------------------------------------------
def _cipher(algorithm: Algorithm, key: bytes, mode: str, iv: bytes):
    m = algorithm.module
    if mode == "ecb":
        return m.new(key, m.MODE_ECB)
    if mode == "cbc":
        return m.new(key, m.MODE_CBC, iv=iv)
    if mode == "cfb":
        return m.new(key, m.MODE_CFB, iv=iv, segment_size=8 * algorithm.block)
    if mode == "cfb8":
        return m.new(key, m.MODE_CFB, iv=iv, segment_size=8)
    if mode == "ofb":
        return m.new(key, m.MODE_OFB, iv=iv)
    if mode == "ctr":
        return m.new(key, m.MODE_CTR, nonce=b"", initial_value=iv)
    raise ValueError(f"Mode inconnu : {mode}")


def pad(data: bytes, block: int) -> bytes:
    n = block - len(data) % block
    return data + bytes([n]) * n


def unpad(data: bytes, block: int) -> Tuple[Optional[bytes], str]:
    """(texte, remplissage reconnu) ; None si le dernier bloc n'a pas de remplissage valide."""
    if not data:
        return None, ""
    n = data[-1]
    if 1 <= n <= block and data.endswith(bytes([n]) * n):
        return data[:-n], "PKCS#7"
    stripped = data.rstrip(b"\0")
    if len(stripped) < len(data):
        return stripped, "zéros"
    return data, "aucun"


def block_decrypt(algorithm: Algorithm, key: bytes, mode: str, iv: bytes, data: bytes) -> Optional[Tuple[bytes, str]]:
    if mode in ("ecb", "cbc") and (not data or len(data) % algorithm.block):
        return None
    try:
        plain = _cipher(algorithm, key, mode, iv).decrypt(data)
    except ValueError:
        return None
    if mode in ("ecb", "cbc"):
        text, padding = unpad(plain, algorithm.block)
        return (text, padding) if text is not None else None
    return plain, ""


def block_encrypt(algorithm: Algorithm, key: bytes, mode: str, iv: bytes, data: bytes) -> bytes:
    if mode in ("ecb", "cbc"):
        data = pad(data, algorithm.block)
    return _cipher(algorithm, key, mode, iv).encrypt(data)


# ----------------------------------------------------------------------
# Lisibilité
# ----------------------------------------------------------------------
def readable(data: bytes) -> Tuple[float, str]:
    """(note 0-1, texte) : part de caractères imprimables, prime si l'UTF-8 est valide."""
    if not data:
        return 0.0, ""
    try:
        text = data.decode("utf-8")
        printable = sum(1 for ch in text if ch in "\n\r\t" or (ch.isprintable() and unicodedata.category(ch) != "Co"))
        bonus = 0.05
    except UnicodeDecodeError:
        # Lecture de secours en Latin-1 : seuls l'ASCII imprimable, les lettres et les blancs comptent,
        # sinon du bruit (§ ª ´ ¬…) passerait pour du texte.
        text = data.decode("latin-1")
        printable = sum(1 for ch in text if " " <= ch <= "~" or ch in "\n\r\t" or ch.isalpha())
        bonus = -0.15
    letters = sum(1 for ch in text if ch.isalpha() or ch == " ")
    return printable / len(text) + bonus + 0.1 * letters / len(text), text


# ----------------------------------------------------------------------
@dataclass
class Attempt:
    quality: float
    text: str
    parameters: Dict[str, Any]
    metadata: Dict[str, Any]


class ModernCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "modern_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        algorithm = str(inputs.get("algorithm", "auto") or "auto").lower()
        block_mode = str(inputs.get("block_mode", "auto") or "auto").lower()
        key_raw = str(inputs.get("key", "") or "")
        key_format = str(inputs.get("key_format", "auto") or "auto").lower()
        derivation = str(inputs.get("key_derivation", "auto") or "auto").lower()
        iv_raw = str(inputs.get("iv", "") or "")
        try:
            drop = max(0, int(inputs.get("rc4_drop") or 0))
        except (TypeError, ValueError):
            return self._error_response("RC4 : nombre d'octets à jeter, un entier.", start)
        if algorithm != "auto" and algorithm not in ALGORITHMS:
            return self._error_response(f"Algorithme inconnu : {algorithm}", start)
        if block_mode != "auto" and block_mode not in MODES:
            return self._error_response(f"Mode inconnu : {block_mode}", start)
        if not key_raw:
            return self._error_response("Il faut la clé (ou la phrase de passe).", start)
        try:
            if mode == "encode":
                return self._encode(text, algorithm, block_mode, key_raw, key_format, derivation, iv_raw, drop,
                                    str(inputs.get("output_format", "base64") or "base64").lower(), start)
            data_readings = parse_bytes(text, str(inputs.get("input_format", "auto") or "auto").lower())
            data_readings = [(d, f) for d, f in data_readings if f != "texte"]
            if not data_readings:
                return self._error_response("Le chiffré doit être en base64 ou en hexadécimal.", start)
            attempts = self._decode(data_readings, algorithm, block_mode, key_raw, key_format, derivation, iv_raw, drop)
        except ValueError as exc:
            return self._error_response(str(exc), start)
        return self._results(attempts, start)

    # ------------------------------------------------------------------
    def _decode(self, readings, algorithm, block_mode, key_raw, key_format, derivation, iv_raw, drop) -> List[Attempt]:
        algorithms = [ALGORITHMS[algorithm]] if algorithm != "auto" else list(ALGORITHMS.values())
        modes = [block_mode] if block_mode != "auto" else list(MODES)
        ivs_given = [v for v, f in key_readings(iv_raw, "auto")] if iv_raw.strip() else []
        attempts: List[Attempt] = []
        for data, data_format in readings:
            if data.startswith(SALTED) and len(data) > 16 and derivation in ("auto",) + OPENSSL_KDFS:
                attempts.extend(self._decode_openssl(data, data_format, algorithms, modes, key_raw, derivation))
                if derivation != "auto":
                    continue
            if derivation in OPENSSL_KDFS:
                continue
            for key, key_label in key_readings(key_raw, key_format):
                for algo in algorithms:
                    for fitted, how in fitted_keys(key, algo, derivation):
                        if algo.name == "rc4":
                            for d in sorted({drop, 0, 768, 3072}) if drop == 0 and algorithm == "auto" else [drop]:
                                plain = rc4(fitted, data, d)
                                self._keep(attempts, plain, data_format, algo, "flux", fitted, key_label, how,
                                           None, "", extra={"rc4_drop": d} if d else {})
                            continue
                        for m in modes:
                            for iv, iv_label, payload in self._iv_options(m, algo, data, ivs_given):
                                found = block_decrypt(algo, fitted, m, iv, payload)
                                if found:
                                    self._keep(attempts, found[0], data_format, algo, m, fitted, key_label, how,
                                               iv, iv_label, padding=found[1])
        return attempts

    @staticmethod
    def _iv_options(mode: str, algo: Algorithm, data: bytes, given: List[bytes]) -> Iterable[Tuple[bytes, str, bytes]]:
        if mode == "ecb":
            yield b"", "", data
            return
        size = algo.block
        for iv in given:
            if len(iv) == size:
                yield iv, "donné", data
        if not given:
            yield b"\0" * size, "zéros", data
            if len(data) > size:
                yield data[:size], "en tête du chiffré", data[size:]

    def _decode_openssl(self, data, data_format, algorithms, modes, key_raw, derivation) -> List[Attempt]:
        salt, payload = data[8:16], data[16:]
        kdfs = OPENSSL_KDFS if derivation == "auto" else (derivation,)
        names = {a.name for a in algorithms}
        attempts: List[Attempt] = []
        for kdf in kdfs:
            for algo_name, key_size, m in OPENSSL_CIPHERS:
                if algo_name not in names or (m not in modes):
                    continue
                algo = ALGORITHMS[algo_name]
                key, iv = derive(key_raw.encode("utf-8"), salt, key_size, algo.block, kdf)
                found = block_decrypt(algo, key, m, iv, payload)
                if found and found[1] != "zéros":
                    self._keep(attempts, found[0], data_format, algo, m, key, "phrase de passe", KDF_LABELS[kdf],
                               iv, "dérivé", padding=found[1], extra={"key_derivation": kdf, "salt": salt.hex()})
        return attempts

    @staticmethod
    def _keep(attempts, plain, data_format, algo, mode, key, key_label, how, iv, iv_label, padding="", extra=None):
        quality, text = readable(plain)
        # un texte court se lit plus souvent par hasard dans du bruit : il doit être plus propre
        if quality < (MIN_PRINTABLE if len(plain) >= 16 else MIN_PRINTABLE_SHORT) or not text.strip():
            return
        if padding == "PKCS#7":
            quality += 0.05
        parameters = {"mode": "decode", "algorithm": algo.name, "block_mode": mode if mode != "flux" else "",
                      "key_hex": key.hex(), "iv_hex": iv.hex() if iv else ""}
        metadata = {"description": f"{algo.label}-{8 * len(key)}" + (f" {mode.upper()}" if mode != "flux" else ""),
                    "input_format": data_format, "key_reading": key_label, "key_fit": how}
        if iv_label:
            metadata["iv"] = iv_label
        if padding:
            metadata["padding"] = padding
        if extra:
            parameters.update({k: v for k, v in extra.items() if k == "key_derivation" or k == "rc4_drop"})
            metadata.update(extra)
        attempts.append(Attempt(quality, text, parameters, metadata))

    def _results(self, attempts: List[Attempt], start: float) -> Dict[str, Any]:
        if not attempts:
            return self._error_response(
                "Aucune combinaison (algorithme, mode, IV, ajustement de la clé) ne donne un texte lisible : "
                "vérifiez la clé, ou précisez l'algorithme, le mode et l'IV.", start)
        attempts.sort(key=lambda a: a.quality, reverse=True)
        results, seen = [], set()
        texts = [a.text for a in attempts]
        for attempt in attempts:
            if attempt.text in seen:
                continue
            # IV pris en tête du chiffré : la même lecture privée de son premier bloc
            if any(len(t) > len(attempt.text) and t.endswith(attempt.text) for t in texts):
                continue
            seen.add(attempt.text)
            confidence = round(max(0.3, min(0.95, attempt.quality - 0.1 * len(results))), 3)
            results.append(self._make_result(attempt.text, confidence, attempt.parameters, attempt.metadata,
                                             result_id=f"result_{len(results) + 1}"))
            if len(results) >= MAX_RESULTS:
                break
        best = results[0]
        return self._ok_response(results, f"{best['metadata']['description']} : {best['text_output'][:80]}", start)

    # ------------------------------------------------------------------
    def _encode(self, text, algorithm, block_mode, key_raw, key_format, derivation, iv_raw, drop, output_format, start):
        algo = ALGORITHMS["aes" if algorithm == "auto" else algorithm]
        mode = "cbc" if block_mode == "auto" else block_mode
        data = text.encode("utf-8")
        parameters: Dict[str, Any] = {"mode": "encode", "algorithm": algo.name, "block_mode": mode if algo.block > 1 else ""}
        metadata: Dict[str, Any] = {}
        if derivation in OPENSSL_KDFS:
            choices = [c for c in OPENSSL_CIPHERS if c[0] == algo.name and c[2] == mode]
            if not choices:
                raise ValueError("Format OpenSSL : AES (CBC ou CTR), 3DES, DES ou Blowfish en CBC.")
            _name, key_size, _m = choices[0]
            salt = os.urandom(8)
            key, iv = derive(key_raw.encode("utf-8"), salt, key_size, algo.block, derivation)
            raw = SALTED + salt + block_encrypt(algo, key, mode, iv, data)
            parameters["key_derivation"] = derivation
            metadata = {"description": f"{algo.label}-{8 * key_size} {mode.upper()}, {KDF_LABELS[derivation]}",
                        "note": "format OpenSSL / CryptoJS : sel aléatoire, clé et IV dérivés de la phrase de passe"}
        else:
            readings = key_readings(key_raw, key_format)
            key_bytes = readings[0][0] if key_format != "auto" else self._best_key(readings, algo)
            fitted = fitted_keys(key_bytes, algo, "raw" if derivation == "auto" else derivation)
            if not fitted:
                sizes = algo.key_sizes if algo.name not in ("rc4", "blowfish") else (f"{algo.key_sizes[0]} à {algo.key_sizes[-1]}",)
                raise ValueError(f"Clé de {len(key_bytes)} octets : {algo.label} demande {', '.join(map(str, sizes))} octets "
                                 "(ou choisissez un ajustement : zéros, SHA-256…).")
            key, how = fitted[0]
            parameters["key_hex"] = key.hex()
            metadata = {"description": f"{algo.label}-{8 * len(key)}" + (f" {mode.upper()}" if algo.block > 1 else ""),
                        "key_fit": how}
            if algo.name == "rc4":
                raw = rc4(key, data, drop)
                if drop:
                    parameters["rc4_drop"] = drop
            else:
                iv = b""
                prefix = b""
                if mode != "ecb":
                    ivs = [v for v, _f in key_readings(iv_raw, "auto") if len(v) == algo.block] if iv_raw.strip() else []
                    if iv_raw.strip() and not ivs:
                        raise ValueError(f"L'IV doit faire {algo.block} octets.")
                    if ivs:
                        iv = ivs[0]
                    else:
                        iv = os.urandom(algo.block)
                        prefix = iv
                        metadata["note"] = "IV aléatoire placé en tête du chiffré"
                    parameters["iv_hex"] = iv.hex()
                raw = prefix + block_encrypt(algo, key, mode, iv, data)
        output = raw.hex() if output_format == "hex" else base64.b64encode(raw).decode("ascii")
        return self._ok_response([self._make_result(output, 1.0, parameters, metadata)], metadata["description"], start)

    @staticmethod
    def _best_key(readings: List[Tuple[bytes, str]], algo: Algorithm) -> bytes:
        """En automatique : la lecture de la clé qui a déjà la bonne taille, sinon le texte."""
        for value, _label in readings:
            if len(value) in algo.key_sizes:
                return value
        return readings[0][0]


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return ModernCipherPlugin().execute(inputs)
