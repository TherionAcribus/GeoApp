"""Clés de contrôle : calcul et vérification.

Chaque système sait dire si un numéro complet est valide (``valid``) et
calculer la clé d'un numéro sans clé (``compute``). Les numéros sont déjà
normalisés : majuscules, sans espaces ni tirets.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

DIGITS = "0123456789"


def _alnum_value(char: str) -> int:
    """0-9, puis A = 10 … Z = 35."""
    return int(char) if char.isdigit() else ord(char) - 55


# ----------------------------------------------------------------------
# Algorithmes génériques
# ----------------------------------------------------------------------
def luhn_sum(digits: str) -> int:
    total = 0
    for index, char in enumerate(reversed(digits)):
        d = int(char)
        if index % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total


def luhn_valid(number: str) -> bool:
    return number.isdigit() and len(number) >= 2 and luhn_sum(number) % 10 == 0


def luhn_compute(payload: str) -> str:
    return str((10 - luhn_sum(payload + "0") % 10) % 10)


def gs1_compute(payload: str) -> str:
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(payload)))
    return str((10 - total % 10) % 10)


def gs1_valid(number: str) -> bool:
    return number.isdigit() and gs1_compute(number[:-1]) == number[-1]


_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 0, 6, 7, 8, 9, 5), (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7), (4, 0, 1, 2, 3, 9, 5, 6, 7, 8), (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2), (7, 6, 5, 9, 8, 2, 1, 0, 4, 3), (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 5, 7, 6, 2, 8, 3, 0, 9, 4), (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7), (9, 4, 5, 3, 1, 2, 6, 8, 7, 0), (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5), (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
_VERHOEFF_INV = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)


def _verhoeff(number: str, offset: int) -> int:
    c = 0
    for index, char in enumerate(reversed(number)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[(index + offset) % 8][int(char)]]
    return c


def verhoeff_valid(number: str) -> bool:
    return number.isdigit() and _verhoeff(number, 0) == 0


def verhoeff_compute(payload: str) -> str:
    return str(_VERHOEFF_INV[_verhoeff(payload, 1)])


_DAMM = (
    (0, 3, 1, 7, 5, 9, 8, 6, 4, 2), (7, 0, 9, 2, 1, 5, 4, 8, 6, 3), (4, 2, 0, 6, 8, 7, 1, 3, 5, 9),
    (1, 7, 5, 0, 9, 8, 3, 4, 2, 6), (6, 1, 2, 3, 0, 4, 5, 9, 7, 8), (3, 6, 7, 4, 2, 0, 9, 5, 8, 1),
    (5, 8, 6, 9, 7, 2, 0, 1, 3, 4), (8, 9, 4, 5, 3, 6, 2, 0, 1, 7), (9, 4, 3, 8, 6, 1, 7, 2, 0, 5),
    (2, 5, 8, 1, 4, 3, 6, 7, 9, 0),
)


def _damm(number: str) -> int:
    interim = 0
    for char in number:
        interim = _DAMM[interim][int(char)]
    return interim


def damm_valid(number: str) -> bool:
    return number.isdigit() and _damm(number) == 0


def damm_compute(payload: str) -> str:
    return str(_damm(payload))


def mrz_compute(payload: str) -> str:
    """ICAO 9303 (passeports, cartes d'identité) : poids 7-3-1, A = 10, < = 0."""
    total = 0
    for index, char in enumerate(payload):
        value = 0 if char == "<" else _alnum_value(char)
        total += value * (7, 3, 1)[index % 3]
    return str(total % 10)


def mrz_valid(number: str) -> bool:
    return bool(re.fullmatch(r"[0-9A-Z<]+[0-9]", number)) and mrz_compute(number[:-1]) == number[-1]


def iso7064_mod11_10_compute(payload: str) -> str:
    product = 10
    for char in payload:
        total = (int(char) + product) % 10 or 10
        product = (total * 2) % 11
    check = 11 - product
    return "0" if check == 10 else str(check % 10)


# ----------------------------------------------------------------------
# Numéros particuliers
# ----------------------------------------------------------------------
def isbn10_compute(payload: str) -> str:
    total = sum(int(d) * w for d, w in zip(payload, range(10, 1, -1)))
    check = (11 - total % 11) % 11
    return "X" if check == 10 else str(check)


def issn_compute(payload: str) -> str:
    total = sum(int(d) * w for d, w in zip(payload, range(8, 1, -1)))
    check = (11 - total % 11) % 11
    return "X" if check == 10 else str(check)


def upce_to_upca(number: str) -> str:
    """UPC-E (8 chiffres : système, 6 chiffres, clé) -> UPC-A (12 chiffres)."""
    system, d, check = number[0], number[1:7], number[7] if len(number) == 8 else ""
    last = d[5]
    if last in "012":
        body = d[0:2] + last + "0000" + d[2:5]
    elif last == "3":
        body = d[0:3] + "00000" + d[3:5]
    elif last == "4":
        body = d[0:4] + "00000" + d[4]
    else:
        body = d[0:5] + "0000" + last
    return system + body + check


def upce_compute(payload: str) -> str:
    return gs1_compute(upce_to_upca(payload + "0")[:11])


def iban_valid(number: str) -> bool:
    if not re.fullmatch(r"[A-Z]{2}\d{2}[0-9A-Z]{8,30}", number):
        return False
    rearranged = number[4:] + number[:4]
    return int("".join(str(_alnum_value(c)) for c in rearranged)) % 97 == 1


def iban_compute(number: str) -> str:
    """Les 2 chiffres de contrôle d'un IBAN écrit avec 00 (ou ??) à la place."""
    rearranged = number[4:] + number[:2] + "00"
    return f"{98 - int(''.join(str(_alnum_value(c)) for c in rearranged)) % 97:02d}"


def isin_compute(payload: str) -> str:
    return luhn_compute("".join(str(_alnum_value(c)) for c in payload))


_VIN_VALUES = dict(zip("ABCDEFGHJKLMNPRSTUVWXYZ", (1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5, 7, 9, 2, 3, 4, 5, 6, 7, 8, 9)))
_VIN_WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)


