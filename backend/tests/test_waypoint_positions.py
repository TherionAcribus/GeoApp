import pytest

from gc_backend import create_app
from gc_backend.database import db
from gc_backend.geocaches.models import Geocache, GeocacheWaypoint
from gc_backend.models import Zone


@pytest.fixture
def app(monkeypatch):
    # La BDD est liée dans create_app : l'isolation doit être posée AVANT.
    monkeypatch.setenv('TESTING', '1')
    monkeypatch.setenv('GEOAPP_TEST_DATABASE_URI', 'sqlite:///:memory:')
    app = create_app()
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'

    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.engine.dispose()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def seeded_geocache(app):
    with app.app_context():
        zone = Zone(name='Waypoints test zone')
        db.session.add(zone)
        db.session.flush()

        gc = Geocache(
            gc_code='GCWPTS1',
            name='Cache waypoints',
            type='Mystery Cache',
            difficulty=3.0,
            terrain=2.0,
            zone_id=zone.id,
        )
        db.session.add(gc)
        db.session.commit()
        return gc.id


def _create(client, geocache_id, **payload):
    base = {'prefix': 'S1', 'lookup': 'S1', 'name': 'Stage 1', 'type': 'Physical Stage'}
    base.update(payload)
    return client.post(f'/api/geocaches/{geocache_id}/waypoints', json=base)


def _waypoint(app, waypoint_id):
    with app.app_context():
        return db.session.get(GeocacheWaypoint, waypoint_id)


@pytest.mark.parametrize('raw, lat, lon', [
    ("N 48° 51.123' E 002° 21.456'", pytest.approx(48.85205), pytest.approx(2.35760)),
    ("N 48° 51.123 E 002° 21.456", pytest.approx(48.85205), pytest.approx(2.35760)),  # sans apostrophe
    ("S 33° 52.000' W 151° 12.500'", pytest.approx(-33.8666667), pytest.approx(-151.2083333)),  # sud/ouest
    ("N 48° 51.123' O 002° 21.456'", pytest.approx(48.85205), pytest.approx(-2.35760)),  # O = Ouest
    ("48.852, 2.357", pytest.approx(48.852), pytest.approx(2.357)),  # décimal virgule
    ("48.852 2.357", pytest.approx(48.852), pytest.approx(2.357)),  # décimal espace
    ("-33.8666;151.2083", pytest.approx(-33.8666), pytest.approx(151.2083)),  # décimal point-virgule
    ("N 90° 00.000' E 180° 00.000'", pytest.approx(90.0), pytest.approx(180.0)),  # bornes exactes
])
def test_create_valid_positions(client, seeded_geocache, raw, lat, lon):
    resp = _create(client, seeded_geocache, gc_coords=raw)
    assert resp.status_code == 201
    body = resp.get_json()
    assert body['gc_coords'] == raw  # raw conservé tel quel
    assert body['latitude'] == lat
    assert body['longitude'] == lon


@pytest.mark.parametrize('raw', [
    "",                                   # vide
    "   ",
    "N 48° 60.000' E 002° 21.456'",       # minutes 60
    "N 48° 61.999' E 002° 21.456'",
    "N 91° 00.000' E 002° 21.456'",       # latitude hors bornes
    "N 48° 00.000' E 181° 00.000'",       # longitude hors bornes
    "91.0, 2.0",                          # décimal hors bornes
    "48.0, 181.0",
    "N 48° 51.ABC E 002° 21.DEF",         # formule -> jamais de parse partiel
    "N 48° AA.BBB E 002° CC.DDD",
    "N A8° 51.123 E 002° 21.456",         # lettre dans les degrés
    "N 48 51.123 E 002 21.456",           # degrés manquants
    "latitude 48 longitude 2",            # prose
    "N 48° 51.123",                       # moitié seule
    ",",
])
def test_create_invalid_positions_yield_nulls(client, seeded_geocache, raw):
    resp = _create(client, seeded_geocache, gc_coords=raw)
    assert resp.status_code == 201
    body = resp.get_json()
    assert body['gc_coords'] == raw
    assert body['latitude'] is None
    assert body['longitude'] is None


def test_create_formula_keeps_raw_and_null_pair(client, seeded_geocache):
    formula = "N 48° 51.(A+B) E 002° 21.(C*D)"
    resp = _create(client, seeded_geocache, gc_coords=formula)
    assert resp.status_code == 201
    body = resp.get_json()
    assert body['gc_coords'] == formula
    assert body['latitude'] is None
    assert body['longitude'] is None


def test_update_to_formula_nulls_pair_keeps_raw(client, seeded_geocache, app):
    resp = _create(client, seeded_geocache, gc_coords="N 48° 51.123' E 002° 21.456'")
    wp_id = resp.get_json()['id']

    formula = "N 48° 51.(A+B) E 002° 21.(C*D)"
    resp = client.put(
        f'/api/geocaches/{seeded_geocache}/waypoints/{wp_id}',
        json={'gc_coords': formula},
    )
    assert resp.status_code == 200
    wp = _waypoint(app, wp_id)
    assert wp.gc_coords == formula
    assert wp.latitude is None
    assert wp.longitude is None


