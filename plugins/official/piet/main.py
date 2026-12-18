"""Piet : programmes en images à la manière de Mondrian (David Morgan-Mar).

Interpréteur conforme à la spécification (dangermouse.net/esoteric/piet.html) : 18 couleurs
(6 teintes × 3 luminosités) plus le blanc et le noir ; l'instruction dépend du changement de
teinte et de luminosité d'un bloc de couleur au suivant ; pointeur de direction (DP) et sélecteur
de coin (CC) ; glissement sur le blanc ; arrêt après 8 tentatives bloquées.

Les images arrivent de la cache (toutes ses images d'origine), d'adresses données, ou d'un
champ texte. geocaching.com convertit les images en JPEG : chaque pixel est ramené à la couleur
Piet la plus proche par Pillow (quantification sans tramage ; les gris et teintes ternes comptent
comme du blanc, comme dans npiet), et la taille des codels se devine aussi sur une image bruitée.
"""

from __future__ import annotations

import io
import math
import time
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

try:
    from PIL import Image
except ImportError:  # pragma: no cover - Pillow fait partie des dépendances du backend
    Image = None  # type: ignore[assignment]

MAX_STEPS = 1_000_000
MAX_OUTPUT = 100_000
MAX_IMAGES = 20
WHITE, BLACK = -1, -2

# (teinte, luminosité) : teintes rouge→jaune→vert→cyan→bleu→magenta, luminosité claire→normale→foncée.
PALETTE: Dict[Tuple[int, int, int], Tuple[int, int]] = {}
for _hue, (_light, _normal, _dark) in enumerate((
    ((0xFF, 0xC0, 0xC0), (0xFF, 0x00, 0x00), (0xC0, 0x00, 0x00)),
    ((0xFF, 0xFF, 0xC0), (0xFF, 0xFF, 0x00), (0xC0, 0xC0, 0x00)),
    ((0xC0, 0xFF, 0xC0), (0x00, 0xFF, 0x00), (0x00, 0xC0, 0x00)),
    ((0xC0, 0xFF, 0xFF), (0x00, 0xFF, 0xFF), (0x00, 0xC0, 0xC0)),
    ((0xC0, 0xC0, 0xFF), (0x00, 0x00, 0xFF), (0x00, 0x00, 0xC0)),
    ((0xFF, 0xC0, 0xFF), (0xFF, 0x00, 0xFF), (0xC0, 0x00, 0xC0)),
)):
    PALETTE[_light] = (_hue, 0)
    PALETTE[_normal] = (_hue, 1)
    PALETTE[_dark] = (_hue, 2)
REFERENCE = list(PALETTE.items()) + [((255, 255, 255), WHITE), ((0, 0, 0), BLACK)]

COMMANDS = {
    (0, 1): "push", (0, 2): "pop",
    (1, 0): "add", (1, 1): "subtract", (1, 2): "multiply",
    (2, 0): "divide", (2, 1): "mod", (2, 2): "not",
    (3, 0): "greater", (3, 1): "pointer", (3, 2): "switch",
    (4, 0): "duplicate", (4, 1): "roll", (4, 2): "in_number",
    (5, 0): "in_char", (5, 1): "out_number", (5, 2): "out_char",
}
# Directions : 0 droite, 1 bas, 2 gauche, 3 haut (sens horaire).
STEPS = ((1, 0), (0, 1), (-1, 0), (0, -1))


class PietError(Exception):
    pass


class InputNeeded(Exception):
    """Le programme lit une saisie qui n'a pas été fournie : on s'arrête, comme GC Wizard."""


# Gris et teintes ternes : couleurs « autres », comptées comme du blanc (comme npiet).
OTHER = [(v, v, v) for v in (48, 96, 128, 160, 208)] + [(128, 64, 0), (96, 48, 48), (64, 96, 64)]
PALETTE_COLORS = [rgb for rgb, _ in REFERENCE] + OTHER
PALETTE_VALUES = [value for _, value in REFERENCE] + [WHITE] * len(OTHER)
MAX_PIXELS = 30_000_000
RUN_SAMPLES = 300           # lignes et colonnes examinées pour deviner la taille des codels


