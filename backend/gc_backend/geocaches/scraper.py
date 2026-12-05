from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional
from urllib.parse import parse_qs, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from ..utils.html_cleaner import html_to_text_with_linebreaks
from ..services.geocaching_auth import get_auth_service


logger = logging.getLogger(__name__)


# lxml est nettement plus rapide que html.parser sur les grosses pages listing
# (300-500 Ko). On l'utilise s'il est présent, avec repli gracieux sinon.
try:
    import lxml  # noqa: F401
    _BS4_PARSER = 'lxml'
except Exception:  # pragma: no cover - dépend de l'environnement
    _BS4_PARSER = 'html.parser'


GEOCACHING_CACHE_TYPE_ID_MAP = {
    '2': 'Traditional',
    '3': 'Multi',
    '4': 'Virtual',
    '5': 'Letterbox Hybrid',
    '6': 'Event',
    '8': 'Mystery',
    '11': 'Webcam',
    '12': 'Locationless',
    '13': 'CITO',
    '137': 'Earthcache',
    '453': 'Mega-Event',
    '1858': 'Wherigo',
    '3773': 'Groundspeak HQ',
    '7005': 'Giga-Event',
}


@dataclass
class ScrapedGeocache:
    gc_code: str
    name: str
    url: str | None
    type: str | None
    size: str | None
    owner: str | None
    difficulty: float | None
    terrain: float | None
    latitude: float | None
    longitude: float | None
    placed_at: Optional[datetime]
    status: str | None
    # Enrichissements
    # GUID Geocaching du propriétaire : clé des URL de profil (/p/?guid=) et du
    # centre de messages (?recipientId=). Le pseudo ne suffit pas pour ce dernier.
    owner_guid: str | None = None
    coordinates_raw: str | None = None  # Coordonnées affichées au format Geocaching (peuvent être corrigées)
    is_corrected: bool | None = None
    original_latitude: float | None = None  # Coordonnées originales en décimal (pour la carte)
    original_longitude: float | None = None  # Coordonnées originales en décimal (pour la carte)
    original_coordinates_raw: str | None = None  # Coordonnées originales au format Geocaching (format utilisé par les joueurs)
    description_html: str | None = None
    description_raw: str | None = None
    hints: str | None = None
    attributes: list[dict] | None = None
    favorites_count: int | None = None
    logs_count: int | None = None
    # Nombre de trouvailles annoncé par la page (compteurs par type de log), par
    # opposition à `logs_count` qui additionne tous les types. C'est le
    # dénominateur du pourcentage de favoris affiché par Geocaching.com.
    finds_count: int | None = None
    images: list[dict] | None = None
    waypoints: list[dict] = field(default_factory=list)
    checkers: list[dict] = field(default_factory=list)
    # Statut trouvé (facultatif)
    found: Optional[bool] = None
    found_date: Optional[datetime] = None


GC_CODE_RE = re.compile(r'^GC[0-9A-Z]+$')

GC_SLASH_DATE_RE = re.compile(r'(?<!\d)(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)')
GC_ISO_DATE_RE = re.compile(r'(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)')

DEFAULT_GC_DATE_ORDER = 'day-first'


def _slash_date_order_hint(first: int, second: int) -> str | None:
    """Déduit l'ordre jour/mois d'une date à slash quand une composante le trahit."""
    if not (1 <= first <= 31 and 1 <= second <= 31):
        return None
    # Un mois ne peut pas dépasser 12 : si la première composante le fait,
    # elle est forcément le jour ; si c'est la seconde, elle est forcément le jour
    # et la première est donc le mois.
    if first > 12 and second <= 12:
        return 'day-first'
    if second > 12 and first <= 12:
        return 'month-first'
    return None


def infer_gc_date_order(*texts: str | None) -> str:
    """Infère la convention de dates à slash affichées sur une page Geocaching."""
    for text in texts:
        if not text:
            continue
        for match in GC_SLASH_DATE_RE.finditer(text):
            hint = _slash_date_order_hint(int(match.group(1)), int(match.group(2)))
            if hint:
                return hint
    # Ce défaut ne s'applique qu'aux dates ambiguës (deux composantes <= 12) :
    # il correspond au réglage jour/mois/année francophone le plus courant.
    return DEFAULT_GC_DATE_ORDER


def parse_gc_date(text: str | None, order: str) -> datetime | None:
    """Parse une date Geocaching ISO ou à slash, sans lever sur une date impossible."""
    if not text:
        return None

    iso_match = GC_ISO_DATE_RE.search(text)
    if iso_match:
        year, month, day = (int(iso_match.group(i)) for i in (1, 2, 3))
    else:
        slash_match = GC_SLASH_DATE_RE.search(text)
        if not slash_match:
            return None
        first, second, year = (int(slash_match.group(i)) for i in (1, 2, 3))
        if order == 'day-first':
            day, month = first, second
        elif order == 'month-first':
            month, day = first, second
        else:
            raise ValueError(f'ordre de date inconnu: {order!r}')

    try:
        return datetime(year, month, day)
    except (TypeError, ValueError):
        return None


# Identifiant de type de log porté par les icônes (`/images/logtypes/<id>.png` dans
# les compteurs, `/images/logtypes/<taille>/<id>.png` dans le bandeau FoundStatus :
# la taille varie selon le gabarit de la page, l'identifiant du type non).
LOG_TYPE_ICON_RE = re.compile(r'/logtypes/(?:\d+/)?(\d+)\.(?:png|gif|jpg)', re.I)

#: Types de log qui comptent comme une trouvaille : ce sont ceux que Geocaching.com
#: additionne pour le pourcentage de favoris (« Found it », « Attended » pour les
#: events, « Webcam Photo Taken ») et ceux qui créditent une trouvaille au compteur
#: du joueur. Les DNF, notes et logs de maintenance en sont exclus.
FIND_LOGTYPE_IDS = frozenset({
    2,   # Found it
    10,  # Attended (events)
    11,  # Webcam Photo Taken
})

#: Type de log « Archive » : sa présence dans les compteurs marque la cache archivée.
ARCHIVE_LOGTYPE_ID = 5


_LONG_DESCRIPTION_OPEN_RE = re.compile(
    r'<[^>]+\bid\s*=\s*["\']ctl00_ContentBody_LongDescription["\'][^>]*>',
    re.I,
)
_LONG_DESCRIPTION_BOUNDARY_RE = re.compile(
    r'<[^>]+\bid\s*=\s*["\'](?:div_hint|ctl00_ContentBody_uxCacheHint|ctl00_ContentBody_Hints)["\'][^>]*>',
    re.I,
)


