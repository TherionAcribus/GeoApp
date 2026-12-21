"""Plugin MysterAI : QR codes et codes-barres dans les images d'une géocache.

Lit tous les codes d'une image avec ``gc_backend.services.barcode_reader``
(zxing-cpp, complété par zbar) : codes linéaires (EAN-13/8, UPC-A/E, Code 39,
Code 93, Code 128, ITF, Codabar, DataBar…) et 2D (QR, Micro QR, DataMatrix,
Aztec, PDF417…). Une image difficile (code inversé, flou, penché, petit) est
retravaillée avant d'abandonner.

Sources d'images, dans cet ordre :

1. ``image_file`` : une image déposée (base64) ;
2. ``image_url`` / ``images`` : des adresses explicites ;
3. la géocache (``geocache_id``) : champ ``images`` puis balises ``<img>`` de la
   description ;
4. les balises ``<img>`` du HTML fourni dans ``text``.

Sortie (contrat inchangé, lu par l'analyse du listing et l'interface) :
``results`` (un résultat par code : ``text_output`` = contenu décodé,
``barcode_type`` au format zbar ``QRCODE``, ``EAN13``…), ``qr_codes``
(``data``, ``type``…), ``images_analyzed``, ``primary_coordinates``.
"""

from __future__ import annotations

import base64
import binascii
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

try:  # pragma: no cover - gestion d'environnement dynamique
    import requests
except Exception:  # noqa: BLE001
    requests = None  # type: ignore[assignment]

try:
    from gc_backend.services.barcode_reader import available_engines, read_barcodes_from_bytes
except ImportError:  # exécution hors backend (tests standalone)
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.services.barcode_reader import available_engines, read_barcodes_from_bytes

DOWNLOAD_TIMEOUT = 15
MAX_IMAGES = 40
EFFORTS = ("fast", "normal", "deep")
_DATA_URL = re.compile(r"^data:image/[\w.+-]+;base64,(.*)$", re.IGNORECASE | re.DOTALL)


def barcode_type_code(format_name: str) -> str:
    """« QR Code » -> ``QRCODE``, « EAN-13 » -> ``EAN13`` (noms historiques de zbar, lus par le listing)."""
    return re.sub(r"[^A-Z0-9]", "", format_name.upper()) or "BARCODE"


def decode_base64_image(value: str) -> Optional[bytes]:
    raw = value.strip()
    match = _DATA_URL.match(raw)
    if match:
        raw = match.group(1)
    try:
        return base64.b64decode(re.sub(r"\s+", "", raw), validate=True)
    except (binascii.Error, ValueError):
        return None


