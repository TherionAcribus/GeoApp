"""
Couverture par cache des analyses « qui a trouvé quoi ».

Ces tests visent les bugs d'origine :

1. un scan limité à un périmètre (sortie) rendait toute la zone « obsolète »
   et ses absences restaient des inconnues — la couverture étant binaire par
   (ami, zone) avec une signature de boîte incomparable ;
2. une zone dispersée (plusieurs clusters) ne pouvait jamais être « fraîche » :
   l'état des scans disait « obsolète » pendant que le re-scan répondait
   « déjà analysés récemment » ;
3. le ``replace_scope`` construit à partir des seules trouvailles ne retirait
   jamais une trouvaille périmée.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import pytest

from gc_backend import create_app
from gc_backend.database import db
from gc_backend.geocaches.models import Geocache
from gc_backend.models import FriendFind, FriendScanCoverage, Zone
from gc_backend.services.geocaching_friend_finds import (
    GeocachingFriendFindsClient,
    fresh_coverage_codes,
    store_finds,
)


# Coordonnées du catalogue de test (identiques à la fixture).
COORDS = {
    'GC1': (49.21, 6.11),
    'GC2': (49.35, 6.30),
    'GC3': (49.50, 6.50),
    'GCA': (49.21, 6.11),
    'GCB': (43.21, 3.11),
}


# ------------------------------------------------------------------ Fakes

class _FakeResponse:
    def __init__(self, payload=None, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def json(self):
        if self._payload is None:
            raise ValueError('no json')
        return self._payload


class _FakeSearchSession:
    """Renvoie tout le catalogue, filtré par boîte, nfb ou fb selon les params."""

    def __init__(self, catalogue: dict[str, list[str]], coords: dict[str, tuple[float, float]] | None = None):
        self.catalogue = catalogue
        # Coordonnées des caches du catalogue : sans elles, le filtre `box`
        # des requêtes est ignoré (comportement historique du fake).
        self.coords = coords or {}
        self.calls: list[dict] = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(dict(params or {}))
        codes = list(self.catalogue['*'])
        # Filtre de boîte : lat_max,lon_min,lat_min,lon_max — c'est lui qui
        # distingue un scan de périmètre d'un scan de zone entière.
        box = (params or {}).get('box')
        if box and self.coords:
            lat_max, lon_min, lat_min, lon_max = [float(x) for x in box.split(',')]
            codes = [
                c for c in codes
                if c in self.coords
                and lat_min <= self.coords[c][0] <= lat_max
                and lon_min <= self.coords[c][1] <= lon_max
            ]
        nfb = (params or {}).get('nfb')
        if nfb:
            codes = [c for c in codes if c not in self.catalogue.get(nfb, [])]
        fb = (params or {}).get('fb')
        if fb:
            codes = [c for c in codes if c in self.catalogue.get(fb, [])]
        skip = int((params or {}).get('skip', 0))
        take = int((params or {}).get('take', 100))
        page = codes[skip:skip + take]
        return _FakeResponse({'total': len(codes), 'results': [{'code': c} for c in page]})


def _session(catalogue):
    """Session fake conscientes des boîtes : le filtre `box` y est honoré."""
    return _FakeSearchSession(catalogue, coords=COORDS)


def _client(session):
    return GeocachingFriendFindsClient(
        session=session, min_interval=0, retry_delays=(), sleep=lambda _s: None
    )


class _LoggedInAuth:
    def is_logged_in(self) -> bool:
        return True


@dataclass
class _FakeFriend:
    username: str


@dataclass
class _FakeFriendsResult:
    friends: list[_FakeFriend]
    fetched_at: datetime


class _FakeFriendsClient:
    def __init__(self, usernames: list[str]):
        self._usernames = usernames

    def get_friends(self, force_refresh: bool = False):
        return _FakeFriendsResult(
            friends=[_FakeFriend(u) for u in self._usernames],
            fetched_at=datetime.now(timezone.utc),
        )


def _parse_ndjson(response) -> list[dict]:
    import json
    lines = response.data.decode('utf-8').strip().split('\n')
    return [json.loads(line) for line in lines if line.strip()]


def _run_scan(client, payload) -> list[dict]:
    """Poste un scan et **consomme** le stream : la réponse est un générateur
    paresseux, le scan ne s'exécute que si on lit les lignes."""
    return _parse_ndjson(client.post('/api/friends/finds/sync-zone-stream', json=payload))