def extract_long_description_html(html: str, soup: BeautifulSoup) -> str | None:
    """Extrait toute la description, même si son ``span`` se ferme trop tôt.

    Certains listings contiennent des tableaux HTML invalides. Le parseur HTML
    referme alors ``ctl00_ContentBody_LongDescription`` au milieu du contenu et
    déplace la suite en éléments frères. La section des indices constitue une
    frontière stable : quand elle est présente, on compare donc le fragment
    source complet avec le ``span`` réparé par BeautifulSoup et garde le plus
    riche des deux.
    """
    desc_el = soup.find(id='ctl00_ContentBody_LongDescription')
    parsed_html = str(desc_el) if desc_el else None

    start_match = _LONG_DESCRIPTION_OPEN_RE.search(html)
    if not start_match:
        return parsed_html
    boundary_match = _LONG_DESCRIPTION_BOUNDARY_RE.search(html, start_match.end())
    if not boundary_match:
        return parsed_html

    source_fragment = html[start_match.start():boundary_match.start()].strip()
    if not source_fragment:
        return parsed_html
    if not parsed_html:
        return source_fragment

    parsed_text = html_to_text_with_linebreaks(parsed_html).strip()
    source_text = html_to_text_with_linebreaks(source_fragment).strip()
    return source_fragment if len(source_text) > len(parsed_text) else parsed_html


def parse_log_type_counts(span) -> list[tuple[int | None, str, str, int | None]]:
    """
    Décompose le bloc de compteurs par type de log d'une page de cache.

    Le bloc (`ctl00_ContentBody_lblFindCounts`) aligne une icône par type de log
    suivie du nombre correspondant : ``<img src=".../logtypes/2.png">165&nbsp;``.
    Le nombre est donc à chercher dans les nœuds qui suivent l'icône, jusqu'à la
    suivante.

    Retourne un tuple ``(logtype_id, alt, title, count)`` par icône ; `logtype_id`
    et `count` valent ``None`` quand la page ne les livre pas sous la forme attendue.
    """
    entries: list[tuple[int | None, str, str, int | None]] = []
    for img in span.find_all('img'):
        match = LOG_TYPE_ICON_RE.search(img.get('src') or '')
        logtype_id = int(match.group(1)) if match else None
        alt = (img.get('alt') or '').strip()
        title = (img.get('title') or '').strip()
        count: int | None = None
        for sibling in img.next_siblings:
            if getattr(sibling, 'name', None) == 'img':
                break
            text = sibling if isinstance(sibling, str) else sibling.get_text()
            digits = ''.join(ch for ch in str(text) if ch.isdigit())
            if digits:
                try:
                    count = int(digits)
                except ValueError:  # pragma: no cover - digits est non vide
                    count = None
                break
        entries.append((logtype_id, alt, title, count))
    return entries


# GUID Geocaching : identifiant stable d'un joueur, seul moyen d'adresser le
# centre de messages. Le pseudo, lui, ne sert qu'à l'URL de profil publique.
GUID_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', re.I)


def guid_from_href(href: str | None, param: str) -> str | None:
    """Extrait un GUID du paramètre ``param`` d'une URL (absolue ou relative)."""
    if not href:
        return None
    try:
        query = parse_qs(urlparse(href).query)
    except Exception:  # pragma: no cover - URL exotique
        return None
    for value in query.get(param, []):
        candidate = (value or '').strip()
        if GUID_RE.match(candidate):
            return candidate.lower()
    return None


def extract_owner_guid(soup) -> str | None:
    """GUID du propriétaire, lu sur le bloc « A cache by ... » du listing.

    Deux sources sur la même ligne de la page, dans l'ordre de fiabilité :
    le lien « Message this owner » (``recipientId``), puis le lien du profil
    (``/p/?guid=``). On ne balaie pas le reste de la page : d'autres joueurs
    (auteurs de logs) y ont aussi des liens de profil.
    """
    message_link = soup.find('a', {'id': 'lnkMessageOwner'})
    if message_link:
        guid = guid_from_href(message_link.get('href'), 'recipientId')
        if guid:
            return guid

    owner_div = soup.find('div', {'id': 'ctl00_ContentBody_mcd1'})
    if owner_div:
        for link in owner_div.find_all('a', href=True):
            guid = guid_from_href(link.get('href'), 'guid')
            if guid:
                return guid
            guid = guid_from_href(link.get('href'), 'recipientId')
            if guid:
                return guid
    return None


_ATTRIBUTE_NEGATIVE_WORD_RE = re.compile(r'\b(?:no|non)\b', re.I)


def extract_attributes(soup) -> list[dict]:
    """Extrait les attributs d'un listing Geocaching.

    Le nom de fichier des icônes (``dogs-no.png``, ``flashlight-yes.png``…)
    porte le signe de l'attribut indépendamment de la langue de l'interface :
    il prime donc sur le texte du titre. Celui-ci ne sert qu'en repli, avec un
    test de mot entier pour éviter les faux positifs comme « noted ».

    Retourne une liste de dictionnaires ``{'name', 'is_negative'}``, avec
    ``base_filename`` quand l'image en fournit un.
    """
    # Les identifiants spécifiques passent avant la classe générique WidgetBody :
    # celle-ci est aussi utilisée par d'autres widgets (trackables notamment) et
    # peut donc apparaître plus tôt dans la page sans contenir les attributs.
    attrs_container = (
        soup.find('div', {'id': 'ctl00_ContentBody_AttributesDiv'})
        or soup.find('div', {'id': 'ctl00_ContentBody_detailWidget'})
        or soup.find('div', {'class': 'WidgetBody'})
    )

    if attrs_container:
        images = list(attrs_container.find_all('img'))
    else:
        images = []

    # Les URL /attributes/ identifient les icônes sans dépendre du conteneur.
    # Si le conteneur retenu n'en contient aucune (widget générique, nouveau
    # gabarit…), on repart donc sur une recherche dans toute la page.
    if not any('/attributes/' in (img.get('src') or '').lower() for img in images):
        images = [
            img
            for img in soup.find_all('img')
            if '/attributes/' in (img.get('src') or '').lower()
        ]

    attributes: list[dict] = []
    seen: set[tuple[str | None, str]] = set()
    for img in images:
        title = (img.get('title') or img.get('alt') or '').strip()
        if not title:
            continue
        text_lower = title.lower()
        if 'blank' in text_lower:
            continue

        base_filename = None
        src = img.get('src') or ''
        if src:
            base = src.split('/')[-1]
            base_filename = base.split('.')[0]

        # Le nettoyage du nom reste celui de l'extraction historique, même
        # quand le nom de fichier décidera ensuite du signe.
        text_is_negative = False
        name_only = title
        if ':' in title:
            parts = title.split(':', 1)
            name_only = parts[0].strip()
            val = parts[1].strip()
            # Le signe doit être un mot entier : « no » dans « noted » ne compte pas.
            text_is_negative = bool(_ATTRIBUTE_NEGATIVE_WORD_RE.search(val))
        elif ' - ' in title:
            parts = title.split(' - ', 1)
            val = parts[1].strip()
            if _ATTRIBUTE_NEGATIVE_WORD_RE.search(val):
                text_is_negative = True
                name_only = parts[0].strip()

        # Le suffixe du nom de fichier est indépendant de la langue de
        # l'interface : il prime sur l'heuristique texte quand il est présent.
        base_filename_lower = (base_filename or '').lower()
        if base_filename_lower.endswith('-no'):
            is_negative = True
        elif base_filename_lower.endswith('-yes'):
            is_negative = False
        else:
            is_negative = text_is_negative

        key = (base_filename, name_only)
        if key in seen:
            continue
        seen.add(key)

        entry = {'name': name_only, 'is_negative': is_negative}
        if base_filename:
            entry['base_filename'] = base_filename
        attributes.append(entry)
    return attributes


