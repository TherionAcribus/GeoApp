"""Codes couleur : une liste de couleurs (noms en français, anglais ou
allemand, ou codes hexadécimaux) -> chiffres, lettres ou notes.

Systèmes (tables relevées sur kryptografie.de, sauf mention) :

- **résistances** : noir 0, marron 1, rouge 2, orange 3, jaune 4, vert 5,
  bleu 6, violet 7, gris 8, blanc 9 ; groupe de 3 à 6 bagues -> valeur en ohms
  (or et argent : multiplicateurs 0,1 et 0,01, ou tolérance) ;
- **Cuisenaire** : réglettes blanc 1, rouge 2, vert clair 3, rose/magenta 4,
  jaune 5, vert foncé 6, noir 7, marron 8, bleu 9, orange 10 (-> 0) ;
- **billard** : blanche 0 ; pleines jaune 1, bleue 2, rouge 3, violette 4,
  orange 5, verte 6, marron 7, noire 8 ; rayées 9 à 15 dans le même ordre ;
- **DIN 2403** (tuyauteries) : bleu 0, vert 1, rouge 2, gris 3, jaune+rouge 4,
  jaune+noir 5, orange 6, violet 7, marron+rouge 8, marron+noir 9 ;
- **Krempel** : 1 à 5 cases d'une couleur = une lettre (rouge A-E, jaune
  F-J, vert K-O, bleu P R S T U, orange V-Z ; Q = vert + orange + orange) ;
- **musique des couleurs** (Farbmusik) : cercle chromatique rouge = fa♯ …
  rouge-violet = fa, nombres 1 à 12 ;
- **Farbcode** (MyGeoTools) : 27 teintes exactes en hexadécimal -> lettres ;
- **CSS** : code hexadécimal -> nom de couleur CSS le plus proche, et
  inversement.
"""

from __future__ import annotations

import re
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

try:
    from .colors import COLORS, Token, normalize, tokenize  # type: ignore[import-not-found]
except ImportError:
    from colors import COLORS, Token, normalize, tokenize  # type: ignore[no-redef]

RESISTOR = {"black": 0, "brown": 1, "red": 2, "orange": 3, "yellow": 4, "green": 5, "blue": 6,
            "violet": 7, "grey": 8, "white": 9}
RESISTOR_MULTIPLIER = {"gold": -1, "silver": -2}
RESISTOR_TOLERANCE = {"brown": "1 %", "red": "2 %", "green": "0,5 %", "blue": "0,25 %", "violet": "0,1 %",
                      "grey": "0,05 %", "gold": "5 %", "silver": "10 %"}
CUISENAIRE = {"white": 1, "red": 2, "light_green": 3, "magenta": 4, "violet": 4, "yellow": 5, "dark_green": 6,
              "black": 7, "brown": 8, "blue": 9, "orange": 0}
BILLIARD_ORDER = ["yellow", "blue", "red", "violet", "orange", "green", "brown", "black"]
DIN2403 = {("blue",): 0, ("green",): 1, ("red",): 2, ("grey",): 3, ("yellow", "red"): 4, ("yellow", "black"): 5,
           ("orange",): 6, ("violet",): 7, ("brown", "red"): 8, ("brown", "black"): 9}
KREMPEL = {"red": "ABCDE", "yellow": "FGHIJ", "green": "KLMNO", "blue": "PRSTU", "orange": "VWXYZ"}
MUSIC = ["red", "red_orange", "orange", "yellow_orange", "yellow", "yellow_green", "green", "blue_green",
         "blue", "blue_violet", "violet", "red_violet"]
MUSIC_NOTES = ["fa♯", "sol", "sol♯", "la", "la♯", "si", "do", "do♯", "ré", "ré♯", "mi", "fa"]
FARBCODE = {  # MyGeoTools, d'après kryptografie.de
    "K": "FFFF96", "M": "CD913F", "L": "CA3E5E", "W": "FF98D5", "T": "538CD0", "V": "B2DCCD", "C": "92F846",
    "Y": "AFC84A", "F": "B9B9B9", "G": "EBEBDE", "I": "FFFF00", "D": "FFC82F", "E": "FF7600", "O": "FF0000",
    "B": "AF0D66", "S": "792187", "A": "0000B4", "N": "0C4B64", "U": "009A25", "H": "646464", "P": "AF9B32",
    "Z": "3F190C", "J": "371370", "X": "00004A", "R": "254619", "Q": "000000", " ": "FFFFFF",
}

