"""Codes postaux à 4 états : RM4SCC (Royal Mail), KIX (PostNL), Australia Post
4-State Customer Barcode et Intelligent Mail Barcode (USPS).

Une barre vaut F (pleine : ascendante + descendante), A (ascendante),
D (descendante) ou T (« tracker », la partie centrale seule). Toutes les
fonctions de ce module travaillent sur des chaînes de lettres F, A, D, T.

Sources (vecteurs de test dans ``test_four_state_postal.py``) :

- RM4SCC / KIX : matrice 6 x 6 (motif haut = rangée, motif bas = colonne),
  somme de contrôle des rangées et des colonnes modulo 6 ; KIX sans barres
  de début/fin ni contrôle (Wikipédia « RM4SCC ») ;
- Australia Post : « Customer Barcoding Technical Specifications »
  (Australia Post, révision du 3 août 2012) — tables N et C, conversion
  barres -> décimal, Reed-Solomon sur GF(64) (polynôme primitif
  1 + x + x^6, générateur (x-α)(x-α²)(x-α³)(x-α⁴)) ;
- Intelligent Mail : spécification USPS-B-3200 révision H (avril 2015) —
  routage, CRC-11 (0xF35), mots de code, tables 5 parmi 13 et 2 parmi 13,
  table de correspondance des 65 barres.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

BARS = "FADT"
# F = haut + bas, A = haut, D = bas, T = ni l'un ni l'autre
_BAR_BITS = {"F": (1, 1), "A": (1, 0), "D": (0, 1), "T": (0, 0)}
_BITS_BAR = {bits: bar for bar, bits in _BAR_BITS.items()}


def bar(ascender: int, descender: int) -> str:
    return _BITS_BAR[(1 if ascender else 0, 1 if descender else 0)]


def flip(bars: str) -> str:
    """Code lu à l'envers (tourné de 180°) : ordre inversé, haut et bas échangés."""
    return bars[::-1].translate(str.maketrans("AD", "DA"))


@dataclass
class Decoded:
    symbology: str  # rm4scc | kix | auspost | imb
    text: str  # contenu lisible
    valid: bool  # contrôle (somme, Reed-Solomon, CRC) vérifié
    fields: Dict[str, str] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)


# ----------------------------------------------------------------------
# RM4SCC et KIX
# ----------------------------------------------------------------------
_RM_PATTERNS = ("0011", "0101", "0110", "1001", "1010", "1100")  # valeurs 1 à 6 (1 = barre allongée)
_RM_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"  # rangée = motif haut, colonne = motif bas