def validate_listing_page(code: str, html: str, soup: BeautifulSoup) -> None:
    """Vérifie que le HTML reçu est bien la page de la cache demandée.

    Lève ``LookupError`` sinon : sans cette validation, une page de connexion,
    une cache Premium tronquée ou une page d'erreur serait « scrapée » sans
    erreur et importée comme cache fantôme (nom de la page d'erreur, aucune
    coordonnée).
    """
    lowered_html = html.lower()
    if soup.find('input', {'type': 'password'}) and 'account/signin' in lowered_html:
        raise LookupError('gc_login_required')

    has_cache_name = soup.find(id='ctl00_ContentBody_CacheName') is not None
    has_structural_marker = (
        soup.find(id='uxLatLon') is not None
        or soup.find(id='ctl00_ContentBody_diffTerr') is not None
        or soup.find(id='ctl00_ContentBody_mcd1') is not None
        or soup.select_one('li.li__cache-type') is not None
    )
    if has_cache_name and not has_structural_marker:
        # « Premium Member Only » est une heuristique non vérifiée sur une page
        # réelle ; elle ne fait que préciser la cause quand le texte est là.
        if 'premium member only' in lowered_html:
            raise LookupError('gc_premium_only')
        # Une vraie page listing porte toujours un marqueur structurel (coords
        # uxLatLon, bloc difficulté/terrain, propriétaire ou type). Une page
        # avec le seul nom de la cache est tronquée — le cas typique étant la
        # cache Premium vue sans abonnement.
        raise LookupError('gc_not_a_listing')

    if not has_cache_name and not soup.select_one('li.li__gccode'):
        raise LookupError('gc_not_a_listing')


def _is_geocaching_ui_chrome(url: str) -> bool:
    """Vrai si l'URL pointe vers l'habillage UI de geocaching.com.

    Le filtre ne s'applique qu'aux images hébergées sur geocaching.com ou un
    de ses sous-domaines (ou sans hôte, donc résolues contre la page du
    listing) : une image externe n'est jamais exclue, même si son chemin
    contient « icons ». Le test de sous-chaîne ne porte que sur le path —
    pas la query — et est insensible à la casse.
    """
    try:
        parsed = urlparse(url)
    except Exception:  # pragma: no cover - URL exotique
        return False
    host = (parsed.hostname or '').lower()
    if host and host != 'geocaching.com' and not host.endswith('.geocaching.com'):
        return False
    path = (parsed.path or '').lower()
    return any(s in path for s in ('wpttypes', 'icons', 'smilies'))


def extract_listing_images(soup, description_html: str | None, page_url: str) -> list[dict]:
    """Extrait les images du listing, de la description puis de la galerie.

    Chaque URL est normalisée par ``urljoin`` contre l'URL du listing avant
    filtrage et stockage : les chemins relatifs, root-absolus et
    protocol-relative deviennent des URL absolues directement
    téléchargeables. L'habillage UI de geocaching.com (wpttypes, icônes,
    smilies) est exclu après normalisation — jamais les images externes.

    La déduplication se fait sur l'URL normalisée, à la position de la
    première occurrence. Une occurrence de galerie (type ``owner`` ou
    ``spoiler``, avec titre) enrichit une entrée ``listing`` sans titre
    déjà connue ; l'inverse ne dégrade jamais une entrée existante.
    """
    images: list[dict] = []
    by_url: dict[str, dict] = {}

    def add_image(raw_url: str, image_type: str, title: str | None = None) -> None:
        normalized = urljoin(page_url, raw_url)
        if _is_geocaching_ui_chrome(normalized):
            return
        existing = by_url.get(normalized)
        if existing is None:
            entry: dict = {'url': normalized, 'type': image_type}
            if title is not None:
                entry['title'] = title
            by_url[normalized] = entry
            images.append(entry)
            return
        # Occurrence ultérieure : l'entrée de galerie, plus riche, prime sur
        # un simple « listing » sans titre ; l'inverse ne dégrade rien.
        if (existing.get('type') == 'listing' and not existing.get('title')
                and image_type in ('owner', 'spoiler')):
            existing['type'] = image_type
            if title:
                existing['title'] = title

    description_image_root = BeautifulSoup(description_html, _BS4_PARSER) if description_html else soup.find(id='ctl00_ContentBody_LongDescription')
    if description_image_root:
        for img in description_image_root.find_all('img'):
            src = img.get('src')
            if not src:
                continue
            add_image(src, 'listing')

    gallery = soup.find(class_='CachePageImages')
    if gallery:
        gallery_links = gallery.find_all('a', href=True)
        logger.debug('[scraper] CachePageImages: found gallery element (%s), %d <a href> found', gallery.name, len(gallery_links))
        for a in gallery_links:
            href = (a.get('href') or '').strip()
            if not href:
                continue
            title = (a.get('data-title') or a.get_text(strip=True) or '').strip()
            img_type = 'spoiler' if 'spoiler' in title.lower() else 'owner'
            logger.debug('[scraper] CachePageImages image: type=%s title=%r url=%s', img_type, title, href)
            add_image(href, img_type, title)
    else:
        logger.debug('[scraper] CachePageImages: no gallery element found in page')

    return images


def text_or_none(el):
    return el.get_text(strip=True) if el else None


def extract_name(soup, code) -> str:
    """Extrait le nom affiché du listing, avec repli sur le code GC."""
    # Nom (ancien format précis)
    logger.debug(f"[{code}] Extracting name...")
    name = None
    name_elem = soup.find('span', {'id': 'ctl00_ContentBody_CacheName'})
    if name_elem:
        name = name_elem.get_text(strip=True)
        logger.debug(f"[{code}] Name found via ctl00_ContentBody_CacheName: {name}")
    if not name:
        # Nouveau format
        h1 = soup.find('h1')
        if h1:
            name = h1.get_text(strip=True)
            logger.debug(f"[{code}] Name found via h1: {name}")
    if not name:
        title_tag = soup.find('title')
        if title_tag:
            name = title_tag.get_text(strip=True)
            logger.debug(f"[{code}] Name found via title: {name}")
    if not name:
        name = code
        logger.debug(f"[{code}] Name fallback to code: {name}")
    return name


def extract_owner_name(soup, code) -> str | None:
    """Extrait le pseudo du propriétaire selon l'ancien puis le nouveau gabarit."""
    # Propriétaire (ancien format précis)
    logger.debug(f"[{code}] Extracting owner...")
    owner_text = None
    owner_div = soup.find('div', {'id': 'ctl00_ContentBody_mcd1'})
    if owner_div:
        owner_link = owner_div.find('a')
        if owner_link:
            owner_text = owner_link.get_text(strip=True)
            logger.debug(f"[{code}] Owner found via ctl00_ContentBody_mcd1: {owner_text}")
    if not owner_text:
        # Nouveau format fallback
        owner_el = soup.select_one('[data-testid="owner-name"], .owner-name a, .owner a')
        owner_text = text_or_none(owner_el)
        if owner_text:
            logger.debug(f"[{code}] Owner found via data-testid: {owner_text}")
    logger.debug(f"[{code}] Final owner: {owner_text}")
    return owner_text


