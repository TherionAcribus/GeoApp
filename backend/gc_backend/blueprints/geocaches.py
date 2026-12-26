from flask import Blueprint, jsonify, request, Response, stream_with_context
import logging
import io
import zipfile
import xml.etree.ElementTree as ET
import xml.dom.minidom as minidom
import json
import html
from datetime import date, datetime, timezone
import re

from sqlalchemy import func
from sqlalchemy.orm import selectinload

from ..database import db
from ..services import zone_scope
from ..models import Zone
from ..geocaches.models import Geocache, GeocacheLog, GeocacheNote
from ..geocaches.importer import GeocacheImporter
from ..geocaches.archive_service import ArchiveService
from ..services.corrected_coordinates_push import maybe_auto_push, retry_pending_pushes
from ..geocaches.scraper import GeocachingScraper
from ..geocaches.search_client import GeocachingSearchClient
from ..geocaches.image_storage import remove_geocache_dir
from ..geocaches.image_sync import ensure_images_v2_for_geocache
from ..geocaches.bookmark_list_importer import BookmarkListImporter
from ..geocaches.pocket_query_importer import PocketQueryImporter
from ..geocaches.gpx_parser import parse_gpx_caches
from ..services.outing_bundle_cache import build_analysis_bundle_cached
from ..services.outing_logs_status import build_logs_status
from ..utils.preferences import get_value_or_default

bp = Blueprint('geocaches', __name__)
logger = logging.getLogger(__name__)

#: Garde-fou sur `/api/geocaches/batch` : borne la clause IN et la longueur de l'URL.
MAX_BATCH_GEOCACHE_IDS = 500

#: Garde-fou propre à `/api/geocaches/analysis-bundle`, bien plus bas : chaque entrée y
#: embarque listing, hint, attributs et logs, là où `/batch` ne renvoie qu'un résumé.
MAX_ANALYSIS_GEOCACHE_IDS = 60


def _new_import_counts() -> dict:
    """Compteurs pour un import de masse (créées / màj / déjà présentes / déplacées / erreurs)."""
    return {'created': 0, 'updated': 0, 'existing': 0, 'moved': 0, 'errors': 0}


def _import_item_label(outcome: str) -> str:
    return {
        'created': 'Importée',
        'updated': 'Mise à jour',
        'existing': 'Déjà présente',
        'moved': 'Déplacée (autre zone)',
    }.get(outcome, 'Importée')


def _bulk_import_summary(counts: dict) -> str:
    parts = []
    if counts.get('created'):
        parts.append(f"{counts['created']} importée(s)")
    if counts.get('updated'):
        parts.append(f"{counts['updated']} mise(s) à jour")
    if counts.get('existing'):
        parts.append(f"{counts['existing']} déjà présente(s)")
    if counts.get('moved'):
        parts.append(f"{counts['moved']} déplacée(s) depuis une autre zone")
    if counts.get('errors'):
        parts.append(f"{counts['errors']} erreur(s)")
    return 'Importation terminée : ' + (', '.join(parts) if parts else 'aucune géocache')


def _import_stats(counts: dict, total: int) -> dict:
    """Stats renvoyées au frontend (rétro-compatibles: success/errors/total)."""
    success = counts['created'] + counts['updated'] + counts['existing'] + counts['moved']
    return {
        'success': success,
        'errors': counts['errors'],
        'total': total,
        'created': counts['created'],
        'updated': counts['updated'],
        'existing': counts['existing'],
        'moved': counts['moved'],
    }


def _progress_line(message: str, progress: int, counts: dict | None = None,
                   error_item: str | None = None) -> str:
    """Sérialise une ligne de progression d'import (JSON + saut de ligne).

    ``counts`` (compteurs cumulés) et ``error_item`` (message d'une cache en
    erreur) permettent au frontend d'afficher un compteur en direct et la liste
    des erreurs dans le dialogue d'import.
    """
    payload: dict = {'message': message, 'progress': progress}
    if counts is not None:
        payload['counts'] = dict(counts)
    if error_item is not None:
        payload['error_item'] = error_item
    return json.dumps(payload) + '\n'


def _attach_waypoints(full_by_code: dict, waypoints_by_code: dict) -> int:
    """Rattache les waypoints additionnels (parsés d'un ``-wpts.gpx``) aux caches.

    Écrase ``sc.waypoints`` pour les caches de ``full_by_code`` qui ont des
    waypoints, et retourne le nombre total rattaché. Les waypoints orphelins
    (cache parente absente de l'import) sont ignorés.
    """
    total = 0
    for code, sc in full_by_code.items():
        wl = waypoints_by_code.get(code)
        if wl:
            sc.waypoints = list(wl)
            total += len(wl)
    return total

def _as_gpx_time(value: datetime | None) -> str:
    if value is None:
        value = datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _groundspeak_cache_type(raw_type: str | None) -> str:
    value = (raw_type or '').strip()
    if not value:
        return 'Unknown Cache'

    normalized = value.lower().strip()

    # If it already looks like a Groundspeak label, keep it.
    already = {
        'traditional cache',
        'unknown (mystery) cache',
        'unknown cache',
        'multi-cache',
        'virtual cache',
        'event cache',
        'cito event cache',
        'mega-event cache',
        'giga-event cache',
        'webcam cache',
        'wherigo cache',
        'earthcache',
        'letterbox hybrid',
        'gps adventures exhibit',
    }
    if normalized in already:
        return value

    mapping = {
        'traditional': 'Traditional Cache',
        'tradi': 'Traditional Cache',
        'mystery': 'Unknown (Mystery) Cache',
        'unknown': 'Unknown (Mystery) Cache',
        'puzzle': 'Unknown (Mystery) Cache',
        'multi': 'Multi-cache',
        'multi-cache': 'Multi-cache',
        'virtual': 'Virtual Cache',
        'event': 'Event Cache',
        'cito': 'CITO Event Cache',
        'mega': 'Mega-Event Cache',
        'giga': 'Giga-Event Cache',
        'webcam': 'Webcam Cache',
        'wherigo': 'Wherigo Cache',
        'earthcache': 'EarthCache',
        'earth': 'EarthCache',
        'letterbox': 'Letterbox Hybrid',
        'letterbox hybrid': 'Letterbox Hybrid',
    }

    return mapping.get(normalized, value)


def _groundspeak_internal_cache_type(raw_type: str | None) -> str:
    """Return value for <groundspeak:type>.

    Groundspeak GPX uses 'Unknown Cache' for puzzles/mystery caches.
    """
    display = _groundspeak_cache_type(raw_type)
    if display.lower() == 'unknown (mystery) cache':
        return 'Unknown Cache'
    return display


def _groundspeak_log_type(raw_type: str | None) -> str:
    value = (raw_type or '').strip()
    if not value:
        return 'Write note'

    normalized = value.lower().strip()
    mapping = {
        'found': 'Found it',
        'found it': 'Found it',
        'did not find': "Didn't find it",
        "didn't find": "Didn't find it",
        "didn't find it": "Didn't find it",
        'note': 'Write note',
        'write note': 'Write note',
        'owner maintenance': 'Owner Maintenance',
        'needs maintenance': 'Needs Maintenance',
        'needs archived': 'Needs Archived',
        'will attend': 'Will Attend',
        'attended': 'Attended',
        'enabled': 'Enabled',
        'temporarily disabled': 'Temporarily Disable Listing',
        'published': 'Publish Listing',
        'retracted': 'Retract Listing',
        'archived': 'Archive',
        'unarchived': 'Unarchive',
        'reviewer note': 'Reviewer Note',
    }
    if normalized in mapping:
        return mapping[normalized]

    return value


def _to_pretty_xml_bytes(root: ET.Element) -> bytes:
    if hasattr(ET, 'indent'):
        ET.indent(root, space='  ', level=0)
        return ET.tostring(root, encoding='utf-8', xml_declaration=True)

    raw = ET.tostring(root, encoding='utf-8')
    return minidom.parseString(raw).toprettyxml(indent='  ', encoding='utf-8')


def _safe_groundspeaks_bool(value: bool) -> str:
    return 'True' if value else 'False'


def _sorted_notes(geocache: Geocache) -> list:
    """Notes de la géocache triées par date décroissante, sans le contenu vide.

    Utilisé à la fois pour l'injection dans la description (mode ``listing``) et
    pour la sérialisation en ``<groundspeak:logs>`` (mode ``logs``).
    """
    return sorted(
        [n for n in (geocache.notes or []) if getattr(n, 'content', None)],
        key=lambda n: getattr(n, 'updated_at', None) or getattr(n, 'created_at', None) or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )


def _personal_note_text(geocache: Geocache) -> str:
    """Note personnelle Geocaching.com de la géocache, nettoyée (ou chaîne vide)."""
    return (getattr(geocache, 'gc_personal_note', None) or '').strip()


def _personal_note_html(text: str) -> str:
    """Note perso GC (texte brut GC.com) convertie en HTML sûr pour le listing."""
    return html.escape(text).replace('\r\n', '\n').replace('\n', '<br/>')


def _build_groundspeak_gpx_bytes(geocaches: list[Geocache]) -> bytes:
    gpx = ET.Element('gpx')
    gpx.set('xmlns:xsi', 'http://www.w3.org/2001/XMLSchema-instance')
    gpx.set('xmlns:xsd', 'http://www.w3.org/2001/XMLSchema')
    gpx.set('version', '1.0')
    gpx.set('creator', 'GeoApp')
    gpx.set('xmlns', 'http://www.topografix.com/GPX/1/0')
    gpx.set('xmlns:groundspeak', 'http://www.groundspeak.com/cache/1/0/1')
    # Namespace GSAK : permet d'exporter les coordonnées originales d'une cache
    # corrigée via ``gsak:wptExtension``, afin que GSAK/c:geo conservent la
    # coordonnée d'origine et marquent la cache comme corrigée.
    gpx.set('xmlns:gsak', 'http://www.gsak.net/cell/2007/11/GSAK')
    gpx.set(
        'xsi:schemaLocation',
        'http://www.topografix.com/GPX/1/0 http://www.topografix.com/GPX/1/0/gpx.xsd '
        'http://www.groundspeak.com/cache/1/0/1 http://www.groundspeak.com/cache/1/0/1/cache.xsd',
    )

    name = ET.SubElement(gpx, 'name')
    name.text = f"GeoApp Export {datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    desc = ET.SubElement(gpx, 'desc')
    desc.text = 'Geocache file generated by GeoApp'
    author = ET.SubElement(gpx, 'author')
    author.text = 'GeoApp'
    time_tag = ET.SubElement(gpx, 'time')
    time_tag.text = _as_gpx_time(datetime.now(timezone.utc))
    keywords = ET.SubElement(gpx, 'keywords')
    keywords.text = 'cache, geocache, geoapp'

    lats: list[float] = []
    lons: list[float] = []

    notes_mode = str(get_value_or_default('geoApp.gpxExport.notesMode', 'logs') or 'logs').strip().lower()
    include_gc_logs = bool(get_value_or_default('geoApp.gpxExport.includeGeocachingLogs', True))
    max_gc_logs = int(get_value_or_default('geoApp.gpxExport.maxGeocachingLogs', 5) or 0)
    personal_note_mode = str(get_value_or_default('geoApp.gpxExport.personalNoteMode', 'logs') or 'logs').strip().lower()

    for geocache in geocaches:
        lat = geocache.latitude
        lon = geocache.longitude
        if lat is None or lon is None:
            continue

        lats.append(float(lat))
        lons.append(float(lon))

        wpt = ET.SubElement(gpx, 'wpt')
        wpt.set('lat', str(lat))
        wpt.set('lon', str(lon))

        wpt_time = ET.SubElement(wpt, 'time')
        wpt_time.text = _as_gpx_time(geocache.placed_at)

        wpt_name = ET.SubElement(wpt, 'name')
        wpt_name.text = geocache.gc_code

        owner = (geocache.owner or '').strip() or 'Unknown'
        cache_type = _groundspeak_cache_type(geocache.type)
        gs_cache_type = _groundspeak_internal_cache_type(geocache.type)
        difficulty = geocache.difficulty
        terrain = geocache.terrain
        dt = f"{difficulty:.1f}" if isinstance(difficulty, (int, float)) else '?'
        tt = f"{terrain:.1f}" if isinstance(terrain, (int, float)) else '?'

        wpt_desc = ET.SubElement(wpt, 'desc')
        wpt_desc.text = f"{geocache.name} by {owner}, {cache_type} ({dt}/{tt})"

        wpt_url = ET.SubElement(wpt, 'url')
        wpt_url.text = f"https://coord.info/{geocache.gc_code}"

        wpt_urlname = ET.SubElement(wpt, 'urlname')
        wpt_urlname.text = geocache.name

        # Symbole conforme aux Pocket Queries Groundspeak : ``Geocache Found``
        # pour une cache trouvée (smiley sur GSAK, c:geo, Garmin), ``Geocache``
        # sinon. ``found`` peut être None en base, on traite tout ce qui n'est pas
        # explicitement vrai comme non trouvé.
        wpt_sym = ET.SubElement(wpt, 'sym')
        wpt_sym.text = 'Geocache Found' if bool(geocache.found) else 'Geocache'

        wpt_type = ET.SubElement(wpt, 'type')
        wpt_type.text = f"Geocache|{cache_type}"

        gs_cache = ET.SubElement(wpt, 'groundspeak:cache')
        gs_cache.set('id', str(geocache.id))
        gs_cache.set('archived', _safe_groundspeaks_bool((geocache.status or '').lower() == 'archived'))
        gs_cache.set('available', _safe_groundspeaks_bool((geocache.status or '').lower() != 'archived'))

        gs_name = ET.SubElement(gs_cache, 'groundspeak:name')
        gs_name.text = geocache.name

        gs_placed_by = ET.SubElement(gs_cache, 'groundspeak:placed_by')
        gs_placed_by.text = owner

        gs_owner = ET.SubElement(gs_cache, 'groundspeak:owner')
        gs_owner.set('id', '0')
        gs_owner.text = owner

        gs_type = ET.SubElement(gs_cache, 'groundspeak:type')
        gs_type.text = gs_cache_type

        if geocache.size:
            gs_container = ET.SubElement(gs_cache, 'groundspeak:container')
            gs_container.text = geocache.size

        if isinstance(geocache.attributes, list) and geocache.attributes:
            gs_attributes = ET.SubElement(gs_cache, 'groundspeak:attributes')
            for i, attr in enumerate(geocache.attributes, start=1):
                if not isinstance(attr, dict):
                    continue
                name_attr = (attr.get('name') or '').strip()
                if not name_attr:
                    continue
                is_negative = bool(attr.get('is_negative'))
                gs_attr = ET.SubElement(gs_attributes, 'groundspeak:attribute')
                gs_attr.set('id', str(i))
                gs_attr.set('inc', '0' if is_negative else '1')
                gs_attr.text = name_attr

        if isinstance(difficulty, (int, float)):
            gs_difficulty = ET.SubElement(gs_cache, 'groundspeak:difficulty')
            gs_difficulty.text = f"{float(difficulty):.1f}"

        if isinstance(terrain, (int, float)):
            gs_terrain = ET.SubElement(gs_cache, 'groundspeak:terrain')
            gs_terrain.text = f"{float(terrain):.1f}"

        personal_note = _personal_note_text(geocache)

        listing_html = geocache.description_html or geocache.description_raw or ''
        # Blocs ajoutés en fin de listing (note perso GC d'abord, puis les Notes
        # GeoApp), chacun selon sa propre préférence de position.
        listing_blocks: list[str] = []
        if personal_note_mode == 'listing' and personal_note:
            listing_blocks.append(
                f"<p><b>[Note perso GC]</b><br/>{_personal_note_html(personal_note)}</p>"
            )
        if notes_mode == 'listing' and geocache.notes:
            sorted_notes = _sorted_notes(geocache)
            if sorted_notes:
                listing_blocks.append('\n'.join(
                    f"<p><b>[GeoApp Note - {getattr(n, 'note_type', 'note')}]</b><br/>{getattr(n, 'content', '')}</p>" for n in sorted_notes
                ))
        if listing_blocks:
            blocks_html = '\n'.join(listing_blocks)
            listing_html = f"{listing_html}\n<hr/>\n{blocks_html}"

        gs_short_desc = ET.SubElement(gs_cache, 'groundspeak:short_description')
        gs_short_desc.set('html', 'True')
        gs_short_desc.text = ''

        gs_long_desc = ET.SubElement(gs_cache, 'groundspeak:long_description')
        gs_long_desc.set('html', 'True')
        gs_long_desc.text = listing_html

        # ``geocache.hints`` est stocké en ROT13 (cf. gpx_parser/importer) ; le champ
        # GPX ``encoded_hints`` est attendu en clair par les outils (GSAK, c:geo,
        # Garmin). On exporte donc la version décodée, en respectant l'éventuel
        # override utilisateur.
        decoded_hint = (
            geocache.hints_decoded_override
            or geocache.hints_decoded
            or (Geocache.decode_hint_rot13(geocache.hints) if geocache.hints else None)
        )
        gs_hints = ET.SubElement(gs_cache, 'groundspeak:encoded_hints')
        gs_hints.text = decoded_hint or ''

        wants_note_logs = notes_mode == 'logs'
        has_notes = bool(geocache.notes)
        wants_personal_log = personal_note_mode == 'logs' and bool(personal_note)
        wants_gc_logs = include_gc_logs and max_gc_logs > 0
        has_logs = bool(geocache.logs) and wants_gc_logs

        if (wants_note_logs and has_notes) or wants_personal_log or has_logs:
            gs_logs = ET.SubElement(gs_cache, 'groundspeak:logs')

            # La note perso GC est placée en premier log : c'est celui que GSAK,
            # c:geo et les GPS affichent en tête de la fiche.
            if wants_personal_log:
                gs_log = ET.SubElement(gs_logs, 'groundspeak:log')
                gs_log.set('id', str(2000000000 + int(getattr(geocache, 'id', 0) or 0)))

                gs_log_date = ET.SubElement(gs_log, 'groundspeak:date')
                gs_log_date.text = _as_gpx_time(
                    getattr(geocache, 'gc_personal_note_synced_at', None)
                    or getattr(geocache, 'gc_personal_note_last_pushed_at', None)
                )

                gs_log_type = ET.SubElement(gs_log, 'groundspeak:type')
                gs_log_type.text = 'Write note'

                gs_log_finder = ET.SubElement(gs_log, 'groundspeak:finder')
                gs_log_finder.set('id', '0')
                gs_log_finder.text = 'GeoApp'

                gs_log_text = ET.SubElement(gs_log, 'groundspeak:text')
                gs_log_text.set('encoded', 'False')
                gs_log_text.text = f"[Note perso GC] {personal_note}"

            if wants_note_logs and has_notes:
                sorted_notes = _sorted_notes(geocache)
                for note in sorted_notes:
                    gs_log = ET.SubElement(gs_logs, 'groundspeak:log')
                    gs_log.set('id', str(1000000000 + int(getattr(note, 'id', 0) or 0)))

                    gs_log_date = ET.SubElement(gs_log, 'groundspeak:date')
                    gs_log_date.text = _as_gpx_time(getattr(note, 'updated_at', None) or getattr(note, 'created_at', None))

                    gs_log_type = ET.SubElement(gs_log, 'groundspeak:type')
                    gs_log_type.text = 'Write note'

                    gs_log_finder = ET.SubElement(gs_log, 'groundspeak:finder')
                    gs_log_finder.set('id', '0')
                    gs_log_finder.text = 'GeoApp'

                    gs_log_text = ET.SubElement(gs_log, 'groundspeak:text')
                    gs_log_text.set('encoded', 'False')
                    note_type = getattr(note, 'note_type', None) or 'note'
                    gs_log_text.text = f"[{note_type}] {getattr(note, 'content', '')}"

            if has_logs:
                for log in (geocache.logs or [])[:max_gc_logs]:
                    gs_log = ET.SubElement(gs_logs, 'groundspeak:log')
                    external_id = getattr(log, 'external_id', None)
                    gs_log.set('id', str(external_id or getattr(log, 'id', 0)))

                    gs_log_date = ET.SubElement(gs_log, 'groundspeak:date')
                    gs_log_date.text = _as_gpx_time(getattr(log, 'date', None))

                    gs_log_type = ET.SubElement(gs_log, 'groundspeak:type')
                    gs_log_type.text = _groundspeak_log_type(getattr(log, 'log_type', None))

                    gs_log_finder = ET.SubElement(gs_log, 'groundspeak:finder')
                    gs_log_finder.set('id', '0')
                    gs_log_finder.text = getattr(log, 'author', None) or 'Unknown'

                    gs_log_text = ET.SubElement(gs_log, 'groundspeak:text')
                    gs_log_text.set('encoded', 'False')
                    gs_log_text.text = getattr(log, 'text', None) or ''

        # Extension GSAK : si la coordonnée a été corrigée, on exporte la
        # coordonnée d'origine dans ``gsak:wptExtension``. GSAK et c:geo
        # l'utilisent pour marquer la cache comme corrigée et conserver
        # l'originale, au lieu de perdre l'information.
        if getattr(geocache, 'is_corrected', None) and (
            geocache.original_latitude is not None
            or geocache.original_longitude is not None
        ):
            gsak_ext = ET.SubElement(wpt, 'gsak:wptExtension')
            if geocache.original_latitude is not None:
                gsak_lat = ET.SubElement(gsak_ext, 'gsak:LatBeforeCorrect')
                gsak_lat.text = str(geocache.original_latitude)
            if geocache.original_longitude is not None:
                gsak_lon = ET.SubElement(gsak_ext, 'gsak:LonBeforeCorrect')
                gsak_lon.text = str(geocache.original_longitude)

    if lats and lons:
        bounds = ET.SubElement(gpx, 'bounds')
        bounds.set('minlat', str(min(lats)))
        bounds.set('minlon', str(min(lons)))
        bounds.set('maxlat', str(max(lats)))
        bounds.set('maxlon', str(max(lons)))

    return _to_pretty_xml_bytes(gpx)