COLOR_TOLERANCE = 60        # image propre : écart maximal par canal pour reconnaître une couleur Piet


def classify(pixel: Sequence[int]) -> Any:
    """Couleur Piet d'un pixel d'image propre ; WHITE si aucune n'est assez proche (comme npiet)."""
    r, g, b = pixel[:3]
    best, best_distance = WHITE, None
    for (cr, cg, cb), color in REFERENCE:
        distance = max(abs(r - cr), abs(g - cg), abs(b - cb))
        if best_distance is None or distance < best_distance:
            best, best_distance = color, distance
    return best if best_distance is not None and best_distance <= COLOR_TOLERANCE else WHITE


def _runs(line: Sequence[int]) -> List[int]:
    runs, count = [], 1
    for previous, current in zip(line, line[1:]):
        if current == previous:
            count += 1
        else:
            runs.append(count)
            count = 1
    runs.append(count)
    return runs


def exact_codel_size(lines: List[Sequence[int]]) -> int:
    size = 0
    for line in lines:
        for run in _runs(line):
            size = math.gcd(size, run)
    return max(1, size)


def noisy_codel_size(lines: List[Sequence[int]], width: int, height: int) -> int:
    """Image bruitée : plus grande taille qui explique presque autant de plages que la meilleure.

    Les franges du JPEG laissent de petites plages (1 ou 2 pixels) qu'on ignore ; une plage est
    expliquée par la taille c si elle vaut un multiple de c à ±c/6 près. On compte les plages (sans
    les pondérer par leur longueur, sinon les grands aplats dictent la réponse), et on retranche la
    part expliquée par hasard, (2·tolérance + 1)/c.
    """
    runs = [run for line in lines for run in _runs(line) if run > 2]
    if not runs:
        return 1
    scores = {}
    for size in range(2, min(64, max(2, min(width, height) // 2)) + 1):
        tolerance = max(1, size // 6)
        if min(width % size, size - width % size) > tolerance or min(height % size, size - height % size) > tolerance:
            continue
        explained = 0
        for run in runs:
            multiple = max(1, round(run / size))
            if abs(run - multiple * size) <= tolerance:
                explained += 1
        # Une petite taille explique toujours tout (toute longueur est à ±1 d'un multiple de 3) :
        # on retire la part que le hasard expliquerait.
        chance = min(1.0, (2 * tolerance + 1) / size)
        scores[size] = explained / len(runs) - chance
    if not scores:
        return 1
    best = max(scores.values())
    if best < 0.25:
        return 1
    return max(size for size, score in scores.items() if score >= best - 0.02)


def load_codels(data: bytes, codel_size: int = 0) -> Tuple[List[List[Any]], int]:
    if Image is None:
        raise PietError("Pillow indisponible")
    try:
        image = Image.open(io.BytesIO(data))
        image.seek(0)
        image = image.convert("RGBA")
    except Exception as exc:  # noqa: BLE001 - format inconnu, fichier abîmé…
        raise PietError(f"image illisible ({exc})")
    width, height = image.size
    if width * height > MAX_PIXELS:
        raise PietError(f"image trop grande ({width} × {height})")
    background = Image.new("RGBA", image.size, (255, 255, 255, 255))
    rgb = Image.alpha_composite(background, image).convert("RGB")
    distinct = rgb.getcolors(maxcolors=256)
    if distinct is not None:
        # Image propre (PNG, GIF) : chaque couleur est classée une fois, règle de npiet.
        values = {color: classify(color) for _, color in distinct}
        table = list(values.values())
        index_of = {color: i for i, color in enumerate(values)}
        raw = rgb.tobytes()
        quantized = bytes(index_of[pixel] for pixel in zip(raw[0::3], raw[1::3], raw[2::3]))
        noisy = False
    else:
        # Image bruitée (JPEG) : quantification en C vers la palette Piet et quelques gris (= blanc).
        palette = Image.new("P", (1, 1))
        flat = [channel for color in PALETTE_COLORS for channel in color]
        palette.putpalette(flat + [0] * (768 - len(flat)))
        quantized = rgb.quantize(palette=palette, dither=Image.Dither.NONE).tobytes()
        table = PALETTE_VALUES
        noisy = True

    if codel_size:
        size = codel_size
    else:
        rows = range(0, height, max(1, height // RUN_SAMPLES))
        cols = range(0, width, max(1, width // RUN_SAMPLES))
        lines: List[Sequence[int]] = [quantized[y * width:(y + 1) * width] for y in rows]
        lines += [quantized[x::width] for x in cols]
        size = noisy_codel_size(lines, width, height) if noisy else exact_codel_size(lines)
    columns, rows_count = round(width / size), round(height / size)
    if columns < 1 or rows_count < 1:
        raise PietError("taille de codel plus grande que l'image")
    codels = [[table[quantized[min(height - 1, int((cy + 0.5) * height / rows_count)) * width
                               + min(width - 1, int((cx + 0.5) * width / columns))]]
               for cx in range(columns)] for cy in range(rows_count)]
    return codels, size


class Interpreter:
    def __init__(self, codels: List[List[Any]], user_input: str = "") -> None:
        self.codels = codels
        self.height, self.width = len(codels), len(codels[0])
        self.user_input = user_input
        self.input_pos = 0
        self.stack: List[int] = []
        self.out: List[str] = []
        self.block_cache: Dict[Tuple[int, int], Tuple[frozenset, int]] = {}
        self.exit_cache: Dict[Tuple[int, int, int], Tuple[int, int]] = {}

    def color(self, x: int, y: int) -> Any:
        if 0 <= x < self.width and 0 <= y < self.height:
            return self.codels[y][x]
        return BLACK

    def block(self, x: int, y: int) -> Tuple[frozenset, int]:
        if (x, y) in self.block_cache:
            return self.block_cache[(x, y)]
        color = self.codels[y][x]
        seen = {(x, y)}
        todo = [(x, y)]
        while todo:
            cx, cy = todo.pop()
            for dx, dy in STEPS:
                nx, ny = cx + dx, cy + dy
                if (nx, ny) not in seen and self.color(nx, ny) == color:
                    seen.add((nx, ny))
                    todo.append((nx, ny))
        result = (frozenset(seen), len(seen))
        for codel in seen:
            self.block_cache[codel] = result
        return result

    @staticmethod
    def exit_codel(block: frozenset, dp: int, cc: int) -> Tuple[int, int]:
        dx, dy = STEPS[dp]
        edge_value = max(x * dx + y * dy for x, y in block)
        edge = [(x, y) for x, y in block if x * dx + y * dy == edge_value]
        side = STEPS[(dp + (1 if cc else -1)) % 4]     # CC gauche = -90°, droite = +90° par rapport au DP
        return max(edge, key=lambda c: c[0] * side[0] + c[1] * side[1])

    def pop(self) -> Optional[int]:
        return self.stack.pop() if self.stack else None

    def read_number(self) -> Optional[int]:
        text = self.user_input
        while self.input_pos < len(text) and not (text[self.input_pos].isdigit() or text[self.input_pos] == "-"):
            self.input_pos += 1
        start = self.input_pos
        if self.input_pos < len(text) and text[self.input_pos] == "-":
            self.input_pos += 1
        while self.input_pos < len(text) and text[self.input_pos].isdigit():
            self.input_pos += 1
        digits = text[start:self.input_pos]
        return int(digits) if digits not in ("", "-") else None

    def command(self, name: str, size: int) -> int:
        """Exécute la commande ; renvoie le nombre de rotations du DP (pointer) ou de bascules du CC."""
        stack = self.stack
        if name == "push":
            stack.append(size)
        elif name == "pop":
            self.pop()
        elif name in ("add", "subtract", "multiply", "divide", "mod", "greater"):
            if len(stack) < 2:
                return 0
            a, b = stack.pop(), stack.pop()
            if name in ("divide", "mod") and a == 0:
                stack.extend((b, a))        # division par zéro : commande ignorée
                return 0
            operations = {"add": lambda: b + a, "subtract": lambda: b - a, "multiply": lambda: b * a,
                          "divide": lambda: b // a, "mod": lambda: b % a, "greater": lambda: int(b > a)}
            stack.append(operations[name]())
        elif name == "not":
            if stack:
                stack.append(int(stack.pop() == 0))
        elif name == "duplicate":
            if stack:
                stack.append(stack[-1])
        elif name == "roll":
            if len(stack) < 2:
                return 0
            rolls, depth = stack.pop(), stack.pop()
            if depth < 0 or depth > len(stack):
                stack.extend((depth, rolls))
                return 0
            if depth:
                rolls %= depth
                segment = stack[-depth:]
                stack[-depth:] = segment[-rolls:] + segment[:-rolls] if rolls else segment
        elif name == "in_number":
            value = self.read_number()
            if value is None:
                raise InputNeeded()
            stack.append(value)
        elif name == "in_char":
            if self.input_pos >= len(self.user_input):
                raise InputNeeded()
            stack.append(ord(self.user_input[self.input_pos]))
            self.input_pos += 1
        elif name == "out_number":
            if stack:
                self.out.append(str(stack.pop()))
        elif name == "out_char":
            if stack:
                value = stack.pop()
                self.out.append(chr(value) if 0 <= value < 0x110000 else "?")
        return 0

    def run(self, max_steps: int = MAX_STEPS) -> Tuple[str, Optional[str], int]:
        if self.color(0, 0) in (BLACK,):
            raise PietError("le coin haut gauche est noir : pas de programme")
        x = y = 0
        dp, cc = 0, 0
        steps = 0
        while True:
            steps += 1
            if steps > max_steps:
                return "".join(self.out), f"arrêté après {max_steps} pas", steps
            if len(self.out) > MAX_OUTPUT:
                return "".join(self.out), "sortie trop longue", steps
            current = self.color(x, y)
            if current == WHITE:
                moved, x, y, dp, cc = self._slide(x, y, dp, cc)
                if not moved:
                    return "".join(self.out), None, steps
                continue
            block, size = self.block(x, y)
            for attempt in range(8):
                key = (id(block), dp, cc)
                if key not in self.exit_cache:
                    self.exit_cache[key] = self.exit_codel(block, dp, cc)
                ex, ey = self.exit_cache[key]
                nx, ny = ex + STEPS[dp][0], ey + STEPS[dp][1]
                target = self.color(nx, ny)
                if target != BLACK:
                    break
                if attempt % 2 == 0:
                    cc ^= 1
                else:
                    dp = (dp + 1) % 4
            else:
                return "".join(self.out), None, steps
            if target != WHITE:
                (h1, l1), (h2, l2) = current, target
                name = COMMANDS.get(((h2 - h1) % 6, (l2 - l1) % 3))
                if name == "pointer" and self.stack:
                    dp = (dp + self.stack.pop()) % 4
                elif name == "switch" and self.stack:
                    cc = (cc + abs(self.stack.pop())) % 2
                elif name:
                    try:
                        self.command(name, size)
                    except InputNeeded:
                        return "".join(self.out), "le programme attend une saisie (champ « Saisie »)", steps
            x, y = nx, ny

    def _slide(self, x: int, y: int, dp: int, cc: int) -> Tuple[bool, int, int, int, int]:
        """Glissement sur le blanc, sans commande ; s'arrête si une configuration se répète."""
        seen = set()
        while True:
            state = (x, y, dp, cc)
            if state in seen:
                return False, x, y, dp, cc
            seen.add(state)
            nx, ny = x + STEPS[dp][0], y + STEPS[dp][1]
            target = self.color(nx, ny)
            if target == BLACK:
                cc ^= 1
                dp = (dp + 1) % 4
                continue
            x, y = nx, ny
            if target != WHITE:
                return True, x, y, dp, cc


def run_image(data: bytes, user_input: str = "", codel_size: int = 0) -> Tuple[str, Optional[str], Dict[str, Any]]:
    codels, size = load_codels(data, codel_size)
    interpreter = Interpreter(codels, user_input)
    output, error, steps = interpreter.run()
    return output, error, {"codel_size": size, "codels": f"{len(codels[0])} × {len(codels)}", "steps": steps}


# ─────────────────────────────────────────────────────────────────────────────
# Génération (dessin propre à GeoApp)
# ─────────────────────────────────────────────────────────────────────────────
#
# Trois rangées de codels : le programme court sur la rangée du milieu, entre deux rangées noires.
# - Départ : un bloc en croix dans le coin (0,0)-(1,1) ; sa sortie vers la droite est sur la rangée
#   du milieu, et la première transition est un « pop » sur pile vide, donc sans effet.
# - Chaque changement de couleur code une commande ; un « push » empile la taille du bloc qu'on
#   quitte (une plage horizontale de codels).
# - Arrivée : un bloc de trois codels de haut au bout de la rangée, entouré de noir et du bord de
#   l'image ; ses huit tentatives de sortie échouent et le programme s'arrête.

DELTAS = {name: delta for delta, name in COMMANDS.items()}
RGB_OF = {color: rgb for rgb, color in PALETTE.items()}
MAX_BLOCK = 25


def push_ops(value: int) -> List[Tuple[str, int]]:
    """Commandes qui empilent ``value`` avec des blocs d'au plus 25 codels."""
    if value == 0:
        return [("push", 1), ("push", 1), ("subtract", 0)]
    if value <= MAX_BLOCK:
        return [("push", value)]
    quotient, rest = divmod(value, 10)
    ops = push_ops(quotient) + [("push", 10), ("multiply", 0)]
    if rest:
        ops += [("push", rest), ("add", 0)]
    return ops


def generate(text: str, codel: int = 10) -> bytes:
    """Image Piet qui affiche ``text``."""
    ops: List[Tuple[str, int]] = []
    for char in text:
        ops += push_ops(ord(char)) + [("out_char", 0)]
    return program_image(ops, codel)


def program_image(ops: List[Tuple[str, int]], codel: int = 10) -> bytes:
    """Image d'une suite de commandes (nom, taille du bloc pour « push »)."""
    if Image is None:
        raise PietError("Pillow indisponible")
    # Rangée du milieu : liste de (couleur, longueur). Le bloc de départ (0) précède, le piège suit.
    start_color = (0, 0)
    color = ((start_color[0] + DELTAS["pop"][0]) % 6, (start_color[1] + DELTAS["pop"][1]) % 3)
    runs: List[Tuple[Tuple[int, int], int]] = []
    for name, size in ops:
        runs.append((color, size if name == "push" else 1))
        dh, dl = DELTAS[name]
        color = ((color[0] + dh) % 6, (color[1] + dl) % 3)
    trap_color = color
    width = 2 + sum(length for _, length in runs) + 1
    grid = [[(0, 0, 0)] * width for _ in range(3)]
    for x, y in ((0, 0), (0, 1), (0, 2), (1, 1)):
        grid[y][x] = RGB_OF[start_color]
    x = 2
    for run_color, length in runs:
        for _ in range(length):
            grid[1][x] = RGB_OF[run_color]
            x += 1
    for y in range(3):
        grid[y][x] = RGB_OF[trap_color]
    image = Image.new("RGB", (width * codel, 3 * codel))
    pixels = image.load()
    for gy in range(3):
        for gx in range(width):
            for py in range(gy * codel, (gy + 1) * codel):
                for px in range(gx * codel, (gx + 1) * codel):
                    pixels[px, py] = grid[gy][gx]
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


# ─────────────────────────────────────────────────────────────────────────────
# Plugin
# ─────────────────────────────────────────────────────────────────────────────

def _targets(inputs: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    targets: List[Dict[str, Any]] = []
    raw = inputs.get("images")
    if isinstance(raw, list):
        for entry in raw:
            url = entry.get("url") if isinstance(entry, dict) else entry
            image_id = entry.get("id") if isinstance(entry, dict) else None
            if url or image_id:
                targets.append({"id": image_id, "url": url})
    for line in str(inputs.get("image_urls", "") or "").split():
        if line.startswith(("http://", "https://")):
            targets.append({"id": None, "url": line})
    note = None
    geocache_ref = str(inputs.get("geocache_id", "") or "").strip()
    if not targets and geocache_ref:
        try:
            from gc_backend.database import db
            from gc_backend.geocaches.models import Geocache, GeocacheImage
            geocache = db.session.get(Geocache, int(geocache_ref)) if geocache_ref.isdigit() else None
            if geocache is None:
                geocache = db.session.query(Geocache).filter(Geocache.gc_code == geocache_ref).first()
            if geocache is None:
                return [], f"Géocache introuvable : {geocache_ref}"
            rows = (db.session.query(GeocacheImage)
                    .filter(GeocacheImage.geocache_id == geocache.id, GeocacheImage.parent_image_id.is_(None))
                    .order_by(GeocacheImage.id).limit(MAX_IMAGES).all())
            targets = [{"id": row.id, "url": row.get_display_url() or row.source_url} for row in rows]
        except Exception as exc:  # noqa: BLE001 - hors du contexte du backend
            note = f"Base de données indisponible : {exc}"
    return targets, note


def _load(target: Dict[str, Any]) -> bytes:
    from gc_backend.steganography.loader import load_gallery_image, load_image
    loaded = load_gallery_image(int(target["id"])) if target.get("id") else load_image(url=target.get("url"))
    return loaded.raw


class PietPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "piet"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        user_input = str(inputs.get("program_input", "") or "")
        try:
            codel_size = max(0, int(inputs.get("codel_size", 0) or 0))
        except (TypeError, ValueError):
            codel_size = 0
        if str(inputs.get("mode", "decode") or "decode").lower() == "encode":
            return self._encode(str(inputs.get("text", "") or ""), start)
        raw_bytes = inputs.get("image_bytes")
        if isinstance(raw_bytes, (bytes, bytearray)):
            sources: List[Tuple[str, Any]] = [("image", bytes(raw_bytes))]
        else:
            targets, note = _targets(inputs)
            if not targets:
                return self._error_response(note or "Aucune image : donnez une géocache ou des adresses d'images.", start)
            sources = [(target.get("url") or f"image {target.get('id')}", target) for target in targets]
        results, problems = [], []
        for label, source in sources:
            try:
                data = source if isinstance(source, bytes) else _load(source)
                output, error, meta = run_image(data, user_input, codel_size)
            except PietError as exc:
                problems.append(f"{label} : {exc}")
                continue
            except Exception as exc:  # noqa: BLE001 - une image ne doit pas bloquer les autres
                problems.append(f"{label} : lecture impossible ({exc})")
                continue
            if not output:
                problems.append(f"{label} : le programme n'affiche rien")
                continue
            printable = sum(1 for c in output if c.isprintable() or c in "\n\t") / len(output)
            confidence = round(printable * (0.6 + 0.4 * self._score_full(output[:2000], default=0.5)) * (0.7 if error else 1), 3)
            metadata = dict(meta, image=label)
            if error:
                metadata["error"] = error
            results.append(self._make_result(output, confidence, {"mode": "decode"}, metadata,
                                             result_id=f"result_{len(results) + 1}"))
        if not results:
            return self._error_response("Aucun programme Piet lisible : " + " ; ".join(problems[:5]), start)
        results.sort(key=lambda r: -r["confidence"])
        summary = f"{len(results)} programme(s) Piet exécuté(s)"
        if problems:
            summary += f" ; {len(problems)} image(s) sans programme"
        return self._ok_response(results, summary, start)

    def _encode(self, text: str, start: float) -> Dict[str, Any]:
        if not text:
            return self._error_response("Aucun texte à écrire en Piet.", start)
        try:
            data = generate(text)
            output, error, meta = run_image(data)
        except PietError as exc:
            return self._error_response(f"Piet : {exc}.", start)
        if output != text or error:
            return self._error_response("Piet : l'image générée ne redonne pas le texte.", start)
        import base64
        url = "data:image/png;base64," + base64.b64encode(data).decode("ascii")
        result = self._make_result(url, 1.0, {"mode": "encode"},
                                   {"format": "image PNG (lien data: à ouvrir dans le navigateur pour l'enregistrer)",
                                    "codels": meta["codels"], "codel_size": meta["codel_size"], "verified": True},
                                   result_id="result_1")
        return self._ok_response([result], f"Image Piet de {meta['codels']} codels, vérifiée", start)



def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return PietPlugin().execute(inputs)