def extract_cache_type(soup, code) -> str | None:
    """Extrait le type de cache depuis les liens, libellés ou icônes du listing."""
    # Type de cache (ancien format précis)
    logger.debug(f"[{code}] Extracting cache type...")
    type_text = None
    type_link = soup.find('a', {'class': 'cacheImage'})
    if type_link:
        type_text = type_link.get('title', '').replace(' Cache', '').strip()
        logger.debug(f"[{code}] Type found via cacheImage: {type_text}")
    if not type_text:
        # Nouveau format fallback
        type_el = soup.select_one('[data-testid="cache-type"], .cache-type, .li__cache-type')
        type_text = text_or_none(type_el)
        if type_text:
            logger.debug(f"[{code}] Type found via data-testid: {type_text}")
    if not type_text:
        type_icon = soup.select_one(
            'svg.cache-icon use[href], svg.cache-icon use[xlink\\:href], '
            'meta[property="og:image"][content*="/wpttypes/"], '
            'meta[name="og:image"][content*="/wpttypes/"]'
        )
        icon_ref = ''
        if type_icon:
            icon_ref = (
                type_icon.get('href')
                or type_icon.get('xlink:href')
                or type_icon.get('content')
                or ''
            )
        icon_match = re.search(r'(?:#icon-|/wpttypes/)(\d+)(?:\.png)?', icon_ref)
        if icon_match:
            type_text = GEOCACHING_CACHE_TYPE_ID_MAP.get(icon_match.group(1))
            if type_text:
                logger.debug(f"[{code}] Type found via cache type icon {icon_match.group(1)}: {type_text}")
    logger.debug(f"[{code}] Final type: {type_text}")
    return type_text


def extract_size(soup, code) -> str | None:
    """Extrait puis standardise la taille du conteneur."""
    # Taille (ancien format précis)
    logger.debug(f"[{code}] Extracting size...")
    size_text = None
    size_div = soup.find('div', {'class': 'CacheSize'})
    if size_div:
        size_img = size_div.find('img')
        if size_img and size_img.get('alt'):
            raw_size = size_img['alt'].split(':')[-1].strip().lower()
            logger.debug(f"[{code}] Raw size from CacheSize: {raw_size}")
            # Conversion standardisée
            size_mapping = {
                'micro': 'micro',
                'small': 'small',
                'regular': 'regular',
                'large': 'large',
                'very large': 'very_large',
                'other': 'other',
                'not chosen': 'unknown',
                'virtual': 'virtual'
            }
            size_text = size_mapping.get(raw_size, raw_size)
            logger.debug(f"[{code}] Size mapped to: {size_text}")
    if not size_text:
        # Nouveau format fallback
        size_el = soup.select_one('[data-testid="container-size"], .cache-size')
        size_text = text_or_none(size_el)
        if size_text:
            logger.debug(f"[{code}] Size found via data-testid: {size_text}")
    logger.debug(f"[{code}] Final size: {size_text}")
    return size_text


def extract_difficulty_terrain(soup, code) -> tuple[float | None, float | None]:
    """Extrait difficulté et terrain dans leur ordre historique de fallbacks."""
    # Difficulté/Terrain (format historique avec images)
    logger.debug(f"[{code}] Extracting difficulty/terrain...")
    difficulty = None
    terrain = None
    difficulty_img = None
    terrain_img = None

    # Le conteneur ASP.NET diffTerr est la source la plus stable :
    # deux <dl> dans l'ordre difficulté puis terrain.
    container = soup.find('div', {'id': 'ctl00_ContentBody_diffTerr'})
    logger.debug(f"[{code}] diffTerr container found: {container is not None}")
    if container:
        dls = container.find_all('dl')
        logger.debug(f"[{code}] Found {len(dls)} dl elements in diffTerr")
        if len(dls) >= 1:
            difficulty_img = dls[0].find('img')
        if len(dls) >= 2:
            terrain_img = dls[1].find('img')

    # Compléter champ par champ depuis les labels (FR/EN), moins fiables.
    difficulty_text_node = soup.find(string=lambda t: t and t.strip().lower() in ('difficulty:', 'difficulté:'))
    terrain_text_node = soup.find(string=lambda t: t and t.strip().lower() == 'terrain:')

    if not difficulty_img and difficulty_text_node:
        difficulty_img = difficulty_text_node.find_next('img')
        logger.debug(f"[{code}] Difficulty img via label: {difficulty_img is not None}")
    if not terrain_img and terrain_text_node:
        terrain_img = terrain_text_node.find_next('img')
        logger.debug(f"[{code}] Terrain img via label: {terrain_img is not None}")

    if difficulty_img and difficulty_img.get('alt'):
        try:
            difficulty = float(difficulty_img['alt'].split()[0])
            logger.debug(f"[{code}] Difficulty extracted from img alt: {difficulty}")
        except Exception as e:
            logger.warning(f"[{code}] Failed to parse difficulty: {e}")
    if terrain_img and terrain_img.get('alt'):
        try:
            terrain = float(terrain_img['alt'].split()[0])
            logger.debug(f"[{code}] Terrain extracted from img alt: {terrain}")
        except Exception as e:
            logger.warning(f"[{code}] Failed to parse terrain: {e}")

    # Nouveau format fallback
    if difficulty is None or terrain is None:
        logger.debug(f"[{code}] Trying fallback for difficulty/terrain...")
        def parse_rating(txt: Optional[str]) -> Optional[float]:
            if not txt:
                return None
            m = re.search(r'(\d+(?:[\.,]\d+)?)', txt)
            if m:
                return float(m.group(1).replace(',', '.'))
            return None

        if difficulty is None:
            d_el = soup.select_one('[data-testid="difficulty"], .difficulty')
            difficulty = parse_rating(text_or_none(d_el))
            if difficulty:
                logger.debug(f"[{code}] Difficulty from fallback: {difficulty}")
        if terrain is None:
            t_el = soup.select_one('[data-testid="terrain"], .terrain')
            terrain = parse_rating(text_or_none(t_el))
            if terrain:
                logger.debug(f"[{code}] Terrain from fallback: {terrain}")

    logger.debug(f"[{code}] Final difficulty: {difficulty}, terrain: {terrain}")
    return difficulty, terrain


# Coordonnées brutes affichées (format GC: N 48° 51.402 E 002° 21.048)
def parse_gc_coordinates(coords_text: str) -> tuple[Optional[float], Optional[float]]:
    try:
        parts = coords_text.split()
        if len(parts) < 6:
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


def decimal_to_gc_coordinates(lat: float, lon: float) -> str:
    """
    Convertit des coordonnées décimales en format Geocaching.
    Exemple: (48.856667, 2.350833) -> "N 48° 51.400 E 002° 21.050"
    """
    try:
        # Latitude
        lat_dir = 'N' if lat >= 0 else 'S'
        lat_abs = abs(lat)
        lat_deg = int(lat_abs)
        lat_min = (lat_abs - lat_deg) * 60.0

        # Longitude
        lon_dir = 'E' if lon >= 0 else 'W'
        lon_abs = abs(lon)
        lon_deg = int(lon_abs)
        lon_min = (lon_abs - lon_deg) * 60.0

        # Format: N 48° 51.400 E 002° 21.050
        return f"{lat_dir} {lat_deg}° {lat_min:.3f} {lon_dir} {lon_deg:03d}° {lon_min:.3f}"
    except Exception:
        return None