# ------------------------------------------------------------------ Fixture

@pytest.fixture
def app():
    app = create_app()
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'

    with app.app_context():
        db.create_all()
        zone = Zone(name='Z1')
        db.session.add(zone)
        db.session.flush()
        # Caches espacées bien au-delà de la marge de boîte (~1 km) : un scan
        # de périmètre sur l'une ne balaie pas les autres, ce qui rend la
        # couverture partielle observable.
        db.session.add_all([
            Geocache(gc_code='GC1', name='Un', type='Mystery', zone_id=zone.id,
                     latitude=49.21, longitude=6.11),
            Geocache(gc_code='GC2', name='Deux', type='Traditional', zone_id=zone.id,
                     latitude=49.35, longitude=6.30),
            Geocache(gc_code='GC3', name='Trois', type='Multi', zone_id=zone.id,
                     latitude=49.50, longitude=6.50),
        ])
        db.session.commit()
        app.zone_id = zone.id
        yield app
        db.session.remove()
        db.drop_all()


def _patch(app, monkeypatch, session, friends):
    import gc_backend.blueprints.friends as blueprint
    import gc_backend.services.geocaching_friend_finds as finds_module
    import gc_backend.services.geocaching_friends as friends_module

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedInAuth())
    monkeypatch.setattr(finds_module, '_client', _client(session))
    monkeypatch.setattr(friends_module, 'get_friends_client',
                        lambda: _FakeFriendsClient(friends))


# ------------------------------------------------------- Bug 1 : périmètre

def test_subset_scan_writes_coverage_for_the_perimeter(app, monkeypatch):
    """Un scan limité à {GC1} couvre GC1 — et seulement GC1."""
    session = _session({
        '*': ['GC1', 'GC2', 'GC3'],
        'ami1': [],
    })
    _patch(app, monkeypatch, session, ['ami1'])

    _run_scan(app.test_client(), {'zone_id': app.zone_id, 'gc_codes': ['GC1']})

    covered = fresh_coverage_codes(['ami1'], {'GC1', 'GC2', 'GC3'})
    assert covered.get('ami1') == {'GC1'}


def test_subset_scan_does_not_invalidate_whole_zone(app, monkeypatch):
    """Le scénario du bug : scan complet puis scan de périmètre — la zone
    reste entièrement couverte, et le périmètre est exploitable."""
    session = _session({
        '*': ['GC1', 'GC2', 'GC3'],
        'ami1': ['GC2'],
    })
    _patch(app, monkeypatch, session, ['ami1'])
    client = app.test_client()

    # 1. Scan complet de la zone.
    _run_scan(client, {'zone_id': app.zone_id})
    assert fresh_coverage_codes(['ami1'], {'GC1', 'GC2', 'GC3'}).get('ami1') == {'GC1', 'GC2', 'GC3'}

    # 2. Scan d'un périmètre de sortie (GC1 seule) : avant le correctif,
    #    la signature de boîte du périmètre écrasait celle de la zone et tout
    #    passait « obsolète ». La couverture complète doit survivre.
    _run_scan(client, {'zone_id': app.zone_id, 'gc_codes': ['GC1'], 'force_all': True})
    assert fresh_coverage_codes(['ami1'], {'GC1', 'GC2', 'GC3'}).get('ami1') == {'GC1', 'GC2', 'GC3'}

    # 3. Et le scan complet n'est pas relancé inutilement : l'ami est sauté.
    events = _run_scan(client, {'zone_id': app.zone_id})
    assert events[0]['skipped'] == 1
    assert events[0]['to_scan'] == 0


