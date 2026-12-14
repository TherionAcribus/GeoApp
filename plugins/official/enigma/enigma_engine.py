"""Moteur Enigma : modèles, simulateur fidèle et recherche des réglages inconnus.

Câblages : cryptomuseum.com, dans la convention de cryptii (le câblage d'un
rotor donne, pour chaque contact d'entrée A-Z, le contact de sortie ; celui
du rotor d'entrée ETW est donné dans le sens clavier -> rotors, d'où
``jwulcm…`` pour le clavier QWERTZ des modèles commerciaux).

Mécanique :

- **à leviers** (Enigma I, M3, M4, D/K, Swiss-K, Reichsbahn, T) : le rotor
  de droite avance à chaque lettre ; le rotor du milieu avance quand celui de
  droite est sur son encoche, et avance une seconde fois de suite quand il est
  lui-même sur son encoche, entraînant celui de gauche (« double pas ») ;
  l'encoche du rotor de gauche ne sert à rien ; le rotor grec du M4 ne bouge
  jamais ;
- **à engrenages** (Zählwerk A-865, Abwehr G) : un compteur kilométrique —
  chaque rotor avance quand son voisin de droite passe une encoche, le
  réflecteur compris ; pas de double pas.

Les positions et les bagues (Ringstellung) sont des entiers 0-25 (A-Z). Les
rotors sont donnés de gauche à droite (pour le M4 : le rotor grec d'abord).

La recherche (``search``) énumère les réglages inconnus ; elle tient en Python
pur grâce à deux précalculs : le trajet « rotor du milieu, rotor de gauche,
réflecteur, retour » (``inner``) ne change que lorsque le milieu ou la gauche
bougent, et l'entrée/sortie par le rotor de droite (tableau de connexions et
rotor d'entrée compris) est tabulée pour ses 26 décalages. Chaque candidat
n'est d'abord jugé que sur ses premières lettres (somme des quadrigrammes) ;
les meilleurs sont déchiffrés en entier, leurs bagues affinées, puis classés.
"""

from __future__ import annotations

import heapq
import itertools
import re
import time
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_NEXT = list(range(1, 26)) + [0]


# ----------------------------------------------------------------------
# Modèles
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class RotorSpec:
    name: str
    wiring: str  # 26 lettres, contact d'entrée -> contact de sortie
    notches: str = ""  # lettres visibles dans la fenêtre au moment d'entraîner le voisin


@dataclass(frozen=True)
class ModelSpec:
    key: str
    label: str
    description: str
    etw: str
    rotors: Tuple[RotorSpec, ...]
    reflectors: Tuple[RotorSpec, ...]
    greek: Tuple[RotorSpec, ...] = ()
    plugboard: bool = False
    reflector_settable: bool = False  # réflecteur réglable à la main (modèles commerciaux…)
    reflector_rotates: bool = False  # réflecteur entraîné par le rotor de gauche (Zählwerk, G)
    stepping: str = "lever"  # "lever" (double pas) ou "cog" (compteur)
    group_size: int = 5
    custom_reflector: bool = False  # UKW D (câblage au choix)

    @property
    def slot_count(self) -> int:
        return 4 if self.greek else 3

    def rotor(self, name: str) -> RotorSpec:
        for spec in self.rotors:
            if spec.name == name:
                return spec
        raise KeyError(name)

    def greek_rotor(self, name: str) -> RotorSpec:
        for spec in self.greek:
            if spec.name == name:
                return spec
        raise KeyError(name)

    def reflector(self, name: str) -> RotorSpec:
        for spec in self.reflectors:
            if spec.name == name:
                return spec
        raise KeyError(name)


def _rotors(*rows: Tuple[str, str, str]) -> Tuple[RotorSpec, ...]:
    return tuple(RotorSpec(name, wiring.upper(), notches.upper()) for name, wiring, notches in rows)


ETW_ABC = ALPHABET
ETW_QWERTZ = "JWULCMNOHPQZYXIRADKEGVBTSF"
ETW_T = "ILXRZTKGJYAMWVDUFCPQEONSHB"

_MILITARY = _rotors(
    ("I", "ekmflgdqvzntowyhxuspaibrcj", "q"),
    ("II", "ajdksiruxblhwtmcqgznpyfvoe", "e"),
    ("III", "bdfhjlcprtxvznyeiwgakmusqo", "v"),
    ("IV", "esovpzjayquirhxlnftgkdcmwb", "j"),
    ("V", "vzbrgityupsdnhlxawmjqofeck", "z"),
    ("VI", "jpgvoumfyqbenhzrdkasxlictw", "zm"),
    ("VII", "nzjhgrcxmyswboufaivlpekqdt", "zm"),
    ("VIII", "fkqhtlxocbjspdzramewniuygv", "zm"),
)
_UKW_A = RotorSpec("A", "EJMZALYXVBWFCRQUONTSPIKHGD")
_UKW_B = RotorSpec("B", "YRUHQSLDPXNGOKMIEBFZCWVJAT")
_UKW_C = RotorSpec("C", "FVPJIAOYEDRZXWGCTKUQSBNMHL")
_UKW_COM = RotorSpec("UKW", "IMETCGFRAYSQBZXWLHKDVUPOJN")

MODELS: Dict[str, ModelSpec] = {}


def _register(model: ModelSpec) -> None:
    MODELS[model.key] = model


