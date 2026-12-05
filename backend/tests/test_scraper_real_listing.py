# -*- coding: utf-8 -*-
"""Test end-to-end du scraper sur une VRAIE page listing Geocaching.com.

Contrairement aux fragments synthétiques de ``test_geocaching_scraper.py``, la
fixture ``fixtures/listing_GC40.html`` est une page complète capturée avec une
session authentifiée. Elle sert de canari : si Geocaching.com change la
structure de ses pages, ce test casse avant que les imports réels ne produisent
des caches fantômes.

Les assertions sont STRUCTURELLES (types, plages, formats) et non des valeurs
exactes : les favoris, les compteurs de logs et la date de trouvaille dérivent
avec le temps et ne doivent pas faire échouer le test.

Régénération de la fixture
--------------------------
1. Capturer la page avec la session authentifiée de l'app, UNE requête :

       python -c "import sys; sys.path.insert(0, '.')
       from gc_backend.services.geocaching_auth import get_auth_service
       from gc_backend.geocaches.scraper import GeocachingScraper
       auth = get_auth_service(); session = auth.get_session()
       assert auth.is_logged_in(), 'pas de session valide'
       html = GeocachingScraper(session=session).fetch_listing_html('GC40')
       open('_raw_gc40.html', 'w', encoding='utf-8').write(html)"

   (écrire le HTML brut HORS du repo, le supprimer après assainissement)

2. Assainir avant tout commit — ce qui a été masqué dans la fixture actuelle :
   - ``username`` du compte (chromeSettings) -> ``geouser``
   - ``userPublicGuid`` du compte -> GUID neutre à zéros
   - ``accountId`` (chromeSettings et ``userInfo = {ID: ...}``) -> 1000001
   - ``avatarUrl`` personnelle -> avatar neutre à GUID zéros
   - ``userToken`` de session (credential API, 167 caractères) -> jeton factice
   - ``findCount`` / ``hideCount`` / ``dateJoined`` personnels -> valeurs neutres
   - ``__RequestVerificationToken`` de session -> valeur factice
   Ne pas oublier de vérifier ``userDefinedCoords`` : si ``isUserDefined:true``,
   remplacer ``newLatLng`` par ``oldLatLng`` (absent ici : pas de coordonnées
   corrigées personnelles sur cette cache).
   CONSERVÉ volontairement : le bandeau ``foundStatus`` (statut trouvé
   personnel) — il enrichit la fixture et divulgue peu.
   Vérification obligatoire : grep zéro occurrence du pseudo avant commit, et
   ``validate_listing_page`` doit accepter la fixture.

3. Écrire le résultat dans ``tests/fixtures/listing_GC40.html`` (utf-8) —
   jamais de HTML brut non assaini dans le repo.
"""
import logging
import re
from pathlib import Path

import requests

from gc_backend.geocaches.scraper import GeocachingScraper

FIXTURE_PATH = Path(__file__).parent / 'fixtures' / 'listing_GC40.html'
FIXTURE_GC_CODE = 'GC40'

KNOWN_CACHE_TYPES = {
    'Traditional', 'Multi', 'Virtual', 'Letterbox Hybrid', 'Event', 'Mystery',
    'Webcam', 'Locationless', 'CITO', 'Earthcache', 'Mega-Event', 'Wherigo',
    'Groundspeak HQ', 'Giga-Event',
}

GUID_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', re.I)


class _FakeResponse:
    def __init__(self, text: str, status_code: int = 200, headers: dict | None = None) -> None:
        self.text = text
        self.status_code = status_code
        self.headers = headers or {}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f'{self.status_code} Error', response=self)
        return None


class _FakeSession:
    def __init__(self, html: str) -> None:
        self.html = html

    def get(self, url: str, timeout=None) -> _FakeResponse:
        return _FakeResponse(self.html)


def _load_fixture() -> str:
    return FIXTURE_PATH.read_text(encoding='utf-8')


def _scrape_fixture():
    html = _load_fixture()
    scraper = GeocachingScraper(session=_FakeSession(html))
    return scraper.scrape(FIXTURE_GC_CODE), html


def test_real_listing_scrapes_without_error_and_has_structural_shape():
    geocache, html = _scrape_fixture()

    # Identité : le nom ne retombe pas sur le code GC (fallback d'échec).
    assert geocache.name
    assert geocache.name != geocache.gc_code

    # Type et taille dans le vocabulaire connu / non vide.
    assert geocache.type in KNOWN_CACHE_TYPES
    assert geocache.size

    # Difficulté et terrain dans la plage Geocaching (1 à 5 par pas de 0.5).
    assert isinstance(geocache.difficulty, float)
    assert 1.0 <= geocache.difficulty <= 5.0
    assert isinstance(geocache.terrain, float)
    assert 1.0 <= geocache.terrain <= 5.0

    # Coordonnées plausibles.
    assert isinstance(geocache.latitude, float)
    assert isinstance(geocache.longitude, float)
    assert -90.0 <= geocache.latitude <= 90.0
    assert -180.0 <= geocache.longitude <= 180.0

    # Propriétaire et GUID au format attendu.
    assert geocache.owner
    assert geocache.owner_guid is not None
    assert GUID_RE.match(geocache.owner_guid)

    # Attributs : la fixture en porte, chacun a un nom et un signe booléen.
    assert geocache.attributes
    for attribute in geocache.attributes:
        assert attribute.get('name')
        assert isinstance(attribute.get('is_negative'), bool)

    # Images : la galerie de cette fixture est peuplée ; URLs toutes absolues.
    assert geocache.images
    for image in geocache.images:
        assert image.get('url', '').startswith('http')

    # Waypoints additionnels : cette fixture n'en a pas (la cache n'en définit
    # pas). Si un jour la fixture est régénérée avec une cache qui en porte,
    # chaque waypoint doit avoir des coordonnées exploitables.
    fixture_has_waypoints = 'ctl00_ContentBody_Waypoints' in html and geocache.waypoints
    if fixture_has_waypoints:
        for waypoint in geocache.waypoints:
            has_coords = waypoint.get('latitude') is not None and waypoint.get('longitude') is not None
            assert has_coords or waypoint.get('gc_coords')

    # Contenu textuel : description non vide, hint str ou None, compteurs entiers.
    assert geocache.description_html
    assert geocache.hints is None or isinstance(geocache.hints, str)
    assert isinstance(geocache.favorites_count, int)
    assert geocache.favorites_count >= 0

    # Statut trouvé : la fixture porte le bandeau foundStatus (conservé lors de
    # l'assainissement), donc le scraper doit trancher — pas rester indéterminé.
    fixture_has_found_banner = 'foundStatus' in html
    assert isinstance(geocache.found, bool) or not fixture_has_found_banner


def test_real_listing_emits_no_warning_during_scrape(caplog):
    """La fixture authentifiée est complète : aucun signal de dérive ne doit apparaître."""
    with caplog.at_level(logging.WARNING, logger='gc_backend.geocaches.scraper'):
        _scrape_fixture()

    warnings = [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert warnings == []


def test_real_listing_fixture_identity_is_pinned():
    """Pin les valeurs stables de la fixture pour détecter une substitution accidentelle."""
    geocache, _ = _scrape_fixture()
    assert geocache.gc_code == 'GC40'
    assert geocache.type == 'Traditional'
