"""Tests de l'envoi automatique des coordonnées corrigées vers GC.com et du retry."""

import pytest

from gc_backend import create_app
from gc_backend.database import db
from gc_backend.geocaches.models import Geocache, PendingCoordinatePush
from gc_backend.models import Zone
from gc_backend.services import corrected_coordinates_push as push_service
from gc_backend.utils.preferences import set_preference_value

PREF_KEY = 'geoApp.geocache.autoPushCorrectedCoordinates'


@pytest.fixture
def app():
    app = create_app()
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'

    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def geocache_corrected(app):
    """Cache avec coordonnées corrigées (is_corrected + lat/lon)."""
    with app.app_context():
        zone = Zone(name='Zone push')
        db.session.add(zone)
        db.session.flush()
        gc = Geocache(
            gc_code='GCPUSH1', name='Cache push', type='Mystery',
            difficulty=3.0, terrain=2.0, zone_id=zone.id,
            latitude=48.852, longitude=2.34,
            coordinates_raw="N 48° 51.120' E 2° 20.400'",
            is_corrected=True,
        )
        db.session.add(gc)
        db.session.commit()
        return gc.id


@pytest.fixture
def push_control(monkeypatch):
    """Mock contrôlable du client de push et de l'auth.

    `calls` enregistre les envois ; `fail_with` bascule le comportement
    (None = succès, sinon message d'erreur) — y compris en cours de test.
    Patche les deux sites de liaison : le service d'auto-push (import au niveau
    module) ET les modules sources (le push manuel importe dans le corps de
    fonction, ce qui relit l'attribut du module à chaque appel).
    """
    control = type('PushControl', (), {})()
    control.calls = []
    control.fail_with = None
    control.logged_in = True

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def push_corrected_coordinates(self, gc_code, latitude, longitude):
            control.calls.append({'gc_code': gc_code, 'latitude': latitude, 'longitude': longitude})
            if control.fail_with:
                return {'ok': False, 'error': control.fail_with}
            return {'ok': True}

    class FakeAuth:
        def is_logged_in(self):
            return control.logged_in

    import gc_backend.services.geocaching_push_coordinates as push_module
    import gc_backend.services.geocaching_auth as auth_module
    monkeypatch.setattr(push_service, 'GeocachingPushCoordinatesClient', FakeClient)
    monkeypatch.setattr(push_service, 'get_auth_service', lambda: FakeAuth())
    monkeypatch.setattr(push_module, 'GeocachingPushCoordinatesClient', FakeClient)
    monkeypatch.setattr(auth_module, 'get_auth_service', lambda: FakeAuth())
    return control


def set_mode(app, mode):
    with app.app_context():
        set_preference_value(PREF_KEY, mode)


def update_coords(client, geocache_id, coords="N 48° 51.000 E 2° 20.000"):
    return client.put(f'/api/geocaches/{geocache_id}/coordinates', json={'coordinates_raw': coords})


def test_mode_off_no_push_by_default(client, app, geocache_corrected, push_control):
    resp = update_coords(client, geocache_corrected)
    assert resp.status_code == 200
    assert push_control.calls == [], 'aucun envoi sans activation de la préférence'
    assert 'auto_push' not in resp.get_json()


def test_on_correction_pushes_on_coordinates_update(client, app, geocache_corrected, push_control):
    set_mode(app, 'on-correction')
    resp = update_coords(client, geocache_corrected)
    assert resp.status_code == 200
    assert len(push_control.calls) == 1
    assert push_control.calls[0]['gc_code'] == 'GCPUSH1'
    outcome = resp.get_json().get('auto_push')
    assert outcome and outcome.get('ok') is True


def test_on_correction_ignores_solved_trigger(client, app, geocache_corrected, push_control):
    set_mode(app, 'on-correction')
    resp = client.put(f'/api/geocaches/{geocache_corrected}/solved-status', json={'solved_status': 'solved'})
    assert resp.status_code == 200
    assert push_control.calls == []


def test_on_solved_pushes_only_on_solved(client, app, geocache_corrected, push_control):
    set_mode(app, 'on-solved')
    client.put(f'/api/geocaches/{geocache_corrected}/solved-status', json={'solved_status': 'in_progress'})
    assert push_control.calls == [], 'in_progress ne déclenche rien'
    resp = client.put(f'/api/geocaches/{geocache_corrected}/solved-status', json={'solved_status': 'solved'})
    assert len(push_control.calls) == 1
    assert resp.get_json().get('auto_push', {}).get('ok') is True


def test_on_solved_ignores_correction(client, app, geocache_corrected, push_control):
    set_mode(app, 'on-solved')
    update_coords(client, geocache_corrected)
    assert push_control.calls == []


