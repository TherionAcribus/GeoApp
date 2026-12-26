"""Route streaming NDJSON pour l'analyse « qui a trouvé quoi » d'une zone."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import pytest

from gc_backend import create_app
from gc_backend.database import db
from gc_backend.geocaches.models import Geocache
from gc_backend.models import FriendFind, FriendZoneScan, Zone
from gc_backend.services.geocaching_friend_finds import (
    GeocachingFriendFindsClient,
    ZoneBox,
)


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
    """Renvoie tout le catalogue, filtré par nfb ou fb selon les params."""

    def __init__(self, catalogue: dict[str, list[str]]):
        self.catalogue = catalogue
        self.calls: list[dict] = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(dict(params or {}))
        codes = list(self.catalogue['*'])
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
    reported_count: int | None = None
    pending_requests: int | None = None


class _FakeFriendsClient:
    def __init__(self, usernames: list[str]):
        self._usernames = usernames

    def get_friends(self, force_refresh: bool = False):
        return _FakeFriendsResult(
            friends=[_FakeFriend(u) for u in self._usernames],
            fetched_at=datetime.now(timezone.utc),
        )


# ------------------------------------------------------------------ Fixture

BOX = ZoneBox(lat_max=49.3, lon_min=6.0, lat_min=49.2, lon_max=6.2)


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
        db.session.add_all([
            Geocache(gc_code='GC1', name='Un', type='Mystery', zone_id=zone.id,
                     latitude=49.21, longitude=6.11),
            Geocache(gc_code='GC2', name='Deux', type='Traditional', zone_id=zone.id,
                     latitude=49.22, longitude=6.12),
        ])
        db.session.commit()
        app.zone_id = zone.id
        yield app
        db.session.remove()
        db.drop_all()


# ------------------------------------------------------------------ Tests

def _parse_ndjson(response) -> list[dict]:
    """Découpe une réponse streaming en liste d'objets JSON."""
    lines = response.data.decode('utf-8').strip().split('\n')
    return [__import__('json').loads(line) for line in lines if line.strip()]


def test_stream_rejects_invalid_payload(app):
    response = app.test_client().post('/api/friends/finds/sync-zone-stream', json={'zone_id': 'x'})
    assert response.status_code == 400
    assert response.get_json()['error'] == 'invalid_params'


def test_stream_rejects_missing_zone_id(app):
    response = app.test_client().post('/api/friends/finds/sync-zone-stream', json={})
    assert response.status_code == 400


def test_stream_rejects_when_not_authenticated(app, monkeypatch):
    import gc_backend.blueprints.friends as blueprint

    class _LoggedOutAuth:
        def is_logged_in(self) -> bool:
            return False

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedOutAuth())

    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream', json={'zone_id': app.zone_id}
    )
    assert response.status_code == 401


def _zone_box_for(app):
    """Calcule la vraie box de la zone (avec marge) pour matcher la route."""
    import gc_backend.blueprints.friends as blueprint
    return blueprint._zone_box(app.zone_id)


def test_stream_scans_all_friends(app, monkeypatch):
    import gc_backend.blueprints.friends as blueprint
    import gc_backend.services.geocaching_friend_finds as finds_module
    import gc_backend.services.geocaching_friends as friends_module

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedInAuth())

    session = _FakeSearchSession({
        '*': ['GC1', 'GC2'],
        'ami1': ['GC1'],
        'ami2': [],
    })
    monkeypatch.setattr(finds_module, '_client', _client(session))
    monkeypatch.setattr(friends_module, 'get_friends_client',
                        lambda: _FakeFriendsClient(['ami1', 'ami2']))

    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream',
        json={'zone_id': app.zone_id},
    )

    assert response.status_code == 200
    events = _parse_ndjson(response)

    phases = [e['phase'] for e in events]
    assert phases[0] == 'start'
    assert phases[-1] == 'done'
    assert 'progress' in phases

    start = events[0]
    assert start['total'] == 2
    assert start['to_scan'] == 2
    assert start['skipped'] == 0

    done = events[-1]
    assert done['scanned'] == 2
    assert done['with_friends'] >= 1  # GC1 trouvé par ami1

    # Les scans sont enregistrés en base.
    scans = FriendZoneScan.query.all()
    assert len(scans) == 2
    assert {s.friend_username for s in scans} == {'ami1', 'ami2'}

    # Les trouvailles sont stockées.
    finds = FriendFind.query.all()
    assert {f.gc_code for f in finds} == {'GC1'}


