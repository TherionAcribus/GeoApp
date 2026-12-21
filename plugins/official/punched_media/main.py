"""Cartes et rubans perforés.

**Cartes** (code IBM 029, cartes 80 colonnes) : chaque colonne porte les
perforations d'un caractère, sur les rangées 12, 11, 0, 1 à 9. Lettres :
A-I = 12 + 1..9, J-R = 11 + 1..9, S-Z = 0 + 2..9 ; chiffres : une
perforation. Écritures acceptées pour une colonne :

- ``12-1``, ``0-2``, ``11-7-8``, ``5`` (rangées séparées par des tirets) ;
- notation de kryptografie.de : ``A1`` (A ou Y = rangée 12), ``B7`` (B ou X
  = rangée 11), ``02`` (rangée 0 puis 2), ``5`` ; ``_`` = colonne vide
  (espace) ;
- une grille de 12 lignes (rangées 12, 11, 0, 1 à 9 de haut en bas), une
  colonne par caractère, ``X``/``o``/``1``/``█`` = trou.

**Rubans** : une ligne par caractère, ``o``/``●``/``*``/``X``/``1`` = trou,
``.``/espace/``0`` = pas de trou, ``·`` (trou d'entraînement) ignoré.
5 trous : code Baudot ITA2 (plugin ``baudot_code``) ; 7 ou 8 trous : ASCII
(8e canal de parité ignoré). Le sens des canaux (canal 1 à gauche ou à
droite) est essayé dans les deux sens et classé par le score de langue.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

ROWS = (12, 11, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9)
IBM029: Dict[str, Tuple[int, ...]] = {" ": ()}
IBM029.update({str(d): (d,) for d in range(10)})
IBM029.update({chr(65 + i): (12, i + 1) for i in range(9)})        # A-I
IBM029.update({chr(74 + i): (11, i + 1) for i in range(9)})        # J-R
IBM029.update({chr(83 + i): (0, i + 2) for i in range(8)})         # S-Z
IBM029.update({
    "&": (12,), "-": (11,), "/": (0, 1),
    "¢": (12, 2, 8), ".": (12, 3, 8), "<": (12, 4, 8), "(": (12, 5, 8), "+": (12, 6, 8), "|": (12, 7, 8),
    "!": (11, 2, 8), "$": (11, 3, 8), "*": (11, 4, 8), ")": (11, 5, 8), ";": (11, 6, 8), "¬": (11, 7, 8),
    ",": (0, 3, 8), "%": (0, 4, 8), "_": (0, 5, 8), ">": (0, 6, 8), "?": (0, 7, 8),
    ":": (2, 8), "#": (3, 8), "@": (4, 8), "'": (5, 8), "=": (6, 8), '"': (7, 8),
})
CARD_DECODE = {tuple(sorted(punches, key=ROWS.index)): char for char, punches in IBM029.items()}

HOLE = set("oO●*X#1■█")
NO_HOLE = set(". 0-_")
SPROCKET = set("·:¦")


# ----------------------------------------------------------------------
# Cartes
# ----------------------------------------------------------------------
_ZONE = {"A": 12, "Y": 12, "B": 11, "X": 11}


def parse_card_token(token: str) -> Tuple[int, ...]:
    raw = token.strip().upper()
    if raw in {"_", "()", "∅"}:
        return ()
    if re.fullmatch(r"\d+(?:[-+/]\d+)+", raw):
        rows = tuple(int(part) for part in re.split(r"[-+/]", raw))
    elif re.fullmatch(r"[AYBX]\d?", raw):
        rows = (_ZONE[raw[0]],) + ((int(raw[1]),) if len(raw) > 1 else ())
    elif re.fullmatch(r"0\d", raw):
        rows = (0, int(raw[1]))
    elif raw in {"12", "11"} or re.fullmatch(r"\d", raw):
        rows = (int(raw),)
    else:
        raise ValueError(f"Colonne de carte illisible : {token!r}")
    if any(row not in ROWS for row in rows):
        raise ValueError(f"Rangée inconnue dans {token!r} (12, 11, 0 à 9)")
    return tuple(sorted(set(rows), key=ROWS.index))


def looks_like_grid(lines: Sequence[str]) -> bool:
    return len(lines) == 12 and all(
        set(re.sub(r"^\s*\d{1,2}\s*[:|]\s*", "", line)) <= HOLE | NO_HOLE for line in lines
    )


def parse_card_grid(lines: Sequence[str]) -> List[Tuple[int, ...]]:
    rows = [re.sub(r"^\s*\d{1,2}\s*[:|]\s*", "", line) for line in lines]
    width = max(len(row) for row in rows)
    rows = [row.ljust(width) for row in rows]
    return [tuple(ROWS[r] for r in range(12) if rows[r][c] in HOLE) for c in range(width)]


def decode_card(columns: Sequence[Tuple[int, ...]]) -> Tuple[str, int]:
    out, unknown = [], 0
    for punches in columns:
        char = CARD_DECODE.get(punches)
        if char is None:
            unknown += 1
            out.append("?")
        else:
            out.append(char)
    return "".join(out), unknown


def card_token(punches: Tuple[int, ...], notation: str) -> str:
    if not punches:
        return "_"
    if notation == "kryptografie" and len(punches) <= 2 and punches[0] in (12, 11, 0) and (
        len(punches) == 1 or punches[1] in range(1, 10)
    ) and not (len(punches) == 1 and punches[0] == 0):
        zone = {12: "A", 11: "B", 0: "0"}[punches[0]]
        return zone + (str(punches[1]) if len(punches) > 1 else "")
    return "-".join(str(p) for p in punches)


def encode_card(text: str, notation: str) -> Tuple[str, str]:
    columns, skipped = [], []
    for char in text.upper():
        punches = IBM029.get(char)
        if punches is None:
            skipped.append(char)
            continue
        columns.append(tuple(sorted(punches, key=ROWS.index)))
    if notation == "grid":
        lines = []
        for row in ROWS:
            lines.append(f"{row:>2}|" + "".join("X" if row in col else "." for col in columns))
        return "\n".join(lines), "".join(dict.fromkeys(skipped))
    return " ".join(card_token(col, notation) for col in columns), "".join(dict.fromkeys(skipped))


# ----------------------------------------------------------------------
# Rubans
# ----------------------------------------------------------------------
def parse_tape(text: str) -> List[str]:
    """Lignes du ruban -> chaînes de bits (1 = trou), canaux dans l'ordre écrit."""
    lines = []
    for line in text.splitlines():
        cleaned = "".join(ch for ch in line if ch not in SPROCKET)
        if not cleaned.strip():
            continue
        if not set(cleaned) <= HOLE | NO_HOLE:
            raise ValueError(f"Ligne de ruban illisible : {line!r} (o = trou, . = pas de trou)")
        lines.append("".join("1" if ch in HOLE else "0" for ch in cleaned))
    if not lines:
        raise ValueError("Aucune ligne de ruban.")
    width = max(len(line) for line in lines)
    return [line.ljust(width, "0") for line in lines]  # trous manquants en fin de ligne