def test_scans_endpoint_reports_covered_codes(app, monkeypatch):
    """L'endpoint /scans expose la couverture fraîche par cache."""
    session = _session({
        '*': ['GC1', 'GC2', 'GC3'],
        'ami1': [],
    })
    _patch(app, monkeypatch, session, ['ami1'])
    client = app.test_client()

    _run_scan(client, {'zone_id': app.zone_id, 'gc_codes': ['GC1']})

    payload = client.get(f'/api/friends/finds/zone/{app.zone_id}/scans').get_json()
    scan = next(s for s in payload['scans'] if s['friend'] == 'ami1')
    assert scan['covered_codes'] == ['GC1']
    assert scan['covered_count'] == 1
    # GC2 et GC3 manquent : la zone n'est pas entièrement couverte.
    assert scan['is_stale'] is True


# ---------------------------------------------- Bug 2 : zone multi-clusters

def test_multi_cluster_zone_becomes_and_stays_fresh(app, monkeypatch):
    """Une zone dispersée en deux clusters : après un scan complet, l'ami est
    sauté — avant, la signature d'un seul cluster ne correspondait jamais à
    celle de la zone entière et tout restait « obsolète »."""
    # Deux caches très éloignées : le clustering produit deux boîtes.
    zone2 = Zone(name='Dispersée')
    db.session.add(zone2)
    db.session.flush()
    db.session.add_all([
        Geocache(gc_code='GCA', name='Nord', type='Traditional', zone_id=zone2.id,
                 latitude=49.21, longitude=6.11),
        Geocache(gc_code='GCB', name='Sud', type='Traditional', zone_id=zone2.id,
                 latitude=43.21, longitude=3.11),
    ])
    db.session.commit()

    session = _session({
        '*': ['GCA', 'GCB'],
        'ami1': [],
    })
    _patch(app, monkeypatch, session, ['ami1'])
    client = app.test_client()

    events = _run_scan(client, {'zone_id': zone2.id})
    # Le scan a bien tourné en multi-clusters (ou en une boîte selon le
    # clustering — peu importe : la couverture est ce qui compte).
    assert events[-1]['phase'] == 'done'

    # La zone entière est couverte, indépendamment des boîtes.
    assert fresh_coverage_codes(['ami1'], {'GCA', 'GCB'}).get('ami1') == {'GCA', 'GCB'}

    # Relancer ne re-scanne pas : la contradiction « obsolète mais déjà
    # analysé » disparaît — l'ami est sauté, sans scan forcé.
    events = _run_scan(client, {'zone_id': zone2.id})
    assert events[0]['skipped'] == 1
    assert events[0]['to_scan'] == 0

    # Et l'endpoint /scans confirme : pas obsolète.
    payload = client.get(f'/api/friends/finds/zone/{zone2.id}/scans').get_json()
    scan = next(s for s in payload['scans'] if s['friend'] == 'ami1')
    assert scan['is_stale'] is False
    assert sorted(scan['covered_codes']) == ['GCA', 'GCB']


# ------------------------------------------------- Scans tronqués

def test_truncated_scan_writes_no_coverage(app, monkeypatch):
    """Un scan tronqué (pagination plafonnée) ne prouve rien sur les caches
    non vues : aucune couverture ne doit être écrite."""
    import gc_backend.services.geocaching_friend_finds as finds_module
    from gc_backend.services.geocaching_friend_finds import FriendFindsResult

    _patch(app, monkeypatch, _session({'*': ['GC1'], 'ami1': []}), ['ami1'])

    # Forcer un résultat tronqué.
    class _TruncatingClient:
        def find_codes_found_by_multi(self, friend, boxes):
            return FriendFindsResult(
                friend_username=friend,
                found_codes=set(),
                zone_codes_count=3,
                truncated=True,
                summaries={},
                baseline_codes={'GC1', 'GC2', 'GC3'},
            )

    monkeypatch.setattr(finds_module, '_client', _TruncatingClient())

    _run_scan(app.test_client(), {'zone_id': app.zone_id, 'force_all': True})

    assert FriendScanCoverage.query.count() == 0