def extract_coordinates(soup, html, code) -> dict:
    """Extrait les coordonnées affichées, corrigées et originales du listing."""
    # Extraction coordonnées (ancien format précis)
    logger.debug(f"[{code}] Extracting coordinates...")
    coordinates_raw = None
    is_corrected: Optional[bool] = None
    latitude = None
    longitude = None
    # Les coordonnées originales seront initialisées avec les coordonnées affichées
    # puis remplacées si des coordonnées corrigées sont détectées
    original_latitude: Optional[float] = None
    original_longitude: Optional[float] = None
    original_coordinates_raw: Optional[str] = None

    coords_span = soup.find('span', {'id': 'uxLatLon'})
    logger.debug(f"[{code}] uxLatLon span found: {coords_span is not None}")

    if coords_span:
        coordinates_raw = coords_span.get_text(strip=True)
        logger.debug(f"[{code}] coordinates_raw from uxLatLon: '{coordinates_raw}'")

        if not coordinates_raw or coordinates_raw == '???':
            # L'avertissement de production est consolidé dans la synthèse de
            # fin de scrape() : doubler ce signal ici créerait du bruit.
            logger.debug(f"[{code}] Coordinates are hidden or require authentication!")
        else:
            lat2, lon2 = parse_gc_coordinates(coordinates_raw)
            logger.debug(f"[{code}] Parsed coordinates: lat={lat2}, lon={lon2}")
            if lat2 is not None and lon2 is not None:
                latitude = lat2
                longitude = lon2
                logger.debug(f"[{code}] Coordinates set successfully")

        # Détection coords corrigées par classe
        classes = coords_span.get('class') or []
        logger.debug(f"[{code}] uxLatLon classes: {classes}")
        if any('myLatLon' in c for c in classes):
            is_corrected = True
            logger.debug(f"[{code}] Detected corrected coordinates via myLatLon class")
    else:
        # L'avertissement de production est consolidé dans la synthèse de
        # fin de scrape() : doubler ce signal ici créerait du bruit.
        logger.debug(f"[{code}] uxLatLon span NOT found - coordinates may require authentication!")

    # Initialiser les coordonnées originales avec les coordonnées affichées
    # Elles seront remplacées si des coordonnées corrigées sont détectées
    original_coordinates_raw = coordinates_raw
    if latitude is not None and longitude is not None:
        original_latitude = latitude
        original_longitude = longitude
        logger.debug(f"[{code}] Initialized original coordinates with displayed coordinates")

    # Détection via script userDefinedCoords (si présent)
    try:
        m = re.search(r'userDefinedCoords\s*=\s*\{[\s\S]*?\};', html)
        if m:
            block = m.group(0)
            new_m = re.search(r'newLatLng\"?\s*:\s*\[\s*([-0-9\.]+)\s*,\s*([-0-9\.]+)\s*\]', block)
            old_m = re.search(r'oldLatLng\"?\s*:\s*\[\s*([-0-9\.]+)\s*,\s*([-0-9\.]+)\s*\]', block)
            is_def = re.search(r'isUserDefined\"?\s*:\s*(true|false)', block, re.I)
            if is_def and is_def.group(1).lower() == 'true':
                is_corrected = True
            if new_m:
                try:
                    latitude = float(new_m.group(1))
                    longitude = float(new_m.group(2))
                except Exception as e:
                    logger.debug(
                        f"[{code}] Unable to parse userDefinedCoords newLatLng "
                        f"({new_m.group(1)!r}, {new_m.group(2)!r}): {e}"
                    )
            else:
                # Le motif d'extraction historique reste limité aux décimaux ;
                # ce second passage ne sert qu'au diagnostic des valeurs malformées.
                raw_new_m = re.search(r'newLatLng\"?\s*:\s*\[\s*([^,\]]+)\s*,\s*([^\]]+?)\s*\]', block)
                if raw_new_m:
                    try:
                        float(raw_new_m.group(1))
                        float(raw_new_m.group(2))
                    except Exception as e:
                        logger.debug(
                            f"[{code}] Unable to parse userDefinedCoords newLatLng "
                            f"({raw_new_m.group(1)!r}, {raw_new_m.group(2)!r}): {e}"
                        )
                    else:
                        logger.debug(
                            f"[{code}] Unable to parse userDefinedCoords newLatLng "
                            f"({raw_new_m.group(1)!r}, {raw_new_m.group(2)!r}): unsupported coordinate format"
                        )
            if old_m:
                try:
                    original_latitude = float(old_m.group(1))
                    original_longitude = float(old_m.group(2))
                    # Convertir les coordonnées originales décimales en format Geocaching
                    original_coordinates_raw = decimal_to_gc_coordinates(original_latitude, original_longitude)
                    logger.debug(f"[{code}] Original coordinates in GC format: '{original_coordinates_raw}'")
                except Exception as e:
                    logger.debug(
                        f"[{code}] Unable to parse userDefinedCoords oldLatLng "
                        f"({old_m.group(1)!r}, {old_m.group(2)!r}): {e}"
                    )
            else:
                raw_old_m = re.search(r'oldLatLng\"?\s*:\s*\[\s*([^,\]]+)\s*,\s*([^\]]+?)\s*\]', block)
                if raw_old_m:
                    try:
                        float(raw_old_m.group(1))
                        float(raw_old_m.group(2))
                    except Exception as e:
                        logger.debug(
                            f"[{code}] Unable to parse userDefinedCoords oldLatLng "
                            f"({raw_old_m.group(1)!r}, {raw_old_m.group(2)!r}): {e}"
                        )
                    else:
                        logger.debug(
                            f"[{code}] Unable to parse userDefinedCoords oldLatLng "
                            f"({raw_old_m.group(1)!r}, {raw_old_m.group(2)!r}): unsupported coordinate format"
                        )
    except Exception as e:
        logger.debug(f"[{code}] Unable to inspect userDefinedCoords block: {e}")

    # Fallback meta tags (nouveau format)
    if latitude is None or longitude is None:
        geo_meta = soup.select_one('meta[property="place:location:latitude"]')
        if geo_meta and geo_meta.get('content'):
            try:
                latitude = latitude or float(geo_meta['content'])
            except Exception as e:
                logger.debug(
                    f"[{code}] Unable to parse place:location:latitude meta content "
                    f"{geo_meta['content']!r}: {e}"
                )
        geo_meta = soup.select_one('meta[property="place:location:longitude"]')
        if geo_meta and geo_meta.get('content'):
            try:
                longitude = longitude or float(geo_meta['content'])
            except Exception as e:
                logger.debug(
                    f"[{code}] Unable to parse place:location:longitude meta content "
                    f"{geo_meta['content']!r}: {e}"
                )
    return {
        'coordinates_raw': coordinates_raw,
        'latitude': latitude,
        'longitude': longitude,
        'is_corrected': is_corrected,
        'original_latitude': original_latitude,
        'original_longitude': original_longitude,
        'original_coordinates_raw': original_coordinates_raw,
    }