def test_stream_skips_fresh_scans(app, monkeypatch):
    import gc_backend.blueprints.friends as blueprint
    import gc_backend.services.geocaching_friend_finds as finds_module
    import gc_backend.services.geocaching_friends as friends_module

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedInAuth())

    # Pré-enregistrer une couverture fraîche pour ami1 sur les deux caches.
    from gc_backend.services.geocaching_friend_finds import record_coverage
    record_coverage('ami1', {'GC1', 'GC2'})

    session = _FakeSearchSession({
        '*': ['GC1', 'GC2'],
        'ami1': ['GC1'],
        'ami2': ['GC2'],
    })
    monkeypatch.setattr(finds_module, '_client', _client(session))
    monkeypatch.setattr(friends_module, 'get_friends_client',
                        lambda: _FakeFriendsClient(['ami1', 'ami2']))

    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream',
        json={'zone_id': app.zone_id},
    )

    events = _parse_ndjson(response)
    start = events[0]
    assert start['total'] == 2
    assert start['skipped'] == 1  # ami1 est frais
    assert start['to_scan'] == 1  # seul ami2 reste

    done = events[-1]
    assert done['scanned'] == 1
    assert done['skipped'] == 1


def test_stream_force_all_ignores_fresh_scans(app, monkeypatch):
    import gc_backend.blueprints.friends as blueprint
    import gc_backend.services.geocaching_friend_finds as finds_module
    import gc_backend.services.geocaching_friends as friends_module

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedInAuth())

    from gc_backend.services.geocaching_friend_finds import record_coverage
    record_coverage('ami1', {'GC1', 'GC2'})

    session = _FakeSearchSession({
        '*': ['GC1', 'GC2'],
        'ami1': ['GC1'],
        'ami2': [],
    })
    monkeypatch.setattr(finds_module, '_client', _client(session))
    monkeypatch.setattr(friends_module, 'get_friends_client',
                        lambda: _FakeFriendsClient(['ami1', 'ami2']))

    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream',
        json={'zone_id': app.zone_id, 'force_all': True},
    )

    events = _parse_ndjson(response)
    start = events[0]
    assert start['skipped'] == 0
    assert start['to_scan'] == 2


def test_stream_selected_fresh_friends_are_skipped(app, monkeypatch):
    """La couverture est par cache : un ami sélectionné explicitement dont le
    périmètre est déjà couvert frais n'a rien de nouveau à apprendre — il est
    sauté comme les autres. ``force_all`` reste la porte de secours."""
    import gc_backend.blueprints.friends as blueprint
    import gc_backend.services.geocaching_friend_finds as finds_module
    import gc_backend.services.geocaching_friends as friends_module

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedInAuth())

    from gc_backend.services.geocaching_friend_finds import record_coverage
    record_coverage('ami1', {'GC1', 'GC2'})

    session = _FakeSearchSession({
        '*': ['GC1', 'GC2'],
        'ami1': ['GC1'],
        'ami2': ['GC2'],
    })
    monkeypatch.setattr(finds_module, '_client', _client(session))
    monkeypatch.setattr(friends_module, 'get_friends_client',
                        lambda: _FakeFriendsClient(['ami1', 'ami2']))

    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream',
        json={'zone_id': app.zone_id, 'friends': ['ami1']},
    )

    events = _parse_ndjson(response)
    start = events[0]
    assert start['skipped'] == 1
    assert start['to_scan'] == 0

    done = events[-1]
    assert done['scanned'] == 0


def test_stream_selected_friend_scanned_when_coverage_incomplete(app, monkeypatch):
    """Un ami sélectionné dont la couverture est partielle est (re)scanné :
    c'est ce qui permet d'étendre le périmètre d'une sortie."""
    import gc_backend.blueprints.friends as blueprint
    import gc_backend.services.geocaching_friend_finds as finds_module
    import gc_backend.services.geocaching_friends as friends_module

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedInAuth())

    from gc_backend.services.geocaching_friend_finds import record_coverage
    record_coverage('ami1', {'GC1'})  # GC2 non couverte

    session = _FakeSearchSession({
        '*': ['GC1', 'GC2'],
        'ami1': ['GC1'],
        'ami2': ['GC2'],
    })
    monkeypatch.setattr(finds_module, '_client', _client(session))
    monkeypatch.setattr(friends_module, 'get_friends_client',
                        lambda: _FakeFriendsClient(['ami1', 'ami2']))

    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream',
        json={'zone_id': app.zone_id, 'friends': ['ami1']},
    )

    events = _parse_ndjson(response)
    start = events[0]
    assert start['skipped'] == 0
    assert start['to_scan'] == 1

    done = events[-1]
    assert done['scanned'] == 1


