"""Plugin : grille tournante (Fleissner) et grille de Cardan.

Grille tournante : un carré n × n percé de n²/4 trous. Le clair est écrit
dans les trous, ligne par ligne, puis la grille tourne d'un quart de tour
(sens horaire ou antihoraire) et on continue ; après quatre positions, chaque
case a reçu une lettre et le chiffré se relève ligne par ligne. Pour un côté
impair, la case centrale reçoit une lettre si elle est percée (au premier
passage), sinon un X. Un texte plus long remplit plusieurs grilles.

La grille s'écrit ligne par ligne (X, #, 1 ou * pour un trou ; ., 0, - ou O
pour une case pleine ; lignes séparées par un retour ou /), ou en abrégé : un
chiffre de 1 à 4 par case du quart haut gauche, qui dit dans quel quart se
trouve le trou de cette case et de ses trois images (1 haut gauche, 2 haut
droit, 3 bas droit, 4 bas gauche).

Cassage (grille inconnue, côté pair) : toutes les grilles en 4 × 4, montée
avec redémarrages au-delà, dans les deux sens de rotation.

Grille de Cardan : un cache posé sur un texte écrit en grille ; on relève les
lettres sous les trous, ligne par ligne.
"""

from __future__ import annotations

import itertools
import math
import random
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
from gc_backend.plugins.code_solving import aca_search as S

Cell = Tuple[int, int]
HOLES = set("X#1*")
SOLIDS = set(".0-O_")
CRACK_BUDGET_SECONDS = 12.0
EXHAUSTIVE_ORBITS = 6  # 4^6 grilles par sens
MAX_SIDE = 12


def rotate(cell: Cell, n: int, clockwise: bool) -> Cell:
    r, c = cell
    return (c, n - 1 - r) if clockwise else (n - 1 - c, r)


def orbits(n: int) -> List[List[Cell]]:
    """Pour chaque case du quart haut gauche, ses 4 images par rotation horaire (quarts 1, 2, 3, 4).
    Côté impair : le quart fait (n // 2) × (n // 2 + 1) cases, le centre est à part."""
    half = n // 2
    out = []
    for r in range(half):
        for c in range(half + n % 2):
            cells = [(r, c)]
            for _ in range(3):
                cells.append(rotate(cells[-1], n, True))
            out.append(cells)
    return out


def parse_grille(raw: str) -> Tuple[int, List[Cell]]:
    """(côté, trous de la position de départ). ValueError si la grille est illisible."""
    text = str(raw or "").strip().upper()
    if not text:
        raise ValueError("Grille vide.")
    compact = re.sub(r"[\s,;/]", "", text)
    if re.fullmatch(r"[1-4]+", compact) and math.isqrt(len(compact)) ** 2 == len(compact) and not re.search(r"[\n/]", text):
        half = math.isqrt(len(compact))
        n = 2 * half
        return n, [orbit[int(d) - 1] for orbit, d in zip(orbits(n), compact)]
    rows = [re.sub(r"\s", "", row) for row in re.split(r"[\n/]", text) if row.strip()]
    n = len(rows)
    if any(len(row) != n for row in rows):
        raise ValueError(f"La grille doit être carrée : {n} lignes de {n} cases.")
    holes = []
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            if ch in HOLES:
                holes.append((r, c))
            elif ch not in SOLIDS:
                raise ValueError(f"Case « {ch} » : X, #, 1 ou * pour un trou ; ., 0, - ou O pour une case pleine.")
    return n, holes