def extract_placed_at(soup) -> tuple[datetime | None, str | None]:
    """Extrait la date ISO éventuelle et la chaîne brute de placement."""
    # Date de placement (si trouvée)
    placed_at = None
    placed_raw = None
    date_el = soup.select_one('[data-testid="placed-on"], time[datetime]')
    if date_el and date_el.get('datetime'):
        try:
            placed_at = datetime.fromisoformat(date_el['datetime'].replace('Z', '+00:00'))
        except Exception:
            placed_at = None
    if not placed_at:
        # Fallback ancienne page: ctl00_ContentBody_mcd2 -> "Hidden: dd/mm/yyyy" ou "Hidden: mm/dd/yyyy".
        # On conserve ici la chaîne brute : l'ordre jour/mois ne pourra être inféré
        # qu'une fois la date de trouvaille extraite, plus bas.
        date_div = soup.find('div', {'id': 'ctl00_ContentBody_mcd2'})
        if date_div:
            txt = date_div.get_text(strip=True)
            if ':' in txt:
                placed_raw = txt.split(':', 1)[1].strip()
    return placed_at, placed_raw


def extract_status_and_counts(soup, code) -> tuple[str, int | None]:
    """Extrait le statut de publication et le nombre de trouvailles."""
    # Compteurs par type de log : ils donnent à la fois le statut archivé et
    # le nombre de trouvailles, sans avoir à parcourir le logbook.
    # 1. Archived : présence du log "Archive" (logtype 5) dans le compteur de logs
    status = 'active'
    finds_count: Optional[int] = None
    find_counts_span = soup.find('span', {'id': 'ctl00_ContentBody_lblFindCounts'})
    if find_counts_span:
        for logtype_id, alt, title, count in parse_log_type_counts(find_counts_span):
            if logtype_id in FIND_LOGTYPE_IDS and count is not None:
                finds_count = (finds_count or 0) + count
            if (logtype_id == ARCHIVE_LOGTYPE_ID
                    or alt.lower() == 'archive' or title.lower() == 'archive'):
                status = 'archived'
                logger.debug(f"[{code}] Cache is archived (archive log found)")
        logger.debug(f"[{code}] Finds count from log counters: {finds_count}")
    # 2. Disabled : icône SVG avec "disabled" dans le href (seulement si pas archivée)
    if status == 'active':
        cache_image_div = soup.find('div', {'id': 'uxCacheImage'})
        if cache_image_div:
            for use_el in cache_image_div.find_all('use'):
                href = (use_el.get('href') or use_el.get('xlink:href') or '')
                if 'disabled' in href.lower():
                    status = 'disabled'
                    logger.debug(f"[{code}] Cache is disabled (disabled icon found)")
                    break
    logger.debug(f"[{code}] Final status: {status}")
    return status, finds_count


def extract_description(html, soup) -> tuple[str | None, str | None]:
    """Extrait la description HTML et sa version texte avec le repli historique."""
    # Description HTML
    description_html = None
    description_raw = None
    desc_el = soup.find(id='ctl00_ContentBody_LongDescription')
    extracted_description_html = extract_long_description_html(html, soup)
    if extracted_description_html:
        try:
            description_html = extracted_description_html
            # Extraire le texte brut avec préservation des sauts de ligne
            description_raw = html_to_text_with_linebreaks(description_html)
        except Exception:
            desc_el = soup.find(id='ctl00_ContentBody_LongDescription')
            description_html = desc_el.get_text(strip=True) if desc_el else None
            description_raw = description_html
    return description_html, description_raw


def extract_favorites_count(soup) -> int | None:
    """Extrait le compteur de favoris et ses fallbacks de gabarit."""
    # Favoris
    favorites_count: Optional[int] = None
    fav_span = soup.find('span', {'class': 'favorite-value'})
    if not fav_span:
        fav_container = soup.find('div', {'class': 'favorite-container'})
        if fav_container:
            fav_span = fav_container.find('span', {'class': 'favorite-value'})
    if not fav_span:
        right = soup.find('div', {'class': 'favorite right'})
        if right:
            fav_span = right.find('span', {'class': 'favorite-value'})
    if not fav_span:
        for span in soup.find_all('span'):
            classes = span.get('class') or []
            if 'favorite-value' in classes:
                fav_span = span
                break
    if fav_span:
        try:
            favorites_count = int(''.join(ch for ch in fav_span.get_text(strip=True) if ch.isdigit()))
        except Exception:
            favorites_count = None
    return favorites_count


def extract_logs_count(soup) -> int | None:
    """Extrait le nombre total de logs affiché par le lien du logbook."""
    # Logs count
    logs_count: Optional[int] = None
    link = soup.find('a', href=lambda x: x and 'geocache_logs.aspx' in x)
    if link:
        try:
            text = link.get_text() or ''
            digits = ''.join(ch for ch in text if ch.isdigit())
            if digits:
                logs_count = int(digits)
        except Exception:
            logs_count = None
    return logs_count


def extract_waypoints(soup) -> list[dict]:
    """Extrait les waypoints additionnels visibles et leurs notes associées."""
    # Waypoints additionnels
    waypoints: list[dict] = []
    wptable = soup.find('table', {'id': 'ctl00_ContentBody_Waypoints'})
    if wptable:
        rows = wptable.find_all('tr', {'class': 'BorderBottom', 'ishidden': 'false'})
        for row in rows:
            tds = row.find_all('td')
            if len(tds) < 6:
                continue
            prefix = (tds[2].find('span').get_text(strip=True) if tds[2].find('span') else '').strip()
            lookup = tds[3].get_text(strip=True)
            name_cell = tds[4]
            name_link = name_cell.find('a')
            if name_link:
                name_wp = name_link.get_text(strip=True)
                type_text2 = name_cell.get_text().split('(')[-1].rstrip(')')
            else:
                name_wp = name_cell.get_text(strip=True)
                type_text2 = ''
            coords_text = tds[5].get_text(strip=True)
            lat_wp, lon_wp = (None, None)
            if coords_text:
                lat_wp, lon_wp = parse_gc_coordinates(coords_text)
            note = ''
            note_row = row.find_next_sibling('tr', {'class': 'BorderBottom'})
            if note_row:
                td_note = note_row.find('td', colspan=True)
                if td_note:
                    note = td_note.get_text(strip=True)
            waypoints.append({
                'prefix': prefix,
                'lookup': lookup,
                'name': name_wp,
                'type': type_text2,
                'latitude': lat_wp,
                'longitude': lon_wp,
                'gc_coords': coords_text,
                'note': note
            })
    return waypoints


def extract_checkers(soup, page_url) -> list[dict]:
    """Extrait les checkers externes et le checker interne Geocaching."""
    # Checkers externes
    checkers: list[dict] = []
    for a in soup.find_all('a', href=True):
        href = a['href']
        low = href.lower()
        if any(dom in low for dom in ['geocheck.org', 'geotjek.dk', 'geo_inputchkcoord.php']):
            entry = {'name': 'GeoCheck', 'url': href}
            if entry not in checkers:
                checkers.append(entry)
        elif 'certitudes.org' in low:
            entry = {'name': 'Certitude', 'url': href}
            if entry not in checkers:
                checkers.append(entry)
    if soup.find('div', {'class': 'CoordChecker'}):
        checkers.append({'name': 'Geocaching', 'url': page_url})
    return checkers