def _build_waypoints_gpx_bytes(geocaches: list[Geocache]) -> bytes | None:
    all_waypoints = []
    for geocache in geocaches:
        for w in (geocache.waypoints or []):
            all_waypoints.append(w)

    if not all_waypoints:
        return None

    gpx = ET.Element('gpx')
    gpx.set('xmlns:xsi', 'http://www.w3.org/2001/XMLSchema-instance')
    gpx.set('xmlns:xsd', 'http://www.w3.org/2001/XMLSchema')
    gpx.set('version', '1.0')
    gpx.set('creator', 'GeoApp')
    gpx.set('xmlns', 'http://www.topografix.com/GPX/1/0')
    gpx.set('xsi:schemaLocation', 'http://www.topografix.com/GPX/1/0 http://www.topografix.com/GPX/1/0/gpx.xsd')

    name = ET.SubElement(gpx, 'name')
    name.text = 'Waypoints for Cache Listings Generated from GeoApp'
    desc = ET.SubElement(gpx, 'desc')
    desc.text = 'This is a list of supporting waypoints for caches generated from GeoApp'
    author = ET.SubElement(gpx, 'author')
    author.text = 'GeoApp'
    time_tag = ET.SubElement(gpx, 'time')
    time_tag.text = _as_gpx_time(datetime.now(timezone.utc))
    keywords = ET.SubElement(gpx, 'keywords')
    keywords.text = 'cache, geocache, waypoints'

    lats: list[float] = []
    lons: list[float] = []

    for waypoint in all_waypoints:
        lat = getattr(waypoint, 'latitude', None)
        lon = getattr(waypoint, 'longitude', None)
        if lat is None or lon is None:
            continue
        lats.append(float(lat))
        lons.append(float(lon))

        wpt = ET.SubElement(gpx, 'wpt')
        wpt.set('lat', str(lat))
        wpt.set('lon', str(lon))

        time_elem = ET.SubElement(wpt, 'time')
        time_elem.text = _as_gpx_time(datetime.now(timezone.utc))

        wp_name = ET.SubElement(wpt, 'name')
        prefix = (getattr(waypoint, 'prefix', None) or '').strip()
        lookup = (getattr(waypoint, 'lookup', None) or '').strip()
        if lookup:
            wp_name.text = lookup
        elif prefix:
            wp_name.text = f"{prefix}{waypoint.geocache.gc_code}"
        else:
            wp_name.text = f"WP{getattr(waypoint, 'id', 0)}_{waypoint.geocache.gc_code}"

        wp_desc = ET.SubElement(wpt, 'desc')
        wp_desc.text = getattr(waypoint, 'name', None) or 'Additional Waypoint'

        # ``wpt.aspx?WID=`` attend l'identifiant Groundspeak du waypoint, or on ne
        # stocke que l'ID interne de la base : l'ancien lien pointait vers un
        # waypoint aléatoire (ou rien) sur geocaching.com. On relie plutôt le
        # waypoint à sa cache parente via ``coord.info``, qui est toujours valide.
        parent_gc_code = getattr(waypoint.geocache, 'gc_code', None) or ''
        if parent_gc_code:
            wp_url = ET.SubElement(wpt, 'url')
            wp_url.text = f"https://coord.info/{parent_gc_code}"

        wp_urlname = ET.SubElement(wpt, 'urlname')
        wp_urlname.text = getattr(waypoint, 'name', None) or 'Additional Waypoint'

        wp_sym = ET.SubElement(wpt, 'sym')
        wp_type = ET.SubElement(wpt, 'type')

        # Symbole du waypoint : on utilise en priorité ``waypoint.type`` (renseigné
        # à l'import depuis le GPX source, au format "Parking Area", "Final
        # Location", etc.). L'heuristique sur le préfixe n'intervient qu'en
        # fallback quand ``type`` est absent — l'ancien comportement devinait le
        # type à partir de la première lettre du préfixe (``p`` -> Parking, ``s``
        # -> Stage...), ce qui produisait des classifications erronées (un
        # préfixe "S" pouvait être n'importe quoi, pas forcément un Stage).
        wp_raw_type = (getattr(waypoint, 'type', None) or '').strip()
        if wp_raw_type:
            sym = wp_raw_type
        else:
            sym = 'Reference Point'
            if prefix:
                p = prefix.lower()
                if p.startswith('pk') or p.startswith('p'):
                    sym = 'Parking Area'
                elif p.startswith('st') or p.startswith('s'):
                    sym = 'Stages of a Multicache'
                elif p.startswith('fn') or p.startswith('f'):
                    sym = 'Final Location'
                elif p.startswith('tr') or p.startswith('t'):
                    sym = 'Trailhead'

        wp_sym.text = sym
        wp_type.text = f"Waypoint|{sym}"

        wp_cmt = ET.SubElement(wpt, 'cmt')
        wp_cmt.text = getattr(waypoint, 'note', None) or ''

    if lats and lons:
        bounds = ET.SubElement(gpx, 'bounds')
        bounds.set('minlat', str(min(lats)))
        bounds.set('minlon', str(min(lons)))
        bounds.set('maxlat', str(max(lats)))
        bounds.set('maxlon', str(max(lons)))

    return ET.tostring(gpx, encoding='utf-8', xml_declaration=True)


def _get_center_from_request_payload(data: dict) -> tuple[float, float]:
    center = data.get('center') if isinstance(data, dict) else None
    if isinstance(center, dict):
        center_type = (center.get('type') or '').strip().lower()
        if center_type == 'point':
            lat = center.get('lat')
            lon = center.get('lon')
            if lat is not None and lon is not None:
                return float(lat), float(lon)

        if center_type == 'geocache_id':
            geocache_id = center.get('geocache_id')
            if geocache_id is not None:
                geocache = db.session.get(Geocache, int(geocache_id))
                if not geocache:
                    raise LookupError('geocache_not_found')
                if geocache.latitude is None or geocache.longitude is None:
                    raise ValueError('geocache_has_no_coordinates')
                return float(geocache.latitude), float(geocache.longitude)

        if center_type == 'gc_code':
            gc_code = (center.get('gc_code') or '').strip().upper()
            if gc_code:
                existing = Geocache.query.filter(Geocache.gc_code == gc_code).first()
                if existing and existing.latitude is not None and existing.longitude is not None:
                    return float(existing.latitude), float(existing.longitude)

                scraper = GeocachingScraper()
                scraped = scraper.scrape(gc_code)
                if scraped.latitude is None or scraped.longitude is None:
                    raise ValueError('geocache_has_no_coordinates')
                return float(scraped.latitude), float(scraped.longitude)

        lat = center.get('lat')
        lon = center.get('lon')
        if lat is not None and lon is not None:
            return float(lat), float(lon)

    geocache_id = data.get('geocache_id')
    if geocache_id is not None:
        geocache = db.session.get(Geocache, int(geocache_id))
        if not geocache:
            raise LookupError('geocache_not_found')
        if geocache.latitude is None or geocache.longitude is None:
            raise ValueError('geocache_has_no_coordinates')
        return float(geocache.latitude), float(geocache.longitude)

    gc_code = (data.get('gc_code') or '').strip().upper()
    if gc_code:
        existing = Geocache.query.filter(Geocache.gc_code == gc_code).first()
        if existing and existing.latitude is not None and existing.longitude is not None:
            return float(existing.latitude), float(existing.longitude)

        scraper = GeocachingScraper()
        scraped = scraper.scrape(gc_code)
        if scraped.latitude is None or scraped.longitude is None:
            raise ValueError('geocache_has_no_coordinates')
        return float(scraped.latitude), float(scraped.longitude)

    raise ValueError('missing_center')


@bp.get('/api/zones/<int:zone_id>/geocaches')
def get_geocaches_for_zone(zone_id: int):
    """Récupère toutes les géocaches d'une zone, ou des zones d'un dossier."""
    try:
        geocaches = (
            Geocache.query
            .filter(zone_scope.in_scope(zone_id))
            .options(selectinload(Geocache.waypoints))
            .all()
        )
        # Dossier : une cache rangée dans deux de ses zones n'apparaît qu'une fois.
        if zone_scope.is_folder(zone_id):
            geocaches = zone_scope.dedupe_by_code(geocaches)
        zone_names = zone_scope.zone_names({gc.zone_id for gc in geocaches})

        # Une seule requête groupée sur la table d'association pour le nombre de
        # notes par géocache, au lieu d'un lazy-load `gc.notes` par cache (N+1).
        gc_ids = [gc.id for gc in geocaches]
        notes_count_by_id = dict(
            db.session.query(GeocacheNote.geocache_id, func.count())
            .filter(GeocacheNote.geocache_id.in_(gc_ids))
            .group_by(GeocacheNote.geocache_id)
            .all()
        ) if gc_ids else {}

        # Adapter les données au format attendu par le frontend
        result = []
        for gc in geocaches:
            notes_count = notes_count_by_id.get(gc.id, 0)
            result.append({
                'id': gc.id,
                'gc_code': gc.gc_code,
                'name': gc.name,
                # Zone réelle de la ligne : dans un dossier, elle diffère de `zone_id`.
                'zone_id': gc.zone_id,
                'zone_name': zone_names.get(gc.zone_id),
                # 'description' et 'hint' sont volontairement absents : ces champs
                # texte lourds ne sont utilisés ni par le tableau ni par la carte.
                # Le flow Plugin les récupère à la demande via
                # `/api/geocaches/batch?full=1`.
                'owner': gc.owner,
                'cache_type': gc.type,  # Le frontend attend 'cache_type'
                'difficulty': gc.difficulty,
                'terrain': gc.terrain,
                'size': gc.size,
                'solved': gc.solved or 'not_solved',
                'found': gc.found or False,
                'favorites_count': gc.favorites_count or 0,
                'hidden_date': gc.placed_at.isoformat() if gc.placed_at else None,
                'placed_at': gc.placed_at.isoformat() if gc.placed_at else None,
                'created_at': gc.created_at.isoformat() if gc.created_at else None,
                'found_date': gc.found_date.isoformat() if gc.found_date else None,
                'has_notes': bool((gc.gc_personal_note or '').strip()) or notes_count > 0,
                'notes_count': notes_count,
                'logs_count': gc.logs_count or 0,
                'logs_total_available': gc.logs_total_available,
                'finds_count': gc.finds_count,
                'favorites_percent': gc.favorites_percent,
                'latitude': gc.latitude,
                'longitude': gc.longitude,
                'coordinates_raw': gc.coordinates_raw,
                'is_corrected': gc.is_corrected or False,
                'original_latitude': gc.original_latitude,
                'original_longitude': gc.original_longitude,
                'status': gc.status or 'active',
                'attributes': gc.attributes or [],
                'waypoints': [w.to_dict() for w in (gc.waypoints or [])],
            })
        
        logger.info(f"Returning {len(result)} geocaches for zone {zone_id}")
        return jsonify(result)
        
    except Exception as e:
        logger.error(f"Error fetching geocaches for zone {zone_id}: {e}")
        raise


