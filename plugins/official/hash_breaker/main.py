"""Recherche de coordonnées (ou de tout texte) à partir de leur empreinte
MD5, SHA… : « l'empreinte MD5 des coordonnées finales est 1a2b… ».

Deux modes :

- **masque** (comme le Hash Breaker de GC Wizard) : un texte avec des
  inconnues, ``N 48° 5A.BCD E 002° 2E.FGH``, et les valeurs possibles de
  chaque inconnue, ``A=0-9; B=1,3,5; C=4-6#2``. Chaque combinaison est
  hashée et comparée. Améliorations par rapport à GC Wizard :

  * ``?`` remplace n'importe quel chiffre sans déclarer de variable ;
  * une plage écrite avec des zéros (``00-59``) garde sa largeur (``07``) ;
  * ``[A+B]``, ``[C*2-1]`` sont calculés (GC Wizard les hashe tels quels).

  Les variables sont des lettres majuscules isolées, remplacées seulement là
  où elles apparaissent en majuscule.

- **zone** : toutes les coordonnées au millième de minute dans un rayon
  autour d'un point (par défaut les coordonnées publiées de la cache), dans
  les écritures courantes (``N 48° 51.234 E 002° 21.456``, sans ``°``,
  compacte, chiffres seuls…).

Algorithmes : déduits de la longueur de l'empreinte (8 caractères : CRC32,
Adler-32 ; 32 : MD5, MD4 ; 40 : SHA-1, RIPEMD-160, BLAKE2b-160 ; 64 :
SHA-256, SHA3-256, Keccak-256…), ou imposés. MD4, Keccak et Whirlpool sont
en Python pur (``extra_hashes.py``) : en mode auto, ils ne passent qu'après
les fonctions natives, si celles-ci n'ont rien trouvé.
"""

from __future__ import annotations

import ast
import hashlib
import itertools
import math
import operator
import re
import time
import zlib
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

try:
    from .extra_hashes import keccak_function, md4, whirlpool  # type: ignore[import-not-found]
except ImportError:
    from extra_hashes import keccak_function, md4, whirlpool  # type: ignore[no-redef]


DEFAULT_BUDGET_SECONDS = 40.0
MAX_BUDGET_SECONDS = 55.0  # le gestionnaire coupe les plugins à 60 s par défaut
MAX_CANDIDATES = 200_000_000  # au-delà, inutile de commencer
MAX_MATCHES = 20
DEFAULT_RADIUS_M = 500
MAX_RADIUS_M = 5000
METERS_PER_MILLI_MINUTE_LAT = 1.852  # 0,001' de latitude ≈ 1,852 m


# ----------------------------------------------------------------------
# Algorithmes
# ----------------------------------------------------------------------
def _blake2b(size: int) -> Callable[[bytes], bytes]:
    return lambda data: hashlib.blake2b(data, digest_size=size).digest()


def _named(name: str) -> Optional[Callable[[bytes], bytes]]:
    try:
        hashlib.new(name, b"")
    except (ValueError, TypeError):
        return None  # absent de cette version d'OpenSSL
    constructor = getattr(hashlib, name, None)
    if constructor is not None:
        return lambda data: constructor(data).digest()
    return lambda data: hashlib.new(name, data).digest()


