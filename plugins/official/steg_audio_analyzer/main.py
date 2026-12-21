"""GeoApp plugin : stéganographie des fichiers audio.

Le moteur vit dans ``gc_backend.audio`` (structure, balises, analyse, sources) ;
ce plugin choisit les sons à analyser, les charge et met les résultats au
format standard.

Sources, dans cet ordre :
1. ``audio_file`` : un fichier déposé (base64, nom dans ``audio_filename``) ;
2. ``audio_url`` : une adresse (liens de partage Dropbox et Google Drive acceptés) ;
3. la géocache (``geocache_id``) : liens audio de sa description ;
4. les liens audio du HTML fourni dans ``text``.

Les liens vers des sites d'écoute (YouTube, SoundCloud…) ne sont pas
téléchargeables : ils sont signalés pour être récupérés à la main.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.audio import analyze_audio_bytes
    from gc_backend.audio.sources import AudioSourceError, decode_uploaded_file, download_audio, find_audio_links
    from gc_backend.steganography.results import NOTABLE_RELEVANCE
except ImportError:  # exécution hors backend (tests directs)
    import pathlib as _pathlib
    import sys as _sys

    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.audio import analyze_audio_bytes
    from gc_backend.audio.sources import AudioSourceError, decode_uploaded_file, download_audio, find_audio_links
    from gc_backend.steganography.results import NOTABLE_RELEVANCE

PLUGIN_NAME = "steg_audio_analyzer"
PLUGIN_VERSION = "1.0.0"

# Résultats montrés dans la liste standard ; la fiche du fichier est ajoutée à part.
DISPLAY_RELEVANCE = 30
INVENTORY_CONFIDENCE = 0.2
MAX_GEOCACHE_FILES = 5


class StegAudioAnalyzerPlugin:
    def __init__(self) -> None:
        self.name = PLUGIN_NAME
        self.version = PLUGIN_VERSION

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        targets: List[Dict[str, Any]] = []
        links: List[Dict[str, Any]] = []
        notes: List[str] = []

        uploaded = inputs.get("audio_file")
        if isinstance(uploaded, str) and uploaded.strip():
            try:
                raw = decode_uploaded_file(uploaded)
            except AudioSourceError as exc:
                return self._error(str(exc), start)
            targets.append({"label": str(inputs.get("audio_filename") or "fichier déposé"), "url": None, "raw": raw})
        else:
            url = inputs.get("audio_url")
            if isinstance(url, str) and url.strip():
                targets.append({"label": url.strip(), "url": url.strip(), "raw": None})
            else:
                html, error = self._description_html(inputs)
                if error and not html:
                    return self._error(error, start)
                found = find_audio_links(html or "")
                links = [link.to_dict() for link in found]
                downloadable = [link for link in found if link.download_url]
                for link in downloadable[:MAX_GEOCACHE_FILES]:
                    targets.append({"label": link.label or link.url, "url": link.url, "raw": None, "link": link.to_dict()})
                if len(downloadable) > MAX_GEOCACHE_FILES:
                    notes.append(f"{len(downloadable)} liens audio : seuls les {MAX_GEOCACHE_FILES} premiers ont été analysés.")

        streams = [link for link in links if link["kind"] == "stream"]
        if not targets:
            if inputs.get("geocache_id") in (None, "") and not inputs.get("text"):
                return self._error("Indiquez un fichier audio, une adresse ou une géocache.", start)
            summary = "Aucun lien vers un fichier audio dans la description."
            if streams:
                summary = f"Aucun fichier audio téléchargeable ; {len(streams)} son(s) sur un site d'écoute à récupérer à la main."
            return self._response(summary, self._stream_results(streams), [], links, None, start)

        files: List[Dict[str, Any]] = []
        results: List[Dict[str, Any]] = []
        inventories: List[Dict[str, Any]] = []
        primary: Optional[Dict[str, Any]] = None
        for target in targets:
            entry = self._analyze_target(target)
            files.append(entry)
            if "error" in entry:
                continue
            for finding in entry["findings"]:
                if finding["relevance"] < DISPLAY_RELEVANCE:
                    continue
                result = self._standard_result(len(results) + 1, entry, finding)
                results.append(result)
                coords = finding.get("coordinates")
                if primary is None and coords and coords.get("decimal_latitude") is not None:
                    primary = {"latitude": coords["decimal_latitude"], "longitude": coords["decimal_longitude"]}
            inventories.append(self._inventory_result(len(targets), entry, len(inventories) + 1))
        results.sort(key=lambda r: -r["confidence"])
        results.extend(inventories)
        results.extend(self._stream_results(streams))

        analyzed = [f for f in files if "error" not in f]
        if not analyzed:
            errors = " ; ".join(f"{f['label']} : {f['error']}" for f in files)
            return self._error(f"Aucun fichier audio n'a pu être lu — {errors}", start, files=files, links=links)
        summary = self._summary(analyzed, files, streams)
        if notes:
            summary += " — " + " ".join(notes)
        return self._response(summary, results, files, links, primary, start)

    # ------------------------------------------------------------------
    # Sources
    # ------------------------------------------------------------------

    @staticmethod
    def _description_html(inputs: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
        geocache_id = inputs.get("geocache_id")
        text = inputs.get("text") if isinstance(inputs.get("text"), str) else None
        if geocache_id in (None, ""):
            return text, None
        try:
            from gc_backend.database import db
            from gc_backend.geocaches.models import Geocache
        except Exception as exc:  # pragma: no cover - dépend du contexte backend
            return text, f"Base de données indisponible : {exc}"
        ref = str(geocache_id).strip()
        try:
            geocache = db.session.get(Geocache, int(ref)) if ref.isdigit() else None
            if geocache is None:
                geocache = db.session.query(Geocache).filter(Geocache.gc_code == ref).first()
        except Exception:  # noqa: BLE001 - hors contexte d'application
            return text, "Base de données indisponible."
        if geocache is None:
            return text, f"Géocache introuvable pour l'identifiant {ref!r}."
        html = geocache.description_override_html or geocache.description_html or ""
        return (html + ("\n" + text if text and text not in html else "")), None

    @staticmethod
    def _analyze_target(target: Dict[str, Any]) -> Dict[str, Any]:
        base = {"label": target["label"], "url": target.get("url")}
        if target.get("link"):
            base["link"] = target["link"]
        raw = target.get("raw")
        if raw is None:
            try:
                raw, used_url = download_audio(target["url"])
            except AudioSourceError as exc:
                return {**base, "error": str(exc)}
            base["download_url"] = used_url
        try:
            analysis = analyze_audio_bytes(raw)
        except Exception as exc:  # noqa: BLE001 - un fichier ne doit pas bloquer les autres
            return {**base, "error": f"Analyse impossible : {exc}"}
        return {**base, **analysis.to_dict()}

    # ------------------------------------------------------------------
    # Mise en forme
    # ------------------------------------------------------------------

    @staticmethod
    def _standard_result(index: int, entry: Dict[str, Any], finding: Dict[str, Any]) -> Dict[str, Any]:
        preview = (finding.get("preview") or "").strip()
        text = finding["title"] + (f" : {preview[:300]}" if preview else "")
        result: Dict[str, Any] = {
            "id": f"audio_{index}",
            "text_output": text,
            "confidence": round(finding["relevance"] / 100, 2),
            "metadata": {
                "file": entry["label"],
                "url": entry.get("url"),
                "kind": finding["kind"],
                "relevance": finding["relevance"],
                "detail": finding.get("detail"),
                "offset": finding.get("offset"),
                "length": finding.get("length"),
                "file_type": finding.get("file_type"),
            },
        }
        coords = finding.get("coordinates")
        if coords:
            result["coordinates"] = coords
            result["decimal_latitude"] = coords.get("decimal_latitude")
            result["decimal_longitude"] = coords.get("decimal_longitude")
        return result

    @staticmethod
    def _inventory_result(count: int, entry: Dict[str, Any], index: int) -> Dict[str, Any]:
        parts = [describe_audio(entry)]
        tags = [t for t in entry.get("tags", []) if not t["technical"]]
        if tags:
            shown = "; ".join(f"{t['label']} « {t['text'][:60]} »" for t in tags[:8])
            parts.append(f"balises : {shown}" + (" …" if len(tags) > 8 else ""))
        pictures = entry.get("pictures") or []
        if pictures:
            pic = pictures[0]
            size = f" {pic['width']}×{pic['height']}" if pic.get("width") else ""
            parts.append(f"{len(pictures)} image(s) jointe(s) ({pic.get('format') or pic.get('mime') or 'image'}{size})")
        prefix = "Fiche du fichier" + (f" {entry['label']}" if count > 1 else "")
        return {
            "id": f"audio_inventory_{index}",
            "text_output": f"{prefix} : " + " · ".join(parts),
            "confidence": INVENTORY_CONFIDENCE,
            "metadata": {"kind": "inventory", "file": entry["label"], "url": entry.get("url"),
                         "warnings": entry.get("warnings"), "notes": entry.get("notes")},
        }

    @staticmethod
    def _stream_results(streams: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [{
            "id": f"audio_stream_{i + 1}",
            "text_output": f"Son sur {link['host']}, à télécharger à la main pour l'analyser : {link['url']}",
            "confidence": INVENTORY_CONFIDENCE,
            "metadata": {**link, "link_kind": link["kind"], "kind": "stream_link"},
        } for i, link in enumerate(streams)]

    @staticmethod
    def _summary(analyzed: List[Dict[str, Any]], files: List[Dict[str, Any]], streams: List[Dict[str, Any]]) -> str:
        count = len(analyzed)
        plural = "s" if count > 1 else ""
        anomalies = [f for entry in analyzed for f in entry["findings"]
                     if f["relevance"] >= NOTABLE_RELEVANCE and f["kind"] != "metadata_text"]
        coords_in_tags = [f for entry in analyzed for f in entry["findings"]
                          if f["kind"] == "metadata_text" and f.get("coordinates")]
        texts = sum(1 for entry in analyzed for f in entry["findings"] if f["kind"] == "metadata_text")
        if anomalies or coords_in_tags:
            best = max(anomalies + coords_in_tags, key=lambda f: f["relevance"])
            summary = f"Stégano audio : {len(anomalies) + len(coords_in_tags)} indice(s) sur {count} fichier{plural} — {best['title']}"
        else:
            summary = f"Stégano audio : rien de caché dans le{plural} fichier{plural}"
            if count == 1:
                summary += f" ({describe_audio(analyzed[0])})"
        if texts and not anomalies:
            summary += f" ; {texts} texte(s) dans les métadonnées"
        failed = len(files) - count
        if failed:
            summary += f" ; {failed} fichier(s) illisible(s)"
        if streams:
            summary += f" ; {len(streams)} son(s) sur un site d'écoute à récupérer à la main"
        return summary

    def _response(self, summary: str, results, files, links, primary, start: float) -> Dict[str, Any]:
        return {
            "status": "ok",
            "summary": summary,
            "results": results,
            "audio_files": files,
            "links": links,
            "files_analyzed": sum(1 for f in files if "error" not in f),
            "primary_coordinates": primary,
            "plugin_info": self._plugin_info(start),
        }

    @staticmethod
    def _plugin_info(start: float) -> Dict[str, Any]:
        return {
            "name": PLUGIN_NAME,
            "version": PLUGIN_VERSION,
            "execution_time_ms": int((time.time() - start) * 1000),
        }

    def _error(self, message: str, start: float, files=None, links=None) -> Dict[str, Any]:
        return {
            "status": "error",
            "summary": message,
            "results": [],
            "audio_files": files or [],
            "links": links or [],
            "files_analyzed": 0,
            "plugin_info": self._plugin_info(start),
        }


def describe_audio(entry: Dict[str, Any]) -> str:
    """« MP3 (MPEG-1 Layer III) · 3 min 12 s · 128 kbit/s · 44,1 kHz stéréo »."""
    parts: List[str] = []
    label = entry.get("format_label") or "format inconnu"
    codec = entry.get("codec")
    if codec and codec.startswith(label):
        parts.append(codec)
    else:
        parts.append(f"{label} ({codec})" if codec and codec != "MP4" else label)
    duration = entry.get("duration")
    if duration:
        if duration >= 60:
            minutes, seconds = divmod(int(round(duration)), 60)
            parts.append(f"{minutes} min {seconds:02d} s")
        else:
            parts.append(f"{duration:.1f} s".replace(".", ","))
    if entry.get("bitrate"):
        parts.append(f"{entry['bitrate']} kbit/s")
    rate = entry.get("sample_rate")
    channels = entry.get("channels")
    if rate:
        khz = f"{rate / 1000:.3f}".rstrip("0").rstrip(".").replace(".", ",")
        layout = {1: " mono", 2: " stéréo"}.get(channels or 0, f" {channels} canaux" if channels else "")
        bits = f" {entry['bits_per_sample']} bits" if entry.get("bits_per_sample") and entry.get("format") in ("WAV", "AIFF", "FLAC") else ""
        parts.append(f"{khz} kHz{bits}{layout}")
    size = entry.get("byte_size")
    if size:
        parts.append(f"{size / 1024:.0f} Ko" if size < 1024 * 1024 else f"{size / 1024 / 1024:.1f} Mo".replace(".", ","))
    return " · ".join(parts)


plugin = StegAudioAnalyzerPlugin()


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    """Fonction de compatibilité pour le chargement dynamique du plugin."""
    return plugin.execute(inputs)