SYSTEMS = {
    "resistor": "Code des résistances",
    "cuisenaire": "Réglettes Cuisenaire",
    "billiard": "Boules de billard",
    "din2403": "Tuyauteries DIN 2403",
    "krempel": "Code Krempel",
    "music": "Musique des couleurs (Farbmusik)",
    "farbcode": "Farbcode (MyGeoTools)",
    "css": "Couleurs CSS",
}
PALETTES = {
    "resistor": list(RESISTOR) + list(RESISTOR_MULTIPLIER),
    "cuisenaire": [k for k in CUISENAIRE if k != "violet"],
    "billiard": BILLIARD_ORDER + ["white"],
    "din2403": ["blue", "green", "red", "grey", "yellow", "black", "orange", "violet", "brown"],
    "krempel": list(KREMPEL),
    "music": MUSIC,
}


def _rgb(hex_value: str) -> Tuple[int, int, int]:
    return int(hex_value[0:2], 16), int(hex_value[2:4], 16), int(hex_value[4:6], 16)


def _distance(a: Tuple[int, int, int], b: Tuple[int, int, int]) -> int:
    return sum((x - y) ** 2 for x, y in zip(a, b))


def _hex_values(text: str) -> List[Tuple[str, Tuple[int, int, int]]]:
    values = []
    for match in re.finditer(r"#?\b([0-9a-fA-F]{6})\b|rgb\s*\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", text):
        if match.group(1):
            values.append((match.group(0), _rgb(match.group(1))))
        else:
            values.append((match.group(0), (int(match.group(2)), int(match.group(3)), int(match.group(4)))))
    return values


class ColorCodesPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "color_codes"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        system = str(inputs.get("system", "auto") or "auto").lower()
        if system != "auto" and system not in SYSTEMS:
            return self._error_response(f"Système inconnu : {system}", start)
        if mode == "encode":
            if system == "auto":
                return self._error_response("Choisissez le système pour encoder.", start)
            try:
                output = self._encode(system, text)
            except ValueError as exc:
                return self._error_response(str(exc), start)
            result = self._make_result(output, 1.0, {"mode": "encode", "system": system}, {"description": SYSTEMS[system]})
            return self._ok_response([result], SYSTEMS[system], start)
        if mode not in {"decode", "detect"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)

        systems = list(SYSTEMS) if system == "auto" else [system]
        results = []
        for name in systems:
            try:
                decoded = getattr(self, f"_decode_{name}")(text)
            except ValueError as exc:
                if system != "auto":
                    return self._error_response(str(exc), start)
                continue
            if decoded is None:
                continue
            output, confidence, metadata = decoded
            metadata = {"description": SYSTEMS[name], **metadata}
            results.append(self._make_result(output, confidence, {"mode": "decode", "system": name}, metadata,
                                             result_id=f"result_{len(results) + 1}"))
        if not results:
            return self._error_response("Aucune couleur reconnue pour ce système.", start)
        results.sort(key=lambda r: r["confidence"], reverse=True)
        for index, result in enumerate(results, 1):
            result["id"] = f"result_{index}"
        best = results[0]
        return self._ok_response(results, f"{best['metadata']['description']} : {best['text_output'][:80]}", start)

    # ------------------------------------------------------------------
    # Lecture commune
    # ------------------------------------------------------------------
    @staticmethod
    def _tokens(text: str, system: str) -> List[Token]:
        tokens, unknown = tokenize(text, PALETTES[system])
        if not tokens:
            return []
        if unknown and len(unknown) > len(tokens):
            return []  # du texte ordinaire, pas une liste de couleurs
        return tokens

    @staticmethod
    def _confidence(tokens: Sequence[Token], unknown_count: int) -> float:
        return round(max(0.2, 0.8 - 0.1 * unknown_count), 3)

    def _simple(self, text: str, system: str, table: Dict[str, int]) -> Optional[Tuple[List[int], List[Token], int]]:
        tokens = self._tokens(text, system)
        if not tokens:
            return None
        values, missing = [], 0
        for token in tokens:
            for _ in range(max(1, token.count)):
                if token.color in table:
                    values.append(table[token.color])
                else:
                    values.append(-1)
                    missing += 1
        if missing == len(values):
            return None
        return values, tokens, missing

    # ------------------------------------------------------------------
    # Systèmes
    # ------------------------------------------------------------------
    def _decode_resistor(self, text: str):
        tokens = self._tokens(text, "resistor")
        if not tokens or any(t.color not in RESISTOR and t.color not in RESISTOR_MULTIPLIER for t in tokens):
            return None
        digits = "".join(str(RESISTOR[t.color]) if t.color in RESISTOR else "x" for t in tokens)
        groups, current = [], []
        for token in tokens:
            current.append(token.color)
            if token.group_end:
                groups.append(current)
                current = []
        values = [self._ohms(group) for group in groups if 3 <= len(group) <= 6]
        metadata: Dict[str, Any] = {"digits": digits.replace("x", "")}
        if values and all(values):
            metadata["resistances"] = values
        output = digits.replace("x", "") if "x" in digits else digits
        if values and all(values) and len(groups) > 0:
            output = f"{output} ({' ; '.join(values)})"
        return output, 0.6, metadata

    @staticmethod
    def _ohms(bands: Sequence[str]) -> Optional[str]:
        tolerance = ""
        if len(bands) >= 4 and bands[-1] in RESISTOR_TOLERANCE and (len(bands) > 4 or bands[-1] in ("gold", "silver") or len(bands) == 4):
            *bands, last = bands if len(bands) < 6 else bands[:-1]
            tolerance = RESISTOR_TOLERANCE.get(last, "")
        if len(bands) < 3:
            return None
        *figures, multiplier = bands
        if any(f not in RESISTOR for f in figures):
            return None
        power = RESISTOR.get(multiplier, RESISTOR_MULTIPLIER.get(multiplier))
        if power is None:
            return None
        value = int("".join(str(RESISTOR[f]) for f in figures)) * 10 ** power
        for unit, scale in (("GΩ", 1e9), ("MΩ", 1e6), ("kΩ", 1e3)):
            if value >= scale:
                text = f"{value / scale:g} {unit}"
                break
        else:
            text = f"{value:g} Ω"
        return text.replace(".", ",") + (f" ± {tolerance}" if tolerance else "")

    def _decode_cuisenaire(self, text: str):
        tokens = self._tokens(text, "cuisenaire")
        if not tokens or not any(t.color in CUISENAIRE or t.color == "green" for t in tokens):
            return None
        digits, notes = [], []
        for token in tokens:
            for _ in range(max(1, token.count)):
                if token.color == "green":
                    digits.append("[3/6]")
                    notes.append("« vert » seul : vert clair (3) ou vert foncé (6) ?")
                else:
                    digits.append(str(CUISENAIRE[token.color]) if token.color in CUISENAIRE else "?")
        return "".join(digits), 0.6 if "?" not in digits else 0.3, {"notes": sorted(set(notes))}

    def _decode_billiard(self, text: str):
        tokens = self._tokens(text, "billiard")
        if not tokens:
            return None
        numbers = []
        for token in tokens:
            if token.color == "white":
                number = 0
            elif token.color in BILLIARD_ORDER:
                number = BILLIARD_ORDER.index(token.color) + 1
                if token.stripe:
                    if token.color == "black":
                        return None
                    number += 8
            elif token.color in ("magenta",):
                number = 4 + (8 if token.stripe else 0)  # boules violettes parfois dites « roses »
            else:
                return None
            numbers.extend([number] * max(1, token.count))
        hexa = "".join(format(n, "X") for n in numbers)
        return " ".join(str(n) for n in numbers), 0.55, {"hex": hexa}

    def _decode_din2403(self, text: str):
        tokens = self._tokens(text, "din2403")
        if not tokens:
            return None
        digits, i = [], 0
        while i < len(tokens):
            token = tokens[i]
            if token.joined and i + 1 < len(tokens):
                key = (token.color, tokens[i + 1].color)
                if key not in DIN2403:
                    return None
                digits.append(str(DIN2403[key]))
                i += 2
                continue
            key = (token.color,)
            if key not in DIN2403:
                return None
            digits.extend([str(DIN2403[key])] * max(1, token.count))
            i += 1
        return "".join(digits), 0.55, {}

    def _decode_krempel(self, text: str):
        tokens = self._tokens(text, "krempel")
        if not tokens:
            return None
        letters, run_color, run_length = [], None, 0
        groups: List[List[Token]] = [[]]
        for token in tokens:
            groups[-1].append(token)
            if token.group_end:
                groups.append([])
        for group in groups:
            if not group:
                continue
            colors = [t.color for t in group for _ in range(max(1, t.count))]
            if colors == ["green", "orange", "orange"]:
                letters.append("Q")
                continue
            if len(set(colors)) != 1 or colors[0] not in KREMPEL or len(colors) > 5:
                return None
            letters.append(KREMPEL[colors[0]][len(colors) - 1])
        return "".join(letters), 0.6, {}

    def _decode_music(self, text: str):
        tokens = self._tokens(text, "music")
        if not tokens or any(t.color not in MUSIC and t.color != "magenta" for t in tokens):
            return None
        numbers = [MUSIC.index("red_violet" if t.color == "magenta" else t.color) + 1 for t in tokens for _ in range(max(1, t.count))]
        notes = [MUSIC_NOTES[n - 1] for n in numbers]
        compact = "".join({10: "0", 11: "A", 12: "B"}.get(n, str(n)) for n in numbers)
        return compact, 0.5, {"numbers": numbers, "notes": " ".join(notes)}

    def _decode_farbcode(self, text: str):
        values = _hex_values(text)
        if not values:
            return None
        letters, exact = [], 0
        for _raw, rgb in values:
            letter, hexa = min(FARBCODE.items(), key=lambda item: _distance(_rgb(item[1]), rgb))
            exact += _rgb(hexa) == rgb
            letters.append(letter)
        confidence = 0.9 if exact == len(values) else 0.4
        return "".join(letters), confidence, {"exact_colors": exact, "colors": len(values)}

    def _decode_css(self, text: str):
        from PIL import ImageColor

        values = _hex_values(text)
        if values:
            names = []
            for _raw, rgb in values:
                name = min(ImageColor.colormap, key=lambda n: _distance(ImageColor.getrgb(n)[:3], rgb))
                names.append(name)
            return " ".join(names), 0.5, {"note": "nom CSS le plus proche ; premières lettres : " + "".join(n[0] for n in names).upper()}
        words = re.findall(r"[a-z]+", normalize(text))
        known = [w for w in words if w in ImageColor.colormap]
        if not known or len(known) < len(words) / 2:
            return None
        return " ".join(ImageColor.colormap[w].upper() for w in known), 0.45, {"names": known}

    # ------------------------------------------------------------------
    # Encodage
    # ------------------------------------------------------------------
    def _encode(self, system: str, text: str) -> str:
        names = {key: value[0] for key, value in COLORS.items()}
        if system == "resistor":
            reverse = {v: k for k, v in RESISTOR.items()}
            return ", ".join(names[reverse[int(d)]] for d in re.sub(r"\D", "", text))
        if system == "cuisenaire":
            reverse = {v: k for k, v in CUISENAIRE.items() if k != "violet"}
            return ", ".join(names[reverse[int(d)]] for d in re.sub(r"\D", "", text))
        if system == "billiard":
            out = []
            for number in (int(n) for n in re.findall(r"\d+", text)):
                if number == 0:
                    out.append("blanche")
                elif 1 <= number <= 8:
                    out.append(f"{names[BILLIARD_ORDER[number - 1]]} pleine")
                elif 9 <= number <= 15:
                    out.append(f"{names[BILLIARD_ORDER[number - 9]]} rayée")
                else:
                    raise ValueError(f"Boule {number} : 0 à 15.")
            return ", ".join(out)
        if system == "din2403":
            reverse = {v: k for k, v in DIN2403.items()}
            return ", ".join(" + ".join(names[c] for c in reverse[int(d)]) for d in re.sub(r"\D", "", text))
        if system == "krempel":
            out = []
            for char in normalize(text).upper():
                if char == "Q":
                    out.append("vert, orange, orange")
                    continue
                for color, letters in KREMPEL.items():
                    if char in letters:
                        out.append(f"{letters.index(char) + 1}×{names[color]}")
                        break
            return " / ".join(out)
        if system == "music":
            out = []
            for char in text.upper():
                value = {"0": 10, "A": 11, "B": 12}.get(char, int(char) if char.isdigit() and char != "0" else None)
                if value:
                    out.append(names[MUSIC[value - 1]])
            return ", ".join(out)
        if system == "farbcode":
            return " ".join("#" + FARBCODE[c] for c in normalize(text).upper() if c in FARBCODE)
        if system == "css":
            from PIL import ImageColor

            return " ".join(ImageColor.colormap.get(w, "?").upper() for w in re.findall(r"[a-z]+", normalize(text)))
        raise ValueError(f"Système inconnu : {system}")


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return ColorCodesPlugin().execute(inputs)