def vin_check(number: str) -> str:
    total = sum((int(c) if c.isdigit() else _VIN_VALUES[c]) * w for c, w in zip(number, _VIN_WEIGHTS))
    remainder = total % 11
    return "X" if remainder == 10 else str(remainder)


def vin_valid(number: str) -> bool:
    return bool(re.fullmatch(r"[0-9A-HJ-NPR-Z]{17}", number)) and vin_check(number) == number[8]


def steuer_id_shape(number: str) -> bool:
    """Steuer-ID : pas de 0 en tête ; parmi les 10 premiers chiffres, un seul est répété (2 ou 3 fois)."""
    if number[0] == "0":
        return False
    counts = sorted((number[:10].count(d) for d in set(number[:10])), reverse=True)
    return counts[0] in (2, 3) and all(c == 1 for c in counts[1:])


def pzn_compute(payload: str) -> str:
    total = sum(int(d) * w for d, w in zip(payload, range(1, 8)))
    check = total % 11
    if check == 10:
        raise ValueError("PZN : ce numéro n'a pas de clé possible (reste 10).")
    return str(check)


def nir_compute(payload: str) -> str:
    """Numéro de sécurité sociale français : clé = 97 - (13 chiffres mod 97) ; Corse 2A -> 19, 2B -> 18."""
    numeric = payload.replace("2A", "19").replace("2B", "18")
    return f"{97 - int(numeric) % 97:02d}"


_RIB_LETTERS = {c: str(v) for v, letters in enumerate(("", "AJ", "BKS", "CLT", "DMU", "ENV", "FOW", "GPX", "HQY", "IRZ")) for c in letters}


def rib_compute(payload: str) -> str:
    """Clé RIB : 97 - ((89 × banque + 15 × guichet + 3 × compte) mod 97), lettres du compte converties."""
    digits = "".join(_RIB_LETTERS.get(c, c) for c in payload)
    bank, branch, account = int(digits[:5]), int(digits[5:10]), int(digits[10:21])
    return f"{97 - (89 * bank + 15 * branch + 3 * account) % 97:02d}"


def upu_s10_compute(payload: str) -> str:
    """Envois postaux UPU S10 (ex. RA123456785FR) : 8 chiffres, poids 8 6 4 2 3 5 9 7."""
    total = sum(int(d) * w for d, w in zip(payload, (8, 6, 4, 2, 3, 5, 9, 7)))
    check = 11 - total % 11
    return {10: "0", 11: "5"}.get(check, str(check))


# ----------------------------------------------------------------------
# Catalogue
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class System:
    key: str
    label: str
    pattern: str  # numéro complet (clé comprise), sur le texte normalisé
    compute: Callable[[str], str]  # charge utile -> clé
    split: Callable[[str], tuple]  # numéro complet -> (charge utile, clé)
    check_at: Optional[int] = None  # position de la clé (None : à la fin)
    check_len: int = 1
    generic: bool = False  # s'applique à n'importe quelle longueur (essayé en dernier en automatique)
    alphabet: str = DIGITS  # caractères possibles pour la clé
    note: str = ""
    shape: Optional[Callable[[str], bool]] = None  # contrainte de forme en plus du motif

    def fits(self, number: str) -> bool:
        if not re.fullmatch(self.pattern, number):
            return False
        return self.shape is None or "?" in number or self.shape(number)

    def span(self, length: int) -> tuple:
        start = length - self.check_len if self.check_at is None else self.check_at
        return start, start + self.check_len

    def with_check(self, body: str, check: str) -> str:
        """Insère la clé dans un numéro qui n'en a pas."""
        at = len(body) if self.check_at is None else self.check_at
        return body[:at] + check + body[at:]

    def replace_check(self, number: str, check: str) -> str:
        a, b = self.span(len(number))
        return number[:a] + check + number[b:]

    def expected(self, number: str) -> str:
        """Clé attendue pour un numéro complet (ValueError si le numéro n'en admet aucune)."""
        return self.compute(self.split(number)[0])

    def valid(self, number: str) -> bool:
        if not self.fits(number):
            return False
        payload, check = self.split(number)
        try:
            return self.compute(payload) == check
        except (ValueError, KeyError, IndexError):
            return False