def extract_found_status(soup, code) -> tuple[bool | None, str | None]:
    """Extrait le statut trouvé et la date brute sans choisir son ordre jour/mois."""
    # Statut trouvé.
    #
    # Le bandeau « FoundStatus » de la colonne de droite porte l'icône du
    # type du dernier log personnel, dont l'URL encode l'identifiant
    # numérique du type :
    #     <div id="ctl00_ContentBody_GeoNav_foundStatus" class="FoundStatus">
    #       <img src="/images/logtypes/48/2.png" id="..._logTypeImage" />
    #       <p><strong id="..._logText">Found It!</strong>
    #          <small id="..._logDate">Logged on: 08/24/2026</small></p>
    #
    # On lit cet identifiant plutôt que le libellé : « Found It! » devient
    # « Trouvée ! », « Gefunden! »… selon la langue du compte, alors que le
    # numéro du type de log, lui, ne bouge pas.
    found = None
    found_date = None
    found_raw = None
    found_div = soup.find('div', {'id': 'ctl00_ContentBody_GeoNav_foundStatus'})
    if not found_div:
        # Bloc absent aussi bien quand la cache n'est pas trouvée que
        # lorsque la page a été servie sans session connectée : dans le
        # doute on laisse found à None plutôt que de répondre False.
        logger.debug("[%s] no foundStatus block on page", code)
    else:
        log_type_id = None
        img = found_div.find('img', {'id': 'ctl00_ContentBody_GeoNav_logTypeImage'})
        if img:
            m = LOG_TYPE_ICON_RE.search(img.get('src') or '')
            if m:
                log_type_id = int(m.group(1))

        if log_type_id is not None:
            found = log_type_id in FIND_LOGTYPE_IDS
            logger.debug(
                "[%s] foundStatus: log type id=%s -> found=%s", code, log_type_id, found
            )
        else:
            # Repli si la structure du bandeau change : le libellé anglais
            # reste exploitable pour les comptes non traduits.
            st = found_div.find('strong', {'id': 'ctl00_ContentBody_GeoNav_logText'})
            label = st.get_text(strip=True) if st else ''
            found = True if 'Found It' in label else None
            logger.warning(
                "[%s] foundStatus present but no usable log type icon "
                "(logText=%r) -> found=%s", code, label, found
            )

        if found:
            date_sm = found_div.find('small', {'id': 'ctl00_ContentBody_GeoNav_logDate'})
            if date_sm:
                txt = date_sm.get_text()
                iso_match = GC_ISO_DATE_RE.search(txt)
                slash_match = GC_SLASH_DATE_RE.search(txt) if not iso_match else None
                if iso_match:
                    found_raw = iso_match.group(0)
                elif slash_match:
                    found_raw = slash_match.group(0)
    return found, found_raw