_register(ModelSpec(
    "I", "Enigma I", "Heer et Luftwaffe (1932-1945)", ETW_ABC, _MILITARY[:5], (_UKW_A, _UKW_B, _UKW_C),
    plugboard=True, custom_reflector=True,
))
_register(ModelSpec(
    "M3", "Enigma M3", "Kriegsmarine et Heer", ETW_ABC, _MILITARY, (_UKW_B, _UKW_C),
    plugboard=True, custom_reflector=True,
))
_register(ModelSpec(
    "M4", "Enigma M4 « Shark »", "Sous-marins (1942-1945)", ETW_ABC, _MILITARY,
    _rotors(("B", "enkqauywjicopblmdxzvfthrgs", ""), ("C", "rdobjntkvehmlfcwzaxgyipsuq", "")),
    greek=_rotors(("BETA", "leyjvcnixwpbqmdrtakzgfuhos", ""), ("GAMMA", "fsokanuerhmbtiycwlqpzxvgjd", "")),
    plugboard=True, group_size=4,
))
_register(ModelSpec(
    "N", "Enigma I « Norenigma »", "Police norvégienne (après 1945)", ETW_ABC,
    _rotors(
        ("I", "wtokasuyvrbxjhqcpzefmdinlg", "q"),
        ("II", "gjlpubswemctqvhxaofzdrkyni", "e"),
        ("III", "jwfmhnbpusdytixvzgrqlaoekc", "v"),
        ("IV", "fgzjmvxepbwshqtliudykcnrao", "j"),
        ("V", "hejxqotzbvfdascilwpgynmurk", "z"),
    ),
    _rotors(("UKW", "mowjypuxndsraibfvlkzgqchet", "")),
    plugboard=True,
))
_register(ModelSpec(
    "S", "Enigma I « Sondermaschine »", "Services de renseignement", ETW_ABC,
    _rotors(
        ("I", "veosirzujdqckgwypnxaflthmb", "q"),
        ("II", "uemoatqlshpkcyfwjzbgvxidnr", "e"),
        ("III", "tzhxmbsipnurjfdkeqvcwglaoy", "v"),
    ),
    _rotors(("UKW", "ciagsndrbytpzfulvhekoqxwjm", "")),
    plugboard=True,
))
_COMMERCIAL = _rotors(
    ("I", "lpgszmhaeoqkvxrfybutnicjdw", "y"),
    ("II", "slvgbtfxjqohewirzyamkpcndu", "e"),
    ("III", "cjgdpshkturawzxfmynqobvlie", "n"),
)
_register(ModelSpec(
    "D", "Enigma D / K", "Modèles commerciaux", ETW_QWERTZ, _COMMERCIAL, (_UKW_COM,), reflector_settable=True,
))
_register(ModelSpec(
    "KS", "Enigma K « Swiss-K »", "Armée suisse", ETW_QWERTZ,
    _rotors(
        ("I", "pezuohxscvfmtbglrinqjwaydk", "y"),
        ("II", "zouesydkfwpciqxhmvblgnjrat", "e"),
        ("III", "ehrvxgaobqusimzflynwktpdjc", "n"),
    ),
    (_UKW_COM,), reflector_settable=True,
))
_register(ModelSpec(
    "KR", "Enigma « Reichsbahn » (Rocket)", "Chemins de fer allemands", ETW_QWERTZ,
    _rotors(
        ("I", "jgdqoxuscamifrvtpnewkblzyh", "n"),
        ("II", "ntzpsfbokmwrcjdivlaeyuxhgq", "e"),
        ("III", "jviubhtcdyakeqzposgxnrmwfl", "y"),
    ),
    _rotors(("UKW", "qyhognecvpuztfdjaxwmkisrbl", "")),
    reflector_settable=True,
))
_register(ModelSpec(
    "T", "Enigma T « Tirpitz »", "Armée japonaise", ETW_T,
    _rotors(
        ("I", "kptyuelocvgrfqdanjmbswhzxi", "wzekq"),
        ("II", "uphzlweqmtdjxcaksoigvbyfnr", "wzflr"),
        ("III", "qudlyrfekonvzaxwhmgpjbsict", "wzekq"),
        ("IV", "ciwtbkxnrespflydagvhquojzm", "wzflr"),
        ("V", "uaxgisnjbverdylfzwtpckohmq", "ycfkr"),
        ("VI", "xfuzgalvhcnysewqtdmrbkpioj", "xeimq"),
        ("VII", "bjvftxplnayozikwgdqeruchsm", "ycfkr"),
        ("VIII", "ymtpnzhwkodajxeluqvgcbisfr", "xeimq"),
    ),
    _rotors(("UKW", "gekpbtaumocniljdxzyfhwvqsr", "")),
    reflector_settable=True,
))
_register(ModelSpec(
    "Z", "Enigma Zählwerk A-865", "Modèle commercial à compteur", ETW_QWERTZ,
    _rotors(
        ("I", "lpgszmhaeoqkvxrfybutnicjdw", "suvwzabcefgiklopq"),
        ("II", "slvgbtfxjqohewirzyamkpcndu", "stvyzacdfghkmnq"),
        ("III", "cjgdpshkturawzxfmynqobvlie", "uwxaefhkmnr"),
    ),
    (_UKW_COM,), reflector_settable=True, reflector_rotates=True, stepping="cog",
))
_register(ModelSpec(
    "G111", "Enigma G-111 (Abwehr)", "Renseignement militaire", ETW_QWERTZ,
    _rotors(
        ("I", "wlrhbqundkjczsexotmagyfpvi", "suvwzabcefgiklopq"),
        ("II", "tfjqazwmhlcuixrdygoevbnskp", "stvyzacdfghkmnq"),
        ("V", "qtpixwvdfrmusljohcanezkybg", "swzfhmq"),
    ),
    (_UKW_COM,), reflector_settable=True, reflector_rotates=True, stepping="cog",
))
_register(ModelSpec(
    "G312", "Enigma G-312 (Abwehr)", "Renseignement militaire", ETW_QWERTZ,
    _rotors(
        ("I", "dmtwsilruyqnkfejcazbpgxohv", "suvwzabcefgiklopq"),
        ("II", "hqzgpjtmoblncifdyawveusrkx", "stvyzacdfghkmnq"),
        ("III", "uqntlszfmrehdpxkibvygjcwoa", "uwxaefhkmnr"),
    ),
    _rotors(("UKW", "rulqmzjsygocetkwdahnbxpvif", "")),
    reflector_settable=True, reflector_rotates=True, stepping="cog",
))
_register(ModelSpec(
    "G260", "Enigma G-260 (Abwehr)", "Renseignement militaire en Argentine", ETW_QWERTZ,
    _rotors(
        ("I", "rcspblkqaumhwytifzvgojnexd", "suvwzabcefgiklopq"),
        ("II", "wcmibvpjxarosgndlzkeyhufqt", "stvyzacdfghkmnq"),
        ("III", "fvdhzelsqmaxokyiwpgcbujtnr", "uwxaefhkmnr"),
    ),
    (_UKW_COM,), reflector_settable=True, reflector_rotates=True, stepping="cog",
))

