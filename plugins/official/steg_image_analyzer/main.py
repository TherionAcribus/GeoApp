"""GeoApp plugin : stéganographie des images d'une géocache.

Le moteur vit dans ``gc_backend.steganography`` (partagé avec les routes de
l'atelier) ; ce plugin lit les entrées, charge les octets de chaque image,
appelle le moteur et met les résultats au format standard.

Entrées :
- ``images`` : liste d'entrées ``{"id": <id galerie>, "url": ...}`` (ou d'URL) ;
- ``geocache_id`` : à défaut d'``images``, toutes les images d'origine de la cache ;
- ``mode`` : ``rapide``, ``approfondi`` (image par image ; une cache entière reste en rapide), ou ``personnalise`` (extraction LSB en plus, avec ``preset``,
  ``channels``, ``bits``, ``scan``, ``byte_order``, ``length``, ``text_encoding`` : voir ``lsb.parse_lsb_params``).
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

try:
    from gc_backend.steganography import analyze_image_bytes
    from gc_backend.steganography.loader import ImageLoadError, load_gallery_image, load_image
    from gc_backend.steganography.lsb import LsbError, parse_lsb_params
    from gc_backend.steganography.results import NOTABLE_RELEVANCE
except ImportError:  # exécution hors backend (tests directs)
    import pathlib as _pathlib
    import sys as _sys

    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.steganography import analyze_image_bytes
    from gc_backend.steganography.loader import ImageLoadError, load_gallery_image, load_image
    from gc_backend.steganography.lsb import LsbError, parse_lsb_params
    from gc_backend.steganography.results import NOTABLE_RELEVANCE

PLUGIN_NAME = "steg_image_analyzer"
PLUGIN_VERSION = "1.0.0"

# Résultats montrés dans la liste standard (spec § 8.3 : en dessous, rien d'utile).
DISPLAY_RELEVANCE = 40
# Plafond quand on analyse toutes les images d'une cache d'un coup.
MAX_GEOCACHE_IMAGES = 40


class StegImageAnalyzerPlugin:
    def __init__(self) -> None:
        self.name = PLUGIN_NAME
        self.version = PLUGIN_VERSION

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        mode = str(inputs.get("mode") or "rapide")
        batch_note = None
        lsb_params = None
        if mode == "personnalise":
            try:
                # « text » est l'entrée texte réservée des plugins : l'encodage arrive par « text_encoding ».
                lsb_params = parse_lsb_params({**inputs, "text": inputs.get("text_encoding")})
            except LsbError as exc:
                return self._error(f"Paramètres LSB invalides : {exc}", start)
        targets = self._explicit_targets(inputs)
        if not targets:
            geocache_id = inputs.get("geocache_id")
            if geocache_id not in (None, ""):
                targets, error = self._geocache_targets(str(geocache_id).strip())
                if error:
                    return self._error(error, start)
                # Toute une cache : l'analyse approfondie (~15 s par grande image) serait trop longue.
                if mode == "approfondi" and len(targets) > 1:
                    mode = "rapide"
                    batch_note = "Analyse de toute la cache : mode Rapide (l'approfondi se lance image par image)."

        if not targets:
            return {
                "status": "ok",
                "summary": "Aucune image à analyser.",
                "results": [],
                "images": [],
                "images_analyzed": 0,
                "plugin_info": self._plugin_info(start),
            }

        images: List[Dict[str, Any]] = []
        results: List[Dict[str, Any]] = []
        primary_coordinates: Optional[Dict[str, Any]] = None
        for target in targets:
            entry = self._analyze_target(target, mode, lsb_params)
            images.append(entry)
            for finding in entry.get("findings", []):
                if finding["relevance"] < DISPLAY_RELEVANCE:
                    continue
                results.append(self._standard_result(len(results) + 1, entry, finding))
                coords = finding.get("coordinates")
                if primary_coordinates is None and coords and coords.get("decimal_latitude") is not None:
                    primary_coordinates = {
                        "latitude": coords["decimal_latitude"],
                        "longitude": coords["decimal_longitude"],
                    }

        results.sort(key=lambda r: -r["confidence"])
        analyzed = [img for img in images if "error" not in img]
        if not analyzed:
            errors = "; ".join(img["error"] for img in images)
            return self._error(f"Aucune image n'a pu être lue : {errors}", start, images=images)

        return {
            "status": "ok",
            "summary": self._summary(analyzed, results, mode) + (f" — {batch_note}" if batch_note else ""),
            "analysis_mode": mode,
            "results": results,
            "images": images,
            "images_analyzed": len(analyzed),
            "primary_coordinates": primary_coordinates,
            "plugin_info": self._plugin_info(start),
        }

    # ------------------------------------------------------------------
    # Choix des images
    # ------------------------------------------------------------------

    @staticmethod
    def _explicit_targets(inputs: Dict[str, Any]) -> List[Dict[str, Any]]:
        targets: List[Dict[str, Any]] = []
        raw_images = inputs.get("images")
        if not isinstance(raw_images, list):
            return targets
        for entry in raw_images:
            if isinstance(entry, dict):
                image_id = entry.get("id")
                url = entry.get("url")
            else:
                image_id, url = None, entry
            try:
                image_id = int(image_id) if image_id not in (None, "") else None
            except (TypeError, ValueError):
                image_id = None
            url = url.strip() if isinstance(url, str) and url.strip() else None
            if image_id is not None or url:
                targets.append({"id": image_id, "url": url})
        return targets

    @staticmethod
    def _geocache_targets(geocache_ref: str) -> tuple[List[Dict[str, Any]], Optional[str]]:
        try:
            from gc_backend.database import db
            from gc_backend.geocaches.models import Geocache, GeocacheImage
        except Exception as exc:  # pragma: no cover - dépend du contexte backend
            return [], f"Base de données indisponible : {exc}"

        geocache = None
        if geocache_ref.isdigit():
            geocache = db.session.get(Geocache, int(geocache_ref))
        if geocache is None:
            geocache = db.session.query(Geocache).filter(Geocache.gc_code == geocache_ref).first()
        if geocache is None:
            return [], f"Géocache introuvable pour l'identifiant {geocache_ref!r}."
        rows = (
            db.session.query(GeocacheImage)
            .filter(GeocacheImage.geocache_id == geocache.id, GeocacheImage.parent_image_id.is_(None))
            .order_by(GeocacheImage.id)
            .limit(MAX_GEOCACHE_IMAGES)
            .all()
        )
        return [{"id": row.id, "url": row.get_display_url() or row.source_url} for row in rows], None

    # ------------------------------------------------------------------
    # Analyse d'une image
    # ------------------------------------------------------------------

    @staticmethod
    def _analyze_target(target: Dict[str, Any], mode: str, lsb_params: Any = None) -> Dict[str, Any]:
        base = {"image_id": target.get("id"), "image_url": target.get("url")}
        try:
            if target.get("id") is not None:
                loaded = load_gallery_image(target["id"])
            else:
                loaded = load_image(url=target.get("url"))
        except ImageLoadError as exc:
            return {**base, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 - une image ne doit pas bloquer les autres
            return {**base, "error": f"Lecture impossible : {exc}"}

        analysis = analyze_image_bytes(
            loaded.raw,
            mode=mode,
            source_url=loaded.source_url,
            used_original=loaded.used_original,
            lsb_params=lsb_params,
        )
        return {
            **base,
            "image_id": loaded.image_id if loaded.image_id is not None else base["image_id"],
            "source_url": loaded.source_url,
            "origin": loaded.origin,
            **analysis.to_dict(),
        }

    @staticmethod
    def _standard_result(index: int, entry: Dict[str, Any], finding: Dict[str, Any]) -> Dict[str, Any]:
        preview = (finding.get("preview") or "").strip()
        text = finding["title"] + (f" : {preview[:300]}" if preview else "")
        coords = finding.get("coordinates") or None
        result = {
            "id": f"steg_{index}",
            "text_output": text,
            "confidence": round(finding["relevance"] / 100, 2),
            "image_url": entry.get("image_url"),
            "metadata": {
                "image_id": entry.get("image_id"),
                "kind": finding["kind"],
                "relevance": finding["relevance"],
                "offset": finding.get("offset"),
                "length": finding.get("length"),
                "file_type": finding.get("file_type"),
            },
        }
        if coords:
            result["coordinates"] = coords
            result["decimal_latitude"] = coords.get("decimal_latitude")
            result["decimal_longitude"] = coords.get("decimal_longitude")
        return result

    @staticmethod
    def _summary(analyzed: List[Dict[str, Any]], results: List[Dict[str, Any]], mode: str = "rapide") -> str:
        notable = [r for r in results if r["metadata"]["relevance"] >= NOTABLE_RELEVANCE]
        count = len(analyzed)
        plural = "s" if count > 1 else ""
        if notable:
            best = notable[0]["text_output"].split(" : ", 1)[0]
            return f"Stégano : {len(notable)} indice(s) sur {count} image{plural} — {best}"
        if any(img.get("warnings") for img in analyzed):
            return f"Stégano : rien trouvé sur {count} image{plural} (source recompressée, voir les avertissements)"
        scope = "dans le fichier ni dans les pixels" if mode in ("rapide", "approfondi") else "dans la structure ni les métadonnées"
        return f"Stégano ({mode}) : rien trouvé {scope} ({count} image{plural})"

    @staticmethod
    def _plugin_info(start: float) -> Dict[str, Any]:
        return {
            "name": PLUGIN_NAME,
            "version": PLUGIN_VERSION,
            "execution_time_ms": int((time.time() - start) * 1000),
        }

    def _error(self, message: str, start: float, images: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        return {
            "status": "error",
            "summary": message,
            "results": [],
            "images": images or [],
            "images_analyzed": 0,
            "plugin_info": self._plugin_info(start),
        }
