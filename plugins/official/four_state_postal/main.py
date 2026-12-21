"""Plugin : codes postaux à 4 états (RM4SCC, KIX, Australia Post, Intelligent Mail).

Décodage d'une suite de barres écrite en texte (lettres F/A/D/T, chiffres
0-3 d'Australia Post, ou dessins ┃ ╹ ╻ ·) ou lue dans une image ; la
symbologie est reconnue d'après la longueur, les barres de début et de fin et
le contrôle (somme RM4SCC, Reed-Solomon, CRC-11). Les deux sens de lecture
sont essayés. Encodage dans les quatre symbologies.
"""

from __future__ import annotations

import base64
import binascii
import io
import re
import time
from typing import Any, Dict, List, Optional

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

try:
    from .symbologies import (  # type: ignore[import-not-found]
        AUSPOST_FORMATS, DECODERS, decode_any, encode_auspost, encode_imb, encode_rm4scc,
    )
    from .bars_image import read_bar_strings  # type: ignore[import-not-found]
except ImportError:
    from symbologies import (  # type: ignore[no-redef]
        AUSPOST_FORMATS, DECODERS, decode_any, encode_auspost, encode_imb, encode_rm4scc,
    )
    from bars_image import read_bar_strings  # type: ignore[no-redef]

NAMES = {
    "rm4scc": "Royal Mail RM4SCC",
    "kix": "PostNL KIX",
    "auspost": "Australia Post 4-State",
    "imb": "USPS Intelligent Mail",
}
_GLYPHS = {
    "F": "|┃█▌▐║▍▎▏",
    "A": "'`´^╹▀ˈ↑",
    "D": ",╻▄ˌ↓",
    "T": "·.•-▪■∙*╸─",
}
_GLYPH_TO_BAR = {glyph: letter for letter, glyphs in _GLYPHS.items() for glyph in glyphs}
OUTPUT_GLYPHS = {"F": "┃", "A": "╹", "D": "╻", "T": "·"}


def parse_bars(text: str) -> str:
    """Texte -> lettres F/A/D/T. Chiffres 0-3 = convention Australia Post (0 = pleine)."""
    compact = re.sub(r"\s+", "", text)
    if not compact:
        return ""
    if set(compact) <= set("0123"):
        return compact.translate(str.maketrans("0123", "FADT"))
    if set(compact.upper()) <= set("FADTH"):
        return compact.upper().replace("H", "F")
    letters = []
    for char in compact:
        bar = _GLYPH_TO_BAR.get(char)
        if bar is None:
            raise ValueError(f"Barre inconnue : {char!r} (F, A, D, T, chiffres 0-3 ou ┃ ╹ ╻ ·)")
        letters.append(bar)
    return "".join(letters)


def render_bars(bars: str, style: str) -> str:
    if style == "digits":
        return bars.translate(str.maketrans("FADT", "0123"))
    if style == "glyphs":
        return "".join(OUTPUT_GLYPHS[b] for b in bars)
    return bars


def decode_image_value(value: str) -> Optional[bytes]:
    raw = value.strip()
    match = re.match(r"^data:image/[\w.+-]+;base64,(.*)$", raw, re.IGNORECASE | re.DOTALL)
    if match:
        raw = match.group(1)
    try:
        return base64.b64decode(re.sub(r"\s+", "", raw), validate=True)
    except (binascii.Error, ValueError):
        return None


class FourStatePostalPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "four_state_postal"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        symbology = str(inputs.get("symbology", "auto") or "auto").lower()
        if symbology != "auto" and symbology not in DECODERS:
            return self._error_response(f"Symbologie inconnue : {symbology}", start)
        if mode == "encode":
            return self._encode(inputs, symbology, start)
        if mode not in {"decode", "detect"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)

        candidates: List[str] = []
        source = "texte"
        image_value = inputs.get("image_file")
        if isinstance(image_value, str) and image_value.strip():
            content = decode_image_value(image_value)
            if content is None:
                return self._error_response("Image illisible (base64 attendu).", start)
            try:
                from PIL import Image

                candidates = read_bar_strings(Image.open(io.BytesIO(content)))
            except Exception as exc:  # noqa: BLE001 - image corrompue
                return self._error_response(f"Image illisible : {exc}", start)
            source = "image"
            if not candidates:
                return self._error_response("Aucune rangée de barres trouvée dans l'image.", start)
        else:
            try:
                bars = parse_bars(self._text(inputs))
            except ValueError as exc:
                return self._error_response(str(exc), start)
            if not bars:
                return self._error_response("Aucune barre fournie (texte ou image).", start)
            candidates = [bars]

        names = list(DECODERS) if symbology == "auto" else [symbology]
        results, seen = [], set()
        for bars in candidates:
            for decoded, flipped in decode_any(bars, names):
                key = (decoded.symbology, decoded.text)
                if key in seen:
                    continue
                seen.add(key)
                confidence = 0.95 if decoded.valid and decoded.symbology != "kix" else 0.6 if decoded.valid else 0.3
                notes = list(decoded.notes) + (["Code lu à l'envers (tourné de 180°)"] if flipped else [])
                results.append(self._make_result(
                    text_output=decoded.text,
                    confidence=confidence,
                    parameters={"mode": "decode", "symbology": decoded.symbology},
                    metadata={
                        "description": NAMES[decoded.symbology],
                        "valid_check": decoded.valid,
                        "fields": decoded.fields,
                        "notes": notes,
                        "bars": bars,
                        "bar_count": len(bars),
                        "source": source,
                    },
                    result_id=f"result_{len(results) + 1}",
                ))
        if not results:
            lengths = ", ".join(str(len(b)) for b in candidates)
            return self._error_response(
                f"Aucune symbologie ne correspond ({lengths} barres) : RM4SCC (A … F), KIX (multiple de 4), "
                "Australia Post (37, 52, 67), Intelligent Mail (65).",
                start,
            )
        results.sort(key=lambda r: r["confidence"], reverse=True)
        for index, result in enumerate(results, 1):
            result["id"] = f"result_{index}"
        best = results[0]
        status = "contrôle valide" if best["metadata"]["valid_check"] else "contrôle en échec"
        return self._ok_response(results, f"{best['metadata']['description']} : {best['text_output']} ({status})", start)

    def _encode(self, inputs: Dict[str, Any], symbology: str, start: float) -> Dict[str, Any]:
        text = self._text(inputs).strip()
        if not text:
            return self._error_response("Aucun texte à encoder.", start)
        if symbology == "auto":
            symbology = "rm4scc"
        try:
            if symbology in {"rm4scc", "kix"}:
                bars = encode_rm4scc(text, kix=symbology == "kix")
            elif symbology == "auspost":
                fcc = str(inputs.get("fcc", "") or "").strip() or None
                table = str(inputs.get("customer_table", "C") or "C").upper()
                bars = encode_auspost(text, fcc, table)
            else:
                digits = re.sub(r"\D", "", text)
                bars = encode_imb(digits[:20], digits[20:])
        except ValueError as exc:
            return self._error_response(str(exc), start)
        style = str(inputs.get("output_format", "letters") or "letters").lower()
        result = self._make_result(
            text_output=render_bars(bars, style),
            confidence=1.0,
            parameters={"mode": "encode", "symbology": symbology, "output_format": style},
            metadata={"description": NAMES[symbology], "bars": bars, "bar_count": len(bars)},
        )
        return self._ok_response([result], f"{NAMES[symbology]} : {len(bars)} barres", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return FourStatePostalPlugin().execute(inputs)
