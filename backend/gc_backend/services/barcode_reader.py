"""Lecture des codes-barres et codes 2D dans une image.

Moteur principal : **zxing-cpp** (Apache 2.0) — codes linéaires (EAN-13/8,
UPC-A/E, Code 39/93/128, ITF, Codabar, DataBar, Telepen…) et 2D (QR, Micro
QR, rMQR, DataMatrix, Aztec, PDF417, MaxiCode). Complément : **pyzbar**
(zbar), s'il est installé, pour les codes linéaires et le QR ; ses rares
lectures en plus (code flou) sont fusionnées. Sur 180 images générées puis
dégradées, zxing-cpp en lit 126 contre 87 pour zbar seul.

Si la première passe ne trouve rien, l'image est retravaillée, une variante
après l'autre, jusqu'à une lecture (``effort="deep"`` : toutes les variantes) :

- inversion (code clair sur fond sombre : ni zxing ni zbar ne lisent un code
  linéaire inversé) ;
- agrandissement x2 / x3 d'une petite image ;
- contraste étiré, netteté (flou), seuillage ;
- rotations de ±15°, ±30°, ±45° (zxing ne cherche qu'à 90° près ; un code
  linéaire penché de 35° lui échappe).

La transparence est posée sur fond blanc (un PNG aux barres noires sur fond
transparent devient sinon tout noir), et les images animées sont lues image
par image (8 au plus).
"""

from __future__ import annotations

import io
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from PIL import Image, ImageFilter, ImageOps, ImageSequence

try:  # moteur principal
    import zxingcpp
except Exception:  # pragma: no cover - dépend de l'installation
    zxingcpp = None  # type: ignore[assignment]

try:  # complément
    from pyzbar.pyzbar import ZBarSymbol
    from pyzbar.pyzbar import decode as _zbar_decode
except Exception:  # pragma: no cover - dépend de l'installation
    _zbar_decode = None  # type: ignore[assignment]
    ZBarSymbol = None  # type: ignore[assignment]

MAX_FRAMES = 8
MAX_SIDE_FOR_VARIANTS = 1600  # au-delà, les variantes travaillent sur une copie réduite
SMALL_SIDE = 400  # en dessous, on essaie d'agrandir
ROTATIONS = (15, -15, 30, -30, 45, -45)


@dataclass
class DecodedBarcode:
    format: str  # nom lisible : « EAN-13 », « QR Code »…
    text: str
    kind: str  # « linear » ou « matrix »
    engine: str  # zxing-cpp | zbar
    variant: str = "original"  # prétraitement qui a permis la lecture
    frame: int = 0
    position: List[Dict[str, int]] = field(default_factory=list)  # coins, dans l'image d'origine si connus
    details: Dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        data = {
            "format": self.format,
            "text": self.text,
            "kind": self.kind,
            "engine": self.engine,
            "variant": self.variant,
            "frame": self.frame,
            "position": self.position,
        }
        data.update(self.details)
        return data


def available_engines() -> List[str]:
    engines = []
    if zxingcpp is not None:
        engines.append("zxing-cpp")
    if _zbar_decode is not None:
        engines.append("zbar")
    return engines


# ----------------------------------------------------------------------
# Préparation des images
# ----------------------------------------------------------------------
def load_image(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    image.load()
    return image


def frames(image: Image.Image, limit: int = MAX_FRAMES) -> List[Image.Image]:
    """Images successives d'un GIF / PNG animé (la première seule sinon)."""
    if getattr(image, "is_animated", False):
        return [frame.copy() for _, frame in zip(range(limit), ImageSequence.Iterator(image))]
    return [image]


def to_gray(image: Image.Image) -> Image.Image:
    """Niveaux de gris, transparence posée sur fond blanc."""
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        image = Image.alpha_composite(background, rgba)
    return image.convert("L")


def _mean(gray: Image.Image) -> float:
    histogram = gray.histogram()
    total = sum(histogram) or 1
    return sum(value * count for value, count in enumerate(histogram)) / total


def _otsu_threshold(gray: Image.Image) -> int:
    histogram = gray.histogram()
    total = sum(histogram)
    sum_all = sum(i * h for i, h in enumerate(histogram))
    weight_back = sum_back = 0.0
    best, threshold = -1.0, 128
    for value in range(256):
        weight_back += histogram[value]
        if not weight_back:
            continue
        weight_fore = total - weight_back
        if not weight_fore:
            break
        sum_back += value * histogram[value]
        mean_back = sum_back / weight_back
        mean_fore = (sum_all - sum_back) / weight_fore
        between = weight_back * weight_fore * (mean_back - mean_fore) ** 2
        if between > best:
            best, threshold = between, value
    return threshold


def _rotate(gray: Image.Image, angle: float) -> Image.Image:
    return gray.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=255)