def _rm_char_bars(char: str) -> str:
    index = _RM_CHARS.index(char)
    top, bottom = _RM_PATTERNS[index // 6], _RM_PATTERNS[index % 6]
    return "".join(bar(int(t), int(b)) for t, b in zip(top, bottom))


_RM_ENCODE = {char: _rm_char_bars(char) for char in _RM_CHARS}
_RM_DECODE = {bars: char for char, bars in _RM_ENCODE.items()}


def rm4scc_check(text: str) -> str:
    rows = sum(_RM_CHARS.index(c) // 6 + 1 for c in text)
    cols = sum(_RM_CHARS.index(c) % 6 + 1 for c in text)
    row, col = (rows % 6 or 6) - 1, (cols % 6 or 6) - 1
    return _RM_CHARS[row * 6 + col]


def encode_rm4scc(text: str, kix: bool = False) -> str:
    cleaned = re.sub(r"[^0-9A-Z]", "", text.upper())
    if not cleaned:
        raise ValueError("RM4SCC / KIX : chiffres et lettres A-Z seulement.")
    body = "".join(_RM_ENCODE[c] for c in cleaned)
    if kix:
        return body
    return "A" + body + _RM_ENCODE[rm4scc_check(cleaned)] + "F"


def _decode_rm_body(body: str) -> Optional[str]:
    if not body or len(body) % 4:
        return None
    chars = []
    for i in range(0, len(body), 4):
        char = _RM_DECODE.get(body[i:i + 4])
        if char is None:
            return None
        chars.append(char)
    return "".join(chars)


def decode_rm4scc(bars: str) -> Optional[Decoded]:
    if len(bars) < 10 or bars[0] != "A" or bars[-1] != "F":
        return None
    chars = _decode_rm_body(bars[1:-1])
    if not chars or len(chars) < 2:
        return None
    data, check = chars[:-1], chars[-1]
    valid = rm4scc_check(data) == check
    notes = [] if valid else [f"Caractère de contrôle {check}, attendu {rm4scc_check(data)}"]
    return Decoded("rm4scc", data, valid, {"check": check}, notes)


def decode_kix(bars: str) -> Optional[Decoded]:
    chars = _decode_rm_body(bars)
    if not chars:
        return None
    return Decoded("kix", chars, True, {}, ["KIX : pas de caractère de contrôle"])


# ----------------------------------------------------------------------
# Australia Post 4-State Customer Barcode
# ----------------------------------------------------------------------
_AP_VALUE = {"F": "0", "A": "1", "D": "2", "T": "3"}  # H (= F) 0, A 1, D 2, T 3
_AP_BAR = {v: k for k, v in _AP_VALUE.items()}
_AP_N = {str(d): code for d, code in enumerate(("00", "01", "02", "10", "11", "12", "20", "21", "22", "30"))}
_AP_N_DECODE = {code: d for d, code in _AP_N.items()}
_AP_C = dict(zip(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "000 001 002 010 011 012 020 021 022 100 101 102 110 111 112 120 121 122 200 201 202 210 211 212 220 221".split(),
))
_AP_C.update(zip("abcdefghijklmnopqrstuvwxyz", (
    "023 030 031 032 033 103 113 123 130 131 132 133 203 213 223 230 231 232 233 303 313 323 330 331 332 333"
).split()))
_AP_C.update(zip("0123456789", "222 300 301 302 310 311 312 320 321 322".split()))
_AP_C.update({" ": "003", "#": "013"})
_AP_C_DECODE = {code: char for char, code in _AP_C.items()}
AUSPOST_FORMATS = {  # FCC -> (nom, barres d'information client)
    "00": ("Null Customer Barcode", 0), "11": ("Standard Customer Barcode", 0),
    "59": ("Customer Barcode 2", 16), "62": ("Customer Barcode 3", 31),
    "45": ("Australia Post (usage interne)", 0), "87": ("Australia Post (usage interne)", 0),
    "92": ("Australia Post (usage interne)", 0), "18": ("Australia Post (usage interne)", 0),
    "33": ("Australia Post (usage interne)", 0), "44": ("Australia Post (usage interne)", 0),
    "52": ("Customer Business Reply Paid", 0), "67": ("Customer Business Reply Paid", 0),
    "70": ("Australia Post (usage interne)", 0), "72": ("International Business Reply Paid", 0),
    "77": ("International Business Reply Paid", 0),
}
_AP_LENGTH_FCC = {37: "11", 52: "59", 67: "62"}

# GF(64), polynôme primitif x^6 + x + 1, α = 000010
_GF_EXP = [0] * 126
_GF_LOG = [0] * 64
_value = 1
for _i in range(63):
    _GF_EXP[_i] = _GF_EXP[_i + 63] = _value
    _GF_LOG[_value] = _i
    _value <<= 1
    if _value & 0x40:
        _value ^= 0x43


def _gf_mul(a: int, b: int) -> int:
    if not a or not b:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator() -> List[int]:
    poly = [1]
    for power in range(1, 5):  # (x - α^i) ; en caractéristique 2, - = +
        root = _GF_EXP[power]
        poly = [a ^ _gf_mul(b, root) for a, b in zip(poly + [0], [0] + poly)]
    return poly  # coefficients, du terme de plus haut degré au terme constant


_RS_GEN = _rs_generator()


def auspost_parity(symbols: Sequence[int]) -> List[int]:
    """Les 4 symboles de parité (reste de info(x)·x^4 par le générateur)."""
    remainder = list(symbols) + [0, 0, 0, 0]
    for i in range(len(symbols)):
        coefficient = remainder[i]
        if coefficient:
            for j in range(1, 5):
                remainder[i + j] ^= _gf_mul(_RS_GEN[j], coefficient)
    return remainder[-4:]


def _ap_symbols(values: str) -> List[int]:
    return [int(values[i]) * 16 + int(values[i + 1]) * 4 + int(values[i + 2]) for i in range(0, len(values), 3)]


def encode_auspost(content: str, fcc: Optional[str] = None, customer_table: str = "C") -> str:
    """``content`` : DPID de 8 chiffres, suivi pour les formats 59 et 62 de l'information client."""
    digits = re.sub(r"\s+", "", content)
    dpid, customer = digits[:8], digits[8:]
    if not re.fullmatch(r"\d{8}", dpid):
        raise ValueError("Australia Post : le DPID doit faire 8 chiffres.")
    if fcc is None:
        fcc = "11" if not customer else ("59" if len(customer) <= (8 if customer_table == "N" else 5) else "62")
    if fcc not in AUSPOST_FORMATS:
        raise ValueError(f"Australia Post : code de format inconnu {fcc}.")
    info_bars = AUSPOST_FORMATS[fcc][1]
    values = "".join(_AP_N[d] for d in fcc + dpid)
    if info_bars:
        table = _AP_N if customer_table == "N" else _AP_C
        encoded = "".join(table[c] for c in customer if c in table)
        if len(encoded) > info_bars:
            raise ValueError(f"Information client trop longue pour le format {fcc} ({info_bars} barres).")
        values += encoded + "3" * (info_bars - len(encoded))
    elif customer:
        raise ValueError(f"Le format {fcc} n'a pas d'information client.")
    values += "3" * (-len(values) % 3)  # barre de remplissage (format 11)
    parity = auspost_parity(_ap_symbols(values))
    values += "".join(f"{p // 16}{p // 4 % 4}{p % 4}" for p in parity)
    return "".join(_AP_BAR[v] for v in "13" + values + "13")


def decode_auspost(bars: str) -> Optional[Decoded]:
    if len(bars) not in _AP_LENGTH_FCC or not (bars.startswith("AT") and bars.endswith("AT")):
        return None
    values = "".join(_AP_VALUE[b] for b in bars[2:-2])
    info, parity_values = values[:-12], values[-12:]
    fcc = "".join(_AP_N_DECODE.get(values[i:i + 2], "?") for i in (0, 2))
    dpid = "".join(_AP_N_DECODE.get(values[i:i + 2], "?") for i in range(4, 20, 2))
    symbols = _ap_symbols(info)
    expected = auspost_parity(symbols)
    actual = _ap_symbols(parity_values)
    valid = expected == actual and "?" not in fcc + dpid
    name = AUSPOST_FORMATS.get(fcc, ("format inconnu", 0))[0]
    fields = {"fcc": fcc, "format": name, "dpid": dpid, "parity": " ".join(str(p) for p in actual)}
    text = f"{fcc} {dpid}"
    customer = values[20:-12] if len(bars) > 37 else ""
    if customer:
        trimmed = customer.rstrip("3")
        as_n = "".join(_AP_N_DECODE.get(trimmed[i:i + 2], "?") for i in range(0, len(trimmed) - len(trimmed) % 2, 2))
        as_c = "".join(_AP_C_DECODE.get(trimmed[i:i + 3], "?") for i in range(0, len(trimmed) - len(trimmed) % 3, 3))
        fields["customer_bars"] = customer
        fields["customer_n"] = as_n
        fields["customer_c"] = as_c
        readable = as_c if "?" not in as_c and as_c else as_n
        if readable:
            text += f" {readable}"
    notes = [] if valid else ["Contrôle Reed-Solomon en échec : barres mal lues ou code modifié"]
    return Decoded("auspost", text, valid, fields, notes)


# ----------------------------------------------------------------------
# Intelligent Mail Barcode (USPS-B-3200)
# ----------------------------------------------------------------------
def _nof13_table(count_bits: int, length: int) -> List[int]:
    """Tables 5 parmi 13 et 2 parmi 13 (annexe D de la spécification)."""
    table = [0] * length
    low, high = 0, length - 1
    for value in range(8192):
        if bin(value).count("1") != count_bits:
            continue
        reverse = int(f"{value:013b}"[::-1], 2)
        if reverse < value:
            continue
        if reverse == value:
            table[high] = value
            high -= 1
        else:
            table[low] = value
            table[low + 1] = reverse
            low += 2
    if low != high + 1:
        raise RuntimeError("Table N parmi 13 incohérente")
    return table


_IMB_5OF13 = _nof13_table(5, 1287)
_IMB_2OF13 = _nof13_table(2, 78)
_IMB_CHAR_TO_CODEWORD = {value: index for index, value in enumerate(_IMB_5OF13)}
_IMB_CHAR_TO_CODEWORD.update({value: 1287 + index for index, value in enumerate(_IMB_2OF13)})

# Table 22 : pour chaque barre, (caractère, bit) de la descendante puis de l'ascendante
_IMB_BAR_MAP = [
    tuple(item) for item in (
        ("H2", "E3"), ("B10", "A0"), ("J12", "C8"), ("F5", "G11"), ("I9", "D1"), ("A1", "F12"), ("C5", "B8"),
        ("E4", "J11"), ("G3", "I10"), ("D9", "H6"), ("F11", "B4"), ("I5", "C12"), ("J10", "A2"), ("H1", "G7"),
        ("D6", "E9"), ("A3", "I6"), ("G4", "C7"), ("B1", "J9"), ("H10", "F2"), ("E0", "D8"), ("G2", "A4"),
        ("I11", "B0"), ("J8", "D12"), ("C6", "H7"), ("F1", "E10"), ("B12", "G9"), ("H3", "I0"), ("F8", "J7"),
        ("E6", "C10"), ("D4", "A5"), ("I4", "F7"), ("H11", "B9"), ("G0", "J6"), ("A6", "E8"), ("C1", "D2"),
        ("F9", "I12"), ("E11", "G1"), ("J5", "H4"), ("D3", "B2"), ("A7", "C0"), ("B3", "E1"), ("G10", "D5"),
        ("I7", "J4"), ("C11", "F6"), ("A8", "H12"), ("E2", "I1"), ("F10", "D0"), ("J3", "A9"), ("G5", "C4"),
        ("H8", "B7"), ("F0", "E5"), ("C3", "A10"), ("G12", "J2"), ("D11", "B6"), ("I8", "H9"), ("F4", "A11"),
        ("B5", "C2"), ("J1", "E12"), ("I3", "G6"), ("H0", "D7"), ("E7", "H5"), ("A12", "B11"), ("C9", "J0"),
        ("G8", "F3"), ("D10", "I2"),
    )
]
_IMB_BAR_MAP = [
    ((ord(desc[0]) - 65, int(desc[1:])), (ord(asc[0]) - 65, int(asc[1:])))
    for desc, asc in _IMB_BAR_MAP
]
assert len(_IMB_BAR_MAP) == 65


def imb_crc11(binary: int) -> int:
    """CRC-11 (polynôme 0xF35) sur les 102 bits de droite, comme le code de l'annexe D."""
    data = binary.to_bytes(13, "big")
    fcs = 0x7FF
    bits = [(data[0] >> (5 - i)) & 1 for i in range(6)]  # 1er octet : 6 bits utiles
    for byte in data[1:]:
        bits.extend((byte >> (7 - i)) & 1 for i in range(8))
    for bit in bits:
        if ((fcs >> 10) & 1) ^ bit:
            fcs = ((fcs << 1) ^ 0xF35) & 0x7FF
        else:
            fcs = (fcs << 1) & 0x7FF
    return fcs


def _imb_routing_value(routing: str) -> int:
    if not routing:
        return 0
    if len(routing) == 5:
        return int(routing) + 1
    if len(routing) == 9:
        return int(routing) + 100000 + 1
    if len(routing) == 11:
        return int(routing) + 1000000000 + 100000 + 1
    raise ValueError("Intelligent Mail : code de routage de 0, 5, 9 ou 11 chiffres.")


def encode_imb(tracking: str, routing: str = "") -> str:
    tracking = re.sub(r"\D", "", tracking)
    routing = re.sub(r"\D", "", routing)
    if len(tracking) != 20:
        raise ValueError("Intelligent Mail : le code de suivi fait 20 chiffres.")
    if tracking[1] not in "01234":
        raise ValueError("Intelligent Mail : le 2e chiffre de l'identifiant de code-barres va de 0 à 4.")
    binary = _imb_routing_value(routing)
    binary = binary * 10 + int(tracking[0])
    binary = binary * 5 + int(tracking[1])
    for digit in tracking[2:]:
        binary = binary * 10 + int(digit)
    fcs = imb_crc11(binary)
    codewords = [0] * 10
    value = binary
    codewords[9] = value % 636
    value //= 636
    for index in range(8, 0, -1):
        codewords[index] = value % 1365
        value //= 1365
    codewords[0] = value
    codewords[9] *= 2
    if fcs & 0x400:
        codewords[0] += 659
    characters = [
        _IMB_5OF13[cw] if cw < 1287 else _IMB_2OF13[cw - 1287]
        for cw in codewords
    ]
    for index in range(10):
        if fcs & (1 << index):
            characters[index] = ~characters[index] & 0x1FFF
    return "".join(
        bar((characters[asc_char] >> asc_bit) & 1, (characters[desc_char] >> desc_bit) & 1)
        for (desc_char, desc_bit), (asc_char, asc_bit) in _IMB_BAR_MAP
    )


def decode_imb(bars: str) -> Optional[Decoded]:
    if len(bars) != 65:
        return None
    characters = [0] * 10
    for bar_letter, ((desc_char, desc_bit), (asc_char, asc_bit)) in zip(bars, _IMB_BAR_MAP):
        ascender, descender = _BAR_BITS[bar_letter]
        characters[desc_char] |= descender << desc_bit
        characters[asc_char] |= ascender << asc_bit
    fcs = 0
    codewords = []
    for index, character in enumerate(characters):
        if character not in _IMB_CHAR_TO_CODEWORD:
            negated = ~character & 0x1FFF
            if negated not in _IMB_CHAR_TO_CODEWORD:
                return None
            character = negated
            fcs |= 1 << index
        codewords.append(_IMB_CHAR_TO_CODEWORD[character])
    if codewords[9] % 2:
        return None  # l'orientation : le mot J est toujours pair
    codewords[9] //= 2
    if codewords[0] > 658:
        codewords[0] -= 659
        fcs |= 0x400
    if codewords[9] > 635 or any(cw > 1364 for cw in codewords[1:9]):
        return None
    binary = codewords[0]
    for cw in codewords[1:9]:
        binary = binary * 1365 + cw
    binary = binary * 636 + codewords[9]
    valid = imb_crc11(binary) == fcs
    digits = []
    for _ in range(18):
        digits.append(str(binary % 10))
        binary //= 10
    digits.append(str(binary % 5))
    binary //= 5
    digits.append(str(binary % 10))
    binary //= 10
    tracking = "".join(reversed(digits))
    if binary == 0:
        routing = ""
    elif binary <= 100000:
        routing = f"{binary - 1:05d}"
    elif binary <= 1000100000:
        routing = f"{binary - 100001:09d}"
    else:
        routing = f"{binary - 1000100001:011d}"
    fields = {
        "barcode_id": tracking[:2], "service_type": tracking[2:5],
        "mailer_id_and_serial": tracking[5:], "routing": routing,
    }
    text = " ".join(part for part in (tracking[:2], tracking[2:5], tracking[5:], routing) if part)
    notes = [] if valid else ["CRC-11 en échec : barres mal lues ou code modifié"]
    return Decoded("imb", text, valid, fields, notes)


# ----------------------------------------------------------------------
# Décodage automatique
# ----------------------------------------------------------------------
DECODERS = {
    "rm4scc": decode_rm4scc,
    "kix": decode_kix,
    "auspost": decode_auspost,
    "imb": decode_imb,
}


def decode_any(bars: str, symbologies: Sequence[str] = tuple(DECODERS)) -> List[Tuple[Decoded, bool]]:
    """Toutes les lectures possibles : (résultat, lu à l'envers ?), les valides d'abord."""
    found = []
    for flipped, candidate in ((False, bars), (True, flip(bars))):
        if flipped and candidate == bars:
            continue
        for name in symbologies:
            decoded = DECODERS[name](candidate)
            if decoded is not None:
                found.append((decoded, flipped))
    found.sort(key=lambda item: (not item[0].valid, item[0].symbology == "kix", item[1]))
    return found


__all__ = [
    "AUSPOST_FORMATS",
    "BARS",
    "DECODERS",
    "Decoded",
    "auspost_parity",
    "bar",
    "decode_any",
    "decode_auspost",
    "decode_imb",
    "decode_kix",
    "decode_rm4scc",
    "encode_auspost",
    "encode_imb",
    "encode_rm4scc",
    "flip",
    "imb_crc11",
    "rm4scc_check",
]