MODEL_ALIASES = {
    "ENIGMAI": "I", "1": "I", "WEHRMACHT": "I", "HEER": "I", "LUFTWAFFE": "I",
    "M1": "M3", "M2": "M3", "KRIEGSMARINE": "M3",
    "SHARK": "M4", "TRITON": "M4",
    "NORENIGMA": "N", "SONDERMASCHINE": "S",
    "K": "D", "DK": "D", "COMMERCIAL": "D", "COMMERCIALE": "D",
    "SWISSK": "KS", "SWISS": "KS", "REICHSBAHN": "KR", "RAILWAY": "KR", "ROCKET": "KR",
    "TIRPITZ": "T", "ZAHLWERK": "Z", "ZAEHLWERK": "Z", "A865": "Z",
    "G": "G312", "ABWEHR": "G312",
}


def get_model(raw: str) -> ModelSpec:
    key = re.sub(r"[^A-Z0-9]", "", strip_accents(str(raw or "I")).upper()) or "I"
    key = MODEL_ALIASES.get(key, key)
    if key.startswith("ENIGMA") and key[6:] in MODELS:
        key = key[6:]
    if key not in MODELS:
        raise ValueError(f"Modèle « {raw} » inconnu (choix : {', '.join(MODELS)}).")
    return MODELS[key]


# ----------------------------------------------------------------------
# Lecture des réglages
# ----------------------------------------------------------------------
UNKNOWN = None  # valeur d'un réglage inconnu (« ? »)

_ROMAN = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V", "6": "VI", "7": "VII", "8": "VIII"}
_GREEK_ALIASES = {"BETA": "BETA", "B": "BETA", "Β": "BETA", "GAMMA": "GAMMA", "G": "GAMMA", "C": "GAMMA", "Γ": "GAMMA"}