class QRCodeDetectorPlugin:
    """QR codes et codes-barres des images d'une géocache."""

    def __init__(self) -> None:
        self.name = "qr_code_detector"
        self.version = "2.0.0"
        self.description = "QR codes, codes-barres et codes 2D des images d'une géocache"

    # ------------------------------------------------------------------
    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start_time = time.time()
        if not available_engines():
            return self._error("Aucun lecteur de codes-barres installé (pip install zxing-cpp).", start_time)
        effort = str(inputs.get("effort", "normal") or "normal").lower()
        if effort not in EFFORTS:
            effort = "normal"

        sources: List[Tuple[str, Optional[bytes]]] = []  # (étiquette / URL, contenu déjà disponible)
        image_file = inputs.get("image_file")
        if isinstance(image_file, str) and image_file.strip():
            content = decode_base64_image(image_file)
            if content is None:
                return self._error("Image déposée illisible (base64 attendu).", start_time)
            sources.append((str(inputs.get("image_filename") or "image déposée"), content))

        explicit = self._explicit_urls(inputs)
        geocache = None
        if not sources and not explicit and inputs.get("geocache_id") is not None:
            geocache, error = self._load_geocache(inputs.get("geocache_id"))
            if error and not inputs.get("text"):
                return self._error(error, start_time)
        urls = explicit or (self._collect_image_urls(geocache) if geocache is not None else [])
        if not sources and not urls and isinstance(inputs.get("text"), str):
            urls = self._img_sources(inputs["text"])
        sources.extend((url, None) for url in urls[:MAX_IMAGES])

        if not sources:
            if inputs.get("geocache_id") is None and not inputs.get("text"):
                return self._error("Indiquez une image, une adresse d'image ou une géocache.", start_time)
            return self._response([], [], 0, None, "Aucune image associée à cette géocache", start_time)

        detect_gps_coordinates = self._coordinate_detector()
        findings: List[Dict[str, Any]] = []
        qr_codes: List[Dict[str, Any]] = []
        images_analyzed = 0
        primary_coordinates = None
        for label, content in sources:
            image_url = label if content is None else ""
            if content is None:
                content = self._download(label)
                if content is None:
                    continue
            try:
                codes = read_barcodes_from_bytes(content, effort=effort)
            except Exception as exc:  # noqa: BLE001 - image corrompue, format inconnu…
                logger.warning("[qr_code_detector] Image illisible {}: {}", label, exc)
                continue
            images_analyzed += 1
            for code in codes:
                coordinates_info, decimal = self._coordinates(detect_gps_coordinates, code.text, label)
                if primary_coordinates is None and decimal is not None:
                    primary_coordinates = {"latitude": decimal[0], "longitude": decimal[1]}
                type_code = barcode_type_code(code.format)
                index = len(qr_codes) + 1
                where = image_url or label
                details = code.as_dict()
                findings.append({
                    "id": f"qr_{index}",
                    "text_output": code.text,
                    "description": f"{code.format} dans {where}" + (f" (après {code.variant})" if code.variant != "original" else ""),
                    "qr_data": code.text,
                    "barcode_type": type_code,
                    "barcode_format": code.format,
                    "image_url": image_url,
                    "confidence": 1.0,
                    "coordinates": coordinates_info,
                    "decimal_latitude": decimal[0] if decimal else None,
                    "decimal_longitude": decimal[1] if decimal else None,
                    "metadata": details,
                })
                qr_codes.append({
                    "data": code.text,
                    "type": type_code,
                    "format": code.format,
                    "kind": code.kind,
                    "image_url": image_url,
                    "image": where,
                    "position": code.position,
                    "variant": code.variant,
                    "engine": code.engine,
                    "frame": code.frame,
                    **{k: v for k, v in code.details.items()},
                })
                logger.info("[qr_code_detector] {} trouvé dans {}: {}", code.format, where, code.text[:80])

        if qr_codes:
            kinds = sorted({q["format"] for q in qr_codes})
            summary = f"{len(qr_codes)} code(s) lu(s) ({', '.join(kinds)}) dans {images_analyzed} image(s) analysée(s)"
        else:
            summary = f"Aucun QR code / code-barres détecté dans {images_analyzed} image(s) analysée(s)"
        return self._response(findings, qr_codes, images_analyzed, primary_coordinates, summary, start_time)

    # ------------------------------------------------------------------
    # Sources
    # ------------------------------------------------------------------
    @staticmethod
    def _explicit_urls(inputs: Dict[str, Any]) -> List[str]:
        urls: List[str] = []
        single = inputs.get("image_url")
        if isinstance(single, str) and single.strip():
            urls.append(single.strip())
        images = inputs.get("images")
        if isinstance(images, list):
            for entry in images:
                url = entry.get("url") if isinstance(entry, dict) else entry
                if isinstance(url, str) and url.strip():
                    urls.append(url.strip())
        return list(dict.fromkeys(urls))

    @staticmethod
    def _load_geocache(raw_id: Any) -> Tuple[Any, Optional[str]]:
        try:
            from gc_backend.database import db
            from gc_backend.geocaches.models import Geocache
        except Exception as exc:  # pragma: no cover - dépend du contexte Flask
            return None, f"Impossible d'importer les modèles Geocache: {exc}"
        identifier = str(raw_id).strip()
        geocache = None
        try:
            geocache = db.session.get(Geocache, int(identifier))
        except (TypeError, ValueError):
            geocache = None
        except Exception:  # noqa: BLE001 - hors contexte d'application
            return None, "Base de données indisponible"
        if geocache is None:
            try:
                geocache = db.session.query(Geocache).filter(Geocache.gc_code == identifier).first()
            except Exception:  # noqa: BLE001
                return None, "Base de données indisponible"
        if geocache is None:
            return None, f"Géocache introuvable pour identifiant {identifier!r}"
        return geocache, None

    def _collect_image_urls(self, geocache: Any) -> List[str]:
        """Champ ``images`` de la géocache, puis balises ``<img>`` de sa description."""
        urls: List[str] = []
        for entry in getattr(geocache, "images", None) or []:
            url = entry.get("url") if isinstance(entry, dict) else None
            if isinstance(url, str) and url.strip():
                urls.append(url.strip())
        description_html = getattr(geocache, "description_html", None)
        if description_html:
            urls.extend(self._img_sources(description_html))
        return list(dict.fromkeys(urls))

    @staticmethod
    def _img_sources(html: str) -> List[str]:
        try:
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(html, "html.parser")
            return list(dict.fromkeys(
                img.get("src").strip() for img in soup.find_all("img")
                if isinstance(img.get("src"), str) and img.get("src").strip()
            ))
        except Exception as exc:  # noqa: BLE001
            logger.warning("[qr_code_detector] Analyse HTML impossible: {}", exc)
            return []

    @staticmethod
    def _normalize_image_url(url: str) -> str:
        url = (url or "").strip()
        if url.startswith("//"):
            return "https:" + url
        if url.startswith(("http://", "https://")):
            return url
        return "https://www.geocaching.com" + url

    def _download(self, url: str) -> Optional[bytes]:
        if _DATA_URL.match(url.strip()):
            return decode_base64_image(url)
        if requests is None:
            return None
        full_url = self._normalize_image_url(url)
        try:
            response = requests.get(full_url, timeout=DOWNLOAD_TIMEOUT)
        except Exception as exc:  # noqa: BLE001 - réseau
            logger.warning("[qr_code_detector] Téléchargement impossible {}: {}", full_url, exc)
            return None
        if response.status_code != 200:
            logger.warning("[qr_code_detector] {} : HTTP {}", full_url, response.status_code)
            return None
        return response.content

    # ------------------------------------------------------------------
    # Coordonnées et réponse
    # ------------------------------------------------------------------
    @staticmethod
    def _coordinate_detector():
        try:
            from gc_backend.blueprints.coordinates import detect_gps_coordinates  # type: ignore
        except Exception:  # pragma: no cover - dépend du contexte Flask
            return None
        return detect_gps_coordinates

    @staticmethod
    def _coordinates(detector, text: str, label: str) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[float, float]]]:
        if not detector or not text:
            return None, None
        try:
            detection = detector(text)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[qr_code_detector] detect_gps_coordinates pour {}: {}", label, exc)
            return None, None
        if not detection or not detection.get("exist"):
            return None, None
        lat, lon = detection.get("decimal_latitude"), detection.get("decimal_longitude")
        formatted = detection.get("ddm") or (
            f"{detection.get('ddm_lat')} {detection.get('ddm_lon')}" if detection.get("ddm_lat") else ""
        )
        info = {
            "latitude": detection.get("ddm_lat") or "",
            "longitude": detection.get("ddm_lon") or "",
            "formatted": formatted or "",
            "decimalLatitude": lat,
            "decimalLongitude": lon,
            "decimal_latitude": lat,
            "decimal_longitude": lon,
        }
        return info, ((lat, lon) if lat is not None and lon is not None else None)

    def _response(self, findings, qr_codes, images_analyzed, primary_coordinates, summary, start_time) -> Dict[str, Any]:
        return {
            "status": "success",
            "summary": summary,
            "results": findings,
            "qr_codes": qr_codes,
            "images_analyzed": images_analyzed,
            "primary_coordinates": primary_coordinates,
            "plugin_info": self._build_plugin_info(start_time),
        }

    def _error(self, summary: str, start_time: float) -> Dict[str, Any]:
        logger.warning("[qr_code_detector] {}", summary)
        return {
            "status": "error",
            "summary": summary,
            "results": [],
            "qr_codes": [],
            "images_analyzed": 0,
            "plugin_info": self._build_plugin_info(start_time),
        }

    def _build_plugin_info(self, start_time: float) -> Dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "execution_time_ms": int((time.time() - start_time) * 1000),
        }


plugin = QRCodeDetectorPlugin()


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    """Fonction de compatibilité pour le chargement dynamique du plugin."""
    return plugin.execute(inputs)
