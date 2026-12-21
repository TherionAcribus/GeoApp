"""Empreintes absentes de ``hashlib`` (OpenSSL 3 a retiré MD4 et Whirlpool,
et ``sha3_*`` n'est pas le Keccak d'origine), écrites en Python pur
d'après leurs spécifications :

- **MD4** : RFC 1320 ;
- **Keccak-224/256/384/512** : la permutation Keccak-f[1600] avec le
  bourrage d'origine (octet 0x01), celui d'Ethereum et des outils en ligne
  d'avant FIPS 202 ; SHA-3 ne diffère que par le bourrage (0x06) ;
- **Whirlpool** : version finale ISO/IEC 10118-3 (boîte S construite à
  partir des mini-boîtes E, E⁻¹ et R de la spécification).

Elles sont 20 à 100 fois plus lentes que les fonctions natives : le plugin
ne les essaie qu'après celles-ci en mode automatique.
"""

from __future__ import annotations

import struct
from typing import Callable, List

_MASK32 = 0xFFFFFFFF
_MASK64 = 0xFFFFFFFFFFFFFFFF


# ----------------------------------------------------------------------
# MD4 (RFC 1320)
# ----------------------------------------------------------------------
def _rotl32(value: int, shift: int) -> int:
    return ((value << shift) | (value >> (32 - shift))) & _MASK32


_MD4_ROUND2_ORDER = (0, 4, 8, 12, 1, 5, 9, 13, 2, 6, 10, 14, 3, 7, 11, 15)
_MD4_ROUND3_ORDER = (0, 8, 4, 12, 2, 10, 6, 14, 1, 9, 5, 13, 3, 11, 7, 15)


def md4(data: bytes) -> bytes:
    length_bits = (len(data) * 8) & _MASK64
    message = data + b"\x80" + b"\x00" * ((55 - len(data)) % 64) + struct.pack("<Q", length_bits)
    a0, b0, c0, d0 = 0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476
    for offset in range(0, len(message), 64):
        x = struct.unpack_from("<16I", message, offset)
        a, b, c, d = a0, b0, c0, d0
        for i in range(16):  # tour 1 : F(b, c, d) = (b & c) | (~b & d)
            shift = (3, 7, 11, 19)[i % 4]
            a = _rotl32((a + ((b & c) | (~b & d)) + x[i]) & _MASK32, shift)
            a, b, c, d = d, a, b, c
        for i, k in enumerate(_MD4_ROUND2_ORDER):  # tour 2 : majorité
            shift = (3, 5, 9, 13)[i % 4]
            a = _rotl32((a + ((b & c) | (b & d) | (c & d)) + x[k] + 0x5A827999) & _MASK32, shift)
            a, b, c, d = d, a, b, c
        for i, k in enumerate(_MD4_ROUND3_ORDER):  # tour 3 : ou exclusif
            shift = (3, 9, 11, 15)[i % 4]
            a = _rotl32((a + (b ^ c ^ d) + x[k] + 0x6ED9EBA1) & _MASK32, shift)
            a, b, c, d = d, a, b, c
        a0 = (a0 + a) & _MASK32
        b0 = (b0 + b) & _MASK32
        c0 = (c0 + c) & _MASK32
        d0 = (d0 + d) & _MASK32
    return struct.pack("<4I", a0, b0, c0, d0)


# ----------------------------------------------------------------------
# Keccak-f[1600]
# ----------------------------------------------------------------------
def _keccak_round_constants() -> List[int]:
    constants = []
    lfsr = 1
    for _ in range(24):
        constant = 0
        for j in range(7):
            lfsr = ((lfsr << 1) ^ ((lfsr >> 7) * 0x71)) & 0xFF
            if lfsr & 2:
                constant ^= 1 << ((1 << j) - 1)
        constants.append(constant)
    return constants