@bp.get('/api/zones/<int:zone_id>/geocaches/tree')
def get_geocaches_tree_for_zone(zone_id: int):
    """Liste allégée des géocaches d'une zone pour l'arbre de navigation.

    Ne renvoie que les colonnes réellement affichées par l'arbre et n'effectue
    aucun chargement de relation : une seule requête projetée, sans lazy-load
    (pas de waypoints/notes/attributs/description), contrairement à
    ``/api/zones/<zone_id>/geocaches`` qui sert la vue tableau complète.
    """
    rows = (
        db.session.query(
            Geocache.id,
            Geocache.gc_code,
            Geocache.name,
            Geocache.type,
            Geocache.difficulty,
            Geocache.terrain,
            Geocache.found,
            Geocache.created_at,
            Geocache.updated_at,
        )
        .filter(zone_scope.in_scope(zone_id))
        .order_by(Geocache.gc_code.asc())
        .all()
    )
    if zone_scope.is_folder(zone_id):
        rows = zone_scope.dedupe_by_code(rows)
    return jsonify([
        {
            'id': row.id,
            'gc_code': row.gc_code,
            'name': row.name,
            'cache_type': row.type,  # Le frontend attend 'cache_type'
            'difficulty': row.difficulty,
            'terrain': row.terrain,
            'found': bool(row.found),
            'created_at': row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ])


@bp.post('/api/geocaches/export-gpx')
def export_gpx():
    data = request.get_json(silent=True) or {}
    ids_raw = data.get('geocache_ids')
    if not isinstance(ids_raw, list) or not ids_raw:
        return jsonify({'error': 'Missing required field: geocache_ids'}), 400

    try:
        geocache_ids = [int(x) for x in ids_raw]
    except (TypeError, ValueError):
        return jsonify({'error': 'Invalid geocache_ids'}), 400

    # Chargement eager des relations utilisées par l'export (notes, logs,
    # waypoints) pour éviter un N+1 : sans cela, chaque accès à
    # ``geocache.notes``/``logs``/``waypoints`` déclenche une requête SQL
    # distincte (3 requêtes par géocache, soit ~1500 pour 500 caches).
    geocaches = (
        Geocache.query
        .options(
            selectinload(Geocache.notes),
            selectinload(Geocache.logs),
            selectinload(Geocache.waypoints),
        )
        .filter(Geocache.id.in_(geocache_ids))
        .all()
    )
    if not geocaches:
        return jsonify({'error': 'No geocaches found'}), 404

    timestamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
    filename = (data.get('filename') or '').strip() or f'geoapp_geocaches_{timestamp}.gpx'
    filename = filename.replace('\\', '_').replace('/', '_')
    filename = re.sub(r'[^A-Za-z0-9._-]+', '_', filename)
    filename = filename.strip('._-') or f'geoapp_geocaches_{timestamp}.gpx'
    if not filename.lower().endswith('.gpx'):
        filename = f'{filename}.gpx'

    base_name = filename[:-4]

    main_payload = _build_groundspeak_gpx_bytes(geocaches)
    wpts_payload = _build_waypoints_gpx_bytes(geocaches)

    if wpts_payload:
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(f'{base_name}.gpx', main_payload)
            zf.writestr(f'{base_name}-wpts.gpx', wpts_payload)
        zip_buffer.seek(0)

        zip_filename = f'{base_name}.zip'
        resp = Response(zip_buffer.getvalue(), mimetype='application/zip')
        resp.headers['Content-Disposition'] = f'attachment; filename="{zip_filename}"; filename*=UTF-8\'\'{zip_filename}'
        resp.headers['X-Content-Type-Options'] = 'nosniff'
        return resp

    resp = Response(main_payload, mimetype='application/octet-stream')
    resp.headers['Content-Disposition'] = f'attachment; filename="{filename}"; filename*=UTF-8\'\'{filename}'
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    return resp


@bp.post('/api/geocaches/import-around')
def import_around():
    """Importe plusieurs géocaches autour d'un point ou d'une géocache.

    Réponse en streaming JSON (une ligne = un objet JSON) compatible avec le frontend.
    """
    try:
        data = request.get_json(silent=True) or {}

        zone_id = data.get('zone_id')
        if not zone_id:
            return jsonify({'error': 'Missing required field: zone_id'}), 400
        try:
            zone_id = int(zone_id)
        except ValueError:
            return jsonify({'error': 'Invalid zone_id'}), 400

        try:
            center_lat, center_lon = _get_center_from_request_payload(data)
        except LookupError as e:
            if 'geocache_not_found' in str(e):
                return jsonify({'error': 'Geocache not found'}), 404
            return jsonify({'error': str(e)}), 400
        except ValueError as e:
            return jsonify({'error': str(e)}), 400

        limit = data.get('limit', 50)
        radius_km = data.get('radius_km')
        min_km = data.get('min_km')
        raw_filters = data.get('filters') or []
        try:
            limit = int(limit)
        except (ValueError, TypeError):
            return jsonify({'error': 'Invalid limit'}), 400

        if radius_km is not None and str(radius_km).strip() != '':
            try:
                radius_km = float(radius_km)
            except (ValueError, TypeError):
                return jsonify({'error': 'Invalid radius_km'}), 400
        else:
            radius_km = None

        if min_km is not None and str(min_km).strip() != '':
            try:
                min_km = float(min_km)
            except (ValueError, TypeError):
                return jsonify({'error': 'Invalid min_km'}), 400
        else:
            min_km = None

        if limit <= 0:
            return jsonify({'error': 'limit must be > 0'}), 400
        if radius_km is not None and radius_km <= 0:
            return jsonify({'error': 'radius_km must be > 0'}), 400

        importer = GeocacheImporter()
        search_client = GeocachingSearchClient(session=importer.scraper.session)

        def _apply_filters(geocache_obj, filters):
            """Return True if geocache_obj passes all filter clauses."""
            for clause in filters:
                field = clause.get('field', '')
                op = clause.get('operator', '')
                value = clause.get('value', '')
                value2 = clause.get('value2')
                values = clause.get('values') or []

                raw_val = getattr(geocache_obj, field, None)
                logger.debug(
                    "[import-around filter] gc=%s field=%s op=%s value=%r value2=%r raw_val=%r (type=%s)",
                    geocache_obj.gc_code, field, op, value, value2, raw_val, type(raw_val).__name__
                )
                if raw_val is None:
                    raw_val = ''

                if field in ('difficulty', 'terrain', 'favorites_count'):
                    try:
                        actual = float(raw_val)
                    except (ValueError, TypeError):
                        return False
                    try:
                        v1 = float(value) if value else None
                        v2 = float(value2) if value2 else None
                    except (ValueError, TypeError):
                        v1 = v2 = None
                    if op == 'between' and v1 is not None and v2 is not None:
                        if not (min(v1, v2) <= actual <= max(v1, v2)):
                            return False
                    elif op in ('eq', '=') and v1 is not None:
                        if actual != v1:
                            return False
                    elif op == 'neq' and v1 is not None:
                        if actual == v1:
                            return False
                    elif op == 'gt' and v1 is not None:
                        if not actual > v1:
                            return False
                    elif op == 'gte' and v1 is not None:
                        if not actual >= v1:
                            return False
                    elif op == 'lt' and v1 is not None:
                        if not actual < v1:
                            return False
                    elif op == 'lte' and v1 is not None:
                        if not actual <= v1:
                            return False
                    continue

                actual_str = str(raw_val).lower()
                wanted = str(value).lower()

                if op in ('in', 'not_in'):
                    norm_values = [str(v).lower() for v in values]
                    ok = any(nv in actual_str or actual_str in nv for nv in norm_values)
                    if op == 'not_in' and ok:
                        return False
                    if op == 'in' and not ok:
                        return False
                elif op == 'contains':
                    if wanted and wanted not in actual_str:
                        return False
                elif op == 'not_contains':
                    if wanted and wanted in actual_str:
                        return False
                elif op in ('eq', '=', 'is'):
                    if wanted and wanted not in actual_str and actual_str not in wanted:
                        return False
                elif op == 'neq':
                    if wanted and (wanted in actual_str or actual_str in wanted):
                        return False
            return True

        # When filters are active, we fetch more candidates from the API since many
        # will be filtered out. We cap the search to a reasonable max radius.
        DEFAULT_MAX_SEARCH_RADIUS_KM = 50
        # Fetch up to this many candidates when filters are active (API pages internally).
        # Keep this moderate to avoid 429 rate-limiting (each 50 = 1 API page).
        FILTERED_FETCH_LIMIT = 200

        def generate():
            try:
                yield json.dumps({'message': 'Recherche des géocaches autour...', 'progress': 0}) + '\n'

                effective_max_radius = radius_km if radius_km is not None else DEFAULT_MAX_SEARCH_RADIUS_KM

                if raw_filters:
                    # Fetch a large pool of candidates, then filter locally.
                    # Cap to FILTERED_FETCH_LIMIT to avoid 429 rate-limiting.
                    fetch_limit = min(FILTERED_FETCH_LIMIT, max(limit * 10, 100))
                    logger.info(
                        "[import-around] filter search: need %d results, fetching up to %d candidates "
                        "within %.1f km, filters=%r",
                        limit, fetch_limit, effective_max_radius, raw_filters,
                    )

                    yield json.dumps({
                        'message': f'Recherche de candidats dans un rayon de {effective_max_radius:.0f} km…',
                        'progress': 2,
                    }) + '\n'

                    try:
                        results = search_client.search(
                            center_lat=center_lat,
                            center_lon=center_lon,
                            limit=fetch_limit,
                            radius_km=effective_max_radius,
                            min_km=min_km,
                        )
                    except Exception as search_err:
                        logger.warning("[import-around] search interrupted: %s", search_err)
                        results = []

                    logger.info(
                        "[import-around] fetched %d candidates from API", len(results),
                    )
                    if results:
                        first = results[0]
                        logger.info(
                            "[import-around] first candidate: gc_code=%s name=%r cache_type=%r "
                            "size=%r difficulty=%s terrain=%s",
                            first.gc_code, first.name, first.cache_type,
                            first.size, first.difficulty, first.terrain,
                        )

                    gc_codes: list[str] = []
                    for r in results:
                        if _apply_filters(r, raw_filters):
                            gc_codes.append(r.gc_code)
                            if len(gc_codes) >= limit:
                                break
                        else:
                            logger.debug(
                                "[import-around] filtered out: %s (name=%r type=%r size=%r D=%s T=%s)",
                                r.gc_code, r.name, r.cache_type, r.size, r.difficulty, r.terrain,
                            )

                    logger.info(
                        "[import-around] filter result: %d candidates -> %d matching (wanted %d)",
                        len(results), len(gc_codes), limit,
                    )
                else:
                    # No filters: simple search
                    results = search_client.search(
                        center_lat=center_lat,
                        center_lon=center_lon,
                        limit=limit,
                        radius_km=radius_km,
                        min_km=min_km,
                    )
                    gc_codes = [r.gc_code for r in results]

                    logger.info(
                        "[import-around] search returned %d results (limit=%d, radius_km=%s, min_km=%s)",
                        len(results), limit, radius_km, min_km,
                    )
                    if results:
                        first = results[0]
                        logger.info(
                            "[import-around] first result sample: gc_code=%s name=%r cache_type=%r "
                            "difficulty=%s terrain=%s size=%r fav=%s owner=%r found=%s",
                            first.gc_code, first.name, first.cache_type,
                            first.difficulty, first.terrain, first.size,
                            first.favorites_count, first.owner, first.found,
                        )

                total = len(gc_codes)

                if total == 0:
                    yield json.dumps({
                        'error': True,
                        'message': f'Aucune géocache trouvée correspondant aux filtres dans un rayon de {effective_max_radius:.0f} km',
                    }) + '\n'
                    return

                yield json.dumps({'message': f'{total} géocache(s) trouvée(s)', 'progress': 10}) + '\n'
                yield json.dumps({'message': f'Import de {total} géocache(s)...', 'progress': 15}) + '\n'

                counts = _new_import_counts()

                for idx, code in enumerate(gc_codes, start=1):
                    try:
                        _, outcome = importer.import_by_code(zone_id, code, return_outcome=True)
                        counts[outcome] += 1
                        msg = f'{_import_item_label(outcome)}: {code} ({idx}/{total})'
                    except Exception as e:
                        counts['errors'] += 1
                        msg = f'Erreur {code}: {e}'

                    pct = 15 + int(idx / total * 85)
                    yield json.dumps({'message': msg, 'progress': pct}) + '\n'

                yield json.dumps({
                    'progress': 100,
                    'message': _bulk_import_summary(counts),
                    'final_summary': True,
                    'stats': _import_stats(counts, total),
                    'center': {'lat': center_lat, 'lon': center_lon},
                    **({'radius_km': radius_km} if radius_km is not None else {}),
                    **({'min_km': min_km} if min_km is not None else {}),
                }) + '\n'

            except Exception as e:
                logger.error(f"Erreur import-around: {e}", exc_info=True)
                yield json.dumps({'error': True, 'message': f'Erreur: {str(e)}'}) + '\n'

        return Response(stream_with_context(generate()), content_type='application/json')

    except Exception as e:
        logger.error(f"Erreur lors de l'import-around: {e}", exc_info=True)
        return jsonify({'error': 'Internal server error'}), 500


@bp.get('/api/geocaches/in-progress')
def list_in_progress_geocaches():
    """Reprises de résolution : uniquement les fiches des zones visibles."""
    rows = (
        db.session.query(Geocache.id, Geocache.gc_code, Geocache.name, Zone.name.label('zone_name'))
        .join(Zone, Zone.id == Geocache.zone_id)
        .filter(Geocache.solved == 'in_progress', Zone.is_hidden.isnot(True))
        .order_by(Geocache.updated_at.desc(), Geocache.id.desc())
        .limit(6)
        .all()
    )
    return jsonify({'geocaches': [dict(row._mapping) for row in rows]})


@bp.get('/api/geocaches/batch')
def get_geocaches_batch():
    """
    Vue légère de plusieurs géocaches en une seule requête : `?ids=1,2,3`.

    Remplace N appels à `/api/geocaches/<id>` côté client. Un identifiant introuvable ne
    fait pas échouer l'appel : il est renvoyé dans `missing`, à charge de l'appelant
    d'afficher ce qu'il a obtenu et de signaler le reste.

    Les géocaches sont renvoyées dans l'ordre demandé, sans doublon : cet ordre porte du
    sens côté client (ordre d'envoi des logs, numérotation des trouvailles).

    `?full=1` (ou `true`/`yes`) bascule chaque entrée de `to_summary()` vers
    `to_dict()` — description, hint, waypoints et checkers compris — avec les
    relations chargées en eager. À réserver aux flows qui en ont besoin (ex. :
    application d'un plugin), le listing de zone reste sur la vue légère.
    """
    raw_ids = (request.args.get('ids') or '').strip()
    if not raw_ids:
        return jsonify({'error': 'Missing ids parameter'}), 400

    requested: list[int] = []
    seen: set[int] = set()
    for token in raw_ids.split(','):
        token = token.strip()
        if not token:
            continue
        try:
            geocache_id = int(token)
        except ValueError:
            return jsonify({'error': f'Invalid geocache id: {token}'}), 400
        if geocache_id not in seen:
            seen.add(geocache_id)
            requested.append(geocache_id)

    if not requested:
        return jsonify({'error': 'Missing ids parameter'}), 400
    if len(requested) > MAX_BATCH_GEOCACHE_IDS:
        return jsonify({'error': f'Too many ids (max {MAX_BATCH_GEOCACHE_IDS})'}), 400

    full = (request.args.get('full') or '').strip().lower() in ('1', 'true', 'yes')

    try:
        query = Geocache.query.filter(Geocache.id.in_(requested))
        if full:
            # Vue complète : waypoints et checkers en eager pour to_dict() sans N+1.
            query = query.options(
                selectinload(Geocache.waypoints),
                selectinload(Geocache.checkers),
            )
        found = {gc.id: gc for gc in query.all()}
        geocaches = [
            (found[gid].to_dict() if full else found[gid].to_summary())
            for gid in requested if gid in found
        ]
        missing = [gid for gid in requested if gid not in found]

        if missing:
            logger.warning(f"Batch geocaches: {len(missing)} introuvable(s) sur {len(requested)}: {missing}")
        else:
            logger.info(f"Batch geocaches: {len(geocaches)} géocache(s) renvoyée(s)")

        return jsonify({'geocaches': geocaches, 'missing': missing})

    except Exception as e:
        logger.error(f"Error fetching geocaches batch: {e}")
        raise


def _parse_bounded_int(data: dict, key: str, default: int, minimum: int, maximum: int) -> int:
    """Entier de payload borné : une valeur hors bornes est ramenée, pas rejetée."""
    raw = data.get(key, default)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))