def _last(n: int = 1):
    return lambda number: (number[:-n], number[-n:])


def _gs1_label(number_length: int) -> str:
    return {8: "EAN-8", 12: "UPC-A", 13: "EAN-13 / ISBN-13", 14: "GTIN-14", 18: "SSCC / NVE-18"}.get(number_length, "GS1")


SYSTEMS: Dict[str, System] = {s.key: s for s in (
    System("ean", "EAN / UPC / GTIN (GS1, poids 3-1)", r"\d{8}|\d{12,14}|\d{18}", gs1_compute, _last()),
    System("upce", "UPC-E (8 chiffres, développé en UPC-A)", r"[01]\d{7}", upce_compute, _last()),
    System("isbn10", "ISBN-10", r"\d{9}[\dX]", isbn10_compute, _last(), alphabet=DIGITS + "X"),
    System("issn", "ISSN", r"\d{7}[\dX]", issn_compute, _last(), alphabet=DIGITS + "X"),
    System("iban", "IBAN (modulo 97)", r"[A-Z]{2}\d{2}[0-9A-Z]{8,30}", iban_compute,
           lambda n: (n[:2] + "00" + n[4:], n[2:4]), check_at=2, check_len=2),
    System("isin", "ISIN (valeurs mobilières)", r"[A-Z]{2}[0-9A-Z]{9}\d", isin_compute, _last()),
    System("vin", "Numéro de châssis VIN (Amérique du Nord, clé en 9e position)", r"[0-9A-HJ-NPR-Z]{17}",
           vin_check, lambda n: (n, n[8]), check_at=8, alphabet=DIGITS + "X", note="les VIN européens n'ont pas toujours de clé"),
    System("nir", "Numéro de sécurité sociale (NIR, France)", r"[12]\d{4}(?:\d{2}|2A|2B)\d{6}\d{2}", nir_compute, _last(2), check_len=2),
    System("rib", "Clé RIB (France)", r"\d{10}[0-9A-Z]{11}\d{2}", rib_compute, _last(2), check_len=2),
    System("steuer_id", "Steuer-ID (Allemagne, ISO 7064 MOD 11,10)", r"\d{11}", iso7064_mod11_10_compute, _last(),
           shape=steuer_id_shape),
    System("pzn", "PZN (Pharmazentralnummer, Allemagne)", r"\d{8}", pzn_compute, _last()),
    System("upu_s10", "Envoi postal UPU S10 (ex. RA123456785FR)", r"[A-Z]{2}\d{9}[A-Z]{2}", upu_s10_compute,
           lambda n: (n[2:10], n[10]), check_at=10),
    System("mrz", "Zone MRZ des passeports / cartes d'identité (ICAO 9303, poids 7-3-1)", r"[0-9A-Z<]{2,}",
           mrz_compute, _last(), generic=True),
    System("luhn", "Luhn (cartes bancaires, IMEI, SIREN, SIRET…)", r"\d{2,}", luhn_compute, _last(), generic=True),
    System("verhoeff", "Verhoeff", r"\d{2,}", verhoeff_compute, _last(), generic=True),
    System("damm", "Damm", r"\d{2,}", damm_compute, _last(), generic=True),
)}


def describe(system: System, number: str) -> str:
    if system.key == "ean":
        return f"{_gs1_label(len(number))} (GS1, poids 3-1)"
    if system.key == "luhn":
        kind = {15: "IMEI", 9: "SIREN", 14: "SIRET", 16: "carte bancaire"}.get(len(number))
        return "Luhn" + (f" ({kind} ?)" if kind else "")
    return system.label


def digit_sums(number: str) -> Dict[str, int]:
    digits = [int(c) for c in number if c.isdigit()]
    total = sum(digits)
    root = 0 if total == 0 else 1 + (total - 1) % 9
    alternating = sum(d if i % 2 == 0 else -d for i, d in enumerate(reversed(digits)))
    return {"digit_sum": total, "digital_root": root, "alternating_sum": alternating}


__all__ = ["SYSTEMS", "System", "describe", "digit_sums", "iban_valid", "upce_to_upca", "vin_valid"]