def passes(n: int, holes: Sequence[Cell], clockwise: bool) -> List[List[Cell]]:
    """Cases écrites à chaque position, dans l'ordre d'écriture ; ValueError si la grille ne couvre pas tout."""
    seen = set()
    out = []
    current = list(holes)
    center = (n // 2, n // 2) if n % 2 else None
    for _ in range(4):
        cells = []
        for cell in sorted(current):
            if cell in seen:
                if cell == center:
                    continue
                raise ValueError(f"La case {cell[0] + 1},{cell[1] + 1} est découverte deux fois : grille incorrecte.")
            seen.add(cell)
            cells.append(cell)
        out.append(cells)
        current = [rotate(cell, n, clockwise) for cell in current]
    missing = [cell for cell in itertools.product(range(n), repeat=2) if cell not in seen and cell != center]
    if missing:
        r, c = missing[0]
        raise ValueError(f"{len(missing)} case(s) jamais découverte(s) (dont {r + 1},{c + 1}) : grille incorrecte.")
    return out


def write_order(n: int, holes: Sequence[Cell], clockwise: bool) -> List[Cell]:
    """Toutes les cases du bloc dans l'ordre d'écriture (centre non percé : à la fin, rempli d'un X)."""
    order = [cell for p in passes(n, holes, clockwise) for cell in p]
    if n % 2 and (n // 2, n // 2) not in order:
        order.append((n // 2, n // 2))
    return order


def encrypt(letters: str, n: int, holes: Sequence[Cell], clockwise: bool) -> str:
    order = write_order(n, holes, clockwise)
    size = n * n
    letters += "X" * (-len(letters) % size)
    out = []
    for start in range(0, len(letters), size):
        grid = {cell: ch for cell, ch in zip(order, letters[start:start + size])}
        out.append("".join(grid[(r, c)] for r in range(n) for c in range(n)))
    return "".join(out)


def decrypt(letters: Sequence[Any], n: int, holes: Sequence[Cell], clockwise: bool) -> List[Any]:
    order = write_order(n, holes, clockwise)
    size = n * n
    out: List[Any] = []
    for start in range(0, len(letters), size):
        block = letters[start:start + size]
        out.extend(block[r * n + c] for r, c in order)
    return out


def cells_of(text: str) -> str:
    """Contenu des cases : lettres, chiffres et & (les espaces et la ponctuation sont ignorés)."""
    return re.sub(r"[^A-Z0-9&]", "", str(text or "").upper())


def grille_text(n: int, holes: Sequence[Cell]) -> str:
    holes = set(holes)
    return "/".join("".join("X" if (r, c) in holes else "." for c in range(n)) for r in range(n))


def cardan(text: str, mask: str) -> str:
    """Lettres du texte (écrit en lignes) sous les trous du cache."""
    lines = [line for line in str(text).splitlines() if line.strip()]
    mask_rows = [row for row in re.split(r"[\n/]", str(mask).upper()) if row.strip()]
    out = []
    for line, row in zip(lines, mask_rows):
        for ch, m in zip(line, re.sub(r"\s", "", row)):
            if m in HOLES:
                out.append(ch)
    return "".join(out)


class TurningGrillePlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "turning_grille"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        raw_text = self._text(inputs)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        kind = str(inputs.get("grille_type", "turning") or "turning").lower()
        grille_raw = str(inputs.get("grille", "") or "")
        direction = str(inputs.get("direction", "auto") or "auto").lower()
        if kind == "cardan":
            if not grille_raw.strip() or not raw_text.strip():
                return self._error_response("Grille de Cardan : le texte en lignes et le cache.", start)
            output = cardan(raw_text, grille_raw)
            if not output:
                return self._error_response("Aucune lettre sous les trous du cache.", start)
            return self._ok_response([self._make_result(output, 0.8, {"mode": "decode", "grille_type": "cardan"})],
                                     f"Cardan : {output[:80]}", start)

        letters = cells_of(raw_text)
        if not letters:
            return self._error_response("Le texte ne contient aucune lettre.", start)
        directions = {"clockwise": [True], "counterclockwise": [False], "auto": [True, False]}.get(direction)
        if directions is None:
            return self._error_response("Sens : clockwise, counterclockwise ou auto.", start)
        if grille_raw.strip():
            try:
                n, holes = parse_grille(grille_raw)
                for clockwise in directions:
                    passes(n, holes, clockwise)
            except ValueError as exc:
                return self._error_response(str(exc), start)
            if mode == "encode":
                directions = directions[:1]  # « auto » : sens horaire
                output = encrypt(letters, n, holes, directions[0])
                return self._ok_response([self._make_result(S.group(output), 1.0, self._parameters(mode, n, holes, directions[0]))],
                                         f"Grille tournante {n}×{n}", start)
            if len(letters) % (n * n):
                return self._error_response(f"Le chiffré doit compter un multiple de {n * n} lettres (ici {len(letters)}).", start)
            results = []
            for clockwise in directions:
                output = "".join(decrypt(letters, n, holes, clockwise))
                results.append((0.0, output, self._parameters(mode, n, holes, clockwise), {}))
            if len(results) == 1:
                return self._ok_response([self._make_result(results[0][1], 0.9, results[0][2])], f"Grille tournante : {results[0][1][:80]}", start)
            scorer = S.Scorer.from_input(inputs.get("language", "auto"))
            return S.build_results(self, scorer.rerank(results), "Grille tournante, sens cherché", start, ("direction",))
        if mode == "encode":
            return self._error_response("Pour encoder, donnez la grille.", start)
        try:
            scorer = S.Scorer.from_input(inputs.get("language", "auto"))
        except ValueError as exc:
            return self._error_response(str(exc), start)
        sides = [n for n in range(4, MAX_SIDE + 1, 2) if len(letters) % (n * n) == 0]
        if not sides:
            return self._error_response(
                f"{len(letters)} lettres : le cassage demande un multiple de 16, 36, 64, 100 ou 144 lettres (côté pair).", start)
        return S.build_results(self, self.crack(letters, sides, directions, scorer), "Grille tournante cassée",
                               start, ("grille", "direction"))

    @staticmethod
    def _parameters(mode: str, n: int, holes: Sequence[Cell], clockwise: bool) -> Dict[str, Any]:
        return {"mode": mode, "grille_type": "turning", "grille": grille_text(n, holes),
                "direction": "clockwise" if clockwise else "counterclockwise"}

    def crack(self, letters: str, sides: Sequence[int], directions: Sequence[bool], scorer: S.Scorer) -> List[S.Scored]:
        values = [ord(ch) - 65 if "A" <= ch <= "Z" else -1 for ch in letters]
        deadline = time.time() + CRACK_BUDGET_SECONDS
        rng = random.Random(0)
        found: Dict[Tuple[int, bool, Tuple[int, ...]], float] = {}
        tasks = [(n, cw) for n in sides for cw in directions]
        for index, (n, clockwise) in enumerate(tasks):
            task_deadline = time.time() + (deadline - time.time()) / (len(tasks) - index)
            orbit_list = orbits(n)
            size = n * n

            def evaluate(choice: Sequence[int], orbit_list=orbit_list, n=n, clockwise=clockwise, size=size) -> float:
                holes = [orbit[q] for orbit, q in zip(orbit_list, choice)]
                order = [cell for p in passes(n, holes, clockwise) for cell in p]
                plain = []
                for start in range(0, len(values), size):
                    plain.extend(values[start + r * n + c] for r, c in order)
                return scorer([v for v in plain if v >= 0])

            m = len(orbit_list)
            if m <= EXHAUSTIVE_ORBITS:
                for choice in itertools.product(range(4), repeat=m):
                    found[(n, clockwise, choice)] = evaluate(choice)
                continue
            while time.time() < task_deadline:
                choice = [rng.randrange(4) for _ in range(m)]
                best = evaluate(choice)
                improved = True
                while improved and time.time() < task_deadline:
                    improved = False
                    for o in rng.sample(range(m), m):
                        keep = choice[o]
                        for q in range(4):
                            if q == keep:
                                continue
                            choice[o] = q
                            score = evaluate(choice)
                            if score > best:
                                best, keep, improved = score, q, True
                        choice[o] = keep
                    if not improved:  # échanger les choix de deux orbites
                        for a, b in itertools.combinations(rng.sample(range(m), m), 2):
                            if choice[a] == choice[b]:
                                continue
                            choice[a], choice[b] = choice[b], choice[a]
                            score = evaluate(choice)
                            if score > best:
                                best, improved = score, True
                                break
                            choice[a], choice[b] = choice[b], choice[a]
                found[(n, clockwise, tuple(choice))] = max(best, found.get((n, clockwise, tuple(choice)), best))
        ranked = sorted(found.items(), key=lambda item: item[1], reverse=True)[:200]
        scored = []
        for (n, clockwise, choice), score in ranked:
            holes = [orbit[q] for orbit, q in zip(orbits(n), choice)]
            text = "".join(decrypt(letters, n, holes, clockwise))
            scored.append((score, text, self._parameters("decode", n, holes, clockwise),
                           {"side": n, "quadrants": "".join(str(q + 1) for q in choice)}))
        return scorer.rerank(scored, 60)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return TurningGrillePlugin().execute(inputs)