def test_stream_gc_codes_subset_scans_only_selected(app, monkeypatch):
    """Un sous-ensemble de gc_codes limite le scan aux caches sélectionnées."""
    import gc_backend.blueprints.friends as blueprint
    import gc_backend.services.geocaching_friend_finds as finds_module
    import gc_backend.services.geocaching_friends as friends_module

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedInAuth())

    session = _FakeSearchSession({
        '*': ['GC1', 'GC2'],
        'ami1': ['GC1'],
        'ami2': ['GC2'],
    })
    monkeypatch.setattr(finds_module, '_client', _client(session))
    monkeypatch.setattr(friends_module, 'get_friends_client',
                        lambda: _FakeFriendsClient(['ami1', 'ami2']))

    # Analyser seulement GC1.
    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream',
        json={'zone_id': app.zone_id, 'gc_codes': ['GC1']},
    )

    events = _parse_ndjson(response)
    start = events[0]
    # Le scan porte sur tous les amis, mais seulement 1 cache.
    assert start['total'] == 2
    done = events[-1]
    assert done['phase'] == 'done'
    assert done['scanned'] >= 1

    # Les zone_matches ne doivent compter que GC1 (la sélection).
    progress_events = [e for e in events if e['phase'] == 'progress']
    for pe in progress_events:
        # zone_matches <= 1 car seule GC1 est dans la sélection.
        assert pe['zone_matches'] <= 1


def test_stream_gc_codes_subset_skip_uses_per_cache_coverage(app, monkeypatch):
    """Le skip est par cache : une couverture qui ne vaut que pour GC1 ne
    suffit pas pour le périmètre complet, mais suffit pour un scan limité
    à GC1 — c'est toute la différence avec l'ancienne signature de boîte."""
    import gc_backend.blueprints.friends as blueprint
    import gc_backend.services.geocaching_friend_finds as finds_module
    import gc_backend.services.geocaching_friends as friends_module

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedInAuth())

    from gc_backend.services.geocaching_friend_finds import record_coverage
    record_coverage('ami1', {'GC1'})  # GC1 seule

    session = _FakeSearchSession({
        '*': ['GC1', 'GC2'],
        'ami1': ['GC1'],
        'ami2': ['GC2'],
    })
    monkeypatch.setattr(finds_module, '_client', _client(session))
    monkeypatch.setattr(friends_module, 'get_friends_client',
                        lambda: _FakeFriendsClient(['ami1']))

    # Scan limité à GC1 : la couverture suffit, ami1 est sauté.
    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream',
        json={'zone_id': app.zone_id, 'gc_codes': ['GC1']},
    )
    events = _parse_ndjson(response)
    assert events[0]['skipped'] == 1
    assert events[0]['to_scan'] == 0

    # Scan de la zone entière : GC2 manque, ami1 est scanné.
    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream',
        json={'zone_id': app.zone_id},
    )
    events = _parse_ndjson(response)
    assert events[0]['skipped'] == 0
    assert events[0]['to_scan'] == 1


def test_stream_empty_friends_list(app, monkeypatch):
    import gc_backend.blueprints.friends as blueprint
    import gc_backend.services.geocaching_friend_finds as finds_module
    import gc_backend.services.geocaching_friends as friends_module

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedInAuth())
    session = _FakeSearchSession({'*': ['GC1', 'GC2']})
    monkeypatch.setattr(finds_module, '_client', _client(session))
    monkeypatch.setattr(friends_module, 'get_friends_client',
                        lambda: _FakeFriendsClient([]))

    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream',
        json={'zone_id': app.zone_id},
    )

    events = _parse_ndjson(response)
    assert len(events) == 1
    assert events[0]['phase'] == 'done'
    assert events[0]['scanned'] == 0