_ALGORITHM_FACTORIES: Dict[str, Callable[[], Optional[Callable[[bytes], bytes]]]] = {
    "md5": lambda: _named("md5"),
    "sha1": lambda: _named("sha1"),
    "ripemd160": lambda: _named("ripemd160"),
    "sha224": lambda: _named("sha224"),
    "sha256": lambda: _named("sha256"),
    "sha384": lambda: _named("sha384"),
    "sha512": lambda: _named("sha512"),
    "sha512_224": lambda: _named("sha512_224"),
    "sha512_256": lambda: _named("sha512_256"),
    "sha3_224": lambda: _named("sha3_224"),
    "sha3_256": lambda: _named("sha3_256"),
    "sha3_384": lambda: _named("sha3_384"),
    "sha3_512": lambda: _named("sha3_512"),
    "blake2b160": lambda: _blake2b(20),
    "blake2b224": lambda: _blake2b(28),
    "blake2b256": lambda: _blake2b(32),
    "blake2b384": lambda: _blake2b(48),
    "blake2b512": lambda: _blake2b(64),
    "blake2s256": lambda: lambda data: hashlib.blake2s(data).digest(),
    "crc32": lambda: lambda data: zlib.crc32(data).to_bytes(4, "big"),
    "adler32": lambda: lambda data: zlib.adler32(data).to_bytes(4, "big"),
    # Python pur (extra_hashes.py) : essayés après les autres en mode auto
    "md4": lambda: md4,
    "keccak224": lambda: keccak_function(28),
    "keccak256": lambda: keccak_function(32),
    "keccak384": lambda: keccak_function(48),
    "keccak512": lambda: keccak_function(64),
    "whirlpool": lambda: whirlpool,
}
DIGEST_SIZES = {
    "crc32": 4, "adler32": 4,
    "md5": 16, "md4": 16,
    "sha1": 20, "ripemd160": 20, "blake2b160": 20,
    "sha224": 28, "sha512_224": 28, "sha3_224": 28, "blake2b224": 28, "keccak224": 28,
    "sha256": 32, "sha512_256": 32, "sha3_256": 32, "blake2b256": 32, "blake2s256": 32, "keccak256": 32,
    "sha384": 48, "sha3_384": 48, "blake2b384": 48, "keccak384": 48,
    "sha512": 64, "sha3_512": 64, "blake2b512": 64, "keccak512": 64, "whirlpool": 64,
}
SLOW_ALGORITHMS = frozenset({"md4", "keccak224", "keccak256", "keccak384", "keccak512", "whirlpool"})
SHORT_DIGEST_BYTES = 4  # CRC32, Adler-32 : des collisions sont possibles sur une grande recherche


def algorithms_for(target: bytes, choice: str) -> List[Tuple[str, Callable[[bytes], bytes]]]:
    names = [choice] if choice != "auto" else [n for n, size in DIGEST_SIZES.items() if size == len(target)]
    found = []
    for name in names:
        if name not in _ALGORITHM_FACTORIES:
            raise ValueError(f"Algorithme inconnu : {name}")
        if DIGEST_SIZES[name] != len(target):
            raise ValueError(f"Une empreinte {name} fait {DIGEST_SIZES[name] * 2} caractères hexadécimaux, pas {len(target) * 2}.")
        function = _ALGORITHM_FACTORIES[name]()
        if function is not None:
            found.append((name, function))
    if not found:
        raise ValueError(f"Aucun algorithme connu ne produit une empreinte de {len(target) * 2} caractères.")
    return found


def parse_target(raw: str) -> bytes:
    cleaned = re.sub(r"[\s:]", "", raw).lower()
    if not cleaned or not re.fullmatch(r"[0-9a-f]+", cleaned) or len(cleaned) % 2:
        raise ValueError("L'empreinte doit être en hexadécimal (ex : 5d41402abc4b2a76b9719d911017c592).")
    return bytes.fromhex(cleaned)


# ----------------------------------------------------------------------
# Masque et variables
# ----------------------------------------------------------------------
_VALUE_ITEM = re.compile(r"^\s*(\d+)\s*(?:-\s*(\d+)\s*(?:#\s*(\d+)\s*)?)?$")


def parse_values(spec: str) -> List[str]:
    """``0-9``, ``1,3,5``, ``4-6#2``, ``00-59`` (zéros gardés) -> valeurs texte, sans doublon, triées."""
    values: List[str] = []
    for item in spec.split(","):
        match = _VALUE_ITEM.match(item)
        if not match:
            raise ValueError(f"Valeurs illisibles : « {item.strip()} » (ex : 0-9, 1,3,5, 4-6#2, 00-59)")
        start_text, end_text, step_text = match.groups()
        width = len(start_text) if start_text.startswith("0") and len(start_text) > 1 else 0
        if end_text is None:
            values.append(start_text)
            continue
        if end_text.startswith("0") and len(end_text) > 1:
            width = max(width, len(end_text))
        start, end, step = int(start_text), int(end_text), int(step_text or 1)
        if step <= 0:
            raise ValueError("Le pas (#) doit être positif")
        direction = 1 if end >= start else -1
        for number in range(start, end + direction, step * direction):
            values.append(str(number).zfill(width))
    unique = list(dict.fromkeys(values))
    return sorted(unique, key=lambda v: (int(v), v))