def _parse_outing_date(data: dict) -> date | None:
    """
    Date de sortie du payload, au format ISO court.

    Une date illisible est ignorée plutôt que rejetée : le service retombe alors sur le
    jour même. Refuser l'analyse entière pour une date mal saisie serait disproportionné —
    elle ne pilote que le calcul solaire.
    """
    raw = (data.get('outing_date') or '').strip() if isinstance(data.get('outing_date'), str) else None
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        logger.warning("Date de sortie illisible dans le bundle d'analyse : %r", raw)
        return None


def _parse_analysis_ids(data: dict) -> tuple[list[int] | None, tuple]:
    """
    Liste d'identifiants d'un payload d'analyse, dédoublonnée et bornée.

    Renvoie `(ids, None)` ou `(None, réponse d'erreur)`. Partagée par le bundle et par
    l'état des logs : les deux endpoints décrivent le même lot, et un plafond qui
    diffèrerait de l'un à l'autre laisserait passer un pré-vol pour une analyse qui
    serait ensuite refusée.
    """
    raw_ids = data.get('ids')
    if not isinstance(raw_ids, list) or not raw_ids:
        return None, (jsonify({'error': 'Missing ids parameter'}), 400)

    requested: list[int] = []
    seen: set[int] = set()
    for token in raw_ids:
        try:
            geocache_id = int(token)
        except (TypeError, ValueError):
            return None, (jsonify({'error': f'Invalid geocache id: {token}'}), 400)
        if geocache_id not in seen:
            seen.add(geocache_id)
            requested.append(geocache_id)

    if not requested:
        return None, (jsonify({'error': 'Missing ids parameter'}), 400)
    if len(requested) > MAX_ANALYSIS_GEOCACHE_IDS:
        return None, (jsonify({'error': f'Too many ids (max {MAX_ANALYSIS_GEOCACHE_IDS})'}), 400)

    return requested, None


@bp.post('/api/geocaches/analysis-logs-status')
def get_geocaches_analysis_logs_status():
    """
    Fraîcheur des logs locaux d'un lot, avant analyse.

    Répond à la seule question qui se pose au moment de lancer une sortie : quelles
    géocaches n'ont aucun log local, et lesquelles n'en ont que de périmés. Purement
    local — deux requêtes SQL, aucun appel à geocaching.com — pour que le front puisse
    proposer un rafraîchissement **avant** de payer la collecte du bundle.

    Body : `{ids: [1,2,3]}`. Un identifiant introuvable ressort dans `missing`.
    """
    data = request.get_json(silent=True) or {}
    requested, error = _parse_analysis_ids(data)
    if error is not None:
        return error

    try:
        status = build_logs_status(requested)
        logger.info(
            "État des logs : %s géocache(s), %s sans logs locaux, %s périmée(s)",
            len(status['geocaches']),
            len(status['without_local_logs']),
            len(status['stale_logs']),
        )
        return jsonify(status)

    except Exception as e:
        logger.error(f"Error building logs status: {e}", exc_info=True)
        raise


@bp.post('/api/geocaches/analysis-bundle')
def get_geocaches_analysis_bundle():
    """
    Bundle d'analyse de sortie pour un lot de géocaches.

    Rassemble en un seul appel ce qu'une IA doit lire pour préparer une sortie : listing,
    hint décodé, attributs traduits en signaux matériel, notes personnelles, questions
    d'EarthCache, santé calculée depuis les logs locaux, et les logs qui mentionnent du
    matériel quelle que soit leur date. Le listing complet et le hint sont en outre
    balayés par le lexique matériel, y compris quand `listing_chars = 0` les exclut du
    transfert : les mentions repérées, elles, partent toujours.

    S'y ajoute la géographie du lot : étendue, ordre de visite indicatif, groupes de
    caches enchaînables à pied et heure du coucher du soleil à la date de sortie.

    Body : `{ids: [1,2,3], listing_chars?, recent_logs_count?, gear_logs_count?,
    outing_date?}`. `outing_date` est au format `AAAA-MM-JJ` et ne pilote que le calcul
    solaire ; absente ou illisible, le jour même est retenu.
    Un identifiant introuvable ne fait pas échouer l'appel : il ressort dans `missing`.

    La réponse porte un `ETag` qui résume la sélection, les options et la fraîcheur des
    tables lues : un client qui le renvoie en `If-None-Match` reçoit un `304` tant que
    rien n'a bougé, et le serveur se dispense de reconstruire le bundle dans tous les cas.
    Voir `services/outing_bundle_cache.py`.
    """
    data = request.get_json(silent=True) or {}
    requested, error = _parse_analysis_ids(data)
    if error is not None:
        return error

    try:
        bundle, etag, from_cache = build_analysis_bundle_cached(
            requested,
            # 0 est une valeur utile ici : le mode léger ne demande aucun listing.
            listing_chars=_parse_bounded_int(data, 'listing_chars', 1800, 0, 6000),
            recent_logs_count=_parse_bounded_int(data, 'recent_logs_count', 5, 0, 20),
            gear_logs_count=_parse_bounded_int(data, 'gear_logs_count', 8, 0, 20),
            outing_date=_parse_outing_date(data),
        )
        logger.info(
            "Bundle d'analyse : %s géocache(s), %s sans logs locaux%s",
            len(bundle['geocaches']), len(bundle['without_local_logs']),
            ' (mémo)' if from_cache else '',
        )

        # Le corps n'est même pas sérialisé quand le client a déjà cette version-là.
        if etag and request.if_none_match.contains(etag):
            return '', 304, {'ETag': f'"{etag}"'}

        response = jsonify(bundle)
        if etag:
            response.set_etag(etag)
        return response

    except Exception as e:
        logger.error(f"Error building analysis bundle: {e}", exc_info=True)
        raise


@bp.get('/api/geocaches/<int:geocache_id>')
def get_geocache_details(geocache_id: int):
    """Récupère les détails complets d'une géocache."""
    try:
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404

        # Retourner le to_dict() complet qui inclut waypoints et checkers
        result = geocache.to_dict()

        # Extras opt-in (`?details_extras=1`) : données affichées par la fiche détail
        # qui nécessiteraient sinon une requête HTTP dédiée chacune (nombre de notes,
        # résumé des logs récents). Deux COUNT + un LIMIT, tous sur colonnes indexées.
        if request.args.get('details_extras'):
            result['notes_count'] = (
                db.session.query(func.count())
                .select_from(GeocacheNote)
                .filter(GeocacheNote.geocache_id == geocache_id)
                .scalar()
            )
            # La note perso Geocaching.com n'est pas une ligne GeocacheNote :
            # flag séparé pour décider d'afficher l'aperçu « Note perso ».
            result['has_personal_note'] = bool((geocache.gc_personal_note or '').strip())

            recent_logs_count = min(request.args.get('recent_logs_count', 5, type=int), 20)
            recent_logs = (
                GeocacheLog.query
                .filter_by(geocache_id=geocache_id)
                .order_by(GeocacheLog.date.desc())
                .limit(recent_logs_count)
                .all()
            )
            result['recent_logs_summary'] = {
                'total_count': GeocacheLog.query.filter_by(geocache_id=geocache_id).count(),
                'entries': [
                    {
                        'log_type': log.log_type,
                        'date': log.date.isoformat() if log.date else None,
                        'author': log.author,
                        'is_favorite': log.is_favorite,
                        'is_own_log': bool(log.is_own_log),
                    }
                    for log in recent_logs
                ],
            }

        logger.info(f"Returning details for geocache {geocache.gc_code} (id={geocache_id})")
        return jsonify(result)

    except Exception as e:
        logger.error(f"Error fetching geocache {geocache_id}: {e}")
        raise


@bp.get('/api/geocaches/<int:geocache_id>/owner-link')
def get_geocache_owner_link(geocache_id: int):
    """Identité du propriétaire : pseudo et GUID Geocaching.

    Le pseudo suffit à ouvrir la fiche publique ; le centre de messages, lui,
    n'accepte que le GUID. Les géocaches importées avant la colonne
    `owner_guid` n'en ont pas : on le rattrape ici en relisant le seul bloc
    propriétaire du listing, puis on le mémorise pour ne le faire qu'une fois.

    `?refresh=1` force la relecture même si un GUID est déjà en base.
    """
    geocache = db.session.get(Geocache, geocache_id)
    if not geocache:
        return jsonify({'error': 'Geocache not found'}), 404

    force = str(request.args.get('refresh', '')).strip().lower() in ('1', 'true', 'yes')
    if geocache.owner_guid and not force:
        return jsonify({
            'id': geocache.id,
            'gc_code': geocache.gc_code,
            'owner': geocache.owner,
            'owner_guid': geocache.owner_guid,
            'scraped': False,
        })

    try:
        scraper = GeocachingScraper()
        owner_name, owner_guid = scraper.scrape_owner_identity(geocache.gc_code)
    except ValueError:
        return jsonify({'error': 'Invalid gc_code'}), 400
    except LookupError as e:
        reason = str(e) or 'gc_lookup_failed'
        logger.warning("Owner lookup failed for %s: %s", geocache.gc_code, reason)
        return jsonify({'error': reason}), 502
    except Exception as e:
        logger.error("Error fetching owner identity for %s: %s", geocache.gc_code, e, exc_info=True)
        return jsonify({'error': 'Failed to fetch owner identity'}), 502

    try:
        if owner_guid:
            geocache.owner_guid = owner_guid
        # Le pseudo peut avoir changé depuis l'import ; on le remet à jour au passage.
        if owner_name and owner_name != geocache.owner:
            geocache.owner = owner_name
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error("Error persisting owner identity for %s: %s", geocache.gc_code, e, exc_info=True)

    return jsonify({
        'id': geocache.id,
        'gc_code': geocache.gc_code,
        'owner': geocache.owner,
        'owner_guid': geocache.owner_guid,
        'scraped': True,
    })


@bp.get('/api/geocaches/by-code/<string:gc_code>')
def get_geocache_by_code(gc_code: str):
    """Récupère les détails complets d'une géocache via son GC code."""
    try:
        code = (gc_code or '').strip().upper()
        if not code:
            return jsonify({'error': 'Missing gc_code'}), 400

        zone_id_raw = request.args.get('zone_id')
        zone_id = int(zone_id_raw) if zone_id_raw is not None and str(zone_id_raw).strip() else None

        query = Geocache.query.filter(Geocache.gc_code == code)
        if zone_id is not None:
            query = query.filter(zone_scope.in_scope(zone_id))

        matches = query.all()
        if zone_id is not None and zone_scope.is_folder(zone_id):
            matches = zone_scope.dedupe_by_code(matches)
        if not matches:
            return jsonify({'error': 'Geocache not found'}), 404

        if len(matches) > 1 and zone_id is None:
            return jsonify({'error': 'Multiple geocaches found for this gc_code. Provide zone_id.'}), 409

        geocache = matches[0]
        result = geocache.to_dict()
        logger.info(f"Returning details for geocache {geocache.gc_code} (id={geocache.id}) via gc_code")
        return jsonify(result)
    except ValueError:
        return jsonify({'error': 'Invalid zone_id'}), 400
    except Exception as e:
        logger.error(f"Error fetching geocache by gc_code {gc_code}: {e}")
        raise


@bp.get('/api/geocaches/<int:geocache_id>/nearby')
def get_nearby_geocaches(geocache_id: int):
    """Récupère les géocaches dans un rayon autour d'une géocache spécifique."""
    try:
        # Paramètres de requête
        radius_km = float(request.args.get('radius', 5.0))  # Rayon en km, défaut 5km

        # Récupérer la géocache centrale
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404

        if not geocache.latitude or not geocache.longitude:
            return jsonify({'error': 'Geocache has no coordinates'}), 400

        center_lat = geocache.latitude
        center_lon = geocache.longitude

        # Approximation simple de la distance :
        # 1 degré latitude ≈ 111 km
        # 1 degré longitude ≈ 111 * cos(lat) km
        import math
        lat_delta = radius_km / 111.0  # degrés
        lon_delta = radius_km / (111.0 * math.cos(math.radians(center_lat)))  # degrés

        # Requête pour les géocaches dans la bounding box approximative
        nearby_geocaches = Geocache.query.filter(
            Geocache.id != geocache_id,  # Exclure la géocache centrale
            Geocache.latitude.between(center_lat - lat_delta, center_lat + lat_delta),
            Geocache.longitude.between(center_lon - lon_delta, center_lon + lon_delta),
            Geocache.latitude.isnot(None),
            Geocache.longitude.isnot(None)
        ).all()

        # Filtrer plus précisément avec la distance exacte (formule de Haversine)
        def haversine_distance(lat1, lon1, lat2, lon2):
            """Calcule la distance en km entre deux points."""
            R = 6371  # Rayon de la Terre en km

            dlat = math.radians(lat2 - lat1)
            dlon = math.radians(lon2 - lon1)

            a = math.sin(dlat/2) * math.sin(dlat/2) + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon/2) * math.sin(dlon/2)
            c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

            return R * c

        # Filtrer les géocaches vraiment dans le rayon
        filtered_geocaches = []
        for gc in nearby_geocaches:
            distance = haversine_distance(center_lat, center_lon, gc.latitude, gc.longitude)
            if distance <= radius_km:
                filtered_geocaches.append({
                    'id': gc.id,
                    'gc_code': gc.gc_code,
                    'name': gc.name,
                    'cache_type': gc.type,
                    'difficulty': gc.difficulty,
                    'terrain': gc.terrain,
                    'latitude': gc.latitude,
                    'longitude': gc.longitude,
                    'found': gc.found or False,
                    'is_corrected': gc.is_corrected or False,
                    'distance_km': round(distance, 2),
                    'zone_id': gc.zone_id
                })

        logger.info(f"Found {len(filtered_geocaches)} geocaches within {radius_km}km of {geocache.gc_code}")
        return jsonify({
            'center_geocache': {
                'id': geocache.id,
                'gc_code': geocache.gc_code,
                'latitude': center_lat,
                'longitude': center_lon
            },
            'nearby_geocaches': filtered_geocaches,
            'radius_km': radius_km
        })

    except Exception as e:
        logger.error(f"Error fetching nearby geocaches for geocache {geocache_id}: {e}")
        raise