class GeocachingScraper:
    BASE_URL = 'https://www.geocaching.com/geocache/'

    # Timeouts (connexion, lecture) par tentative : la lecture est le temps
    # maximal ENTRE deux octets, pas la durée totale — les listings font 300-500 Ko.
    ATTEMPT_TIMEOUTS = [(5, 15), (5, 20), (5, 30)]
    # Pause avant les tentatives 2 et 3 (backoff exponentiel tronqué).
    RETRY_BACKOFFS = (1, 4)
    # Au-delà, inutile de faire attendre l'utilisateur : on abandonne.
    MAX_RETRY_AFTER = 30
    # Statuts HTTP pour lesquels une nouvelle tentative a une chance d'aboutir.
    RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})

    def __init__(self, session: Optional[requests.Session] = None, sleep: Callable[[float], None] = time.sleep) -> None:
        # Utiliser la session du service d'authentification centralisé
        if session is not None:
            self.session = session
        else:
            auth_service = get_auth_service()
            self.session = auth_service.get_session()

            if not auth_service.is_logged_in():
                logger.warning("Not logged in to Geocaching.com - scraping may fail!")
                logger.warning("Please configure authentication in GeoApp preferences.")
        self._sleep = sleep

    @staticmethod
    def validate_gc_code(gc_code: str) -> str:
        code = (gc_code or '').strip().upper()
        if not GC_CODE_RE.match(code):
            raise ValueError('invalid_gc_code')
        return code

    @staticmethod
    def _retry_after_seconds(resp) -> int | None:
        """Valeur entière de l'en-tête ``Retry-After``, ``None`` si absente ou illisible."""
        raw = resp.headers.get('Retry-After') if getattr(resp, 'headers', None) else None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    def fetch_listing_html(self, code: str) -> str:
        """Récupère le HTML du listing avec retries et backoff exponentiel.

        Trois tentatives aux timeouts (connexion, lecture) croissants
        (``ATTEMPT_TIMEOUTS``), séparées par des pauses exponentielles
        (``RETRY_BACKOFFS``). Sont retentés : timeouts, erreurs de connexion,
        429 et 5xx — les 429 respectent l'en-tête ``Retry-After`` sauf s'il
        dépasse ``MAX_RETRY_AFTER`` (auquel cas on abandonne tout de suite en
        ``gc_rate_limited``). Les autres statuts d'erreur (404, 401, 403…)
        échouent immédiatement, sans retry.
        """
        url = f'{self.BASE_URL}{code}'
        attempts = len(self.ATTEMPT_TIMEOUTS)
        pending_sleep: float | None = None

        for attempt in range(attempts):
            timeout = self.ATTEMPT_TIMEOUTS[attempt]
            if pending_sleep is not None:
                self._sleep(pending_sleep)
                pending_sleep = None

            logger.debug(f"Attempt {attempt + 1}/{attempts} for {code} with timeout {timeout}")
            backoff = self.RETRY_BACKOFFS[min(attempt, len(self.RETRY_BACKOFFS) - 1)]
            retries_left = attempt + 1 < attempts

            try:
                logger.debug(f"Fetching URL: {url}")
                resp = self.session.get(url, timeout=timeout)
                logger.debug(f"HTTP response status: {resp.status_code}")
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
                reason = 'timeout' if isinstance(e, requests.exceptions.Timeout) else 'connection error'
                if retries_left:
                    logger.warning(
                        f"{reason.capitalize()} on attempt {attempt + 1}/{attempts} for {code}, "
                        f"retrying in {backoff}s..."
                    )
                    pending_sleep = backoff
                    continue
                logger.error(f"All attempts failed for {code}: {e}")
                if isinstance(e, requests.exceptions.Timeout):
                    raise LookupError('gc_timeout') from e
                # Erreur de connexion persistante : comportement historique,
                # on propage l'exception d'origine.
                raise

            status = resp.status_code

            if status == 404:
                logger.warning(f"Geocache {code} not found (404)")
                raise LookupError('gc_not_found')

            if status == 429:
                retry_after = self._retry_after_seconds(resp)
                if retry_after is not None and retry_after > self.MAX_RETRY_AFTER:
                    logger.warning(
                        f"Rate limited on {code} with Retry-After {retry_after}s "
                        f"(> {self.MAX_RETRY_AFTER}s), giving up immediately"
                    )
                    raise LookupError('gc_rate_limited')
                if retries_left:
                    pause = min(max(retry_after, 0), self.MAX_RETRY_AFTER) if retry_after is not None else backoff
                    logger.warning(
                        f"Rate limited (429) on attempt {attempt + 1}/{attempts} for {code}, "
                        f"retrying in {pause}s..."
                    )
                    pending_sleep = pause
                    continue
                logger.error(f"Still rate limited after {attempts} attempts for {code}")
                raise LookupError('gc_rate_limited')

            if status in self.RETRYABLE_STATUSES:
                # 5xx : une nouvelle tentative a une chance d'aboutir.
                if retries_left:
                    logger.warning(
                        f"HTTP {status} on attempt {attempt + 1}/{attempts} for {code}, "
                        f"retrying in {backoff}s..."
                    )
                    pending_sleep = backoff
                    continue
                logger.error(f"HTTP {status} after {attempts} attempts for {code}")
                resp.raise_for_status()

            if not 200 <= status < 300:
                # 401, 403 et autres erreurs non retentables : échec immédiat.
                resp.raise_for_status()

            return resp.text

        raise RuntimeError(f"Unexpected error scraping {code}")  # pragma: no cover - la boucle retourne ou lève toujours

    def scrape_owner_identity(self, gc_code: str) -> tuple[str | None, str | None]:
        """Pseudo et GUID du propriétaire, sans analyser tout le listing.

        Sert au rattrapage à la demande : les géocaches importées avant l'ajout
        de ``owner_guid`` n'ont pas de GUID en base, et un rafraîchissement
        complet serait disproportionné pour aller chercher un seul champ.
        """
        code = self.validate_gc_code(gc_code)
        logger.info(f"Fetching owner identity for {code}")
        soup = BeautifulSoup(self.fetch_listing_html(code), _BS4_PARSER)

        owner_name = None
        owner_div = soup.find('div', {'id': 'ctl00_ContentBody_mcd1'})
        if owner_div:
            owner_link = owner_div.find('a')
            if owner_link:
                owner_name = owner_link.get_text(strip=True)
        return owner_name, extract_owner_guid(soup)

    def scrape(self, gc_code: str) -> ScrapedGeocache:
        code = self.validate_gc_code(gc_code)
        logger.info(f"Scraping geocache {code}")
        url = f'{self.BASE_URL}{code}'

        html = self.fetch_listing_html(code)

        logger.debug(f"Parsing HTML for {code}")
        soup = BeautifulSoup(html, _BS4_PARSER)
        validate_listing_page(code, html, soup)

        name = extract_name(soup, code)
        owner_text = extract_owner_name(soup, code)
        owner_guid = extract_owner_guid(soup)
        logger.debug(f"[{code}] Owner guid: {owner_guid}")
        type_text = extract_cache_type(soup, code)
        size_text = extract_size(soup, code)
        difficulty, terrain = extract_difficulty_terrain(soup, code)

        coordinates = extract_coordinates(soup, html, code)
        coordinates_raw = coordinates['coordinates_raw']
        latitude = coordinates['latitude']
        longitude = coordinates['longitude']
        is_corrected = coordinates['is_corrected']
        original_latitude = coordinates['original_latitude']
        original_longitude = coordinates['original_longitude']
        original_coordinates_raw = coordinates['original_coordinates_raw']

        placed_at, placed_raw = extract_placed_at(soup)
        status, finds_count = extract_status_and_counts(soup, code)
        description_html, description_raw = extract_description(html, soup)

        # Hints
        hints = None
        hint_div = soup.find('div', {'id': 'div_hint'})
        if hint_div:
            # Pas get_text(strip=True) : il concatène les nœuds texte sans
            # séparateur et perd les sauts de ligne des indices multi-lignes.
            hints = html_to_text_with_linebreaks(hint_div.decode_contents())

        attributes: list[dict] = extract_attributes(soup)
        favorites_count = extract_favorites_count(soup)
        logs_count = extract_logs_count(soup)
        waypoints = extract_waypoints(soup)
        checkers = extract_checkers(soup, url)
        images: list[dict] = extract_listing_images(soup, description_html, url)
        found, found_raw = extract_found_status(soup, code)
        found_date = None

        date_order = infer_gc_date_order(placed_raw, found_raw)
        if placed_at is None:
            placed_at = parse_gc_date(placed_raw, date_order)
        if found and found_date is None:
            found_date = parse_gc_date(found_raw, date_order)

        # Les vraies pages listing comportent toujours ces champs pour un
        # utilisateur connecté, et les pages invalides sont déjà rejetées par
        # validate_listing_page : un champ manquant signale donc soit une
        # dérive structurelle de Geocaching.com, soit une session expirée.
        # C'est le signal à surveiller en production — en un seul warning.
        missing = []
        if latitude is None or longitude is None:
            missing.append('coordonnées')
        if difficulty is None:
            missing.append('difficulté')
        if terrain is None:
            missing.append('terrain')
        if not type_text:
            missing.append('type')
        if not owner_text:
            missing.append('propriétaire')
        if not description_html:
            missing.append('description')
        if name == code:
            missing.append('nom')
        if missing:
            logger.warning(
                f"[{code}] champs critiques non extraits : {', '.join(missing)} — "
                "la structure de la page Geocaching.com a peut-être changé "
                "(ou la session n'est plus connectée)"
            )

        scraped = ScrapedGeocache(
            gc_code=code, name=name, url=url, type=type_text, size=size_text,
            owner=owner_text, owner_guid=owner_guid,
            difficulty=difficulty, terrain=terrain,
            latitude=latitude, longitude=longitude, placed_at=placed_at,
            status=status, coordinates_raw=coordinates_raw, is_corrected=is_corrected,
            original_latitude=original_latitude, original_longitude=original_longitude,
            original_coordinates_raw=original_coordinates_raw,
            description_html=description_html, description_raw=description_raw,
            hints=hints, attributes=attributes or None,
            favorites_count=favorites_count, logs_count=logs_count, finds_count=finds_count,
            images=images or None, waypoints=waypoints, checkers=checkers,
            # Passer aussi le statut trouvé
            # types stables: Optional[bool]/Optional[datetime]
            **({'found': found} if found is not None else {}),
            **({'found_date': found_date} if found_date is not None else {}),
        )

        listing_imgs = [i for i in (images or []) if i.get('type') == 'listing']
        owner_imgs = [i for i in (images or []) if i.get('type') == 'owner']
        spoiler_imgs = [i for i in (images or []) if i.get('type') == 'spoiler']
        logger.info(
            "[scraper] %s: %d image(s) au total — listing=%d, owner=%d, spoiler=%d",
            code, len(images or []), len(listing_imgs), len(owner_imgs), len(spoiler_imgs),
        )
        logger.info(f"Successfully scraped {code}: name='{name}', owner='{owner_text}', type='{type_text}', size='{size_text}', difficulty={difficulty}, terrain={terrain}, coords={latitude},{longitude}, favs={favorites_count}, logs={logs_count}, finds={finds_count}")
        return scraped