def variants(gray: Image.Image) -> Iterable[Tuple[str, Image.Image]]:
    """Variantes retravaillées, des plus utiles aux plus coûteuses (générateur paresseux)."""
    base = gray
    if max(base.size) > MAX_SIDE_FOR_VARIANTS:
        ratio = MAX_SIDE_FOR_VARIANTS / max(base.size)
        base = base.resize((max(1, int(base.width * ratio)), max(1, int(base.height * ratio))), Image.LANCZOS)
    inverted = ImageOps.invert(base)
    yield "inversion", inverted
    if _mean(base) < 110:  # image surtout sombre : la suite travaille sur l'image inversée
        base = inverted
    if min(base.size) < SMALL_SIDE:
        factor = 3 if min(base.size) < SMALL_SIDE // 2 else 2
        yield f"agrandie x{factor}", base.resize((base.width * factor, base.height * factor), Image.NEAREST)
    yield "contraste", ImageOps.autocontrast(base, cutoff=2)
    yield "netteté", base.filter(ImageFilter.UnsharpMask(radius=2, percent=200, threshold=0))
    threshold = _otsu_threshold(base)
    yield "seuillage", base.point(lambda v: 255 if v > threshold else 0)
    for angle in ROTATIONS:
        yield f"rotation {angle}°", _rotate(base, angle)


# ----------------------------------------------------------------------
# Moteurs
# ----------------------------------------------------------------------
_MATRIX_WORDS = ("QR", "Data Matrix", "DataMatrix", "Aztec", "PDF417", "MaxiCode")


def _kind(format_name: str) -> str:
    return "matrix" if any(word.lower() in format_name.lower() for word in _MATRIX_WORDS) else "linear"


def _zxing(gray: Image.Image, variant: str, frame: int) -> List[DecodedBarcode]:
    if zxingcpp is None:
        return []
    found = []
    try:
        decoded = zxingcpp.read_barcodes(gray, try_denoise=True)
    except (ValueError, RuntimeError):  # ex. « Codeword length exceeds field maximum » sur une variante
        return []
    for result in decoded:
        position = []
        pos = getattr(result, "position", None)
        if pos is not None:
            for corner in ("top_left", "top_right", "bottom_right", "bottom_left"):
                point = getattr(pos, corner, None)
                if point is not None:
                    position.append({"x": int(point.x), "y": int(point.y)})
        details: Dict[str, Any] = {}
        raw = bytes(getattr(result, "bytes", b"") or b"")
        if raw and raw.decode("utf-8", "replace") != result.text:
            details["bytes_hex"] = raw.hex()
        found.append(DecodedBarcode(
            format=str(result.format).split(".")[-1] if not isinstance(result.format, str) else result.format,
            text=result.text,
            kind=_kind(str(result.format)),
            engine="zxing-cpp",
            variant=variant,
            frame=frame,
            position=position if variant == "original" else [],
            details=details,
        ))
    return found


_ZBAR_SYMBOLS = None


