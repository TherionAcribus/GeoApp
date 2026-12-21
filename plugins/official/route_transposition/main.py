"""Plugin : transposition par route (ACA).

Le clair est écrit dans un bloc de R lignes × C colonnes en suivant une route,
puis relevé en suivant une autre route. Routes : lignes, colonnes, lignes ou
colonnes en serpentin, diagonales (descendantes ou remontantes, alternées ou
non), spirales horaires ou antihoraires vers le centre ou vers l'extérieur ;
chacune part de l'un des quatre coins (les spirales vers l'extérieur y
finissent). Le bloc est complet (ACA) : à l'encodage, des X le complètent.

Cassage : toutes les tailles de bloc et toutes les paires de routes.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
from gc_backend.plugins.code_solving import aca_search as S

Cell = Tuple[int, int]

ROUTES: Dict[str, str] = {
    "rows": "lignes",
    "snake_rows": "lignes en serpentin",
    "cols": "colonnes",
    "snake_cols": "colonnes en serpentin",
    "diagonal": "diagonales descendantes",
    "diagonal_up": "diagonales remontantes",
    "snake_diagonal": "diagonales alternées (la 2e descend)",
    "snake_diagonal_up": "diagonales alternées (la 2e remonte)",
    "spiral_cw": "spirale horaire vers le centre",
    "spiral_ccw": "spirale antihoraire vers le centre",
    "spiral_cw_out": "spirale horaire vers l'extérieur (finit au coin)",
    "spiral_ccw_out": "spirale antihoraire vers l'extérieur (finit au coin)",
}
CORNERS: Dict[str, str] = {"tl": "en haut à gauche", "tr": "en haut à droite", "bl": "en bas à gauche", "br": "en bas à droite"}
RERANK_LETTERS = 60_000
MAX_SIDE = 40


def _diagonals(rows: int, cols: int, down: Sequence[bool]) -> List[Cell]:
    """Anti-diagonales depuis le coin haut gauche ; ``down[d]`` : la d-ième se lit vers le bas."""
    out: List[Cell] = []
    for d in range(rows + cols - 1):
        cells = [(r, d - r) for r in range(max(0, d - cols + 1), min(rows - 1, d) + 1)]
        out.extend(cells if down[d] else reversed(cells))
    return out


def _spiral_cw(rows: int, cols: int) -> List[Cell]:
    out: List[Cell] = []
    top, bottom, left, right = 0, rows - 1, 0, cols - 1
    while top <= bottom and left <= right:
        out.extend((top, c) for c in range(left, right + 1))
        out.extend((r, right) for r in range(top + 1, bottom + 1))
        if top < bottom:
            out.extend((bottom, c) for c in range(right - 1, left - 1, -1))
        if left < right:
            out.extend((r, left) for r in range(bottom - 1, top, -1))
        top, bottom, left, right = top + 1, bottom - 1, left + 1, right - 1
    return out


def _base(route: str, rows: int, cols: int) -> List[Cell]:
    """Route partant du coin haut gauche."""
    if route == "rows":
        return [(r, c) for r in range(rows) for c in range(cols)]
    if route == "snake_rows":
        return [(r, c if r % 2 == 0 else cols - 1 - c) for r in range(rows) for c in range(cols)]
    if route in ("cols", "snake_cols", "spiral_ccw", "spiral_cw_out"):
        transposed = {"cols": "rows", "snake_cols": "snake_rows", "spiral_ccw": "spiral_cw", "spiral_cw_out": "spiral_ccw_out"}[route]
        return [(r, c) for c, r in _base(transposed, cols, rows)]
    n_diag = rows + cols - 1
    if route == "diagonal":
        return _diagonals(rows, cols, [True] * n_diag)
    if route == "diagonal_up":
        return _diagonals(rows, cols, [False] * n_diag)
    if route == "snake_diagonal":
        return _diagonals(rows, cols, [d % 2 == 1 for d in range(n_diag)])
    if route == "snake_diagonal_up":
        return _diagonals(rows, cols, [d % 2 == 0 for d in range(n_diag)])
    if route == "spiral_cw":
        return _spiral_cw(rows, cols)
    if route == "spiral_ccw_out":
        return list(reversed(_spiral_cw(rows, cols)))
    raise ValueError(f"Route inconnue : {route}")


def route_cells(route: str, corner: str, rows: int, cols: int) -> List[Cell]:
    if corner not in CORNERS:
        raise ValueError(f"Coin inconnu : {corner}")
    if route in ("spiral_cw_out", "spiral_ccw_out"):
        # vers l'extérieur = la spirale de sens contraire vers le centre, parcourue à l'envers
        inward = "spiral_ccw" if route == "spiral_cw_out" else "spiral_cw"
        return list(reversed(route_cells(inward, corner, rows, cols)))
    cells = _base(route, rows, cols)
    flip_r, flip_c = corner in ("bl", "br"), corner in ("tr", "br")
    if (flip_r != flip_c) and route.startswith("spiral"):
        # un miroir inverse le sens de rotation : on part de la spirale de sens contraire
        cells = _base("spiral_ccw" if route == "spiral_cw" else "spiral_cw", rows, cols)
    return [(rows - 1 - r if flip_r else r, cols - 1 - c if flip_c else c) for r, c in cells]


def encrypt(text: str, rows: int, cols: int, write: Tuple[str, str], read: Tuple[str, str]) -> str:
    grid: Dict[Cell, str] = {}
    for char, cell in zip(text, route_cells(*write, rows, cols)):
        grid[cell] = char
    return "".join(grid[cell] for cell in route_cells(*read, rows, cols))


def decrypt(text: Sequence[Any], rows: int, cols: int, write: Tuple[str, str], read: Tuple[str, str]) -> List[Any]:
    grid: Dict[Cell, Any] = dict(zip(route_cells(*read, rows, cols), text))
    return [grid[cell] for cell in route_cells(*write, rows, cols)]


def all_routes(rows: int, cols: int) -> Dict[Tuple[str, str], Tuple[Cell, ...]]:
    """Routes distinctes du bloc (deux noms peuvent donner le même parcours)."""
    seen: Dict[Tuple[Cell, ...], Tuple[str, str]] = {}
    for route in ROUTES:
        for corner in CORNERS:
            seen.setdefault(tuple(route_cells(route, corner, rows, cols)), (route, corner))
    return {name: cells for cells, name in seen.items()}


def shapes(n: int) -> List[Tuple[int, int]]:
    return [(r, n // r) for r in range(2, n // 2 + 1) if n % r == 0 and n // r >= 2 and max(r, n // r) <= MAX_SIDE]


def describe(route: Tuple[str, str]) -> str:
    return f"{ROUTES[route[0]]}, {CORNERS[route[1]]}"


class RouteTranspositionPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "route_transposition"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        letters = S.letters_only(self._text(inputs))
        if not letters:
            return self._error_response("Le texte ne contient aucune lettre.", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        write = (str(inputs.get("write_route") or "").lower(), str(inputs.get("write_corner") or "tl").lower())
        read = (str(inputs.get("read_route") or "").lower(), str(inputs.get("read_corner") or "tl").lower())
        try:
            rows = int(inputs.get("rows") or 0)
            cols = int(inputs.get("cols") or 0)
        except (TypeError, ValueError):
            return self._error_response("Lignes et colonnes : des entiers.", start)
        for route, corner in (write, read):
            if route and route not in ROUTES:
                return self._error_response(f"Route inconnue : {route}", start)
            if corner not in CORNERS:
                return self._error_response(f"Coin inconnu : {corner}", start)
        known = bool(write[0] and read[0])

        if mode == "encode" or known:
            if not known:
                return self._error_response("Pour encoder, choisissez la route d'écriture et la route de lecture.", start)
            try:
                rows, cols, text = self._shape(letters, rows, cols, pad=mode == "encode")
            except ValueError as exc:
                return self._error_response(str(exc), start)
            parameters = {"mode": mode, "rows": rows, "cols": cols, "write_route": write[0], "write_corner": write[1],
                          "read_route": read[0], "read_corner": read[1]}
            metadata = {"write": describe(write), "read": describe(read)}
            if mode == "encode":
                output = S.group(encrypt(text, rows, cols, write, read))
                return self._ok_response([self._make_result(output, 1.0, parameters, metadata)],
                                         f"Route {rows}×{cols} : écrit en {describe(write)}, relevé en {describe(read)}", start)
            output = "".join(decrypt(text, rows, cols, write, read))
            return self._ok_response([self._make_result(output, 0.9, parameters, metadata)], f"Route : {output[:80]}", start)

        try:
            scorer = S.Scorer.from_input(inputs.get("language", "auto"))
        except ValueError as exc:
            return self._error_response(str(exc), start)
        candidates = [(r, c) for r, c in shapes(len(letters)) if (not rows or r == rows) and (not cols or c == cols)]
        if not candidates:
            return self._error_response(
                f"{len(letters)} lettres : aucun bloc complet possible (le bloc d'une route est toujours plein).", start)
        return S.build_results(self, self.crack(letters, candidates, scorer, write, read), "Route cassée",
                               start, ("rows", "cols"))

    @staticmethod
    def _shape(letters: str, rows: int, cols: int, pad: bool) -> Tuple[int, int, str]:
        n = len(letters)
        if rows and not cols:
            cols = -(-n // rows)
        elif cols and not rows:
            rows = -(-n // cols)
        elif not rows and not cols:
            raise ValueError("Donnez le nombre de lignes ou de colonnes du bloc.")
        if rows * cols < n:
            raise ValueError(f"Le bloc {rows}×{cols} est trop petit pour {n} lettres.")
        if rows * cols > n:
            if not pad:
                raise ValueError(f"Le bloc {rows}×{cols} demande {rows * cols} lettres, le texte en a {n}.")
            letters += "X" * (rows * cols - n)
        return rows, cols, letters

    def crack(self, letters: str, candidates: List[Tuple[int, int]], scorer: S.Scorer,
              write: Tuple[str, str], read: Tuple[str, str]) -> List[S.Scored]:
        values = S.to_values(letters)
        n = len(values)
        found: Dict[Tuple[int, ...], Tuple[float, int, int, Tuple[str, str], Tuple[str, str]]] = {}
        for rows, cols in candidates:
            routes = all_routes(rows, cols)
            for read_name, read_cells in routes.items():
                if read[0] and read_name != read:
                    continue
                index = {cell: j for j, cell in enumerate(read_cells)}
                for write_name, write_cells in routes.items():
                    if write[0] and write_name != write:
                        continue
                    order = tuple(index[cell] for cell in write_cells)
                    if order in found:
                        continue
                    found[order] = (scorer([values[j] for j in order]), rows, cols, write_name, read_name)
        rerank = max(300, RERANK_LETTERS // max(1, n))
        ranked = sorted(found.items(), key=lambda item: item[1][0], reverse=True)[:rerank]
        scored = []
        for order, (score, rows, cols, write_name, read_name) in ranked:
            text = "".join(letters[j] for j in order)
            scored.append((score, text,
                           {"mode": "decode", "rows": rows, "cols": cols, "write_route": write_name[0],
                            "write_corner": write_name[1], "read_route": read_name[0], "read_corner": read_name[1]},
                           {"write": describe(write_name), "read": describe(read_name)}))
        return scorer.rerank(scored, rerank)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return RouteTranspositionPlugin().execute(inputs)