def test_logbook_scan_covers_only_successful_caches(app, monkeypatch):
    """Le logbook écrit la couverture cache par cache : une cache en échec
    (sf=true, userToken) reste une inconnue, les autres sont couvertes —
    y compris quand le scan est globalement « partiel »."""
    import json
    import gc_backend.blueprints.friends as blueprint

    def _fake_scan(*a, **k):
        if False:
            yield
        return {
            'scanned': 2,
            'friend_finds': {'ami1': ['GC1']},
            'errors': ['GC3'],
            'covered': ['GC1', 'GC2'],
            'rate_limited': False,
        }

    monkeypatch.setattr(blueprint, 'iter_finds_via_logbook', _fake_scan)

    from gc_backend.services.geocaching_friend_finds import ZoneBox
    box = ZoneBox(lat_max=49.3, lon_min=6.0, lat_min=49.2, lon_max=6.2)
    list(blueprint._generate_logbook_scan(
        app.zone_id, ['GC1', 'GC2', 'GC3'], ['ami1'], 0, box, 1, 1, ['ami1'],
    ))

    covered = fresh_coverage_codes(['ami1'], {'GC1', 'GC2', 'GC3'})
    assert covered.get('ami1') == {'GC1', 'GC2'}  # GC3 en échec : pas couverte


# ------------------------------------------------- Bug 5 : replace_scope

def test_stale_find_removed_on_rescan(app, monkeypatch):
    """Une trouvaille déduite puis absente du nouveau scan perd sa preuve
    zone_search : le replace_scope — la vraie référence balayée, pas les
    seules trouvailles — doit la retirer."""
    session = _session({
        '*': ['GC1', 'GC2', 'GC3'],
        'ami1': ['GC1'],
    })
    _patch(app, monkeypatch, session, ['ami1'])
    client = app.test_client()

    _run_scan(client, {'zone_id': app.zone_id, 'force_all': True})
    assert {f.gc_code for f in FriendFind.query.all()} == {'GC1'}

    # L'ami « perd » sa trouvaille (archivage, faux positif initial…).
    session.catalogue['ami1'] = []
    # Nouveau client : la baseline du premier scan est en cache mémoire.
    import gc_backend.services.geocaching_friend_finds as finds_module
    monkeypatch.setattr(finds_module, '_client', _client(session))

    _run_scan(client, {'zone_id': app.zone_id, 'force_all': True})
    assert FriendFind.query.count() == 0


# --------------------------------------- Bug 5 : purge dans le scan logbook

def _run_logbook(app, monkeypatch, scan_result, to_scan, all_friends, gc_codes=None):
    """Exécute un scan logbook simulé et consomme le générateur."""
    import gc_backend.blueprints.friends as blueprint
    from gc_backend.services.geocaching_friend_finds import ZoneBox

    def _fake_scan(*a, **k):
        if False:
            yield
        return scan_result

    monkeypatch.setattr(blueprint, 'iter_finds_via_logbook', _fake_scan)
    gc_codes = gc_codes or ['GC1', 'GC2']
    box = ZoneBox(lat_max=49.3, lon_min=6.0, lat_min=49.2, lon_max=6.2)
    list(blueprint._generate_logbook_scan(
        app.zone_id, gc_codes, to_scan, 0, box, len(gc_codes), 1, all_friends,
    ))


def test_logbook_scan_removes_stale_finds(app, monkeypatch):
    """Une trouvaille apprise par logbook dont le log a disparu est retirée
    au re-scan : la vérification sf=true est autoritaire sur les caches
    couvertes."""
    store_finds('ami1', ['GC1'], source='cache_logs')

    _run_logbook(app, monkeypatch, {
        'scanned': 2,
        'friend_finds': {},  # plus rien : le log de GC1 a été supprimé
        'errors': [],
        'covered': ['GC1', 'GC2'],
        'rate_limited': False,
    }, to_scan=['ami1'], all_friends=['ami1'])

    assert FriendFind.query.count() == 0


def test_logbook_scan_preserves_finds_on_uncovered_caches(app, monkeypatch):
    """Une cache en échec n'est pas couverte : la trouvaille qu'elle porte
    ne doit pas être purgée — le scan ne prouve rien sur elle."""
    store_finds('ami1', ['GC1', 'GC3'], source='cache_logs')

    _run_logbook(app, monkeypatch, {
        'scanned': 1,
        'friend_finds': {},
        'errors': ['GC3'],  # GC3 non vérifiée
        'covered': ['GC1'],
        'rate_limited': False,
    }, to_scan=['ami1'], all_friends=['ami1'], gc_codes=['GC1', 'GC3'])

    remaining = {row.gc_code for row in FriendFind.query.all()}
    assert remaining == {'GC3'}  # GC1 purgée, GC3 préservée