@bp.post('/api/geocaches/add')
def add_geocache():
    """Ajoute une nouvelle géocache à une zone."""
    try:
        data = request.get_json(silent=True) or {}
        code = (data.get('code') or '').strip().upper()
        zone_id = data.get('zone_id')
        
        if not code:
            return jsonify({'error': 'Missing required field: code'}), 400
        if not zone_id:
            return jsonify({'error': 'Missing required field: zone_id'}), 400
        
        logger.info(f"Adding geocache {code} to zone {zone_id}")
        
        # Utiliser l'importer existant
        importer = GeocacheImporter()
        # ``update_existing`` : un « Importer » explicite rafraîchit la fiche
        # quand la géocache existe déjà — sans cela l'early-return laissait les
        # lignes créées sans scraping (GPX, GPS) privées de trouvaille/favoris.
        geocache = importer.import_by_code(zone_id, code, update_existing=True)
        
        logger.info(f"Successfully added geocache {code} (id={geocache.id})")
        
        return jsonify({
            'message': f'Geocache {code} added successfully',
            'id': geocache.id,
            'gc_code': geocache.gc_code,
            'name': geocache.name,
        }), 201
        
    except LookupError as e:
        error_msg = str(e)
        logger.warning(f"Lookup error adding geocache: {error_msg}")
        if 'zone_not_found' in error_msg:
            return jsonify({'error': 'Zone not found'}), 404
        elif 'gc_not_found' in error_msg:
            return jsonify({'error': 'Geocache not found on geocaching.com'}), 404
        elif 'gc_timeout' in error_msg:
            return jsonify({'error': 'Timeout fetching geocache data'}), 504
        elif 'gc_login_required' in error_msg:
            return jsonify({'error': 'Session Geocaching.com expirée : reconnectez-vous dans les préférences', 'code': 'gc_login_required'}), 401
        elif 'gc_premium_only' in error_msg:
            return jsonify({'error': 'Cache réservée aux membres Premium', 'code': 'gc_premium_only'}), 422
        elif 'gc_rate_limited' in error_msg:
            return jsonify({'error': 'Geocaching.com limite le débit : réessayez dans quelques minutes', 'code': 'gc_rate_limited'}), 429
        return jsonify({'error': error_msg}), 400
        
    except ValueError as e:
        logger.warning(f"Validation error adding geocache: {e}")
        return jsonify({'error': str(e)}), 400
        
    except Exception as e:
        logger.error(f"Error adding geocache: {e}", exc_info=True)
        return jsonify({'error': 'Internal server error'}), 500


@bp.delete('/api/geocaches/<int:geocache_id>')
def delete_geocache(geocache_id: int):
    """Supprime une géocache."""
    try:
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404
        
        gc_code = geocache.gc_code
        logger.info(f"Deleting geocache {gc_code} (id={geocache_id})")
        
        ArchiveService.snapshot_before_delete(geocache)

        db.session.delete(geocache)
        db.session.commit()

        try:
            remove_geocache_dir(geocache_id)
        except Exception as e:
            logger.warning(f"Failed to cleanup stored images for geocache {geocache_id}: {e}")
        
        logger.info(f"Successfully deleted geocache {gc_code}")
        return jsonify({'message': f'Geocache {gc_code} deleted successfully'}), 200
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error deleting geocache {geocache_id}: {e}")
        return jsonify({'error': 'Failed to delete geocache'}), 500