def parse_variables(raw: str) -> Dict[str, List[str]]:
    """``A=0-9; B=1,3,5`` (ou une variable par ligne) -> {lettre: valeurs}."""
    variables: Dict[str, List[str]] = {}
    for chunk in re.split(r"[;\n]+", raw or ""):
        chunk = chunk.strip()
        if not chunk:
            continue
        match = re.match(r"^([A-Za-z])\s*[=:]\s*(.+)$", chunk)
        if not match:
            raise ValueError(f"Variable illisible : « {chunk} » (format : A=0-9)")
        name = match.group(1).upper()
        if name in variables:
            raise ValueError(f"La variable {name} est définie deux fois")
        variables[name] = parse_values(match.group(2))
    return variables


_ALLOWED_OPERATORS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.USub: operator.neg, ast.UAdd: operator.pos,
}


def _compile_expression(expression: str, names: Sequence[str]) -> Callable[[Dict[str, int]], str]:
    """``A+B*2`` -> fonction(valeurs) -> texte. Opérations arithmétiques seulement."""
    tree = ast.parse(expression.strip(), mode="eval")

    def evaluate(node: ast.AST, values: Dict[str, int]) -> float:
        if isinstance(node, ast.Expression):
            return evaluate(node.body, values)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.Name) and node.id in names:
            return values[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_OPERATORS:
            if isinstance(node.op, ast.Pow):
                exponent = evaluate(node.right, values)
                if abs(exponent) > 10:
                    raise ValueError("Exposant trop grand")
                return evaluate(node.left, values) ** exponent
            return _ALLOWED_OPERATORS[type(node.op)](evaluate(node.left, values), evaluate(node.right, values))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_OPERATORS:
            return _ALLOWED_OPERATORS[type(node.op)](evaluate(node.operand, values))
        raise ValueError(f"Expression non autorisée : [{expression}] (nombres, variables et + - * / // % ** seulement)")

    def render(values: Dict[str, int]) -> str:
        result = evaluate(tree, values)
        if isinstance(result, float) and result.is_integer():
            result = int(result)
        return str(result)

    # Validation immédiate avec des valeurs factices (noms inconnus, syntaxe…).
    render({name: 1 for name in names})
    return render


class Mask:
    """Masque découpé en morceaux fixes et en trous (variable, ``?`` ou expression)."""

    def __init__(self, mask: str, variables: Dict[str, List[str]]) -> None:
        self.variables = dict(variables)
        pieces: List[Any] = []  # str (texte fixe) ou ("var", nom) / ("expr", fonction)
        wildcard_count = 0
        position = 0
        pattern = re.compile(r"\[([^\[\]]+)\]|\?|([A-Z])")
        for match in pattern.finditer(mask):
            expression, letter = match.group(1), match.group(2)
            if letter is not None and letter not in variables:
                continue  # lettre ordinaire (N, E, texte…)
            pieces.append(mask[position:match.start()])
            if expression is not None:
                pieces.append(("expr", _compile_expression(expression, list(variables))))
            elif letter is not None:
                pieces.append(("var", letter))
            else:
                wildcard_count += 1
                name = f"?{wildcard_count}"
                self.variables[name] = [str(d) for d in range(10)]
                pieces.append(("var", name))
            position = match.end()
        pieces.append(mask[position:])
        self.pieces = [p for p in pieces if p != ""]
        used = {p[1] for p in self.pieces if isinstance(p, tuple) and p[0] == "var"}
        self.unused = sorted(name for name in variables if name not in used and not self._in_expressions(mask, name))
        self.names = list(self.variables)

    @staticmethod
    def _in_expressions(mask: str, name: str) -> bool:
        return any(re.search(rf"\b{name}\b", expr) for expr in re.findall(r"\[([^\[\]]+)\]", mask))

    @property
    def combinations(self) -> int:
        return math.prod(len(v) for v in self.variables.values()) if self.variables else 1

    def candidates(self) -> Iterator[str]:
        names = self.names
        if not any(isinstance(p, tuple) and p[0] == "expr" for p in self.pieces):
            # Chemin rapide : une chaîne de format, remplie au niveau C.
            index = {name: i for i, name in enumerate(names)}
            fmt = "".join(
                p.replace("{", "{{").replace("}", "}}") if isinstance(p, str) else "{%d}" % index[p[1]]
                for p in self.pieces
            )
            for combo in itertools.product(*(self.variables[n] for n in names)):
                yield fmt.format(*combo)
            return
        for combo in itertools.product(*(self.variables[n] for n in names)):
            values = dict(zip(names, combo))
            numbers = None
            parts = []
            for piece in self.pieces:
                if isinstance(piece, str):
                    parts.append(piece)
                elif piece[0] == "var":
                    parts.append(values[piece[1]])
                else:
                    if numbers is None:
                        numbers = {k: int(v) for k, v in values.items()}
                    parts.append(piece[1](numbers))
            yield "".join(parts)


# ----------------------------------------------------------------------
# Zone autour d'un point
# ----------------------------------------------------------------------
_DDM = re.compile(
    r"([NS])\s*(\d{1,2})\s*[°º]?\s*(\d{1,2}(?:[.,]\d+)?)\s*['′]?\s*[,;/]?\s*([EWO])\s*(\d{1,3})\s*[°º]?\s*(\d{1,2}(?:[.,]\d+)?)",
    re.IGNORECASE,
)
_DECIMAL = re.compile(r"(-?\d{1,2}\.\d+)\s*[,;\s]\s*(-?\d{1,3}\.\d+)")


def parse_center(raw: str) -> Tuple[int, int]:
    """Coordonnée -> (latitude, longitude) signées en millièmes de minute."""
    text = (raw or "").strip()
    match = _DDM.search(text)
    if match:
        ns, lat_deg, lat_min, ew, lon_deg, lon_min = match.groups()
        lat = round((int(lat_deg) * 60 + float(lat_min.replace(",", "."))) * 1000)
        lon = round((int(lon_deg) * 60 + float(lon_min.replace(",", "."))) * 1000)
        return (-lat if ns.upper() == "S" else lat), (-lon if ew.upper() == "W" else lon)
    match = _DECIMAL.search(text)
    if match:
        return round(float(match.group(1)) * 60000), round(float(match.group(2)) * 60000)
    raise ValueError("Centre illisible : attendu « N 48° 51.234 E 002° 21.456 » ou « 48.8539, 2.3576 ».")


def _split(milli: int) -> Tuple[int, int, int]:
    value = abs(milli)
    degrees, rest = divmod(value, 60000)
    minutes, thousandths = divmod(rest, 1000)
    return degrees, minutes, thousandths


def _lat_text(milli: int, style: str) -> str:
    d, m, t = _split(milli)
    h = "N" if milli >= 0 else "S"
    return {
        "gc": f"{h} {d:02d}° {m:02d}.{t:03d}",
        "no_degree": f"{h} {d:02d} {m:02d}.{t:03d}",
        "compact": f"{h}{d:02d} {m:02d}.{t:03d}",
        "compact_degree": f"{h}{d:02d}° {m:02d}.{t:03d}",
        "letters_digits": f"{h}{d:02d}{m:02d}{t:03d}",
        "digits": f"{d:02d}{m:02d}{t:03d}",
    }[style]


def _lon_text(milli: int, style: str) -> str:
    d, m, t = _split(milli)
    h = "E" if milli >= 0 else "W"
    return {
        "gc": f"{h} {d:03d}° {m:02d}.{t:03d}",
        "no_degree": f"{h} {d:03d} {m:02d}.{t:03d}",
        "compact": f"{h}{d:03d} {m:02d}.{t:03d}",
        "compact_degree": f"{h}{d:03d}° {m:02d}.{t:03d}",
        "letters_digits": f"{h}{d:03d}{m:02d}{t:03d}",
        "digits": f"{d:03d}{m:02d}{t:03d}",
    }[style]


ZONE_STYLES = {
    "gc": ("N 48° 51.234 E 002° 21.456", " "),
    "no_degree": ("N 48 51.234 E 002 21.456", " "),
    "compact": ("N48 51.234 E002 21.456", " "),
    "compact_degree": ("N48° 51.234 E002° 21.456", " "),
    "letters_digits": ("N4851234E00221456", ""),
    "digits": ("4851234 00221456", " "),
}


def zone_points(center: Tuple[int, int], radius_m: float) -> Tuple[List[Tuple[int, int, int]], int]:
    """Lignes de latitude (lat, lon_min, lon_max) du disque, et nombre de points."""
    lat0, lon0 = center
    meters_per_lon = METERS_PER_MILLI_MINUTE_LAT * max(0.01, math.cos(math.radians(abs(lat0) / 60000)))
    half_lat = int(radius_m / METERS_PER_MILLI_MINUTE_LAT)
    rows = []
    total = 0
    for dlat in range(-half_lat, half_lat + 1):
        remaining = radius_m ** 2 - (dlat * METERS_PER_MILLI_MINUTE_LAT) ** 2
        half_lon = int(math.sqrt(max(0.0, remaining)) / meters_per_lon)
        rows.append((lat0 + dlat, lon0 - half_lon, lon0 + half_lon))
        total += 2 * half_lon + 1
    return rows, total


def zone_candidates(rows, styles: Sequence[str]) -> Iterator[Tuple[str, int, int]]:
    # Les longitudes sont écrites une fois par écriture, puis réutilisées à chaque ligne.
    lon_low = min(row[1] for row in rows)
    lon_high = max(row[2] for row in rows)
    lon_texts = {style: [_lon_text(lon, style) for lon in range(lon_low, lon_high + 1)] for style in styles}
    for lat, lon_min, lon_max in rows:
        for style in styles:
            prefix = _lat_text(lat, style) + ZONE_STYLES[style][1]
            texts = lon_texts[style]
            for lon in range(lon_min, lon_max + 1):
                yield prefix + texts[lon - lon_low], lat, lon


def _ddm(lat: int, lon: int) -> str:
    return f"{_lat_text(lat, 'gc')} {_lon_text(lon, 'gc')}"


# ----------------------------------------------------------------------
# Plugin
# ----------------------------------------------------------------------
class HashBreakerPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "hash_breaker"
        self.version = "1.1.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        try:
            target = parse_target(str(inputs.get("hash") or inputs.get("text") or ""))
            algorithms = algorithms_for(target, str(inputs.get("algorithm", "auto") or "auto").lower())
            encodings = self._encodings(str(inputs.get("encoding", "utf-8") or "utf-8").lower())
            budget = min(MAX_BUDGET_SECONDS, max(1.0, float(inputs.get("max_seconds") or DEFAULT_BUDGET_SECONDS)))
            mode = str(inputs.get("search", "mask") or "mask").lower()
            if mode == "mask":
                return self._mask_search(inputs, target, algorithms, encodings, budget, start)
            if mode == "zone":
                return self._zone_search(inputs, target, algorithms, encodings, budget, start)
            return self._error_response(f"Recherche inconnue : {mode} (mask ou zone)", start)
        except (ValueError, SyntaxError, ZeroDivisionError) as exc:
            return self._error_response(str(exc), start)

    @staticmethod
    def _encodings(choice: str) -> List[str]:
        if choice == "both":
            return ["utf-8", "latin-1"]
        if choice not in {"utf-8", "latin-1"}:
            raise ValueError("Encodage : utf-8, latin-1 ou both")
        return [choice]

    @staticmethod
    def _case_variants(choice: str) -> List[Callable[[str], str]]:
        variants = {"as_is": lambda s: s, "upper": str.upper, "lower": str.lower}
        if choice == "all":
            return list(variants.values())
        if choice not in variants:
            raise ValueError("Casse : as_is, upper, lower ou all")
        return [variants[choice]]

    def _run(self, candidates, target, algorithms, encodings, budget, transform=None):
        """Parcourt les candidats ; renvoie (correspondances, nombre testé, terminé ?)."""
        deadline = time.perf_counter() + budget
        matches = []
        tested = 0
        for item in candidates:
            text = item[0] if isinstance(item, tuple) else item
            variants = transform(text) if transform else (text,)
            for variant in variants:
                for encoding in encodings:
                    try:
                        data = variant.encode(encoding)
                    except UnicodeEncodeError:
                        continue
                    for name, function in algorithms:
                        if function(data) == target:
                            matches.append((item, variant, name, encoding))
                            if len(matches) >= MAX_MATCHES:
                                return matches, tested + 1, False
            tested += 1
            if tested % 4096 == 0 and time.perf_counter() > deadline:
                return matches, tested, False
        return matches, tested, True

    def _run_passes(self, make_candidates, target, algorithms, encodings, budget, info, transform=None):
        """Fonctions natives d'abord ; les fonctions en Python pur (lentes) ensuite,
        avec le temps restant, seulement si les premières n'ont rien trouvé."""
        fast = [item for item in algorithms if item[0] not in SLOW_ALGORITHMS]
        slow = [item for item in algorithms if item[0] in SLOW_ALGORITHMS]
        deadline = time.perf_counter() + budget
        matches, tested, complete = [], 0, True
        if fast:
            matches, tested, complete = self._run(make_candidates(), target, fast, encodings, budget, transform)
        if slow and not matches and complete:
            remaining = deadline - time.perf_counter()
            names = ", ".join(name for name, _ in slow)
            if remaining <= 0.5:
                complete = False
                info["warnings"].append(f"{names} (Python pur, plus lent) : plus de temps pour les essayer.")
            else:
                matches, slow_tested, complete = self._run(make_candidates(), target, slow, encodings, remaining, transform)
                info["slow_pass"] = {"algorithms": [name for name, _ in slow], "tested": slow_tested, "complete": complete}
                if not fast:
                    tested = slow_tested
                elif not complete and not matches:
                    info["warnings"].append(
                        f"{names} (Python pur, plus lent) : interrompu après "
                        f"{slow_tested:,} essais sur {tested:,}.".replace(",", " ")
                    )
        info["tested"], info["complete"] = tested, complete
        if len(target) <= SHORT_DIGEST_BYTES and matches:
            info["warnings"].append(
                "Empreinte de 32 bits (CRC32, Adler-32) : sur une grande recherche, un texte peut correspondre par "
                "hasard ; vérifiez la vraisemblance."
            )
        return matches

    def _mask_search(self, inputs, target, algorithms, encodings, budget, start) -> Dict[str, Any]:
        mask_text = str(inputs.get("mask") or "")
        if not mask_text.strip():
            raise ValueError("Indiquez le masque, ex : N 48° 5A.BCD E 002° 2E.FGH (ou des ? pour les chiffres inconnus).")
        mask = Mask(mask_text, parse_variables(str(inputs.get("variables") or "")))
        warnings = []
        if mask.unused:
            warnings.append(f"Variable(s) absente(s) du masque : {', '.join(mask.unused)}.")
        stray = sorted({
            m.group(0) for m in re.finditer(r"(?<=[\d.])[A-Z]|[A-Z](?=\.)", re.sub(r"\[[^\[\]]*\]", "", mask_text))
            if m.group(0) not in mask.variables
        })
        if stray:
            warnings.append(
                f"Lettre(s) non déclarée(s) collée(s) à un nombre : {', '.join(stray)}. "
                "Elles sont hashées telles quelles ; déclarez-les si ce sont des inconnues."
            )
        for direction in ("N", "S", "E", "W", "O"):
            if direction in mask.variables and re.search(rf"(^|\s){direction}\s*\d", mask_text):
                warnings.append(
                    f"La variable {direction} remplace aussi la lettre {direction} du masque : "
                    "choisissez un autre nom de variable."
                )
        combinations = mask.combinations
        cases = self._case_variants(str(inputs.get("case", "as_is") or "as_is").lower())
        total = combinations * len(cases) * len(encodings) * len(algorithms)
        if total > MAX_CANDIDATES:
            raise ValueError(f"{combinations:,} combinaisons : trop pour une recherche (maximum ~{MAX_CANDIDATES:,} empreintes).".replace(",", " "))
        transform = None
        if len(cases) > 1 or cases[0]("a") != "a":
            transform = lambda text: list(dict.fromkeys(case(text) for case in cases))  # noqa: E731
        info = {
            "combinations": combinations,
            "algorithms": [name for name, _ in algorithms],
            "warnings": warnings,
        }
        matches = self._run_passes(mask.candidates, target, algorithms, encodings, budget, info, transform)
        return self._response(matches, info, start, zone=False)

    def _zone_search(self, inputs, target, algorithms, encodings, budget, start) -> Dict[str, Any]:
        center = parse_center(str(inputs.get("center") or ""))
        radius = float(inputs.get("radius_m") or DEFAULT_RADIUS_M)
        if not 0 < radius <= MAX_RADIUS_M:
            raise ValueError(f"Rayon entre 1 et {MAX_RADIUS_M} m")
        style_choice = str(inputs.get("zone_format", "all") or "all").lower()
        styles = list(ZONE_STYLES) if style_choice == "all" else [style_choice]
        if any(style not in ZONE_STYLES for style in styles):
            raise ValueError(f"Écriture inconnue : {style_choice}")
        rows, points = zone_points(center, radius)
        total = points * len(styles) * len(encodings) * len(algorithms)
        if total > MAX_CANDIDATES:
            raise ValueError("Zone trop grande : réduisez le rayon ou choisissez une seule écriture.")
        info = {
            "points": points,
            "candidates": points * len(styles),
            "radius_m": radius,
            "center": _ddm(*center),
            "formats": [ZONE_STYLES[s][0] for s in styles],
            "algorithms": [name for name, _ in algorithms],
            "warnings": [],
        }
        matches = self._run_passes(lambda: zone_candidates(rows, styles), target, algorithms, encodings, budget, info)
        return self._response(matches, info, start, zone=True)

    def _response(self, matches, info, start, zone: bool) -> Dict[str, Any]:
        tested = f"{info['tested']:,}".replace(",", " ")
        if not info["complete"] and not matches:
            info["warnings"].append(
                f"Recherche interrompue après {tested} essais (limite de temps) : réduisez les plages, le rayon "
                "ou les écritures, ou augmentez la durée."
            )
        if not matches:
            if info["complete"]:
                message = f"Aucune correspondance parmi {tested} essais : vérifiez le masque, les plages, l'algorithme et l'encodage."
                if info["warnings"]:
                    message += " " + " ".join(info["warnings"])
            else:
                message = info["warnings"][-1]
            response = self._error_response(message, start)
            response["metadata"] = info
            return response
        results = []
        for position, (item, variant, algorithm, encoding) in enumerate(matches, 1):
            metadata = {**info, "algorithm": algorithm, "encoding": encoding}
            extra: Dict[str, Any] = {}
            if zone:
                _, lat, lon = item
                extra["coordinates"] = {
                    "exist": True,
                    "decimal": {"lat": round(lat / 60000, 7), "lon": round(lon / 60000, 7)},
                    "raw": [_ddm(lat, lon)],
                }
            results.append(
                self._make_result(
                    variant, 1.0, {"algorithm": algorithm, "encoding": encoding}, metadata,
                    result_id=f"result_{position}", **extra,
                )
            )
        summary = f"Trouvé ({results[0]['parameters']['algorithm']}) : {results[0]['text_output']}"
        if len(results) > 1:
            summary += f" — {len(results)} correspondances"
        if any(warning.startswith("Empreinte de 32 bits") for warning in info["warnings"]):
            summary += " (empreinte de 32 bits : des coïncidences sont possibles)"
        return self._ok_response(results, summary, start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return HashBreakerPlugin().execute(inputs)