def test_stream_all_fresh_emits_done(app, monkeypatch):
    import gc_backend.blueprints.friends as blueprint
    import gc_backend.services.geocaching_friend_finds as finds_module
    import gc_backend.services.geocaching_friends as friends_module

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedInAuth())

    from gc_backend.services.geocaching_friend_finds import record_coverage
    record_coverage('ami1', {'GC1', 'GC2'})
    record_coverage('ami2', {'GC1', 'GC2'})

    session = _FakeSearchSession({'*': ['GC1', 'GC2']})
    monkeypatch.setattr(finds_module, '_client', _client(session))
    monkeypatch.setattr(friends_module, 'get_friends_client',
                        lambda: _FakeFriendsClient(['ami1', 'ami2']))

    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream',
        json={'zone_id': app.zone_id},
    )

    events = _parse_ndjson(response)
    # start + done, aucun progress.
    phases = [e['phase'] for e in events]
    assert phases == ['start', 'done']
    assert events[0]['skipped'] == 2
    assert events[0]['to_scan'] == 0
    assert events[-1]['scanned'] == 0


def test_stream_filters_selected_friends(app, monkeypatch):
    """Le paramètre friends[] filtre la liste d'amis à scanner."""
    import gc_backend.blueprints.friends as blueprint
    import gc_backend.services.geocaching_friend_finds as finds_module
    import gc_backend.services.geocaching_friends as friends_module

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedInAuth())

    session = _FakeSearchSession({
        '*': ['GC1', 'GC2'],
        'ami1': ['GC1'],
        'ami2': ['GC2'],
        'ami3': [],
    })
    monkeypatch.setattr(finds_module, '_client', _client(session))
    monkeypatch.setattr(friends_module, 'get_friends_client',
                        lambda: _FakeFriendsClient(['ami1', 'ami2', 'ami3']))

    # Ne scanner que ami1 et ami3 (pas ami2).
    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream',
        json={'zone_id': app.zone_id, 'friends': ['ami1', 'ami3']},
    )

    events = _parse_ndjson(response)
    start = events[0]
    assert start['total'] == 2  # 2 amis dans le sous-ensemble
    assert start['to_scan'] == 2
    assert start['skipped'] == 0

    done = events[-1]
    assert done['scanned'] == 2

    # Seuls ami1 et ami3 ont un scan enregistré.
    scans = {s.friend_username for s in FriendZoneScan.query.all()}
    assert scans == {'ami1', 'ami3'}


def test_stream_rejects_invalid_friends_param(app, monkeypatch):
    """friends doit être une liste, pas une chaîne."""
    import gc_backend.blueprints.friends as blueprint

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedInAuth())

    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream',
        json={'zone_id': app.zone_id, 'friends': 'ami1'},
    )
    assert response.status_code == 400
    assert response.get_json()['error'] == 'invalid_params'


def test_stream_empty_friends_subset_emits_done(app, monkeypatch):
    """Une liste friends vide → 0 amis à scanner, done immédiat."""
    import gc_backend.blueprints.friends as blueprint
    import gc_backend.services.geocaching_friend_finds as finds_module
    import gc_backend.services.geocaching_friends as friends_module

    monkeypatch.setattr(blueprint, 'get_auth_service', lambda: _LoggedInAuth())
    session = _FakeSearchSession({'*': ['GC1', 'GC2']})
    monkeypatch.setattr(finds_module, '_client', _client(session))
    monkeypatch.setattr(friends_module, 'get_friends_client',
                        lambda: _FakeFriendsClient(['ami1', 'ami2']))

    response = app.test_client().post(
        '/api/friends/finds/sync-zone-stream',
        json={'zone_id': app.zone_id, 'friends': []},
    )

    events = _parse_ndjson(response)
    assert len(events) == 1
    assert events[0]['phase'] == 'done'
    assert events[0]['scanned'] == 0


# ---------------------------------------------------------- Chemin logbook

def test_logbook_scan_records_friends_without_finds(app, monkeypatch):
    """
    Le logbook (sf=true) couvre tous les amis du compte d'un coup : ceux qui
    n'ont rien trouvé doivent aussi recevoir un scan. Sinon ils restent
    « jamais analysés », sont re-scannés à chaque fois, et leurs « non
    trouvées » seraient affichées comme des inconnues dans la matrice.
    """
    import json
    import gc_backend.blueprints.friends as blueprint

    def _fake_scan(*a, **k):
        if False:
            yield  # transforme en générateur
        return {
            'scanned': 2,
            'friend_finds': {'ami1': ['GC1']},
            'errors': [],
            'covered': ['GC1', 'GC2'],
            'rate_limited': False,
        }

    monkeypatch.setattr(blueprint, 'iter_finds_via_logbook', _fake_scan)

    lines = list(blueprint._generate_logbook_scan(
        app.zone_id, ['GC1', 'GC2'], ['ami1', 'ami2'], 0, BOX, 2, 2,
    ))
    events = [json.loads(line) for line in lines]

    assert events[-1]['phase'] == 'done'
    assert [e['friend'] for e in events if e['phase'] == 'progress'] == ['ami1', 'ami2']

    scans = {s.friend_username: s for s in FriendZoneScan.query.all()}
    assert set(scans) == {'ami1', 'ami2'}
    assert scans['ami1'].found_count == 1
    assert scans['ami2'].found_count == 0
    assert all(not s.truncated for s in scans.values())


