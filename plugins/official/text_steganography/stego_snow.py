"""SNOW : message caché dans les espaces et tabulations en fin de ligne.

Portage en Python de SNOW de Matthew Kwan (http://www.darkside.com.au/snow/, version du
16 juin 2013, licence Apache 2.0) : même codage des blancs, même compression de Huffman
(``-C``), même chiffrement ICE en mode CFB à 1 bit (``-p``). Un texte produit par
``snow -C -p mot_de_passe`` se relit donc ici, et inversement.

Codage : le message est découpé en groupes de 3 bits ; chaque groupe s'écrit en fin de ligne
comme 0 à 7 espaces (une tabulation seule pour 0), deux groupes sur la même ligne étant
séparés par une tabulation. Une première tabulation marque le début des données.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

LINE_LENGTH = 80

# ─────────────────────────────────────────────────────────────────────────────
# Chiffre ICE (Information Concealment Engine), Matthew Kwan 1997
# ─────────────────────────────────────────────────────────────────────────────

_SMOD = ((333, 313, 505, 369), (379, 375, 319, 391), (361, 445, 451, 397), (397, 425, 395, 505))
_SXOR = ((0x83, 0x85, 0x9B, 0xCD), (0xCC, 0xA7, 0xAD, 0x41), (0x4B, 0x2E, 0xD4, 0x33), (0xEA, 0xCB, 0x2E, 0x04))
_PBOX = (
    0x00000001, 0x00000080, 0x00000400, 0x00002000, 0x00080000, 0x00200000, 0x01000000, 0x40000000,
    0x00000008, 0x00000020, 0x00000100, 0x00004000, 0x00010000, 0x00800000, 0x04000000, 0x20000000,
    0x00000004, 0x00000010, 0x00000200, 0x00008000, 0x00020000, 0x00400000, 0x08000000, 0x10000000,
    0x00000002, 0x00000040, 0x00000800, 0x00001000, 0x00040000, 0x00100000, 0x02000000, 0x80000000,
)
_KEYROT = (0, 1, 2, 3, 2, 1, 3, 0, 1, 3, 2, 0, 3, 1, 0, 2)
_SBOX: List[List[int]] = []


def _gf_mult(a: int, b: int, m: int) -> int:
    res = 0
    while b:
        if b & 1:
            res ^= a
        a <<= 1
        b >>= 1
        if a >= 256:
            a ^= m
    return res


def _gf_exp7(b: int, m: int) -> int:
    if b == 0:
        return 0
    x = _gf_mult(b, b, m)
    x = _gf_mult(b, x, m)
    x = _gf_mult(x, x, m)
    return _gf_mult(b, x, m)


def _perm32(x: int) -> int:
    res = 0
    index = 0
    while x:
        if x & 1:
            res |= _PBOX[index]
        index += 1
        x >>= 1
    return res


def _sboxes() -> List[List[int]]:
    if not _SBOX:
        for box, shift in enumerate((24, 16, 8, 0)):
            table = []
            for i in range(1024):
                col = (i >> 1) & 0xFF
                row = (i & 0x1) | ((i & 0x200) >> 8)
                table.append(_perm32(_gf_exp7(col ^ _SXOR[box][row], _SMOD[box][row]) << shift))
            _SBOX.append(table)
    return _SBOX


class IceKey:
    """Clé ICE de niveau ``level`` (0 = Thin-ICE, 8 tours ; n >= 1 : 16·n tours)."""

    def __init__(self, level: int) -> None:
        self.sbox = _sboxes()
        if level < 1:
            self.size, self.rounds = 1, 8
        else:
            self.size, self.rounds = level, level * 16
        self.schedule: List[List[int]] = [[0, 0, 0] for _ in range(self.rounds)]

    def _build(self, kb: List[int], n: int, keyrot: Tuple[int, ...]) -> None:
        for i in range(8):
            kr = keyrot[i]
            subkey = [0, 0, 0]
            for j in range(15):
                for k in range(4):
                    index = (kr + k) & 3
                    bit = kb[index] & 1
                    subkey[j % 3] = (subkey[j % 3] << 1) | bit
                    kb[index] = (kb[index] >> 1) | ((bit ^ 1) << 15)
            self.schedule[n + i] = subkey

    def set(self, key: bytes) -> None:
        if self.rounds == 8:
            kb = [0, 0, 0, 0]
            for i in range(4):
                kb[3 - i] = (key[i * 2] << 8) | key[i * 2 + 1]
            self._build(kb, 0, _KEYROT)
            return
        for i in range(self.size):
            kb = [0, 0, 0, 0]
            for j in range(4):
                kb[3 - j] = (key[i * 8 + j * 2] << 8) | key[i * 8 + j * 2 + 1]
            self._build(kb, i * 8, _KEYROT)
            self._build(kb, self.rounds - 8 - i * 8, _KEYROT[8:])

    def _f(self, p: int, sk: List[int]) -> int:
        tl = ((p >> 16) & 0x3FF) | (((p >> 14) | (p << 18)) & 0xFFC00)
        tr = (p & 0x3FF) | ((p << 2) & 0xFFC00)
        al = sk[2] & (tl ^ tr)
        ar = al ^ tr
        al ^= tl
        al ^= sk[0]
        ar ^= sk[1]
        s0, s1, s2, s3 = self.sbox
        return s0[al >> 10] | s1[al & 0x3FF] | s2[ar >> 10] | s3[ar & 0x3FF]

    def encrypt_block(self, block: int) -> int:
        """Chiffre un bloc de 64 bits (entier gros-boutiste)."""
        left, right = block >> 32, block & 0xFFFFFFFF
        for i in range(0, self.rounds, 2):
            left ^= self._f(right, self.schedule[i])
            right ^= self._f(left, self.schedule[i + 1])
        return (right << 32) | left

    def encrypt(self, data: bytes) -> bytes:
        return self.encrypt_block(int.from_bytes(data[:8], "big")).to_bytes(8, "big")


class _CfbBits:
    """Chiffrement ICE de SNOW : CFB à 1 bit, vecteur initial tiré du mot de passe."""

    def __init__(self, password: str) -> None:
        raw = password.encode("utf-8")
        level = (len(raw) * 7 + 63) // 64
        level = 1 if level == 0 else min(level, 128)
        self.key = IceKey(level)
        buf = bytearray(1024)
        i = 0
        for byte in raw:
            c = byte & 0x7F
            idx, bit = i // 8, i & 7
            if bit == 0:
                buf[idx] = (c << 1) & 0xFF
            elif bit == 1:
                buf[idx] |= c
            else:
                buf[idx] |= c >> (bit - 1)
                buf[idx + 1] = (c << (9 - bit)) & 0xFF
            i += 7
            if i > 8184:
                break
        self.key.set(bytes(buf))
        self.iv = self.key.encrypt_block(int.from_bytes(bytes(buf[:8]), "big"))

    def _mask(self) -> int:
        return self.key.encrypt_block(self.iv) >> 63

    def decrypt(self, bit: int) -> int:
        plain = bit ^ self._mask()
        self.iv = ((self.iv << 1) & 0xFFFFFFFFFFFFFFFF) | bit
        return plain

    def encrypt(self, bit: int) -> int:
        cipher = bit ^ self._mask()
        self.iv = ((self.iv << 1) & 0xFFFFFFFFFFFFFFFF) | cipher
        return cipher


# ─────────────────────────────────────────────────────────────────────────────
# Compression de Huffman de SNOW (table fixe pour l'anglais, huffcode.h)
# ─────────────────────────────────────────────────────────────────────────────

HUFFMAN_CODES = (
    '010011101110011001000', '010011101110011001001', '010011101110011001010', '010011101110011001011',
    '010011101110011001100', '010011101110011001101', '010011101110011001110', '010011101110011001111',
    '101100010101', '0100100', '101101', '010011101110011010000',
    '0100111011100111', '010011101110011010001', '010011101110011010010', '010011101110011010011',
    '010011101110011010100', '010011101110011010101', '010011101110011010110', '010011101110011010111',
    '010011101110011011000', '010011101110011011001', '010011101110011011010', '010011101110011011011',
    '010011101110011011100', '010011101110011011101', '010011101110011011110', '010011101110001',
    '010011101110011011111', '01001110111000000000', '01001110111000000001', '01001110111000000010',
    '111', '0100101000', '101100100', '10111111111',
    '101111010010', '1011000101000', '0010100010101', '00101011',
    '101111110', '00100011', '010010101', '101111010011',
    '1010110', '10111110', '101000', '101111001',
    '0010000', '01001011', '101100101', '001010101',
    '001010011', '1011110111', '1011001100', '0100101001',
    '1010011001', '001010000', '101111000', '10111111110',
    '01001110110', '10100101010', '10111101000', '1010010100',
    '0010100011', '01001111', '1011110110', '101100011',
    '101001101', '00100010', '001010010', '1011000000',
    '1011001101', '0111000', '10110000011', '10110001011',
    '001010100', '101100111', '101001011', '101100001',
    '010011100', '1010011110001', '101001110', '10100100',
    '10101110', '1011110101', '10100111101', '1011000100',
    '10110000010', '0100111010', '010011101111', '101001111001',
    '001010001011', '101001010111', '1011000101001', '10111111100',
    '00101000100', '0101', '001001', '110110',
    '01000', '1100', '101010', '011101',
    '10001', '0011', '1010011111', '0100110',
    '01111', '101110', '0001', '0110',
    '100001', '10111111101', '11010', '0000',
    '1001', '110111', '0111001', '001011',
    '10101111', '100000', '1010011000', '1010011110000',
    '101001010110', '0100111011101', '0010100010100', '01001110111000000011',
    '010011101110000001000', '010011101110000001001', '010011101110000001010', '010011101110000001011',
    '010011101110000001100', '010011101110000001101', '010011101110000001110', '010011101110000001111',
    '010011101110000010000', '010011101110000010001', '010011101110000010010', '010011101110000010011',
    '010011101110000010100', '010011101110000010101', '010011101110000010110', '010011101110000010111',
    '010011101110000011000', '010011101110000011001', '010011101110000011010', '010011101110000011011',
    '010011101110000011100', '010011101110000011101', '010011101110000011110', '010011101110000011111',
    '010011101110000100000', '010011101110000100001', '010011101110000100010', '010011101110000100011',
    '010011101110000100100', '010011101110000100101', '010011101110000100110', '010011101110000100111',
    '010011101110000101000', '010011101110000101001', '010011101110000101010', '010011101110000101011',
    '010011101110000101100', '010011101110000101101', '010011101110000101110', '010011101110000101111',
    '010011101110000110000', '010011101110000110001', '010011101110000110010', '010011101110000110011',
    '010011101110000110100', '010011101110000110101', '010011101110000110110', '010011101110000110111',
    '010011101110000111000', '010011101110000111001', '010011101110000111010', '010011101110000111011',
    '010011101110000111100', '010011101110000111101', '010011101110000111110', '010011101110000111111',
    '010011101110010000000', '010011101110010000001', '010011101110010000010', '010011101110010000011',
    '010011101110010000100', '010011101110010000101', '010011101110010000110', '010011101110010000111',
    '010011101110010001000', '010011101110010001001', '010011101110010001010', '010011101110010001011',
    '010011101110010001100', '010011101110010001101', '010011101110010001110', '010011101110010001111',
    '010011101110010010000', '010011101110010010001', '010011101110010010010', '010011101110010010011',
    '010011101110010010100', '010011101110010010101', '010011101110010010110', '010011101110010010111',
    '010011101110010011000', '010011101110010011001', '010011101110010011010', '010011101110010011011',
    '010011101110010011100', '010011101110010011101', '010011101110010011110', '010011101110010011111',
    '010011101110010100000', '010011101110010100001', '010011101110010100010', '010011101110010100011',
    '010011101110010100100', '010011101110010100101', '010011101110010100110', '010011101110010100111',
    '010011101110010101000', '010011101110010101001', '010011101110010101010', '010011101110010101011',
    '010011101110010101100', '010011101110010101101', '010011101110010101110', '010011101110010101111',
    '010011101110010110000', '010011101110010110001', '010011101110010110010', '010011101110010110011',
    '010011101110010110100', '010011101110010110101', '010011101110010110110', '010011101110010110111',
    '010011101110010111000', '010011101110010111001', '010011101110010111010', '010011101110010111011',
    '010011101110010111100', '010011101110010111101', '010011101110010111110', '010011101110010111111',
    '010011101110011000000', '010011101110011000001', '010011101110011000010', '010011101110011000011',
    '010011101110011000100', '010011101110011000101', '010011101110011000110', '010011101110011000111',
)
_HUFFMAN_DECODE: Dict[str, int] = {code: value for value, code in enumerate(HUFFMAN_CODES)}


# ─────────────────────────────────────────────────────────────────────────────
# Lecture
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class SnowResult:
    data: bytes
    bits: int            # bits lus dans les blancs
    residual: int        # bits restés en attente à la fin (0 à 2 normalement, plus si erreur)
    lines: int           # lignes porteuses de données


def trailing_whitespace(line: str) -> str:
    stripped = line.rstrip(" \t")
    return line[len(stripped):]


def extract_bits(text: str, skip_blank_lines: bool = False) -> Tuple[List[int], int]:
    """Bits cachés en fin de ligne, comme ``message_extract`` de SNOW."""
    bits: List[int] = []
    started = False
    lines = 0
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        tail = trailing_whitespace(line)
        if not tail:
            continue
        if skip_blank_lines and len(tail) == len(line):
            continue
        if not started:
            if tail[0] != "\t":
                continue
            started = True
            tail = tail[1:]
            if not tail:
                continue
        lines += 1
        spaces = 0
        for char in tail:
            if char == " ":
                spaces += 1
            else:
                bits.extend(_value_bits(spaces))
                spaces = 0
        if spaces:
            bits.extend(_value_bits(spaces))
    return bits, lines


def _value_bits(spaces: int) -> List[int]:
    if spaces > 7:
        raise ValueError(f"{spaces} espaces de suite : ce n'est pas du SNOW")
    return [spaces & 1, (spaces >> 1) & 1, (spaces >> 2) & 1]


def decode(text: str, password: str = "", compressed: bool = False,
           skip_blank_lines: bool = False) -> Optional[SnowResult]:
    bits, lines = extract_bits(text, skip_blank_lines)
    if not bits:
        return None
    cipher = _CfbBits(password) if password else None
    out = bytearray()
    value = count = 0
    pending = ""
    for bit in bits:
        if cipher:
            bit = cipher.decrypt(bit)
        if compressed:
            pending += "1" if bit else "0"
            byte = _HUFFMAN_DECODE.get(pending)
            if byte is None:
                if len(pending) > 21:
                    return SnowResult(bytes(out), len(bits), len(pending), lines)
                continue
            pending = ""
            out.append(byte)
            continue
        value = (value << 1) | bit
        count += 1
        if count == 8:
            out.append(value)
            value = count = 0
    residual = len(pending) if compressed else count
    return SnowResult(bytes(out), len(bits), residual, lines)


def has_snow_marker(text: str) -> bool:
    """Une ligne au moins se termine par des blancs contenant une tabulation."""
    for line in text.replace("\r", "\n").split("\n"):
        if "\t" in trailing_whitespace(line):
            return True
    return False


# ─────────────────────────────────────────────────────────────────────────────
# Écriture (portage de encode.c)
# ─────────────────────────────────────────────────────────────────────────────

def _tabpos(n: int) -> int:
    return (n + 8) & ~7


class _Encoder:
    def __init__(self, cover: str, line_length: int) -> None:
        self.cover = [line.rstrip(" \t\r\n") for line in cover.replace("\r\n", "\n").split("\n")]
        if cover.endswith("\n"):
            self.cover.pop()
        self.line_length = line_length
        self.out: List[str] = []
        self.buffer = ""
        self.column = 0
        self.loaded = False
        self.first_tab = False
        self.needs_tab = False
        self.extra_lines = 0
        self.value = 0
        self.count = 0

    def _load(self) -> None:
        if self.cover:
            self.buffer = self.cover.pop(0)
        else:
            self.buffer = ""
            self.extra_lines += 1
        self.column = 0
        for char in self.buffer:
            self.column = _tabpos(self.column) if char == "\t" else self.column + 1
        self.loaded = True
        self.needs_tab = False

    def _append(self, nsp: int) -> bool:
        col = self.column
        if self.needs_tab:
            col = _tabpos(col)
        col = _tabpos(col) if nsp == 0 else col + nsp
        if col >= self.line_length:
            return False
        if self.needs_tab:
            self.buffer += "\t"
            self.column = _tabpos(self.column)
        if nsp == 0:
            self.buffer += "\t"
            self.column = _tabpos(self.column)
            self.needs_tab = False
        else:
            self.buffer += " " * nsp
            self.column += nsp
            self.needs_tab = True
        return True

    def _write_value(self, val: int) -> None:
        if not self.loaded:
            self._load()
        if not self.first_tab:
            while _tabpos(self.column) >= self.line_length:
                self.out.append(self.buffer)
                self._load()
            self.buffer += "\t"
            self.column = _tabpos(self.column)
            self.first_tab = True
        nspc = ((val & 1) << 2) | (val & 2) | ((val & 4) >> 2)
        while not self._append(nspc):
            self.out.append(self.buffer)
            self._load()

    def bit(self, bit: int) -> None:
        self.value = (self.value << 1) | bit
        self.count += 1
        if self.count == 3:
            self._write_value(self.value)
            self.value = self.count = 0

    def finish(self) -> str:
        if self.count:
            while self.count < 3:
                self.value <<= 1
                self.count += 1
            self._write_value(self.value)
        if self.loaded:
            self.out.append(self.buffer)
        self.out.extend(self.cover)
        return "".join(line + "\n" for line in self.out)


def encode(message: bytes, cover: str, password: str = "", compressed: bool = False,
           line_length: int = LINE_LENGTH) -> Tuple[str, int]:
    """Cache ``message`` dans ``cover`` ; renvoie le texte et le nombre de lignes ajoutées."""
    encoder = _Encoder(cover, line_length)
    cipher = _CfbBits(password) if password else None
    bits: List[int] = []
    for byte in message:
        if compressed:
            bits.extend(int(char) for char in HUFFMAN_CODES[byte])
        else:
            bits.extend((byte >> (7 - i)) & 1 for i in range(8))
    for bit in bits:
        encoder.bit(cipher.encrypt(bit) if cipher else bit)
    return encoder.finish(), encoder.extra_lines