def test_set_corrected_from_waypoint_triggers_correction(client, app, geocache_corrected, push_control):
    set_mode(app, 'on-correction')
    create = client.post(
        f'/api/geocaches/{geocache_corrected}/waypoints',
        json={'name': 'Final', 'gc_coords': "N 48° 52.000' E 2° 21.000'"},
    )
    waypoint_id = create.get_json()['id']
    resp = client.post(f'/api/geocaches/{geocache_corrected}/set-corrected-coords/{waypoint_id}')
    assert resp.status_code == 200
    assert len(push_control.calls) == 1


def test_failure_is_recorded_for_retry(client, app, geocache_corrected, push_control):
    set_mode(app, 'on-correction')
    push_control.fail_with = 'session expirée'
    resp = update_coords(client, geocache_corrected)
    assert resp.status_code == 200
    outcome = resp.get_json().get('auto_push')
    assert outcome and outcome.get('ok') is False and outcome.get('will_retry') is True
    with app.app_context():
        pending = PendingCoordinatePush.query.filter_by(geocache_id=geocache_corrected).first()
        assert pending is not None
        assert pending.attempts == 1
        assert 'session expirée' in (pending.last_error or '')


def test_second_correction_updates_same_pending(client, app, geocache_corrected, push_control):
    set_mode(app, 'on-correction')
    push_control.fail_with = 'réseau'
    update_coords(client, geocache_corrected, "N 48° 51.000 E 2° 20.000")
    update_coords(client, geocache_corrected, "N 48° 52.000 E 2° 21.000")
    with app.app_context():
        pendings = PendingCoordinatePush.query.filter_by(geocache_id=geocache_corrected).all()
        assert len(pendings) == 1, 'une seule ligne par cache — pas d’empilement'
        assert pendings[0].attempts == 2


def test_success_clears_pending(client, app, geocache_corrected, push_control):
    """Un échec mémorisé puis une correction réussie : la demande en attente disparaît."""
    set_mode(app, 'on-correction')
    push_control.fail_with = 'réseau'
    update_coords(client, geocache_corrected)
    with app.app_context():
        assert PendingCoordinatePush.query.count() == 1
    push_control.fail_with = None  # le réseau revient
    resp = update_coords(client, geocache_corrected, "N 48° 52.000 E 2° 21.000")
    assert resp.get_json().get('auto_push', {}).get('ok') is True
    with app.app_context():
        assert PendingCoordinatePush.query.count() == 0


def test_retry_endpoint_success_clears(client, app, geocache_corrected, push_control):
    set_mode(app, 'on-correction')
    push_control.fail_with = 'réseau'
    update_coords(client, geocache_corrected)
    push_control.fail_with = None
    resp = client.post('/api/geocaches/pending-pushes/retry', json={})
    assert resp.status_code == 200
    outcomes = resp.get_json()['outcomes']
    assert len(outcomes) == 1 and outcomes[0]['ok'] is True
    with app.app_context():
        assert PendingCoordinatePush.query.count() == 0


def test_retry_drops_when_no_longer_corrected(client, app, geocache_corrected, push_control):
    set_mode(app, 'on-correction')
    push_control.fail_with = 'réseau'
    update_coords(client, geocache_corrected)
    with app.app_context():
        gc = db.session.get(Geocache, geocache_corrected)
        gc.is_corrected = False
        db.session.commit()
    resp = client.post('/api/geocaches/pending-pushes/retry', json={})
    outcomes = resp.get_json()['outcomes']
    assert outcomes[0].get('dropped') is True
    with app.app_context():
        assert PendingCoordinatePush.query.count() == 0


def test_retry_scoped_to_one_geocache(client, app, geocache_corrected, push_control):
    set_mode(app, 'on-correction')
    push_control.fail_with = 'réseau'
    update_coords(client, geocache_corrected)
    resp = client.post('/api/geocaches/pending-pushes/retry', json={'geocache_id': geocache_corrected})
    assert resp.status_code == 200
    assert resp.get_json()['outcomes'][0]['ok'] is False
    with app.app_context():
        assert PendingCoordinatePush.query.count() == 1


def test_manual_push_success_clears_pending(client, app, geocache_corrected, push_control):
    """Le bouton manuel « Envoyer vers GC.com » réussi rend la demande de retry obsolète."""
    set_mode(app, 'on-correction')
    push_control.fail_with = 'réseau'
    update_coords(client, geocache_corrected)
    with app.app_context():
        assert PendingCoordinatePush.query.count() == 1
    push_control.fail_with = None
    resp = client.post(f'/api/geocaches/{geocache_corrected}/push-corrected-coordinates')
    assert resp.status_code == 200
    with app.app_context():
        assert PendingCoordinatePush.query.count() == 0, 'le push manuel réussi efface la demande en attente'


def test_not_logged_in_records_failure(client, app, geocache_corrected, push_control):
    set_mode(app, 'on-correction')
    push_control.logged_in = False
    resp = update_coords(client, geocache_corrected)
    outcome = resp.get_json().get('auto_push')
    assert outcome and outcome.get('ok') is False
    assert push_control.calls == [], 'pas de tentative réseau sans session'
    with app.app_context():
        assert PendingCoordinatePush.query.count() == 1