def test_logbook_purge_keeps_rows_confirmed_by_another_source(app, monkeypatch):
    """La purge ne retire que la preuve cache_logs : une trouvaille confirmée
    par le flux d'activité survit, amputée de sa source logbook."""
    store_finds('ami1', ['GC1'], source='cache_logs')
    store_finds('ami1', ['GC1'], source='activity')

    _run_logbook(app, monkeypatch, {
        'scanned': 1,
        'friend_finds': {},
        'errors': [],
        'covered': ['GC1'],
        'rate_limited': False,
    }, to_scan=['ami1'], all_friends=['ami1'], gc_codes=['GC1'])

    row = FriendFind.query.filter_by(gc_code='GC1').one()
    assert row.source == 'activity'


def test_logbook_purge_reaches_friends_skipped_as_fresh(app, monkeypatch):
    """Un ami sauté (couverture fraîche) mais vérifié par sf=true : ses
    trouvailles cache_logs périmées du périmètre sont purgées aussi, sinon
    la couverture écrite pour lui contredirait ses données."""
    store_finds('ami2', ['GC1'], source='cache_logs')

    # ami2 n'est pas dans to_scan (sauté), mais la liste d'amis le couvre.
    _run_logbook(app, monkeypatch, {
        'scanned': 1,
        'friend_finds': {},
        'errors': [],
        'covered': ['GC1'],
        'rate_limited': False,
    }, to_scan=['ami1'], all_friends=['ami1', 'ami2'], gc_codes=['GC1'])

    assert FriendFind.query.count() == 0

# ------------------------------------------------------- Purge des ex-amis

def test_purge_ex_friends_removes_all_their_data(app):
    """Les trouvailles, scans, couverture et activité d'un ex-ami sont purgées ;
    celles des amis actuels et mes propres logs sont épargnés."""
    from gc_backend.models import FriendActivity, FriendZoneScan
    from gc_backend.services.geocaching_friend_finds import purge_ex_friends, record_coverage
    from gc_backend.services.geocaching_friend_finds import record_scan
    from gc_backend.services.geocaching_friend_finds import ZoneBox

    box = ZoneBox(lat_max=49.3, lon_min=6.0, lat_min=49.2, lon_max=6.2)
    for username in ('ami_actuel', 'ex_ami'):
        store_finds(username, ['GC1'], source='zone_search')
        record_scan(username, zone_id=app.zone_id, box=box, found_count=1, baseline_total=1, zone_matches=1, truncated=False)
        record_coverage(username, ['GC1'])
    now = datetime.now(timezone.utc)
    db.session.add(FriendActivity(
        log_reference_code='GL1', activity_type=2, author_username='ex_ami',
        is_self=False, log_type_id=2, log_date=now, last_seen_at=now,
    ))
    db.session.add(FriendActivity(
        log_reference_code='GL2', activity_type=2, author_username='moi',
        is_self=True, log_type_id=2, log_date=now, last_seen_at=now,
    ))
    db.session.commit()

    purged = purge_ex_friends(['ami_actuel'])

    assert purged.get('friend_find') == 1
    assert purged.get('friend_zone_scan') == 1
    assert purged.get('friend_scan_coverage') == 1
    assert purged.get('friend_activity') == 1

    # ami_actuel est intact, mes logs aussi.
    assert {row.friend_username for row in FriendFind.query.all()} == {'ami_actuel'}
    assert FriendScanCoverage.query.count() == 1
    assert {row.author_username for row in FriendActivity.query.all()} == {'moi'}


def test_purge_ex_friends_nothing_when_everyone_is_current(app):
    """Liste conforme : aucune suppression."""
    from gc_backend.services.geocaching_friend_finds import purge_ex_friends

    store_finds('ami1', ['GC1'])

    assert purge_ex_friends(['ami1']) == {}
    assert FriendFind.query.count() == 1