@bp.post('/api/geocaches/<int:geocache_id>/refresh')
def refresh_geocache(geocache_id: int):
    """Rafraîchit les données d'une géocache depuis geocaching.com."""
    try:
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404
        
        gc_code = geocache.gc_code
        # zone_id = geocache.zone_id  # réservé pour évolutions futures
        
        logger.info(f"Refreshing geocache {gc_code} (id={geocache_id})")
        
        # Scraper les nouvelles données
        scraper = GeocachingScraper()
        s = scraper.scrape(gc_code)
        
        # Mettre à jour les champs (préserver les données utilisateur)
        geocache.name = s.name
        geocache.url = s.url
        geocache.type = s.type
        geocache.size = s.size
        geocache.owner = s.owner
        geocache.owner_guid = getattr(s, 'owner_guid', None) or geocache.owner_guid
        geocache.difficulty = s.difficulty
        geocache.terrain = s.terrain
        geocache.placed_at = s.placed_at
        geocache.status = s.status or 'active'

        # Statut « trouvé » : le scrape ne renseigne l'attribut que lorsqu'il a
        # repéré le bandeau « Found It » sur la page ; il n'émet jamais
        # found=False (page consultée sans être connecté, bandeau absent…).
        # On ne remonte donc que dans le sens non-trouvé -> trouvé, pour ne pas
        # effacer un found posé localement (log envoyé depuis GeoApp, archive).
        scraped_found = getattr(s, 'found', None)
        if scraped_found:
            geocache.found = True
            scraped_found_date = getattr(s, 'found_date', None)
            if scraped_found_date:
                geocache.found_date = scraped_found_date

        # Coordonnées : ne pas écraser une solution résolue localement mais non
        # poussée sur Geocaching.com. Si GC possède des coordonnées corrigées,
        # elles font foi ; sinon, on conserve les coordonnées locales corrigées.
        scrape_has_corrected = bool(getattr(s, 'is_corrected', False))
        preserve_local_coords = bool(geocache.is_corrected) and not scrape_has_corrected

        if preserve_local_coords:
            logger.info(
                f"Preserving locally-solved coordinates for {gc_code} "
                f"(no corrected coordinates on Geocaching.com)"
            )
        else:
            geocache.latitude = s.latitude
            geocache.longitude = s.longitude
            geocache.coordinates_raw = getattr(s, 'coordinates_raw', None)
            geocache.is_corrected = getattr(s, 'is_corrected', None)

        # Les coordonnées d'origine (listing) proviennent toujours du scrape.
        geocache.original_latitude = getattr(s, 'original_latitude', None)
        geocache.original_longitude = getattr(s, 'original_longitude', None)
        geocache.original_coordinates_raw = getattr(s, 'original_coordinates_raw', None)

        # Mettre à jour les données enrichies
        geocache.description_html = getattr(s, 'description_html', None)
        geocache.hints = getattr(s, 'hints', None)
        geocache.attributes = getattr(s, 'attributes', None)
        geocache.favorites_count = getattr(s, 'favorites_count', None)
        # Compteurs par type de log : dénominateur du pourcentage de favoris. Une
        # page muette sur le sujet laisse la dernière valeur connue en place.
        if getattr(s, 'finds_count', None) is not None:
            geocache.finds_count = s.finds_count
        geocache.update_favorites_percent()
        geocache.logs_count = getattr(s, 'logs_count', None)
        # La page de la cache annonce le total réel : c'est la meilleure valeur
        # connue tant qu'un rafraîchissement des logs n'a pas lu `totalRows`.
        if getattr(s, 'logs_count', None) is not None:
            geocache.logs_total_available = s.logs_count
        geocache.images = getattr(s, 'images', None)

        ensure_images_v2_for_geocache(geocache)
        
        # Supprimer et recréer les waypoints et checkers
        from ..geocaches.models import GeocacheWaypoint, GeocacheChecker
        
        GeocacheWaypoint.query.filter_by(geocache_id=geocache_id).delete()
        GeocacheChecker.query.filter_by(geocache_id=geocache_id).delete()
        
        for w in getattr(s, 'waypoints', []) or []:
            db.session.add(GeocacheWaypoint(
                geocache_id=geocache.id,
                prefix=w.get('prefix'),
                lookup=w.get('lookup'),
                name=w.get('name'),
                type=w.get('type'),
                latitude=w.get('latitude'),
                longitude=w.get('longitude'),
                gc_coords=w.get('gc_coords'),
                note=w.get('note'),
            ))
        
        for c in getattr(s, 'checkers', []) or []:
            db.session.add(GeocacheChecker(
                geocache_id=geocache.id,
                name=c.get('name'),
                url=c.get('url'),
            ))
        
        db.session.commit()
        
        logger.info(f"Successfully refreshed geocache {gc_code}")
        return jsonify({
            'message': f'Geocache {gc_code} refreshed successfully',
            'id': geocache.id,
            'gc_code': geocache.gc_code,
            'name': geocache.name,
        }), 200
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error refreshing geocache {geocache_id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to refresh geocache'}), 500


@bp.patch('/api/geocaches/<int:geocache_id>/move')
def move_geocache(geocache_id: int):
    """Déplace une géocache vers une autre zone."""
    try:
        data = request.get_json(silent=True) or {}
        target_zone_id = data.get('target_zone_id')

        if not target_zone_id:
            return jsonify({'error': 'Missing required field: target_zone_id'}), 400

        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404

        # Vérifier que la zone cible existe
        from ..models import Zone
        target_zone = db.session.get(Zone, target_zone_id)
        if not target_zone:
            return jsonify({'error': 'Target zone not found'}), 404
        if target_zone.is_folder:
            return jsonify({'error': 'La cible est un dossier : choisis une de ses zones'}), 400

        old_zone_id = geocache.zone_id
        gc_code = geocache.gc_code

        # Déjà dans la zone cible (possible depuis le tableau d'un dossier) : rien à
        # faire. Sans cette garde, la cache « existe déjà dans la cible » et serait
        # supprimée de sa propre zone.
        if str(target_zone_id) == str(old_zone_id):
            return jsonify({
                'message': f'Geocache {gc_code} already in target zone',
                'id': geocache.id,
                'gc_code': gc_code,
                'old_zone_id': old_zone_id,
                'new_zone_id': old_zone_id,
            }), 200

        # Vérifier si la géocache existe déjà dans la zone cible
        existing_geocache = Geocache.query.filter_by(
            gc_code=gc_code,
            zone_id=target_zone_id
        ).first()

        if existing_geocache:
            # La géocache existe déjà dans la zone cible, on la supprime de la zone source
            logger.info(f"Geocache {gc_code} already exists in target zone {target_zone_id}, removing from source zone {old_zone_id}")
            db.session.delete(geocache)
            db.session.commit()

            return jsonify({
                'message': f'Geocache {gc_code} removed from source zone (already exists in target zone)',
                'id': geocache.id,
                'gc_code': geocache.gc_code,
                'old_zone_id': old_zone_id,
                'new_zone_id': target_zone_id,
                'already_exists': True,
            }), 200
        else:
            # Déplacement normal
            logger.info(f"Moving geocache {gc_code} from zone {old_zone_id} to zone {target_zone_id}")

            # Mettre à jour la zone
            geocache.zone_id = target_zone_id
            db.session.commit()

            logger.info(f"Successfully moved geocache {gc_code}")
            return jsonify({
                'message': f'Geocache {gc_code} moved successfully',
                'id': geocache.id,
                'gc_code': geocache.gc_code,
                'old_zone_id': old_zone_id,
                'new_zone_id': target_zone_id,
                'already_exists': False,
            }), 200

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error moving geocache {geocache_id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to move geocache'}), 500


@bp.post('/api/geocaches/<int:geocache_id>/copy')
def copy_geocache(geocache_id: int):
    """Copie une géocache vers une autre zone."""
    try:
        data = request.get_json(silent=True) or {}
        target_zone_id = data.get('target_zone_id')
        
        if not target_zone_id:
            return jsonify({'error': 'Missing required field: target_zone_id'}), 400
        
        # Récupérer la géocache source
        source_geocache = db.session.get(Geocache, geocache_id)
        if not source_geocache:
            return jsonify({'error': 'Geocache not found'}), 404
        
        # Vérifier que la zone cible existe
        from ..models import Zone
        target_zone = db.session.get(Zone, target_zone_id)
        if not target_zone:
            return jsonify({'error': 'Target zone not found'}), 404
        if target_zone.is_folder:
            return jsonify({'error': 'La cible est un dossier : choisis une de ses zones'}), 400
        
        # Vérifier si la géocache existe déjà dans la zone cible
        existing = Geocache.query.filter_by(
            gc_code=source_geocache.gc_code,
            zone_id=target_zone_id
        ).first()
        
        if existing:
            return jsonify({
                'error': f'La géocache {source_geocache.gc_code} existe déjà dans la zone cible'
            }), 400
        
        from ..services.zone_membership import copy_geocache_to_zone

        logger.info(f"Copying geocache {source_geocache.gc_code} from zone {source_geocache.zone_id} to zone {target_zone_id}")
        new_geocache = copy_geocache_to_zone(source_geocache, target_zone_id)
        db.session.commit()

        logger.info(f"Successfully copied geocache {source_geocache.gc_code} to zone {target_zone_id}")
        return jsonify({
            'message': f'Geocache {source_geocache.gc_code} copied successfully',
            'new_id': new_geocache.id,
            'gc_code': new_geocache.gc_code,
            'source_zone_id': source_geocache.zone_id,
            'target_zone_id': target_zone_id,
        }), 200
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error copying geocache {geocache_id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to copy geocache'}), 500


@bp.post('/api/geocaches/import-gpx')
def import_gpx():
    """Importe des géocaches depuis un fichier GPX (Pocket Query) ou ZIP.

    Implémentation simplifiée: extrait les codes GC des fichiers GPX et
    utilise GeocacheImporter.import_by_code(zone_id, code) pour créer/mettre à jour
    les géocaches. Emet un flux JSON par lignes (progress streaming) compatible
    avec le frontend.
    """
    try:
        uploaded_file = request.files.get('gpxFile')
        zone_id_raw = request.form.get('zone_id')
        update_existing = request.form.get('updateExisting') == 'on'

        if not uploaded_file:
            return jsonify({'error': 'Aucun fichier sélectionné'}), 400
        if not zone_id_raw:
            return jsonify({'error': 'ID de zone manquant'}), 400

        try:
            zone_id = int(zone_id_raw)
        except ValueError:
            return jsonify({'error': 'ID de zone invalide'}), 400

        importer = GeocacheImporter()

        # Lire le fichier entier AVANT le streaming pour éviter les fermetures
        _filename = (uploaded_file.filename or '').lower()
        _file_bytes = uploaded_file.read()

        def generate():
            try:
                yield json.dumps({'message': 'Analyse du fichier...', 'progress': 0}) + '\n'

                # full_caches: données Groundspeak complètes (import sans réseau)
                # scrape_codes: codes GC sans données (GPX générique) -> scraping
                # waypoints_by_code: waypoints additionnels (fichier -wpts.gpx),
                #   accumulés puis rattachés à leur cache parente.
                full_by_code: dict[str, object] = {}
                scrape_codes: list[str] = []
                waypoints_by_code: dict[str, list] = {}

                def ingest(data: bytes) -> tuple[int, int]:
                    caches, codes, wpts = parse_gpx_caches(data)
                    for sc in caches:
                        full_by_code.setdefault(sc.gc_code, sc)
                    for parent, wl in wpts.items():
                        waypoints_by_code.setdefault(parent, []).extend(wl)
                    for code in codes:
                        if code not in full_by_code and code not in scrape_codes:
                            scrape_codes.append(code)
                    return len(caches), len(codes)

                if _filename.endswith('.zip'):
                    with zipfile.ZipFile(io.BytesIO(_file_bytes), 'r') as zf:
                        members = [m for m in zf.namelist() if m.lower().endswith('.gpx')]
                        if not members:
                            yield json.dumps({'error': True, 'message': 'Aucun fichier GPX dans l\'archive ZIP'}) + '\n'
                            return
                        yield json.dumps({'message': f'{len(members)} fichier(s) GPX détecté(s) dans le ZIP', 'progress': 5}) + '\n'
                        for m in members:
                            n_full, n_codes = ingest(zf.read(m))
                            yield json.dumps({'message': f'Lecture {m}: {n_full} cache(s) complète(s), {n_codes} code(s)', 'progress': 5}) + '\n'
                else:
                    n_full, n_codes = ingest(_file_bytes)
                    yield json.dumps({'message': f'{n_full} cache(s) complète(s), {n_codes} code(s) sans données', 'progress': 5}) + '\n'

                # Rattacher les waypoints additionnels à leur cache parente.
                n_wpts = _attach_waypoints(full_by_code, waypoints_by_code)
                if n_wpts:
                    yield json.dumps({'message': f'{n_wpts} waypoint(s) additionnel(s) rattaché(s)', 'progress': 6}) + '\n'

                # Les codes déjà couverts par des données complètes ne sont pas scrapés.
                scrape_codes = [c for c in scrape_codes if c not in full_by_code]
                total = len(full_by_code) + len(scrape_codes)
                if total == 0:
                    yield json.dumps({'error': True, 'message': 'Aucun code GC détecté dans le fichier'}) + '\n'
                    return

                if full_by_code:
                    yield json.dumps({
                        'message': f'{len(full_by_code)} cache(s) importée(s) depuis le GPX (sans téléchargement)'
                                   + (f', {len(scrape_codes)} à télécharger' if scrape_codes else ''),
                        'progress': 8,
                    }) + '\n'
                yield json.dumps({'message': f'Import de {total} géocache(s)...', 'progress': 10}) + '\n'

                counts = _new_import_counts()
                idx = 0

                # 1) Import rapide des caches complètes (pas de réseau), par lots
                for result in importer.import_scraped_bulk(
                    zone_id, list(full_by_code.values()), update_existing=update_existing
                ):
                    idx += 1
                    err_item = None
                    if result['error']:
                        counts['errors'] += 1
                        msg = f"Erreur {result['gc_code']}: {result['error']}"
                        err_item = msg
                    else:
                        counts[result['outcome']] += 1
                        msg = f"{_import_item_label(result['outcome'])}: {result['gc_code']} ({idx}/{total})"
                    pct = 10 + int(idx / total * 90)
                    yield _progress_line(msg, pct, counts=counts, error_item=err_item)

                # 2) Repli scraping pour les GPX génériques sans données Groundspeak
                for code in scrape_codes:
                    idx += 1
                    err_item = None
                    try:
                        _, outcome = importer.import_by_code(
                            zone_id, code, return_outcome=True, update_existing=update_existing
                        )
                        counts[outcome] += 1
                        msg = f'{_import_item_label(outcome)} (téléchargée): {code} ({idx}/{total})'
                    except Exception as e:
                        counts['errors'] += 1
                        msg = f'Erreur {code}: {e}'
                        err_item = msg
                    pct = 10 + int(idx / total * 90)
                    yield _progress_line(msg, pct, counts=counts, error_item=err_item)

                yield json.dumps({
                    'progress': 100,
                    'message': _bulk_import_summary(counts),
                    'final_summary': True,
                    'stats': _import_stats(counts, total),
                }) + '\n'
            except Exception as e:
                logger.error(f"Erreur import GPX: {e}", exc_info=True)
                yield json.dumps({'error': True, 'message': f'Erreur: {str(e)}'}) + '\n'

        return Response(stream_with_context(generate()), content_type='application/json')

    except Exception as e:
        logger.error(f"Erreur lors de l'import GPX: {e}")
        raise


@bp.get('/api/geocaches/user-bookmark-lists')
def get_user_bookmark_lists():
    """Récupère les listes de favoris de l'utilisateur."""
    try:
        importer = GeocacheImporter()
        bookmark_importer = BookmarkListImporter(session=importer.scraper.session)
        
        lists = bookmark_importer.get_user_bookmark_lists()
        
        return jsonify({'lists': lists}), 200
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des listes de favoris: {e}")
        raise


@bp.get('/api/geocaches/user-pocket-queries')
def get_user_pocket_queries():
    """Récupère les Pocket Queries de l'utilisateur."""
    try:
        importer = GeocacheImporter()
        pq_importer = PocketQueryImporter(session=importer.scraper.session)
        
        queries = pq_importer.get_user_pocket_queries()
        
        return jsonify({'queries': queries}), 200
    except Exception as e:
        logger.error(f"Erreur lors de la récupération des Pocket Queries: {e}")
        raise


@bp.post('/api/geocaches/import-bookmark-list')
def import_bookmark_list():
    """Importe des géocaches depuis une liste de favoris (Bookmark List).
    
    Extrait les codes GC de la liste et les importe un par un.
    Emet un flux JSON par lignes (progress streaming) compatible avec le frontend.
    """
    try:
        data = request.get_json(silent=True) or {}
        bookmark_code = data.get('bookmark_code', '').strip()
        zone_id_raw = data.get('zone_id')
        update_existing = bool(data.get('update_existing'))

        if not bookmark_code:
            return jsonify({'error': 'Code de liste de favoris manquant'}), 400
        if not zone_id_raw:
            return jsonify({'error': 'ID de zone manquant'}), 400
        
        try:
            zone_id = int(zone_id_raw)
        except ValueError:
            return jsonify({'error': 'ID de zone invalide'}), 400
        
        importer = GeocacheImporter()
        bookmark_importer = BookmarkListImporter(session=importer.scraper.session)
        
        def generate():
            try:
                yield json.dumps({'message': f'Récupération de la liste {bookmark_code}...', 'progress': 0}) + '\n'

                # Get list info
                try:
                    list_info = bookmark_importer.get_list_info(bookmark_code)
                    yield json.dumps({'message': f'Liste: {list_info.get("name", bookmark_code)}', 'progress': 5}) + '\n'
                except Exception as e:
                    logger.warning(f"Could not get list info: {e}")

                # full_by_code: données Groundspeak complètes (import sans réseau)
                # scrape_codes: codes GC restants -> scraping page par page (throttlé)
                full_by_code: dict[str, object] = {}
                scrape_codes: list[str] = []
                waypoints_by_code: dict[str, list] = {}

                def ingest(data: bytes) -> None:
                    caches, codes, wpts = parse_gpx_caches(data)
                    for sc in caches:
                        full_by_code.setdefault(sc.gc_code, sc)
                    for parent, wl in wpts.items():
                        waypoints_by_code.setdefault(parent, []).extend(wl)
                    for c in codes:
                        if c not in full_by_code and c not in scrape_codes:
                            scrape_codes.append(c)

                # 0) Tentative de téléchargement GPX complet (Premium) : 1 requête
                # au lieu d'un scrape par cache. Échoue en silence -> repli scraping.
                gpx_bytes = None
                try:
                    gpx_bytes = bookmark_importer.download_list_gpx(bookmark_code)
                except Exception as e:
                    logger.debug(f"List GPX download error: {e}")

                if gpx_bytes:
                    yield json.dumps({'message': 'Liste téléchargée en GPX, analyse...', 'progress': 8}) + '\n'
                    try:
                        if gpx_bytes[:2] == b'PK':
                            with zipfile.ZipFile(io.BytesIO(gpx_bytes), 'r') as zf:
                                for m in [x for x in zf.namelist() if x.lower().endswith('.gpx')]:
                                    ingest(zf.read(m))
                        else:
                            ingest(gpx_bytes)
                        _attach_waypoints(full_by_code, waypoints_by_code)
                    except Exception as e:
                        logger.warning(f"Failed to parse list GPX, falling back to scraping: {e}")
                        full_by_code.clear()
                        scrape_codes.clear()
                        waypoints_by_code.clear()

                # 1) Repli : extraction des codes GC + scraping (si pas de données GPX)
                if not full_by_code:
                    try:
                        gc_codes = bookmark_importer.get_geocaches_from_list(bookmark_code)
                    except LookupError as e:
                        error_msg = str(e)
                        if 'not_found' in error_msg:
                            yield json.dumps({'error': True, 'message': 'Liste de favoris introuvable'}) + '\n'
                        elif 'private' in error_msg:
                            yield json.dumps({'error': True, 'message': 'Liste de favoris privée ou authentification requise'}) + '\n'
                        elif 'no_geocaches' in error_msg:
                            yield json.dumps({'error': True, 'message': 'Aucune géocache trouvée dans cette liste'}) + '\n'
                        else:
                            yield json.dumps({'error': True, 'message': f'Erreur: {error_msg}'}) + '\n'
                        return
                    except Exception as e:
                        yield json.dumps({'error': True, 'message': f'Erreur lors de la récupération de la liste: {str(e)}'}) + '\n'
                        return
                    scrape_codes = [c for c in gc_codes if c not in full_by_code]

                scrape_codes = [c for c in scrape_codes if c not in full_by_code]
                total = len(full_by_code) + len(scrape_codes)
                if total == 0:
                    yield json.dumps({'error': True, 'message': 'Aucune géocache trouvée dans cette liste'}) + '\n'
                    return

                if full_by_code:
                    yield json.dumps({
                        'message': f'{len(full_by_code)} cache(s) importée(s) depuis le GPX (sans téléchargement page par page)'
                                   + (f', {len(scrape_codes)} à télécharger' if scrape_codes else ''),
                        'progress': 9,
                    }) + '\n'
                yield json.dumps({'message': f'{total} géocache(s) à importer...', 'progress': 10}) + '\n'

                counts = _new_import_counts()
                idx = 0

                # 2) Import rapide (par lots, sans réseau) des caches complètes
                for result in importer.import_scraped_bulk(
                    zone_id, list(full_by_code.values()), update_existing=update_existing
                ):
                    idx += 1
                    err_item = None
                    if result['error']:
                        counts['errors'] += 1
                        msg = f"Erreur {result['gc_code']}: {result['error']}"
                        err_item = msg
                    else:
                        counts[result['outcome']] += 1
                        msg = f"{_import_item_label(result['outcome'])}: {result['gc_code']} ({idx}/{total})"
                    pct = 10 + int(idx / total * 90)
                    yield _progress_line(msg, pct, counts=counts, error_item=err_item)

                # 3) Scraping des codes restants (throttlé pour ménager Geocaching.com)
                for code in scrape_codes:
                    idx += 1
                    err_item = None
                    try:
                        _, outcome = importer.import_by_code(
                            zone_id, code, return_outcome=True, update_existing=update_existing
                        )
                        counts[outcome] += 1
                        msg = f'{_import_item_label(outcome)} (téléchargée): {code} ({idx}/{total})'
                    except Exception as e:
                        counts['errors'] += 1
                        msg = f'Erreur {code}: {e}'
                        err_item = msg
                    pct = 10 + int(idx / total * 90)
                    yield _progress_line(msg, pct, counts=counts, error_item=err_item)

                yield json.dumps({
                    'progress': 100,
                    'message': _bulk_import_summary(counts),
                    'final_summary': True,
                    'stats': _import_stats(counts, total),
                }) + '\n'

            except Exception as e:
                logger.error(f"Erreur import bookmark list: {e}", exc_info=True)
                yield json.dumps({'error': True, 'message': f'Erreur: {str(e)}'}) + '\n'
        
        return Response(stream_with_context(generate()), content_type='application/json')
    
    except Exception as e:
        logger.error(f"Erreur lors de l'import de la liste de favoris: {e}")
        raise


@bp.post('/api/geocaches/import-pocket-query')
def import_pocket_query():
    """Importe des géocaches depuis une Pocket Query.
    
    Télécharge le fichier GPX/ZIP de la Pocket Query et l'importe.
    Emet un flux JSON par lignes (progress streaming) compatible avec le frontend.
    """
    try:
        data = request.get_json(silent=True) or {}
        pq_code = data.get('pq_code', '').strip()
        zone_id_raw = data.get('zone_id')
        update_existing = bool(data.get('update_existing'))

        if not pq_code:
            return jsonify({'error': 'Code de Pocket Query manquant'}), 400
        if not zone_id_raw:
            return jsonify({'error': 'ID de zone manquant'}), 400
        
        try:
            zone_id = int(zone_id_raw)
        except ValueError:
            return jsonify({'error': 'ID de zone invalide'}), 400
        
        importer = GeocacheImporter()
        pq_importer = PocketQueryImporter(session=importer.scraper.session)

        def generate():
            try:
                yield json.dumps({'message': f'Téléchargement de la Pocket Query {pq_code}...', 'progress': 0}) + '\n'

                # Download the pocket query : le générateur émet des messages de
                # progression au fil des tentatives, puis les octets téléchargés.
                file_bytes = None
                try:
                    for item in pq_importer.iter_download_pocket_query_gpx(pq_code):
                        if isinstance(item, (bytes, bytearray)):
                            file_bytes = bytes(item)
                        else:
                            yield json.dumps({'message': item, 'progress': 3}) + '\n'
                except LookupError as e:
                    error_msg = str(e)
                    if 'not_found' in error_msg:
                        yield json.dumps({'error': True, 'message': 'Pocket Query introuvable'}) + '\n'
                    elif 'premium' in error_msg:
                        yield json.dumps({'error': True, 'message': 'Pocket Query nécessite un compte Premium ou une authentification'}) + '\n'
                    else:
                        yield json.dumps({'error': True, 'message': f'Erreur: {error_msg}'}) + '\n'
                    return
                except Exception as e:
                    yield json.dumps({'error': True, 'message': f'Erreur lors du téléchargement: {str(e)}'}) + '\n'
                    return

                if not file_bytes:
                    yield json.dumps({'error': True, 'message': 'Téléchargement de la Pocket Query échoué'}) + '\n'
                    return
                yield json.dumps({'message': f'Fichier téléchargé ({len(file_bytes)} octets)', 'progress': 5}) + '\n'

                # Parse full Groundspeak data (une Pocket Query contient toutes les
                # données : on importe sans re-télécharger chaque page cache).
                yield json.dumps({'message': 'Analyse du fichier...', 'progress': 10}) + '\n'

                full_by_code: dict[str, object] = {}
                scrape_codes: list[str] = []
                waypoints_by_code: dict[str, list] = {}

                def ingest(data: bytes) -> None:
                    caches, codes, wpts = parse_gpx_caches(data)
                    for sc in caches:
                        full_by_code.setdefault(sc.gc_code, sc)
                    for parent, wl in wpts.items():
                        waypoints_by_code.setdefault(parent, []).extend(wl)
                    for code in codes:
                        if code not in full_by_code and code not in scrape_codes:
                            scrape_codes.append(code)

                if file_bytes[:2] == b'PK':
                    try:
                        with zipfile.ZipFile(io.BytesIO(file_bytes), 'r') as zf:
                            members = [m for m in zf.namelist() if m.lower().endswith('.gpx')]
                            if not members:
                                yield json.dumps({'error': True, 'message': 'Aucun fichier GPX dans l\'archive ZIP'}) + '\n'
                                return
                            yield json.dumps({'message': f'{len(members)} fichier(s) GPX détecté(s)', 'progress': 15}) + '\n'
                            for m in members:
                                ingest(zf.read(m))
                    except Exception as e:
                        yield json.dumps({'error': True, 'message': f'Erreur lors de la lecture du ZIP: {str(e)}'}) + '\n'
                        return
                else:
                    ingest(file_bytes)

                # Rattacher les waypoints additionnels (fichier -wpts.gpx du ZIP).
                n_wpts = _attach_waypoints(full_by_code, waypoints_by_code)

                scrape_codes = [c for c in scrape_codes if c not in full_by_code]
                total = len(full_by_code) + len(scrape_codes)

                if total == 0:
                    yield json.dumps({'error': True, 'message': 'Aucun code GC détecté dans le fichier'}) + '\n'
                    return

                yield json.dumps({
                    'message': f'{total} géocache(s) trouvée(s)'
                               + (f', {n_wpts} waypoint(s) additionnel(s)' if n_wpts else ''),
                    'progress': 20,
                }) + '\n'

                counts = _new_import_counts()
                idx = 0

                # 1) Import rapide des caches complètes (pas de réseau), par lots
                for result in importer.import_scraped_bulk(
                    zone_id, list(full_by_code.values()), update_existing=update_existing
                ):
                    idx += 1
                    err_item = None
                    if result['error']:
                        counts['errors'] += 1
                        msg = f"Erreur {result['gc_code']}: {result['error']}"
                        err_item = msg
                    else:
                        counts[result['outcome']] += 1
                        msg = f"{_import_item_label(result['outcome'])}: {result['gc_code']} ({idx}/{total})"
                    pct = 20 + int(idx / total * 80)
                    yield _progress_line(msg, pct, counts=counts, error_item=err_item)

                # 2) Repli scraping pour les entrées sans données Groundspeak
                for code in scrape_codes:
                    idx += 1
                    err_item = None
                    try:
                        _, outcome = importer.import_by_code(
                            zone_id, code, return_outcome=True, update_existing=update_existing
                        )
                        counts[outcome] += 1
                        msg = f'{_import_item_label(outcome)} (téléchargée): {code} ({idx}/{total})'
                    except Exception as e:
                        counts['errors'] += 1
                        msg = f'Erreur {code}: {e}'
                        err_item = msg
                    pct = 20 + int(idx / total * 80)
                    yield _progress_line(msg, pct, counts=counts, error_item=err_item)

                yield json.dumps({
                    'progress': 100,
                    'message': _bulk_import_summary(counts),
                    'final_summary': True,
                    'stats': _import_stats(counts, total),
                }) + '\n'

            except Exception as e:
                logger.error(f"Erreur import pocket query: {e}", exc_info=True)
                yield json.dumps({'error': True, 'message': f'Erreur: {str(e)}'}) + '\n'
        
        return Response(stream_with_context(generate()), content_type='application/json')
    
    except Exception as e:
        logger.error(f"Erreur lors de l'import de la Pocket Query: {e}")
        raise


# ============================================================================
# ENDPOINTS CRUD POUR LES WAYPOINTS
# ============================================================================

def _parse_waypoint_position(raw: str | None) -> tuple[float | None, float | None]:
    """Parse strict d'un gc_coords de waypoint vers (latitude, longitude).

    Accepte le format sexagésimal « N 48° 51.123' E 002° 21.456' » (O = Ouest)
    et le format décimal « 48.852, 2.357 ». Un raw de formule, incomplet ou
    invalide renvoie (None, None) — jamais d'exception ni de parse partiel.
    """
    if not raw or not isinstance(raw, str):
        return None, None
    text = raw.strip()
    if not text:
        return None, None

    dmm = re.fullmatch(
        r"([NS])\s*([0-9]{1,2})\s*°\s*([0-9]{1,2}(?:[.,][0-9]+)?)\s*['′]?\s*,?\s*"
        r"([EWO])\s*([0-9]{1,3})\s*°\s*([0-9]{1,2}(?:[.,][0-9]+)?)\s*['′]?",
        text,
        re.IGNORECASE,
    )
    if dmm:
        ns, lat_deg, lat_min, ewo, lon_deg, lon_min = dmm.groups()
        lat_minutes = float(lat_min.replace(',', '.'))
        lon_minutes = float(lon_min.replace(',', '.'))
        lat = float(lat_deg) + lat_minutes / 60.0
        lon = float(lon_deg) + lon_minutes / 60.0
        if lat_minutes >= 60 or lon_minutes >= 60 or lat > 90 or lon > 180:
            return None, None
        if ns.upper() == 'S':
            lat = -lat
        if ewo.upper() in ('W', 'O'):
            lon = -lon
        return lat, lon

    dec = re.fullmatch(
        r'([+-]?[0-9]{1,3}(?:\.[0-9]+)?)\s*[,; ]\s*([+-]?[0-9]{1,3}(?:\.[0-9]+)?)',
        text,
    )
    if dec:
        lat, lon = float(dec.group(1)), float(dec.group(2))
        if abs(lat) > 90 or abs(lon) > 180:
            return None, None
        return lat, lon

    return None, None


@bp.post('/api/geocaches/<int:geocache_id>/waypoints')
def create_waypoint(geocache_id: int):
    """Crée un nouveau waypoint pour une géocache."""
    try:
        from ..geocaches.models import GeocacheWaypoint
        
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404
        
        data = request.get_json()
        
        # 🔍 LOG DÉTAILLÉ : Données reçues
        logger.info(f"[CREATE WAYPOINT] Geocache {geocache_id}")
        logger.info(f"[CREATE WAYPOINT] Données reçues: {data}")
        logger.info(f"[CREATE WAYPOINT] gc_coords reçu: {data.get('gc_coords')}")
        
        # ✅ PARSER les coordonnées GC pour calculer lat/lon (raw conservé tel quel)
        gc_coords = data.get('gc_coords')
        if gc_coords is not None and not isinstance(gc_coords, str):
            return jsonify({'error': 'gc_coords doit être une chaîne'}), 400
        latitude, longitude = _parse_waypoint_position(gc_coords)
        if gc_coords and latitude is None:
            logger.warning(f"[CREATE WAYPOINT] ⚠️ Impossible de parser: {gc_coords}")
        
        waypoint = GeocacheWaypoint(
            geocache_id=geocache_id,
            prefix=data.get('prefix'),
            lookup=data.get('lookup'),
            name=data.get('name'),
            type=data.get('type'),
            latitude=latitude,  # ✅ Coordonnées parsées par le backend
            longitude=longitude,  # ✅ Coordonnées parsées par le backend
            gc_coords=gc_coords,
            note=data.get('note'),
            note_override=(data.get('note_override') if data.get('note_override') is not None else data.get('note'))
        )
        
        # 🔍 LOG DÉTAILLÉ : Avant commit
        logger.info(f"[CREATE WAYPOINT] Avant commit - waypoint.gc_coords: {waypoint.gc_coords}")
        logger.info(f"[CREATE WAYPOINT] Avant commit - waypoint.latitude: {waypoint.latitude}")
        logger.info(f"[CREATE WAYPOINT] Avant commit - waypoint.longitude: {waypoint.longitude}")
        
        db.session.add(waypoint)
        db.session.commit()
        
        # 🔍 LOG DÉTAILLÉ : Après commit
        logger.info(f"[CREATE WAYPOINT] Après commit - ID: {waypoint.id}")
        logger.info(f"[CREATE WAYPOINT] Après commit - waypoint.gc_coords: {waypoint.gc_coords}")
        logger.info(f"[CREATE WAYPOINT] Après commit - waypoint.latitude: {waypoint.latitude}")
        logger.info(f"[CREATE WAYPOINT] Après commit - waypoint.longitude: {waypoint.longitude}")

        if (geocache.solved or 'not_solved') in ('in_progress', 'solved') or geocache.is_corrected:
            ArchiveService.sync_from_geocache(geocache)

        return jsonify(waypoint.to_dict()), 201
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error creating waypoint: {e}", exc_info=True)
        raise


@bp.put('/api/geocaches/<int:geocache_id>/waypoints/<int:waypoint_id>')
def update_waypoint(geocache_id: int, waypoint_id: int):
    """Met à jour un waypoint existant."""
    try:
        from ..geocaches.models import GeocacheWaypoint
        
        waypoint = GeocacheWaypoint.query.filter_by(
            id=waypoint_id,
            geocache_id=geocache_id
        ).first()
        
        if not waypoint:
            return jsonify({'error': 'Waypoint not found'}), 404
        
        data = request.get_json()
        
        # 🔍 LOG DÉTAILLÉ : Données reçues
        logger.info(f"[UPDATE WAYPOINT] Waypoint {waypoint_id} - Geocache {geocache_id}")
        logger.info(f"[UPDATE WAYPOINT] Données reçues: {data}")
        logger.info(f"[UPDATE WAYPOINT] gc_coords reçu: {data.get('gc_coords')}")
        
        # 🔍 LOG DÉTAILLÉ : Avant modification
        logger.info(f"[UPDATE WAYPOINT] Avant - waypoint.gc_coords: {waypoint.gc_coords}")
        logger.info(f"[UPDATE WAYPOINT] Avant - waypoint.latitude: {waypoint.latitude}")
        logger.info(f"[UPDATE WAYPOINT] Avant - waypoint.longitude: {waypoint.longitude}")
        
        # Rejet de type avant toute mutation.
        if 'gc_coords' in data and data['gc_coords'] is not None and not isinstance(data['gc_coords'], str):
            return jsonify({'error': 'gc_coords doit être une chaîne'}), 400

        waypoint.prefix = data.get('prefix', waypoint.prefix)
        waypoint.lookup = data.get('lookup', waypoint.lookup)
        waypoint.name = data.get('name', waypoint.name)
        waypoint.type = data.get('type', waypoint.type)
        note_override = data.get('note_override')
        if note_override is None and 'note' in data:
            note_override = data.get('note')
        if note_override is not None:
            waypoint.note_override = str(note_override)
            waypoint.note_override_updated_at = datetime.now(timezone.utc)
        
        # ✅ Si gc_coords change (incl. passage à une formule ou effacement),
        # stocker le raw tel quel ET recalculer la paire — y compris vers NULL.
        if 'gc_coords' in data and data['gc_coords'] != waypoint.gc_coords:
            new_gc_coords = data['gc_coords']
            lat, lon = _parse_waypoint_position(new_gc_coords)
            waypoint.latitude = lat
            waypoint.longitude = lon
            waypoint.gc_coords = new_gc_coords
            if new_gc_coords and lat is None:
                logger.warning(f"[UPDATE WAYPOINT] ⚠️ Impossible de parser: {new_gc_coords}")
            elif lat is not None:
                logger.info(f"[UPDATE WAYPOINT] ✅ Coordonnées parsées: {new_gc_coords} → lat={lat}, lon={lon}")
        
        # 🔍 LOG DÉTAILLÉ : Après modification, avant commit
        logger.info(f"[UPDATE WAYPOINT] Après modif - waypoint.gc_coords: {waypoint.gc_coords}")
        logger.info(f"[UPDATE WAYPOINT] Après modif - waypoint.latitude: {waypoint.latitude}")
        logger.info(f"[UPDATE WAYPOINT] Après modif - waypoint.longitude: {waypoint.longitude}")
        
        db.session.commit()
        
        # 🔍 LOG DÉTAILLÉ : Après commit
        logger.info(f"[UPDATE WAYPOINT] Après commit - waypoint.gc_coords: {waypoint.gc_coords}")
        logger.info(f"[UPDATE WAYPOINT] Après commit - waypoint.latitude: {waypoint.latitude}")
        logger.info(f"[UPDATE WAYPOINT] Après commit - waypoint.longitude: {waypoint.longitude}")

        geocache_for_archive = db.session.get(Geocache, geocache_id)
        if geocache_for_archive and (geocache_for_archive.solved or 'not_solved') in ('in_progress', 'solved'):
            ArchiveService.sync_from_geocache(geocache_for_archive)

        return jsonify(waypoint.to_dict())
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Erreur lors de la mise à jour du waypoint: {str(e)}")
        raise


@bp.put('/api/geocaches/<int:geocache_id>/translated-content')
def update_translated_content(geocache_id: int):
    try:
        from ..geocaches.models import GeocacheWaypoint

        data = request.get_json() or {}

        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404

        any_update = False

        # Cet endpoint ne sert qu'a enregistrer une traduction: une valeur vide ne peut venir
        # que d'une reponse IA vide ou tronquee, et ecraserait un override existant.
        def _translated_value(key):
            value = data.get(key)
            if value is None:
                return None
            value = str(value)
            return value if value.strip() else None

        override_raw = _translated_value('description_override_raw')
        override_html = _translated_value('description_override_html')
        if override_raw is not None or override_html is not None:
            if override_raw is not None:
                geocache.description_override_raw = override_raw
            if override_html is not None:
                geocache.description_override_html = override_html
            geocache.description_override_updated_at = datetime.now(timezone.utc)
            geocache.description_override_source = 'translation'
            any_update = True

        hints_decoded_override = _translated_value('hints_decoded_override')
        if hints_decoded_override is not None:
            geocache.hints_decoded_override = hints_decoded_override
            geocache.hints_decoded_override_updated_at = datetime.now(timezone.utc)
            geocache.hints_decoded_override_source = 'translation'
            any_update = True

        waypoints = data.get('waypoints')
        if isinstance(waypoints, list):
            for item in waypoints:
                if not isinstance(item, dict):
                    continue
                waypoint_id = item.get('id')
                note_override = item.get('note_override')
                if waypoint_id is None or note_override is None or not str(note_override).strip():
                    continue

                waypoint = GeocacheWaypoint.query.filter_by(id=int(waypoint_id), geocache_id=geocache_id).first()
                if not waypoint:
                    continue

                waypoint.note_override = str(note_override)
                waypoint.note_override_updated_at = datetime.now(timezone.utc)
                waypoint.note_override_source = 'translation'
                any_update = True

        if not any_update:
            return jsonify({'error': 'No updates provided'}), 400

        db.session.commit()
        return jsonify({'success': True, 'geocache': geocache.to_dict()})

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error updating translated content: {e}", exc_info=True)
        raise


@bp.post('/api/geocaches/<int:geocache_id>/set-corrected-coords/<int:waypoint_id>')
def set_corrected_coords_from_waypoint(geocache_id: int, waypoint_id: int):
    """Définit les coordonnées d'un waypoint comme coordonnées corrigées de la géocache."""
    try:
        from ..geocaches.models import Geocache, GeocacheWaypoint
        
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404
        
        waypoint = GeocacheWaypoint.query.filter_by(
            id=waypoint_id,
            geocache_id=geocache_id
        ).first()
        
        if not waypoint:
            return jsonify({'error': 'Waypoint not found'}), 404
        
        if not waypoint.gc_coords:
            return jsonify({'error': 'Waypoint has no gc_coords'}), 400

        # Re-parse le raw : une formule non résolue rejette même si des valeurs
        # numériques obsolètes traînent encore en base.
        parsed_lat, parsed_lon = _parse_waypoint_position(waypoint.gc_coords)
        if parsed_lat is None or parsed_lon is None:
            return jsonify({'error': 'Waypoint has no resolvable coordinates'}), 400
        
        logger.info(f"[SET CORRECTED COORDS] Geocache {geocache_id} - Waypoint {waypoint_id}")
        logger.info(f"[SET CORRECTED COORDS] Anciennes coords: {geocache.coordinates_raw} (lat={geocache.latitude}, lon={geocache.longitude})")
        logger.info(f"[SET CORRECTED COORDS] Nouvelles coords: {waypoint.gc_coords} (lat={waypoint.latitude}, lon={waypoint.longitude})")
        
        # Sauvegarder les coordonnées originales si ce n'est pas déjà fait
        if not geocache.is_corrected:
            geocache.original_latitude = geocache.latitude
            geocache.original_longitude = geocache.longitude
            geocache.original_coordinates_raw = geocache.coordinates_raw
            logger.info(f"[SET CORRECTED COORDS] Sauvegarde des coordonnées originales: {geocache.original_coordinates_raw}")
        
        # Mettre à jour avec les coordonnées du waypoint (format raw + décimales
        # re-parsées — les valeurs stockées peuvent être obsolètes)
        geocache.coordinates_raw = waypoint.gc_coords
        geocache.latitude = parsed_lat
        geocache.longitude = parsed_lon
        geocache.is_corrected = True
        
        db.session.commit()
        
        logger.info("[SET CORRECTED COORDS] Coordonnées corrigées mises à jour")

        response = {
            'success': True,
            'geocache': geocache.to_dict()
        }
        auto_push = maybe_auto_push(geocache, 'correction')
        if auto_push is not None:
            response['auto_push'] = auto_push
        return jsonify(response)
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Erreur lors de la mise à jour des coordonnées corrigées: {str(e)}")
        raise


@bp.delete('/api/geocaches/<int:geocache_id>/waypoints/<int:waypoint_id>')
def delete_waypoint(geocache_id: int, waypoint_id: int):
    """Supprime un waypoint."""
    try:
        from ..geocaches.models import GeocacheWaypoint
        
        waypoint = GeocacheWaypoint.query.filter_by(
            id=waypoint_id,
            geocache_id=geocache_id
        ).first()
        
        if not waypoint:
            return jsonify({'error': 'Waypoint not found'}), 404
        
        db.session.delete(waypoint)
        db.session.commit()
        
        logger.info(f"Deleted waypoint {waypoint_id} for geocache {geocache_id}")
        return jsonify({'success': True}), 200
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error deleting waypoint: {e}", exc_info=True)
        raise


@bp.put('/api/geocaches/<int:geocache_id>/coordinates')
def update_coordinates(geocache_id: int):
    """
    Met à jour les coordonnées d'une géocache.
    Permet de corriger les coordonnées en conservant les originales.
    """
    try:
        data = request.get_json()
        coordinates_raw = data.get('coordinates_raw')
        
        if not coordinates_raw:
            return jsonify({'error': 'coordinates_raw required'}), 400
        
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404
        
        # Parse les coordonnées pour calculer lat/lon
        def parse_gc_coordinates(coords_text: str):
            try:
                # Nettoyer les apostrophes qui peuvent rester
                coords_text = coords_text.replace("'", "").replace("'", "").replace("ʼ", "").replace("′", "")
                logger.info(f"Parsing coordinates: '{coords_text}'")
                parts = coords_text.split()
                logger.info(f"Parts: {parts}")
                if len(parts) < 6:
                    logger.warning(f"Not enough parts: {len(parts)}")
                    return None, None
                lat_dir = parts[0].upper()
                lat_deg = float(parts[1].replace('°', ''))
                lat_min = float(parts[2])
                lat = lat_deg + (lat_min / 60.0)
                if lat_dir == 'S':
                    lat = -lat
                lon_dir = parts[3].upper()
                lon_deg = float(parts[4].replace('°', ''))
                lon_min = float(parts[5])
                lon = lon_deg + (lon_min / 60.0)
                if lon_dir == 'W':
                    lon = -lon
                return lat, lon
            except Exception:
                return None, None
        
        lat, lon = parse_gc_coordinates(coordinates_raw)
        if lat is None or lon is None:
            return jsonify({'error': 'Invalid coordinates format'}), 400
        
        # Mettre à jour les coordonnées
        geocache.coordinates_raw = coordinates_raw
        geocache.latitude = lat
        geocache.longitude = lon
        geocache.is_corrected = True
        
        db.session.commit()

        ArchiveService.sync_from_geocache(geocache)

        logger.info(f"Updated coordinates for geocache {geocache_id}")
        response = {'success': True, 'geocache': geocache.to_dict()}
        auto_push = maybe_auto_push(geocache, 'correction')
        if auto_push is not None:
            response['auto_push'] = auto_push
        return jsonify(response)
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error updating coordinates: {e}", exc_info=True)
        raise


@bp.put('/api/geocaches/<int:geocache_id>/description')
def update_description(geocache_id: int):
    try:
        data = request.get_json() or {}
        override_raw = data.get('description_override_raw')
        override_html = data.get('description_override_html')

        if override_raw is None and override_html is None:
            return jsonify({'error': 'description_override_raw or description_override_html required'}), 400

        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404

        # Store raw text as the primary edited variant.
        if override_raw is not None:
            geocache.description_override_raw = str(override_raw)

        # HTML is optional (frontend can send it, or keep it unset).
        if override_html is not None:
            geocache.description_override_html = str(override_html)

        geocache.description_override_updated_at = datetime.now(timezone.utc)
        geocache.description_override_source = 'manual'

        db.session.commit()

        logger.info(f"Updated description override for geocache {geocache_id}")
        return jsonify({'success': True, 'geocache': geocache.to_dict()})

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error updating description override: {e}", exc_info=True)
        raise


@bp.post('/api/geocaches/<int:geocache_id>/reset-coordinates')
def reset_coordinates(geocache_id: int):
    """
    Réinitialise les coordonnées aux valeurs originales.
    """
    try:
        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404
        
        # Restaurer les coordonnées originales
        if geocache.original_coordinates_raw:
            geocache.coordinates_raw = geocache.original_coordinates_raw
        if geocache.original_latitude is not None:
            geocache.latitude = geocache.original_latitude
        if geocache.original_longitude is not None:
            geocache.longitude = geocache.original_longitude
        geocache.is_corrected = False
        
        db.session.commit()

        ArchiveService.sync_from_geocache(geocache)
        
        logger.info(f"Reset coordinates for geocache {geocache_id}")
        return jsonify({'success': True, 'geocache': geocache.to_dict()})
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error resetting coordinates: {e}", exc_info=True)
        raise


@bp.post('/api/geocaches/<int:geocache_id>/reset-description')
def reset_description(geocache_id: int):
    try:
        from ..geocaches.models import GeocacheWaypoint

        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404

        # Reset de la description modifiee/traduite.
        geocache.description_override_raw = None
        geocache.description_override_html = None
        geocache.description_override_updated_at = None
        geocache.description_override_source = None

        # Reset des indices traduits (symetrique avec « Tout traduire » : sans cela, un
        # hints_decoded_override restait impossible a annuler depuis l'UI).
        geocache.hints_decoded_override = None
        geocache.hints_decoded_override_updated_at = None
        geocache.hints_decoded_override_source = None

        # Reset des notes de waypoints traduites.
        waypoints = GeocacheWaypoint.query.filter_by(geocache_id=geocache_id).all()
        for waypoint in waypoints:
            waypoint.note_override = None
            waypoint.note_override_updated_at = None
            waypoint.note_override_source = None

        db.session.commit()

        logger.info(f"Reset description/hints/waypoints overrides for geocache {geocache_id}")
        return jsonify({'success': True, 'geocache': geocache.to_dict()})

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error resetting description override: {e}", exc_info=True)
        raise


@bp.post('/api/geocaches/pending-pushes/retry')
def retry_pending_coordinate_pushes():
    """Retente les envois automatiques de coordonnées corrigées en échec.

    Appelé par le frontend au démarrage de l'application (toutes les demandes)
    et à l'ouverture d'une fiche (demande de cette cache seulement, via le
    corps optionnel {'geocache_id': N}). Les coordonnées retentées sont les
    coordonnées actuelles de la cache ; une cache sans coordonnées corrigées
    voit sa demande abandonnée.
    """
    try:
        data = request.get_json(silent=True) or {}
        geocache_id = data.get('geocache_id')
        outcomes = retry_pending_pushes(geocache_id=geocache_id)
        return jsonify({'outcomes': outcomes})
    except Exception as e:
        logger.error(f"Error retrying pending coordinate pushes: {e}", exc_info=True)
        raise


@bp.post('/api/geocaches/<int:geocache_id>/push-corrected-coordinates')
def push_corrected_coordinates(geocache_id: int):
    """
    Envoie les coordonnées corrigées de la géocache vers Geocaching.com.

    La géocache doit avoir des coordonnées corrigées (is_corrected=True).
    Utilise le service d'authentification centralisé (GeocachingAuthService).

    Returns:
        200 {'success': True, 'message': '...'}
        400 si pas de coordonnées corrigées ou code GC manquant
        401 si non connecté à Geocaching.com
        500 en cas d'erreur réseau ou API
    """
    try:
        from ..services.geocaching_push_coordinates import GeocachingPushCoordinatesClient
        from ..services.geocaching_auth import get_auth_service

        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404

        if not geocache.gc_code:
            return jsonify({'error': 'Code GC manquant pour cette géocache'}), 400

        if not geocache.is_corrected or geocache.latitude is None or geocache.longitude is None:
            return jsonify({'error': 'Aucune coordonnée corrigée disponible pour cette géocache'}), 400

        auth_service = get_auth_service()
        if not auth_service.is_logged_in():
            return jsonify({'error': 'Non connecté à Geocaching.com — configurez l\'authentification'}), 401

        client = GeocachingPushCoordinatesClient()
        result = client.push_corrected_coordinates(
            gc_code=geocache.gc_code,
            latitude=geocache.latitude,
            longitude=geocache.longitude,
        )

        if not result.get('ok'):
            status_code = result.get('status', 500)
            error_msg = result.get('error') or result.get('body') or 'Erreur inconnue'
            logger.error(f"Push corrected coords failed for {geocache.gc_code}: {error_msg}")
            if status_code in (401, 403):
                return jsonify({'error': error_msg}), 401
            return jsonify({'error': error_msg}), 502

        logger.info(f"Corrected coordinates pushed to Geocaching.com for {geocache.gc_code}")
        # Un envoi manuel reussi rend obsolete une eventuelle demande de retry automatique.
        from ..services.corrected_coordinates_push import clear_pending_push
        clear_pending_push(geocache.id)
        return jsonify({
            'success': True,
            'message': f'Coordonnées corrigées envoyées vers Geocaching.com ({geocache.gc_code})',
            'gc_code': geocache.gc_code,
            'latitude': geocache.latitude,
            'longitude': geocache.longitude,
            'coordinates_raw': geocache.coordinates_raw,
        })

    except Exception as e:
        logger.error(f"Error pushing corrected coordinates for geocache {geocache_id}: {e}", exc_info=True)
        raise


@bp.post('/api/geocaches/<int:geocache_id>/waypoints/<int:waypoint_id>/push-coordinates')
def push_waypoint_coordinates(geocache_id: int, waypoint_id: int):
    """
    Envoie les coordonnées d'un waypoint comme coordonnées corrigées vers Geocaching.com.

    Utile pour définir la position finale d'une mystery cache depuis un waypoint résolu.

    Returns:
        200 {'success': True, 'message': '...'}
        400 si coordonnées manquantes
        401 si non connecté
        404 si geocache ou waypoint introuvable
        502 si l'API Geocaching.com renvoie une erreur
    """
    try:
        from ..services.geocaching_push_coordinates import GeocachingPushCoordinatesClient
        from ..services.geocaching_auth import get_auth_service
        from ..geocaches.models import GeocacheWaypoint

        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404

        if not geocache.gc_code:
            return jsonify({'error': 'Code GC manquant pour cette géocache'}), 400

        waypoint = GeocacheWaypoint.query.filter_by(id=waypoint_id, geocache_id=geocache_id).first()
        if not waypoint:
            return jsonify({'error': 'Waypoint not found'}), 404

        # Un raw non résolvable (formule…) rejette même avec des numériques
        # obsolètes ; sans raw, les numériques seuls restent valides.
        if waypoint.gc_coords:
            push_lat, push_lon = _parse_waypoint_position(waypoint.gc_coords)
        else:
            push_lat, push_lon = waypoint.latitude, waypoint.longitude
        if push_lat is None or push_lon is None \
                or not (-90 <= push_lat <= 90) or not (-180 <= push_lon <= 180):
            return jsonify({'error': 'Ce waypoint n\'a pas de coordonnées valides'}), 400

        auth_service = get_auth_service()
        if not auth_service.is_logged_in():
            return jsonify({'error': 'Non connecté à Geocaching.com — configurez l\'authentification'}), 401

        client = GeocachingPushCoordinatesClient()
        result = client.push_corrected_coordinates(
            gc_code=geocache.gc_code,
            latitude=push_lat,
            longitude=push_lon,
        )

        if not result.get('ok'):
            error_msg = result.get('error') or result.get('body') or 'Erreur inconnue'
            logger.error(f"Push waypoint coords failed for {geocache.gc_code} wp={waypoint_id}: {error_msg}")
            status_code = result.get('status', 500)
            if status_code in (401, 403):
                return jsonify({'error': error_msg}), 401
            return jsonify({'error': error_msg}), 502

        coords_display = waypoint.gc_coords or f"{push_lat:.6f}, {push_lon:.6f}"
        logger.info(f"Waypoint {waypoint_id} coordinates pushed to Geocaching.com for {geocache.gc_code}")
        return jsonify({
            'success': True,
            'message': f'Coordonnées du waypoint envoyées vers Geocaching.com ({geocache.gc_code})',
            'gc_code': geocache.gc_code,
            'waypoint_id': waypoint_id,
            'waypoint_name': waypoint.name,
            'latitude': push_lat,
            'longitude': push_lon,
            'coordinates_display': coords_display,
        })

    except Exception as e:
        logger.error(f"Error pushing waypoint coordinates for geocache {geocache_id} wp={waypoint_id}: {e}", exc_info=True)
        raise


@bp.delete('/api/geocaches/<int:geocache_id>/push-corrected-coordinates')
def delete_corrected_coordinates_on_gc(geocache_id: int):
    """
    Supprime les coordonnées corrigées sur Geocaching.com (remet les coords originales).

    Returns:
        200 {'success': True}
        401 si non connecté
        404 si geocache introuvable
        502 si l'API Geocaching.com renvoie une erreur
    """
    try:
        from ..services.geocaching_push_coordinates import GeocachingPushCoordinatesClient
        from ..services.geocaching_auth import get_auth_service

        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404

        if not geocache.gc_code:
            return jsonify({'error': 'Code GC manquant pour cette géocache'}), 400

        auth_service = get_auth_service()
        if not auth_service.is_logged_in():
            return jsonify({'error': 'Non connecté à Geocaching.com — configurez l\'authentification'}), 401

        client = GeocachingPushCoordinatesClient()
        result = client.delete_corrected_coordinates(gc_code=geocache.gc_code)

        if not result.get('ok'):
            error_msg = result.get('error') or result.get('body') or 'Erreur inconnue'
            logger.error(f"Delete corrected coords failed for {geocache.gc_code}: {error_msg}")
            status_code = result.get('status', 500)
            if status_code in (401, 403):
                return jsonify({'error': error_msg}), 401
            return jsonify({'error': error_msg}), 502

        logger.info(f"Corrected coordinates deleted on Geocaching.com for {geocache.gc_code}")
        return jsonify({
            'success': True,
            'message': f'Coordonnées corrigées supprimées sur Geocaching.com ({geocache.gc_code})',
        })

    except Exception as e:
        logger.error(f"Error deleting corrected coordinates for geocache {geocache_id}: {e}", exc_info=True)
        raise


@bp.put('/api/geocaches/<int:geocache_id>/solved-status')
def update_solved_status(geocache_id: int):
    """
    Met à jour le statut de résolution d'une géocache.
    """
    try:
        data = request.get_json()
        solved_status = data.get('solved_status')

        if solved_status not in ['not_solved', 'in_progress', 'solved']:
            return jsonify({'error': 'Invalid solved_status'}), 400

        geocache = db.session.get(Geocache, geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404

        geocache.solved = solved_status
        db.session.commit()

        ArchiveService.sync_from_geocache(geocache)

        logger.info(f"Updated solved status for geocache {geocache_id} to {solved_status}")
        response = {'success': True, 'solved': solved_status}
        if solved_status == 'solved':
            auto_push = maybe_auto_push(geocache, 'solved')
            if auto_push is not None:
                response['auto_push'] = auto_push
        return jsonify(response)

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error updating solved status: {e}", exc_info=True)
        raise