def test_update_resolving_restores_pair(client, seeded_geocache, app):
    resp = _create(client, seeded_geocache, gc_coords="N 48° 51.(A+B) E 002° 21.(C*D)")
    wp_id = resp.get_json()['id']

    resp = client.put(
        f'/api/geocaches/{seeded_geocache}/waypoints/{wp_id}',
        json={'gc_coords': "S 33° 52.000' W 151° 12.500'"},
    )
    assert resp.status_code == 200
    wp = _waypoint(app, wp_id)
    assert wp.latitude == pytest.approx(-33.8666667)
    assert wp.longitude == pytest.approx(-151.2083333)


def test_update_clearing_coords_nulls_pair(client, seeded_geocache, app):
    resp = _create(client, seeded_geocache, gc_coords="N 48° 51.123' E 002° 21.456'")
    wp_id = resp.get_json()['id']

    resp = client.put(
        f'/api/geocaches/{seeded_geocache}/waypoints/{wp_id}',
        json={'gc_coords': ''},
    )
    assert resp.status_code == 200
    wp = _waypoint(app, wp_id)
    assert wp.gc_coords == ''
    assert wp.latitude is None
    assert wp.longitude is None


def test_update_omitted_coords_preserve_numeric_pair(client, seeded_geocache, app):
    resp = _create(client, seeded_geocache, gc_coords="N 48° 51.123' E 002° 21.456'")
    wp_id = resp.get_json()['id']

    resp = client.put(
        f'/api/geocaches/{seeded_geocache}/waypoints/{wp_id}',
        json={'name': 'Nouveau nom', 'note': 'repère derrière le chêne'},
    )
    assert resp.status_code == 200
    wp = _waypoint(app, wp_id)
    assert wp.name == 'Nouveau nom'
    assert wp.gc_coords == "N 48° 51.123' E 002° 21.456'"
    assert wp.latitude == pytest.approx(48.85205)
    assert wp.longitude == pytest.approx(2.35760)


def test_set_corrected_rejects_formula_waypoint(client, seeded_geocache):
    resp = _create(client, seeded_geocache, gc_coords="N 48° 51.(A+B) E 002° 21.(C*D)")
    wp_id = resp.get_json()['id']

    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/set-corrected-coords/{wp_id}',
        json={},
    )
    assert resp.status_code == 400


def test_push_rejects_formula_waypoint(client, seeded_geocache):
    resp = _create(client, seeded_geocache, gc_coords="N 48° 51.(A+B) E 002° 21.(C*D)")
    wp_id = resp.get_json()['id']

    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/waypoints/{wp_id}/push-coordinates',
        json={},
    )
    assert resp.status_code == 400


def test_create_rejects_non_string_gc_coords(client, seeded_geocache):
    resp = _create(client, seeded_geocache, gc_coords=['N 48', 'E 002'])
    assert resp.status_code == 400
    resp = _create(client, seeded_geocache, gc_coords=123)
    assert resp.status_code == 400


def test_update_rejects_non_string_gc_coords(client, seeded_geocache, app):
    resp = _create(client, seeded_geocache, gc_coords="N 48° 51.123' E 002° 21.456'")
    wp_id = resp.get_json()['id']

    resp = client.put(
        f'/api/geocaches/{seeded_geocache}/waypoints/{wp_id}',
        json={'gc_coords': ['x'], 'name': 'inchangé'},
    )
    assert resp.status_code == 400
    wp = _waypoint(app, wp_id)
    assert wp.gc_coords == "N 48° 51.123' E 002° 21.456'"
    assert wp.name == 'Stage 1'  # rejet avant toute mutation


def _seed_stale_formula(app, geocache_id):
    """Waypoint de formule avec des numériques obsolètes en base (données héritées)."""
    with app.app_context():
        wp = GeocacheWaypoint(
            geocache_id=geocache_id,
            prefix='MY', lookup='MY', name='Mystère', type='Final Location',
            gc_coords="N 48° 51.(A+B) E 002° 21.(C*D)",
            latitude=48.1, longitude=2.1,  # valeurs périmées pré-strict
        )
        db.session.add(wp)
        db.session.commit()
        return wp.id


def test_set_corrected_rejects_stale_formula(client, seeded_geocache, app):
    wp_id = _seed_stale_formula(app, seeded_geocache)
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/set-corrected-coords/{wp_id}',
        json={},
    )
    assert resp.status_code == 400
    wp = _waypoint(app, wp_id)
    # rejet sans mutation : le raw de formule reste
    assert wp.gc_coords.startswith('N 48°')


def test_push_rejects_stale_formula_before_auth(client, seeded_geocache, app, monkeypatch):
    wp_id = _seed_stale_formula(app, seeded_geocache)

    # L'auth ne doit JAMAIS être consultée pour une formule non résolue.
    def _forbidden():
        raise AssertionError('get_auth_service reached on unresolved formula')

    monkeypatch.setattr(
        'gc_backend.services.geocaching_auth.get_auth_service', _forbidden
    )
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/waypoints/{wp_id}/push-coordinates',
        json={},
    )
    assert resp.status_code == 400