def strip_accents(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def _tokens(raw: str) -> List[str]:
    return [token for token in re.split(r"[\s,;/|\-–.]+", raw.strip()) if token]


def parse_rotor_order(raw: str, model: ModelSpec) -> List[Optional[str]]:
    """``"I II III"``, ``"1-2-3"``, ``"123"``, ``"Beta II IV I"``, ``"? ? III"`` -> noms (None = inconnu)."""
    text = str(raw or "").strip().upper()
    slots = model.slot_count
    if not text:
        raise ValueError("Ordre des rotors manquant (ex. : I II III, ? = inconnu).")
    tokens = _tokens(text)
    if len(tokens) == 1 and len(tokens[0]) == slots and re.fullmatch(r"[1-8?]+", tokens[0]):
        tokens = list(tokens[0])
    if len(tokens) == 1 and tokens[0] == "?":
        tokens = ["?"] * slots
    if model.greek and len(tokens) == 3:
        tokens = ["BETA"] + tokens  # rotor grec non précisé : Beta, le plus courant
    if len(tokens) != slots:
        raise ValueError(f"{model.label} : {slots} rotors attendus (de gauche à droite), {len(tokens)} reçus.")
    names: List[Optional[str]] = []
    for index, token in enumerate(tokens):
        if token == "?":
            names.append(None)
            continue
        if model.greek and index == 0:
            name = _GREEK_ALIASES.get(token)
            if name is None:
                raise ValueError(f"Rotor grec « {token} » inconnu (Beta ou Gamma).")
            names.append(name)
            continue
        name = _ROMAN.get(token, token)
        try:
            model.rotor(name)
        except KeyError:
            raise ValueError(
                f"Rotor « {token} » absent de {model.label} (choix : {', '.join(r.name for r in model.rotors)})."
            ) from None
        names.append(name)
    known = [name for name in names[1 if model.greek else 0:] if name]
    if len(known) != len(set(known)):
        raise ValueError("Un même rotor ne peut occuper deux emplacements.")
    return names


def parse_letter_values(raw: str, count: int, what: str, allow_unknown: bool = True) -> List[Optional[int]]:
    """``"AAA"``, ``"A A A"``, ``"01 01 01"``, ``"1-1-1"``, ``"?"``, ``"A?C"`` -> entiers 0-25 (None = inconnu)."""
    text = str(raw if raw is not None else "").strip().upper()
    if not text:
        return [0] * count
    tokens = _tokens(text)
    if len(tokens) == 1:
        token = tokens[0]
        if token == "?":
            tokens = ["?"] * count
        elif re.fullmatch(r"[A-Z?]+", token) and len(token) == count:
            tokens = list(token)
        elif re.fullmatch(r"\d+", token) and len(token) == 2 * count:
            tokens = [token[i:i + 2] for i in range(0, len(token), 2)]
        elif re.fullmatch(r"[\d?]+", token) and len(token) == count:
            tokens = list(token)
    if len(tokens) != count:
        raise ValueError(f"{what} : {count} valeurs attendues, « {raw} » en donne {len(tokens)}.")
    values: List[Optional[int]] = []
    for token in tokens:
        if token == "?":
            if not allow_unknown:
                raise ValueError(f"{what} : « ? » n'est pas permis ici.")
            values.append(None)
        elif re.fullmatch(r"[A-Z]", token):
            values.append(ord(token) - 65)
        elif re.fullmatch(r"\d{1,2}", token) and 1 <= int(token) <= 26:
            values.append(int(token) - 1)
        else:
            raise ValueError(f"{what} : « {token} » n'est ni une lettre ni un nombre de 1 à 26.")
    return values


def parse_plugboard(raw: str) -> List[Tuple[int, int]]:
    """``"AT BL DF"`` (ou ``AT-BL``, ``at,bl``) -> paires ; une lettre ne peut servir deux fois."""
    text = re.sub(r"[^A-Z?]", " ", strip_accents(str(raw or "")).upper())
    if "?" in text:
        raise ValueError(
            "Tableau de connexions inconnu : sa recherche n'est pas possible sur un texte de géocache "
            "(trop court). Laissez-le vide s'il n'y en a pas."
        )
    pairs: List[Tuple[int, int]] = []
    letters = "".join(text.split())
    for token in text.split():
        if len(token) % 2:
            raise ValueError(f"Tableau de connexions : « {token} » n'est pas une suite de paires de lettres.")
        pairs.extend((ord(token[i]) - 65, ord(token[i + 1]) - 65) for i in range(0, len(token), 2))
    if len(set(letters)) != len(letters):
        raise ValueError("Tableau de connexions : une lettre apparaît dans deux paires.")
    if any(a == b for a, b in pairs):
        raise ValueError("Tableau de connexions : une paire relie une lettre à elle-même.")
    return pairs


def parse_reflector_wiring(raw: str) -> str:
    """UKW D : 13 paires (``AB CD …``) ou 26 lettres -> câblage involutif sans point fixe."""
    text = re.sub(r"[^A-Z]", "", strip_accents(str(raw or "")).upper())
    wiring = ["?"] * 26
    if len(text) == 26 and len(set(text)) == 26 and not re.search(r"\s", str(raw).strip()):
        candidate = list(text)
        if all(candidate[ord(candidate[i]) - 65] == ALPHABET[i] and candidate[i] != ALPHABET[i] for i in range(26)):
            return text
    if len(text) != 26 or len(set(text)) != 26:
        raise ValueError("Réflecteur personnalisé : 13 paires couvrant les 26 lettres attendues (ex. : AQ BW CE …).")
    for i in range(0, 26, 2):
        a, b = ord(text[i]) - 65, ord(text[i + 1]) - 65
        wiring[a], wiring[b] = chr(b + 65), chr(a + 65)
    return "".join(wiring)


def letters_to_ints(text: str) -> List[int]:
    return [ord(ch) - 65 for ch in text]


def ints_to_letters(values: Iterable[int]) -> str:
    return "".join(chr(v + 65) for v in values)


def format_letters(values: Sequence[Optional[int]]) -> str:
    return " ".join("?" if v is None else ALPHABET[v] for v in values)


# ----------------------------------------------------------------------
# Machine
# ----------------------------------------------------------------------
@lru_cache(maxsize=None)
def _tables(wiring: str) -> Tuple[Tuple[Tuple[int, ...], ...], Tuple[Tuple[int, ...], ...]]:
    """(aller, retour)[décalage][contact] d'un rotor, pour ses 26 décalages."""
    forward = [ord(ch) - 65 for ch in wiring]
    backward = [0] * 26
    for i, out in enumerate(forward):
        backward[out] = i
    fwd = tuple(tuple((forward[(c + o) % 26] - o) % 26 for c in range(26)) for o in range(26))
    bwd = tuple(tuple((backward[(c + o) % 26] - o) % 26 for c in range(26)) for o in range(26))
    return fwd, bwd


def _inverse(perm: Sequence[int]) -> List[int]:
    inv = [0] * len(perm)
    for i, out in enumerate(perm):
        inv[out] = i
    return inv


@dataclass
class EnigmaKey:
    """Réglage complet d'une machine (aucun inconnu)."""

    model: ModelSpec
    rotors: Tuple[str, ...]  # gauche -> droite (M4 : rotor grec en premier)
    rings: Tuple[int, ...]
    positions: Tuple[int, ...]
    reflector: str = ""  # nom dans model.reflectors, ou "CUSTOM"
    reflector_wiring: str = ""  # câblage du réflecteur personnalisé
    reflector_position: int = 0
    plugboard: Tuple[Tuple[int, int], ...] = ()

    def __post_init__(self) -> None:
        if not self.reflector:
            self.reflector = self.model.reflectors[0].name

    def with_positions(self, positions: Sequence[int]) -> "EnigmaKey":
        return EnigmaKey(
            self.model, self.rotors, self.rings, tuple(positions), self.reflector,
            self.reflector_wiring, self.reflector_position, self.plugboard,
        )

    def rotor_specs(self) -> List[RotorSpec]:
        specs = []
        for index, name in enumerate(self.rotors):
            if self.model.greek and index == 0:
                specs.append(self.model.greek_rotor(name))
            else:
                specs.append(self.model.rotor(name))
        return specs

    def reflector_wiring_letters(self) -> str:
        if self.reflector == "CUSTOM":
            return self.reflector_wiring
        return self.model.reflector(self.reflector).wiring

    def reflector_label(self) -> str:
        if self.reflector == "CUSTOM":
            return "UKW D (personnalisé)"
        if self.model.greek:
            return f"UKW {self.reflector} mince"
        return self.reflector if self.reflector.startswith("UKW") else f"UKW {self.reflector}"

    def rotor_label(self) -> str:
        names = list(self.rotors)
        if self.model.greek:
            names[0] = names[0].capitalize()
        return " ".join(names)

    def plugboard_label(self) -> str:
        return " ".join(chr(a + 65) + chr(b + 65) for a, b in self.plugboard)

    def describe(self) -> str:
        parts = [self.model.label, self.reflector_label()]
        if self.model.reflector_settable:
            parts[-1] += f" en {ALPHABET[self.reflector_position]}"
        parts.append(f"rotors {self.rotor_label()}")
        parts.append(f"bagues {format_letters(self.rings)}")
        parts.append(f"positions {format_letters(self.positions)}")
        if self.plugboard:
            parts.append(f"connexions {self.plugboard_label()}")
        return " · ".join(parts)

    def as_parameters(self) -> Dict[str, object]:
        params: Dict[str, object] = {
            "model": self.model.key,
            "rotors": self.rotor_label(),
            "reflector": self.reflector_label(),
            "rings": format_letters(self.rings),
            "positions": format_letters(self.positions),
            "plugboard": self.plugboard_label(),
        }
        if self.model.reflector_settable:
            params["reflector_position"] = ALPHABET[self.reflector_position]
        return params


class EnigmaMachine:
    """Simulation lettre à lettre, fidèle à la mécanique de chaque modèle."""

    def __init__(self, key: EnigmaKey) -> None:
        model = key.model
        if len(key.rotors) != model.slot_count:
            raise ValueError(f"{model.label} : {model.slot_count} rotors attendus.")
        self.key = key
        self.model = model
        specs = key.rotor_specs()
        self.fwd = [_tables(spec.wiring)[0] for spec in specs]
        self.bwd = [_tables(spec.wiring)[1] for spec in specs]
        self.notches = [[ALPHABET[i] in spec.notches for i in range(26)] for spec in specs]
        self.rings = list(key.rings)
        self.positions = list(key.positions)
        self.reflector = _tables(key.reflector_wiring_letters())[0]
        self.reflector_position = key.reflector_position
        plug = list(range(26))
        for a, b in key.plugboard:
            plug[a], plug[b] = b, a
        self.plug = plug
        self.etw = [ord(ch) - 65 for ch in model.etw]
        self.etw_inv = _inverse(self.etw)
        self.first_moving = 1 if model.greek else 0

    def step(self) -> None:
        p = self.positions
        n = len(p)
        right, middle, left = n - 1, n - 2, n - 3
        if self.model.stepping == "cog":
            turnover = self.notches[right][p[right]]
            p[right] = _NEXT[p[right]]
            if turnover:
                turnover = self.notches[middle][p[middle]]
                p[middle] = _NEXT[p[middle]]
                if turnover:
                    turnover = self.notches[left][p[left]]
                    p[left] = _NEXT[p[left]]
                    if turnover and self.model.reflector_rotates:
                        self.reflector_position = _NEXT[self.reflector_position]
            return
        at_right = self.notches[right][p[right]]
        if self.notches[middle][p[middle]]:
            p[middle] = _NEXT[p[middle]]
            p[left] = _NEXT[p[left]]
        elif at_right:
            p[middle] = _NEXT[p[middle]]
        p[right] = _NEXT[p[right]]

    def press(self, c: int) -> int:
        self.step()
        p, r = self.positions, self.rings
        c = self.etw[self.plug[c]]
        for i in range(len(p) - 1, -1, -1):
            c = self.fwd[i][(p[i] - r[i]) % 26][c]
        c = self.reflector[self.reflector_position][c]
        for i in range(len(p)):
            c = self.bwd[i][(p[i] - r[i]) % 26][c]
        return self.plug[self.etw_inv[c]]

    def process(self, letters: Iterable[int]) -> List[int]:
        return [self.press(c) for c in letters]


def run_key(key: EnigmaKey, letters: Sequence[int]) -> Tuple[List[int], Tuple[int, ...]]:
    """Chiffre (= déchiffre) ``letters`` ; renvoie aussi les positions finales."""
    machine = EnigmaMachine(key)
    out = machine.process(letters)
    return out, tuple(machine.positions)


# ----------------------------------------------------------------------
# Texte
# ----------------------------------------------------------------------
_UMLAUTS = {"Ä": "AE", "Ö": "OE", "Ü": "UE", "ß": "SS", "ẞ": "SS", "Æ": "AE", "Œ": "OE"}


def normalize_letters(text: str) -> str:
    """Majuscules A-Z seulement ; trémas allemands développés (Ä -> AE), accents retirés."""
    upper = str(text).upper()
    upper = "".join(_UMLAUTS.get(ch, ch) for ch in upper)
    return re.sub(r"[^A-Z]", "", strip_accents(upper))


_GERMAN_DIGITS = ["NULL", "EINS", "ZWO", "DREI", "VIER", "FUENF", "SEQS", "SIEBEN", "ACHT", "NEUN"]


def military_preparation(text: str) -> str:
    """Règles de rédaction de la Wehrmacht : X pour les espaces et la ponctuation,
    chiffres en toutes lettres (ZWO, SEQS…), CH -> Q, trémas développés."""
    upper = "".join(_UMLAUTS.get(ch, ch) for ch in str(text).upper())
    upper = strip_accents(upper)
    upper = re.sub(r"\d", lambda m: f" {_GERMAN_DIGITS[int(m.group())]} ", upper)
    upper = upper.replace("CH", "Q")
    upper = re.sub(r"[^A-Z]+", "X", upper.strip())
    return re.sub(r"X{2,}", "X", upper).strip("X")


def group_letters(text: str, size: int) -> str:
    return " ".join(text[i:i + size] for i in range(0, len(text), size))


# ----------------------------------------------------------------------
# Procédures d'indicateur (clé de message)
# ----------------------------------------------------------------------
def doubled_message_key(decoded_indicator: Sequence[int], count: int) -> Optional[Tuple[int, ...]]:
    """Clé de message si les 2n lettres déchiffrées forment un motif doublé (XYZXYZ)."""
    if len(decoded_indicator) < 2 * count:
        return None
    head = tuple(decoded_indicator[:count])
    return head if head == tuple(decoded_indicator[count:2 * count]) else None


# ----------------------------------------------------------------------
# Recherche des réglages inconnus
# ----------------------------------------------------------------------
@dataclass
class SearchSpec:
    """Réglages partiellement connus (None = inconnu)."""

    model: ModelSpec
    rotors: List[Optional[str]]
    rings: List[Optional[int]]
    positions: List[Optional[int]]
    reflectors: List[str]  # un ou plusieurs (inconnu = tous ceux du modèle)
    reflector_wiring: str = ""
    reflector_position: Optional[int] = 0
    plugboard: Tuple[Tuple[int, int], ...] = ()

    def unknowns(self) -> List[str]:
        names = []
        if any(r is None for r in self.rotors):
            names.append("rotors")
        if len(self.reflectors) > 1:
            names.append("réflecteur")
        if self.model.reflector_settable and self.reflector_position is None:
            names.append("position du réflecteur")
        if any(v is None for v in self.rings):
            names.append("bagues")
        if any(v is None for v in self.positions):
            names.append("positions")
        return names

    def has_unknowns(self) -> bool:
        return bool(self.unknowns())


@dataclass
class Candidate:
    key: EnigmaKey
    plaintext: List[int]
    score: float  # moyenne des quadrigrammes (log10)
    indicator: str = ""  # indicateur doublé détecté (clé de message)
    message_key: Optional[Tuple[int, ...]] = None
    crib_found: bool = False

    @property
    def text(self) -> str:
        return ints_to_letters(self.plaintext)


@dataclass
class SearchReport:
    candidates: List[Candidate]
    evaluated: int
    total: int
    elapsed: float
    complete: bool
    notes: List[str] = field(default_factory=list)


class SearchTooLarge(ValueError):
    pass


def _thousands(value: int) -> str:
    return f"{value:,}".replace(",", " ")


@lru_cache(maxsize=8)
def merged_quadgrams(languages: Tuple[str, ...]) -> Tuple[float, ...]:
    """Table des quadrigrammes, maximum sur les langues demandées (un texte dans
    l'une d'elles y obtient le score de sa langue)."""
    try:
        from gc_backend.plugins.scoring.language_model import language_model
    except ImportError:  # pragma: no cover - exécution hors backend
        import sys as _sys
        import pathlib as _pathlib

        _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
        from gc_backend.plugins.scoring.language_model import language_model
    tables = [model.table for model in (language_model(lang) for lang in languages) if model]
    if not tables:
        raise ValueError("Aucune table de quadrigrammes disponible pour ces langues.")
    if len(tables) == 1:
        return tables[0]
    return tuple(map(max, *tables))


def quadgram_mean(letters: Sequence[int], table: Sequence[float]) -> float:
    windows = len(letters) - 3
    if windows <= 0:
        return -6.0
    total = 0.0
    q = (letters[0] * 26 + letters[1]) * 26 + letters[2]
    for c in letters[3:]:
        q = (q % 17576) * 26 + c
        total += table[q]
    return total / windows


class _Order:
    """Tables précalculées pour un ordre de rotors, un réflecteur et un décalage
    du rotor grec (M4) : seules restent variables les positions/bagues des
    trois rotors mobiles (et le décalage du réflecteur s'il tourne)."""

    def __init__(self, model: ModelSpec, specs: Sequence[RotorSpec], reflector_wiring: str,
                 greek: Optional[Tuple[RotorSpec, int]], plug: Sequence[int],
                 reflector_offsets: Sequence[int]) -> None:
        left, middle, right = specs
        lf, lb = _tables(left.wiring)
        mf, mb = _tables(middle.wiring)
        rf, rb = _tables(right.wiring)
        refl = _tables(reflector_wiring)[0]
        etw = [ord(ch) - 65 for ch in model.etw]
        etw_inv = _inverse(etw)
        self.notch_l = [ALPHABET[i] in left.notches for i in range(26)]
        self.notch_m = [ALPHABET[i] in middle.notches for i in range(26)]
        self.notch_r = [ALPHABET[i] in right.notches for i in range(26)]
        # Entrée/sortie par le rotor de droite, connexions et ETW compris.
        self.rf = [[rf[o][etw[plug[c]]] for c in range(26)] for o in range(26)]
        self.rb = [[plug[etw_inv[rb[o][c]]] for c in range(26)] for o in range(26)]
        # Réflecteur effectif (rotor grec compris) pour chaque décalage demandé.
        self.inner: Dict[int, List[List[int]]] = {}
        for k in reflector_offsets:
            if greek is not None:
                gf, gb = _tables(greek[0].wiring)
                g = greek[1]
                z = [gb[g][refl[k][gf[g][c]]] for c in range(26)]
            else:
                z = list(refl[k])
            tables = []
            for ol in range(26):
                lfo, lbo = lf[ol], lb[ol]
                for om in range(26):
                    mfo, mbo = mf[om], mb[om]
                    tables.append([mbo[lbo[z[lfo[mfo[c]]]]] for c in range(26)])
            self.inner[k] = tables

    def run_lever(self, ct: Sequence[int], pl: int, pm: int, pr: int, rl: int, rm: int, rr: int,
                  k: int, table: Sequence[float], crib: Optional[Dict[int, int]] = None) -> Optional[float]:
        """Somme des quadrigrammes du déchiffrement de ``ct`` (None si le crib est contredit)."""
        inner_all = self.inner[k]
        nm, nr = self.notch_m, self.notch_r  # l'encoche du rotor de gauche ne sert pas
        rf, rb = self.rf, self.rb
        nxt = _NEXT
        ol, om, orr = (pl - rl) % 26, (pm - rm) % 26, (pr - rr) % 26
        inner = inner_all[ol * 26 + om]
        total = 0.0
        q = 0
        i = 0
        for c in ct:
            if nm[pm]:
                pm = nxt[pm]
                om = nxt[om]
                pl = nxt[pl]
                ol = nxt[ol]
                inner = inner_all[ol * 26 + om]
            elif nr[pr]:
                pm = nxt[pm]
                om = nxt[om]
                inner = inner_all[ol * 26 + om]
            pr = nxt[pr]
            orr = nxt[orr]
            z = rb[orr][inner[rf[orr][c]]]
            if crib is not None and i in crib and crib[i] != z:
                return None
            q = (q % 17576) * 26 + z
            if i >= 3:
                total += table[q]
            i += 1
        return total

    def run_cog(self, ct: Sequence[int], pl: int, pm: int, pr: int, rl: int, rm: int, rr: int,
                k: int, table: Sequence[float], crib: Optional[Dict[int, int]] = None,
                rotates: bool = True) -> Optional[float]:
        nl, nm, nr = self.notch_l, self.notch_m, self.notch_r
        rf, rb = self.rf, self.rb
        nxt = _NEXT
        ol, om, orr = (pl - rl) % 26, (pm - rm) % 26, (pr - rr) % 26
        inner = self.inner[k][ol * 26 + om]
        total = 0.0
        q = 0
        i = 0
        for c in ct:
            if nr[pr]:
                if nm[pm]:
                    if nl[pl] and rotates:
                        k = nxt[k]
                    pl = nxt[pl]
                    ol = nxt[ol]
                pm = nxt[pm]
                om = nxt[om]
                inner = self.inner[k][ol * 26 + om]
            pr = nxt[pr]
            orr = nxt[orr]
            z = rb[orr][inner[rf[orr][c]]]
            if crib is not None and i in crib and crib[i] != z:
                return None
            q = (q % 17576) * 26 + z
            if i >= 3:
                total += table[q]
            i += 1
        return total


def _slot_choices(position: Optional[int], ring: Optional[int]) -> Tuple[List[Tuple[int, int]], bool]:
    """Couples (position, bague) à essayer pour un rotor ; True si la bague
    reste à affiner (position et bague inconnues : seul leur écart compte
    pour le câblage, la bague n'agit plus que sur le moment de l'entraînement)."""
    if position is not None and ring is not None:
        return [(position, ring)], False
    if position is not None:
        return [(position, r) for r in range(26)], False
    if ring is not None:
        return [(p, ring) for p in range(26)], False
    return [(p, 0) for p in range(26)], True


def search(
    ciphertext: Sequence[int],
    spec: SearchSpec,
    languages: Sequence[str],
    *,
    crib: Optional[Dict[int, int]] = None,
    crib_words: Sequence[str] = (),
    doubled_indicator: str = "no",  # "no", "try" (en plus), "only"
    max_results: int = 10,
    budget_seconds: float = 40.0,
    screen_length: int = 36,
    keep: int = 400,
    now: Callable[[], float] = time.perf_counter,
) -> SearchReport:
    """Cherche les réglages inconnus de ``spec`` qui donnent le texte le plus vraisemblable.

    ``crib`` : {index dans le texte: lettre} imposées (une lettre en clair connue
    à une place connue) ; ``crib_words`` : mots attendus quelque part (bonus).
    ``doubled_indicator`` : les 2n premières lettres peuvent être la clé de
    message doublée (procédure 1930-1940) ; « only » n'essaie que cette lecture.
    """
    start = now()
    model = spec.model
    table = merged_quadgrams(tuple(languages))
    n_slots = model.slot_count
    greek_slot = bool(model.greek)
    moving = slice(1, 4) if greek_slot else slice(0, 3)
    count_key = n_slots  # longueur de la clé de message

    # Ordres de rotors possibles (sans répétition parmi les rotors mobiles).
    choices: List[List[str]] = []
    for index, name in enumerate(spec.rotors):
        if name is not None:
            choices.append([name])
        elif greek_slot and index == 0:
            choices.append([g.name for g in model.greek])
        else:
            choices.append([r.name for r in model.rotors])
    orders = [order for order in itertools.product(*choices) if len(set(order[moving])) == 3]
    if not orders:
        raise ValueError("Aucun ordre de rotors possible avec ces contraintes.")

    reflector_offsets = list(range(26)) if (model.reflector_settable and spec.reflector_position is None) else [
        spec.reflector_position or 0
    ]
    if model.reflector_rotates:
        reflector_tables = list(range(26))  # le réflecteur tourne : tous ses décalages servent
    else:
        reflector_tables = None

    greek_choices: List[Tuple[int, int]] = [(0, 0)]
    if greek_slot:
        greek_choices, _ = _slot_choices(spec.positions[0], spec.rings[0])
        # Le rotor grec ne tourne jamais : seul l'écart position - bague compte.
        offsets = sorted({(p - r) % 26 for p, r in greek_choices})
        greek_choices = [(o, 0) for o in offsets]

    slot_lists = []
    refine_slots: List[int] = []  # 0 = gauche, 1 = milieu, 2 = droite (rotors mobiles)
    base = 1 if greek_slot else 0
    for j in range(3):
        pairs, refine = _slot_choices(spec.positions[base + j], spec.rings[base + j])
        if refine and j == 0 and model.stepping == "lever":
            refine = False  # l'encoche du rotor de gauche ne sert à rien (à leviers)
        slot_lists.append(pairs)
        if refine:
            refine_slots.append(j)
    rotor_states = len(slot_lists[0]) * len(slot_lists[1]) * len(slot_lists[2])
    per_order = rotor_states * len(reflector_offsets) * len(greek_choices)
    total = len(orders) * len(spec.reflectors) * per_order

    n = len(ciphertext)
    screen = list(ciphertext[: max(screen_length, (max(crib) + 1) if crib else 0)])
    run_doubled = doubled_indicator in {"try", "only"} and n > 2 * count_key + 4
    body_start = 2 * count_key
    notes: List[str] = []
    if doubled_indicator == "only" and not run_doubled:
        raise ValueError("Texte trop court pour contenir une clé de message doublée.")

    # Estimation prudente du temps (mesuré : ~0,15 µs par lettre et par réglage,
    # ~1 µs de frais par réglage, ~10 ms de tables par ordre de rotors).
    letters_per_candidate = (0 if doubled_indicator == "only" else len(screen)) + (
        3 * body_start if run_doubled else 0
    )
    estimate = total * (letters_per_candidate * 0.2e-6 + 1.0e-6) + len(orders) * len(spec.reflectors) * 0.02
    if estimate > budget_seconds * 1.5:
        more_time = " ou allongez la durée de recherche (55 s au plus)" if estimate < 55 * 1.5 else ""
        raise SearchTooLarge(
            f"{_thousands(total)} réglages à essayer (environ {max(1, round(estimate))} s) : trop pour le temps "
            "imparti. Fixez une partie des réglages (souvent l'ordre des rotors ou le réflecteur), donnez un mot "
            f"connu à une place connue{more_time}."
        )

    heap: List[Tuple[float, int, tuple]] = []  # (score, tie, état) : les ``keep`` meilleurs
    doubled_hits: List[tuple] = []
    tie = 0
    evaluated = 0
    deadline = start + budget_seconds
    complete = True
    cog = model.stepping == "cog"
    plug = list(range(26))
    for a, b in spec.plugboard:
        plug[a], plug[b] = b, a

    indicator_letters = list(ciphertext[:body_start])
    outer = itertools.product(spec.reflectors, orders, greek_choices)
    for reflector, order, greek in outer:
        wiring = spec.reflector_wiring if reflector == "CUSTOM" else model.reflector(reflector).wiring
        specs = [model.rotor(name) for name in order[moving]]
        greek_rotor = (model.greek_rotor(order[0]), greek[0]) if greek_slot else None
        tables = _Order(model, specs, wiring, greek_rotor, plug,
                        reflector_tables if reflector_tables is not None else reflector_offsets)
        run = tables.run_cog if cog else tables.run_lever
        for k, sl, sm, sr in itertools.product(reflector_offsets, *slot_lists):
            evaluated += 1
            if evaluated & 1023 == 0 and now() > deadline:
                complete = False
                break
            if doubled_indicator != "only":
                score = run(screen, sl[0], sm[0], sr[0], sl[1], sm[1], sr[1], k, table, crib)
                if score is not None:
                    tie += 1
                    if len(heap) < keep:
                        heapq.heappush(heap, (score, tie, (order, reflector, k, greek, sl, sm, sr)))
                    elif score > heap[0][0]:
                        heapq.heapreplace(heap, (score, tie, (order, reflector, k, greek, sl, sm, sr)))
            if run_doubled:
                doubled = _decrypt_prefix(tables, indicator_letters, sl, sm, sr, k, cog, model.reflector_rotates)
                if doubled[:count_key] == doubled[count_key:]:
                    doubled_hits.append((order, reflector, k, greek, sl, sm, sr))
        if not complete:
            break

    # Déchiffrement complet des meilleurs, affinage des bagues, classement.
    def make_key(state, positions_override=None, rings_override=None) -> EnigmaKey:
        order, reflector, k, greek, sl, sm, sr = state
        positions = [sl[0], sm[0], sr[0]]
        rings = [sl[1], sm[1], sr[1]]
        if positions_override:
            positions = list(positions_override)
        if rings_override:
            rings = list(rings_override)
        if greek_slot:
            positions = [greek[0]] + positions
            rings = [0] + rings
        return EnigmaKey(
            model, tuple(order), tuple(rings), tuple(positions), reflector,
            spec.reflector_wiring, k, spec.plugboard,
        )

    def full_score(key: EnigmaKey, text: Sequence[int]) -> Tuple[List[int], float]:
        plain = EnigmaMachine(key).process(text)
        return plain, quadgram_mean(plain, table)

    pool: List[Candidate] = []
    states = [state for _, _, state in sorted(heap, reverse=True)]
    for state in states:
        key = make_key(state)
        plain, score = full_score(key, ciphertext)
        pool.append(Candidate(key, plain, score))
    pool.sort(key=lambda c: c.score, reverse=True)

    if refine_slots and pool:
        refined = []
        for candidate in pool[: max(8, max_results)]:
            refined.append(_refine_rings(candidate, ciphertext, refine_slots, greek_slot, full_score))
        pool = refined + pool[max(8, max_results):]
        notes.append(
            "Bagues et positions inconnues ensemble : seul leur écart compte pour le câblage ; "
            "les bagues affichées sont équivalentes (la bague de gauche est mise à A)."
        )

    for state in doubled_hits:
        indicator_key = make_key(state)
        decoded_indicator = EnigmaMachine(indicator_key).process(ciphertext[:body_start])
        message_key = tuple(decoded_indicator[:count_key])
        body_key = indicator_key.with_positions(message_key)
        plain, score = full_score(body_key, ciphertext[body_start:])
        pool.append(Candidate(indicator_key, plain, score, indicator=ints_to_letters(decoded_indicator),
                              message_key=message_key))

    words = [w for w in (normalize_letters(word) for word in crib_words) if w]
    for candidate in pool:
        if words:
            text = candidate.text
            candidate.crib_found = any(word in text for word in words)

    # Un même clair peut venir de réglages équivalents : garder le premier.
    pool.sort(key=lambda c: (c.crib_found, c.score), reverse=True)
    seen = set()
    unique: List[Candidate] = []
    for candidate in pool:
        if candidate.text in seen:
            continue
        seen.add(candidate.text)
        unique.append(candidate)

    elapsed = now() - start
    if not complete:
        notes.append(
            f"Recherche interrompue après {elapsed:.0f} s : {_thousands(evaluated)} réglages sur "
            f"{_thousands(total)} essayés."
        )
    return SearchReport(unique[: max(max_results, 1) * 2], evaluated, total, elapsed, complete, notes)


def _decrypt_prefix(tables: _Order, ct: Sequence[int], sl, sm, sr, k: int, cog: bool, rotates: bool) -> List[int]:
    """Déchiffrement court (indicateur) avec les tables précalculées."""
    pl, rl = sl
    pm, rm = sm
    pr, rr = sr
    nl, nm, nr = tables.notch_l, tables.notch_m, tables.notch_r
    out = []
    for c in ct:
        if cog:
            if nr[pr]:
                if nm[pm]:
                    if nl[pl] and rotates:
                        k = _NEXT[k]
                    pl = _NEXT[pl]
                pm = _NEXT[pm]
        else:
            if nm[pm]:
                pm = _NEXT[pm]
                pl = _NEXT[pl]
            elif nr[pr]:
                pm = _NEXT[pm]
        pr = _NEXT[pr]
        inner = tables.inner[k][((pl - rl) % 26) * 26 + (pm - rm) % 26]
        orr = (pr - rr) % 26
        out.append(tables.rb[orr][inner[tables.rf[orr][c]]])
    return out


def _refine_rings(candidate: Candidate, ciphertext: Sequence[int], slots: Sequence[int], greek_slot: bool,
                  full_score) -> Candidate:
    """Décale ensemble position et bague (même câblage, autre moment d'entraînement)
    pour les rotors dont l'encoche compte ; deux passes, droite puis milieu."""
    best = candidate
    offset = 1 if greek_slot else 0
    for _ in range(2):
        improved = False
        for j in sorted(slots, reverse=True):
            index = offset + j
            for d in range(1, 26):
                positions = list(best.key.positions)
                rings = list(best.key.rings)
                positions[index] = (positions[index] + d) % 26
                rings[index] = (rings[index] + d) % 26
                key = EnigmaKey(best.key.model, best.key.rotors, tuple(rings), tuple(positions), best.key.reflector,
                                best.key.reflector_wiring, best.key.reflector_position, best.key.plugboard)
                plain, score = full_score(key, ciphertext)
                if score > best.score + 1e-9:
                    best = Candidate(key, plain, score)
                    improved = True
        if not improved:
            break
    return best


__all__ = [
    "ALPHABET",
    "Candidate",
    "EnigmaKey",
    "EnigmaMachine",
    "MODELS",
    "ModelSpec",
    "SearchReport",
    "SearchSpec",
    "SearchTooLarge",
    "doubled_message_key",
    "format_letters",
    "get_model",
    "group_letters",
    "ints_to_letters",
    "letters_to_ints",
    "merged_quadgrams",
    "military_preparation",
    "normalize_letters",
    "parse_letter_values",
    "parse_plugboard",
    "parse_reflector_wiring",
    "parse_rotor_order",
    "quadgram_mean",
    "run_key",
    "search",
]