def test_logbook_scan_marks_partial_coverage(app, monkeypatch):
    """Un logbook interrompu (429, caches en échec) n'est pas une couverture fiable."""
    import gc_backend.blueprints.friends as blueprint

    def _fake_scan(*a, **k):
        if False:
            yield  # transforme en générateur
        return {
            'scanned': 1,
            'friend_finds': {'ami1': ['GC1']},
            'errors': ['GC2'],
            'covered': ['GC1'],
            'rate_limited': True,
        }

    monkeypatch.setattr(blueprint, 'iter_finds_via_logbook', _fake_scan)

    list(blueprint._generate_logbook_scan(
        app.zone_id, ['GC1', 'GC2'], ['ami1'], 0, BOX, 1, 1,
    ))

    scan = FriendZoneScan.query.filter_by(friend_username='ami1').one()
    assert scan.truncated is True


def test_logbook_scan_streams_cache_progress(app, monkeypatch):
    """
    La progression réelle est streamée : chaque cache traitée émet un
    événement 'cache' avec le code GC, avant les événements 'progress'
    par ami de la phase de persistance.
    """
    import json
    import gc_backend.blueprints.friends as blueprint

    def _fake_scan(zone_id, gc_codes):
        for i, code in enumerate(gc_codes, start=1):
            yield {'done': i, 'total': len(gc_codes), 'gc_code': code}
        return {
            'scanned': len(gc_codes),
            'friend_finds': {'ami1': ['GC1']},
            'errors': [],
            'covered': list(gc_codes),
            'rate_limited': False,
        }

    monkeypatch.setattr(blueprint, 'iter_finds_via_logbook', _fake_scan)

    lines = list(blueprint._generate_logbook_scan(
        app.zone_id, ['GC1', 'GC2'], ['ami1'], 0, BOX, 1, 1,
    ))
    events = [json.loads(line) for line in lines]

    cache_events = [e for e in events if e['phase'] == 'cache']
    assert [(e['done'], e['total'], e['gc_code']) for e in cache_events] == [
        (1, 2, 'GC1'),
        (2, 2, 'GC2'),
    ]
    # Les événements 'cache' précèdent la persistance et le bilan.
    assert events[-1]['phase'] == 'done'
    first_progress = next(i for i, e in enumerate(events) if e['phase'] == 'progress')
    assert all(i < first_progress for i, e in enumerate(events) if e['phase'] == 'cache')


def test_logbook_scan_reports_created_finds_accurately(app, monkeypatch):
    """
    Bug : le compte rendu affichait « 0 nouvelle » systématiquement — les
    trouvailles étaient enregistrées deux fois (dans le service puis dans
    l'orchestrateur), et la seconde passe ne voyait que des « déjà connues ».
    """
    import json
    import gc_backend.blueprints.friends as blueprint

    def _fake_scan(*a, **k):
        if False:
            yield
        return {
            'scanned': 2,
            'friend_finds': {'ami1': ['GC1']},
            'errors': [],
            'covered': ['GC1', 'GC2'],
            'rate_limited': False,
        }

    monkeypatch.setattr(blueprint, 'iter_finds_via_logbook', _fake_scan)

    lines = list(blueprint._generate_logbook_scan(
        app.zone_id, ['GC1', 'GC2'], ['ami1'], 0, BOX, 2, 2,
    ))
    events = [json.loads(line) for line in lines]

    progress = next(e for e in events if e['phase'] == 'progress' and e['friend'] == 'ami1')
    # Première analyse : la trouvaille de GC1 est nouvelle, pas « déjà connue ».
    assert (progress['created'], progress['known']) == (1, 0)

    # Seconde analyse : elle est connue — c'est là, et là seulement, que
    # « 0 nouvelle » est correct.
    lines = list(blueprint._generate_logbook_scan(
        app.zone_id, ['GC1', 'GC2'], ['ami1'], 0, BOX, 2, 2,
    ))
    events = [json.loads(line) for line in lines]
    progress = next(e for e in events if e['phase'] == 'progress' and e['friend'] == 'ami1')
    assert (progress['created'], progress['known']) == (0, 1)