def _baudot_module():
    path = Path(__file__).resolve().parent.parent / "baudot_code" / "main.py"
    name = "geoapp_punched_media_baudot"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


class PunchedMediaPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "punched_media"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        medium = str(inputs.get("medium", "auto") or "auto").lower()
        try:
            if mode == "encode":
                return self._encode(text, inputs, medium, start)
            if mode not in {"decode", "detect"}:
                return self._error_response(f"Mode '{mode}' non pris en charge.", start)
            lines = [line for line in text.splitlines() if line.strip()]
            if medium == "tape" or (medium == "auto" and not looks_like_grid(lines) and self._is_tape(lines)):
                return self._decode_tape(text, inputs, start)
            return self._decode_card(text, lines, start)
        except ValueError as exc:
            return self._error_response(str(exc), start)

    @staticmethod
    def _is_tape(lines: Sequence[str]) -> bool:
        cleaned = ["".join(ch for ch in line if ch not in SPROCKET) for line in lines]
        return len(lines) >= 2 and all(set(c) <= HOLE | NO_HOLE for c in cleaned) and any(set(c) & HOLE for c in cleaned)

    # ------------------------------------------------------------------
    def _decode_card(self, text: str, lines: Sequence[str], start: float) -> Dict[str, Any]:
        if looks_like_grid(lines):
            columns, source = parse_card_grid(lines), "grille"
        else:
            columns = [parse_card_token(t) for t in re.split(r"[\s,;]+", text.strip()) if t]
            source = "colonnes"
        decoded, unknown = decode_card(columns)
        result = self._make_result(
            decoded, 0.95 if not unknown else max(0.2, 0.9 - unknown / max(1, len(columns))),
            {"mode": "decode", "medium": "card"},
            {"description": "Carte perforée, code IBM 029", "columns": len(columns), "unknown": unknown, "source": source},
        )
        summary = f"Carte perforée (IBM 029) : {decoded[:80]}"
        if unknown:
            summary += f" — {unknown} colonne(s) inconnue(s)"
        return self._ok_response([result], summary, start)

    def _decode_tape(self, text: str, inputs: Dict[str, Any], start: float) -> Dict[str, Any]:
        rows = parse_tape(text)
        width = len(rows[0])
        order = str(inputs.get("channel_order", "auto") or "auto").lower()
        orders = ["left", "right"] if order == "auto" else [order]
        candidates = []
        for direction in orders:
            # canal 1 = bit de poids faible ; « left » : canal 1 écrit à gauche
            values = [int(row[::-1] if direction == "left" else row, 2) for row in rows]
            if width == 5:
                decoded = self._baudot(values)
                description = "Ruban 5 trous, code Baudot ITA2"
            elif width in (7, 8):
                masked = [v & 0x7F for v in values]
                decoded = "".join(chr(v) if 32 <= v < 127 else ("\n" if v == 10 else "") for v in masked)
                description = f"Ruban {width} trous, ASCII" + (" (8e canal ignoré)" if width == 8 and any(v & 0x80 for v in values) else "")
            else:
                raise ValueError(f"Ruban de {width} canaux : 5 (Baudot) ou 7/8 (ASCII) attendus.")
            if decoded:
                score = self._score_fast(decoded, 0.5)
                candidates.append((score, decoded, direction, description))
        if not candidates:
            return self._error_response("Ruban illisible.", start)
        candidates.sort(key=lambda item: item[0], reverse=True)
        results = [
            self._make_result(decoded, round(0.5 + 0.45 * score, 3),
                              {"mode": "decode", "medium": "tape", "channel_order": direction},
                              {"description": description + (", canal 1 à gauche" if direction == "left" else ", canal 1 à droite"),
                               "lines": len(rows)},
                              result_id=f"result_{i}")
            for i, (score, decoded, direction, description) in enumerate(candidates, 1)
        ]
        return self._ok_response(results, f"{candidates[0][3]} : {candidates[0][1][:80]}", start)

    def _baudot(self, values: Sequence[int]) -> str:
        bits = " ".join(f"{v:05b}" for v in values)
        inputs = {"text": bits, "mode": "decode", "variant": "ita2", "bit_order": "msb_first"}
        manager = getattr(self, "plugin_manager", None)
        result = None
        if manager is not None:
            try:
                result = manager.execute_plugin("baudot_code", inputs)
            except Exception:  # noqa: BLE001 - repli sur le module
                result = None
        if not result or not result.get("results"):
            result = _baudot_module().execute(inputs)
        items = result.get("results") or []
        return items[0].get("text_output", "") if items else ""

    # ------------------------------------------------------------------
    def _encode(self, text: str, inputs: Dict[str, Any], medium: str, start: float) -> Dict[str, Any]:
        if medium in {"auto", "card"}:
            notation = str(inputs.get("notation", "rows") or "rows").lower()
            output, skipped = encode_card(text, notation)
            metadata: Dict[str, Any] = {"description": "Carte perforée, code IBM 029"}
            if skipped:
                metadata["skipped"] = skipped
            result = self._make_result(output, 1.0, {"mode": "encode", "medium": "card", "notation": notation}, metadata)
            return self._ok_response([result], "Carte perforée (IBM 029)", start)
        if medium == "tape":
            lines = []
            for char in text:
                code = ord(char)
                if code > 127:
                    continue
                bits = f"{code:08b}"[::-1]  # canal 1 (bit de poids faible) à gauche
                lines.append("".join("o" if b == "1" else "." for b in bits[:3]) + "·"
                             + "".join("o" if b == "1" else "." for b in bits[3:]))
            result = self._make_result("\n".join(lines), 1.0, {"mode": "encode", "medium": "tape"},
                                       {"description": "Ruban 8 trous ASCII, canal 1 à gauche, · = entraînement"})
            return self._ok_response([result], "Ruban perforé ASCII", start)
        return self._error_response(f"Support inconnu : {medium} (card ou tape)", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return PunchedMediaPlugin().execute(inputs)