def _keccak_rho_pi() -> List[tuple]:
    """(destination, source, rotation) dans le tableau à plat index x + 5y."""
    steps = []
    x, y = 1, 0
    for t in range(24):
        nx, ny = y, (2 * x + 3 * y) % 5
        steps.append((x + 5 * y, nx + 5 * ny, ((t + 1) * (t + 2) // 2) % 64))
        x, y = nx, ny
    return steps


_KECCAK_RC = _keccak_round_constants()
_KECCAK_RHO_PI = _keccak_rho_pi()


def _keccak_f(lanes: List[int]) -> None:
    for round_constant in _KECCAK_RC:
        # θ
        c = [lanes[x] ^ lanes[x + 5] ^ lanes[x + 10] ^ lanes[x + 15] ^ lanes[x + 20] for x in range(5)]
        for x in range(5):
            right = c[(x + 1) % 5]
            d = c[(x + 4) % 5] ^ (((right << 1) | (right >> 63)) & _MASK64)
            for y in range(0, 25, 5):
                lanes[x + y] ^= d
        # ρ et π : la voie (x, y) part en (y, 2x + 3y), tournée
        current = lanes[1]
        for _source, destination, rotation in _KECCAK_RHO_PI:
            moved = lanes[destination]
            lanes[destination] = ((current << rotation) | (current >> (64 - rotation))) & _MASK64 if rotation else current
            current = moved
        # χ
        for y in range(0, 25, 5):
            row = lanes[y:y + 5]
            for x in range(5):
                lanes[y + x] = row[x] ^ ((~row[(x + 1) % 5]) & row[(x + 2) % 5])
        # ι
        lanes[0] ^= round_constant


def keccak(data: bytes, output_bytes: int, padding: int = 0x01) -> bytes:
    """Éponge Keccak[c = 2 × sortie] ; ``padding`` 0x01 = Keccak d'origine, 0x06 = SHA-3."""
    rate = 200 - 2 * output_bytes
    padded = bytearray(data)
    padded.append(padding)
    padded.extend(b"\x00" * (-len(padded) % rate))
    padded[-1] |= 0x80
    lanes = [0] * 25
    words = rate // 8
    for offset in range(0, len(padded), rate):
        block = struct.unpack_from(f"<{words}Q", padded, offset)
        for i in range(words):
            lanes[i] ^= block[i]
        _keccak_f(lanes)
    return struct.pack("<25Q", *lanes)[:output_bytes]


def keccak_function(output_bytes: int) -> Callable[[bytes], bytes]:
    return lambda data: keccak(data, output_bytes)


# ----------------------------------------------------------------------
# Whirlpool (ISO/IEC 10118-3)
# ----------------------------------------------------------------------
_E = (0x1, 0xB, 0x9, 0xC, 0xD, 0x6, 0xF, 0x3, 0xE, 0x8, 0x7, 0x4, 0xA, 0x2, 0x5, 0x0)
_R = (0x7, 0xC, 0xB, 0xD, 0xE, 0x4, 0x9, 0xF, 0x6, 0x3, 0x8, 0xA, 0x2, 0x5, 0x1, 0x0)
_E_INV = tuple(_E.index(i) for i in range(16))


def _whirlpool_sbox() -> List[int]:
    box = []
    for value in range(256):
        high, low = _E[value >> 4], _E_INV[value & 0xF]
        middle = _R[high ^ low]
        box.append((_E[high ^ middle] << 4) | _E_INV[low ^ middle])
    return box


def _gf_mul(a: int, b: int) -> int:
    """Produit dans GF(2^8) modulo x^8 + x^4 + x^3 + x^2 + 1 (0x11D)."""
    result = 0
    while b:
        if b & 1:
            result ^= a
        a <<= 1
        if a & 0x100:
            a ^= 0x11D
        b >>= 1
    return result


_W_SBOX = _whirlpool_sbox()
_W_ROW = (0x01, 0x01, 0x04, 0x01, 0x08, 0x05, 0x02, 0x09)  # matrice circulante cir(1, 1, 4, 1, 8, 5, 2, 9)
_W_C0 = [
    int.from_bytes(bytes(_gf_mul(_W_SBOX[x], coefficient) for coefficient in _W_ROW), "big")
    for x in range(256)
]
_W_TABLES = [
    [((word >> (8 * t)) | (word << (64 - 8 * t))) & _MASK64 if t else word for word in _W_C0]
    for t in range(8)
]
_W_RC = [int.from_bytes(bytes(_W_SBOX[8 * r:8 * r + 8]), "big") for r in range(10)]


def _whirlpool_rho(state: List[int]) -> List[int]:
    c0, c1, c2, c3, c4, c5, c6, c7 = _W_TABLES
    return [
        c0[state[i] >> 56]
        ^ c1[(state[(i - 1) & 7] >> 48) & 0xFF]
        ^ c2[(state[(i - 2) & 7] >> 40) & 0xFF]
        ^ c3[(state[(i - 3) & 7] >> 32) & 0xFF]
        ^ c4[(state[(i - 4) & 7] >> 24) & 0xFF]
        ^ c5[(state[(i - 5) & 7] >> 16) & 0xFF]
        ^ c6[(state[(i - 6) & 7] >> 8) & 0xFF]
        ^ c7[state[(i - 7) & 7] & 0xFF]
        for i in range(8)
    ]


def whirlpool(data: bytes) -> bytes:
    length_bits = len(data) * 8
    message = data + b"\x80" + b"\x00" * ((31 - len(data)) % 64) + length_bits.to_bytes(32, "big")
    digest = [0] * 8
    for offset in range(0, len(message), 64):
        block = list(struct.unpack_from(">8Q", message, offset))
        key = digest[:]
        state = [block[i] ^ key[i] for i in range(8)]
        for round_constant in _W_RC:
            key = _whirlpool_rho(key)
            key[0] ^= round_constant
            state = _whirlpool_rho(state)
            state = [state[i] ^ key[i] for i in range(8)]
        digest = [digest[i] ^ state[i] ^ block[i] for i in range(8)]
    return struct.pack(">8Q", *digest)