def _zbar(gray: Image.Image, variant: str, frame: int) -> List[DecodedBarcode]:
    global _ZBAR_SYMBOLS
    if _zbar_decode is None:
        return []
    if _ZBAR_SYMBOLS is None:
        # PDF417 exclu : le décodeur expérimental de zbar écrit des assertions sur stderr.
        _ZBAR_SYMBOLS = [s for s in ZBarSymbol if s.name not in {"PDF417", "NONE", "PARTIAL"}]
    found = []
    try:
        decoded = _zbar_decode(gray, symbols=_ZBAR_SYMBOLS)
    except Exception:  # noqa: BLE001 - zbar (bibliothèque C) : une image illisible ne doit rien casser
        return []
    for result in decoded:
        name = _ZBAR_NAMES.get(str(result.type), str(result.type))
        rect = getattr(result, "rect", None)
        position = []
        if rect is not None and variant == "original":
            position = [
                {"x": rect.left, "y": rect.top}, {"x": rect.left + rect.width, "y": rect.top},
                {"x": rect.left + rect.width, "y": rect.top + rect.height}, {"x": rect.left, "y": rect.top + rect.height},
            ]
        found.append(DecodedBarcode(
            format=name, text=(result.data or b"").decode("utf-8", "replace"), kind=_kind(name),
            engine="zbar", variant=variant, frame=frame, position=position,
        ))
    return found


_ZBAR_NAMES = {
    "EAN13": "EAN-13", "EAN8": "EAN-8", "UPCA": "UPC-A", "UPCE": "UPC-E", "ISBN10": "ISBN-10",
    "ISBN13": "ISBN-13", "I25": "ITF", "CODE39": "Code 39", "CODE93": "Code 93", "CODE128": "Code 128",
    "CODABAR": "Codabar", "DATABAR": "DataBar", "DATABAR_EXP": "DataBar Expanded", "QRCODE": "QR Code",
    "SQCODE": "SQ Code", "EAN2": "EAN-2", "EAN5": "EAN-5",
}


def _digits_key(text: str) -> str:
    """Clé de déduplication : « (01)0123… » et « 010123… », « 0036… » et « 036… » se rejoignent."""
    compact = "".join(ch for ch in text if ch.isalnum())
    return compact.lstrip("0") if compact.isdigit() else text


def _merge(results: List[DecodedBarcode], new: Sequence[DecodedBarcode]) -> int:
    added = 0
    keys = {_digits_key(r.text) for r in results}
    for item in new:
        key = _digits_key(item.text)
        if item.text and key not in keys:
            keys.add(key)
            results.append(item)
            added += 1
    return added


def _annotate(item: DecodedBarcode) -> None:
    """Formes lisibles d'un code commercial : UPC-A derrière un EAN-13 commençant par 0."""
    digits = item.text
    if item.format in ("EAN-13", "EAN13") and digits.isdigit() and len(digits) == 13 and digits.startswith("0"):
        item.details.setdefault("upc_a", digits[1:])
    if digits.isdigit():
        item.details.setdefault("digits", digits)


def read_barcodes(
    image: Image.Image,
    *,
    effort: str = "normal",
    max_frames: int = MAX_FRAMES,
    time_budget: float = 10.0,
) -> List[DecodedBarcode]:
    """Tous les codes lisibles de ``image`` (``effort`` : ``fast``, ``normal`` ou ``deep``).

    - ``fast`` : image telle quelle seulement ;
    - ``normal`` : variantes retravaillées tant que rien n'est trouvé ;
    - ``deep`` : toutes les variantes, même après une lecture (plusieurs codes).
    """
    if not available_engines():
        raise RuntimeError("Aucun lecteur de codes-barres installé (zxing-cpp ou pyzbar).")
    deadline = time.perf_counter() + time_budget
    results: List[DecodedBarcode] = []
    for index, frame in enumerate(frames(image, max_frames)):
        gray = to_gray(frame)
        _merge(results, _zxing(gray, "original", index))
        _merge(results, _zbar(gray, "original", index))
        if effort == "fast":
            continue
        frame_found = any(r.frame == index for r in results)
        if frame_found and effort != "deep":
            continue
        for name, variant in variants(gray):
            if time.perf_counter() > deadline:
                break
            added = _merge(results, _zxing(variant, name, index))
            added += _merge(results, _zbar(variant, name, index))
            if added and effort != "deep":
                break
    for item in results:
        _annotate(item)
    return results


def read_barcodes_from_bytes(data: bytes, **kwargs: Any) -> List[DecodedBarcode]:
    return read_barcodes(load_image(data), **kwargs)


__all__ = [
    "DecodedBarcode",
    "available_engines",
    "frames",
    "load_image",
    "read_barcodes",
    "read_barcodes_from_bytes",
    "to_gray",
    "variants",
]
