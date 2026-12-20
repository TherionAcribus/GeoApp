"""Erreurs locales après un envoi réussi : le log est publié, la réponse doit le dire.

Avant, un `commit` qui échouait (base verrouillée) après l'envoi vers
Geocaching.com remontait en 500 non structuré : le frontend classait l'échec
comme ferme et l'utilisateur renvoyait un log déjà publié — doublon. Tout le
bookkeeping local est désormais best-effort, et une erreur inattendue ressort
en `UNKNOWN_REMOTE_OUTCOME` (incertain), jamais en échec ferme.
"""
from __future__ import annotations

import pytest

from gc_backend import create_app
from gc_backend.blueprints import logs as logs_bp
from gc_backend.database import db
from gc_backend.geocaches.archive_service import ArchiveService
from gc_backend.geocaches.models import Geocache
from gc_backend.models import Zone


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
        geocache = Geocache(gc_code='GC12345', name='Test', type='Traditional Cache',
                            zone_id=zone.id, logs_count=7)
        db.session.add(geocache)
        db.session.commit()
        app.geocache_id = geocache.id
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture(autouse=True)
def clean_operations():
    with logs_bp._log_submit_operations_lock:
        logs_bp._log_submit_operations.clear()
    yield
    with logs_bp._log_submit_operations_lock:
        logs_bp._log_submit_operations.clear()


class _FakeUserInfo:
    username = 'therion'
    public_guid = 'guid-moi'


class _FakeAuthService:
    def is_logged_in(self) -> bool:
        return True

    def get_auth_state(self, force_check: bool = False):
        return type('State', (), {'user_info': _FakeUserInfo()})()

    def apply_submitted_log(self, **kwargs):
        return None


@pytest.fixture
def submitting_client(app, monkeypatch):
    """Client de test + faux client Geocaching.com qui accepte tout et compte ses appels."""
    calls = []

    class _AcceptingSubmitClient:
        def submit_geocache_log(self, gc_code, **kwargs):
            calls.append((gc_code, kwargs))
            return {'logReferenceCode': 'GL7ABCDEF', 'ok': True}

    monkeypatch.setattr(logs_bp, 'GeocachingSubmitLogsClient', lambda *a, **k: _AcceptingSubmitClient())
    monkeypatch.setattr(logs_bp, 'get_auth_service', lambda: _FakeAuthService())
    client = app.test_client()
    client.submit_calls = calls
    return client


def _submit(client, geocache_id, **overrides):
    payload = {'text': 'Trouvée sans souci, merci !', 'date': '2026-07-26', 'logType': 'found'}
    payload.update(overrides)
    return client.post(f'/api/geocaches/{geocache_id}/logs/submit', json=payload)


def test_a_commit_failure_after_the_send_still_returns_success(submitting_client, app, monkeypatch):
    """Base verrouillée au moment du commit : le log est publié, la réponse reste un succès."""

    def locked_commit():
        raise RuntimeError('database is locked')

    monkeypatch.setattr(db.session, 'commit', locked_commit)

    response = _submit(submitting_client, app.geocache_id)

    assert response.status_code == 200
    body = response.get_json()
    assert body['submitted'] is True
    assert body['log_reference_code'] == 'GL7ABCDEF'
    assert len(submitting_client.submit_calls) == 1


def test_a_failure_in_mark_found_everywhere_still_returns_success(submitting_client, app, monkeypatch):
    def boom(gc_code, found_date):
        raise RuntimeError('zonk')

    monkeypatch.setattr(logs_bp, 'mark_found_everywhere', boom)

    response = _submit(submitting_client, app.geocache_id)

    assert response.status_code == 200
    assert response.get_json()['log_reference_code'] == 'GL7ABCDEF'


def test_a_failure_in_the_archive_sync_still_returns_success(submitting_client, app, monkeypatch):
    def boom(geocache, *args, **kwargs):
        raise RuntimeError('disque plein')

    monkeypatch.setattr(ArchiveService, 'sync_from_geocache', staticmethod(boom))

    response = _submit(submitting_client, app.geocache_id)

    assert response.status_code == 200
    assert response.get_json()['log_reference_code'] == 'GL7ABCDEF'


def test_an_unexpected_error_is_uncertain_never_a_plain_500(submitting_client, app, monkeypatch):
    """Une erreur qui échappe aux protections (bug, jsonification…) : avant ou
    après l'envoi, impossible à savoir — « incertain », pas un 500 classé ferme."""

    def boom(*args, **kwargs):
        raise RuntimeError('bug inattendu')

    monkeypatch.setattr(logs_bp, '_store_submitted_log', boom)

    response = _submit(submitting_client, app.geocache_id)

    assert response.status_code == 502
    assert response.get_json()['error_code'] == 'UNKNOWN_REMOTE_OUTCOME'


def test_the_uncertain_response_is_memorized_under_the_operation_id(submitting_client, app, monkeypatch):
    """Le retry automatique (même `operationId`) rejoue l'incertain au lieu de reposter."""

    def boom(*args, **kwargs):
        raise RuntimeError('bug inattendu')

    monkeypatch.setattr(logs_bp, '_store_submitted_log', boom)

    first = _submit(submitting_client, app.geocache_id, operationId='op-1', logType='note')
    second = _submit(submitting_client, app.geocache_id, operationId='op-1', logType='note')

    assert first.status_code == 502
    assert second.status_code == 502
    assert second.get_json() == first.get_json()
    # Un seul POST vers Geocaching.com malgré les deux appels.
    assert len(submitting_client.submit_calls) == 1


def test_a_successful_send_marks_the_geocache_found(submitting_client, app):
    """Le chemin normal reste intact : la cache passe trouvée avec la date de visite."""
    response = _submit(submitting_client, app.geocache_id)

    assert response.status_code == 200
    with app.app_context():
        geocache = db.session.get(Geocache, app.geocache_id)
        assert geocache.found is True
        assert geocache.found_date.isoformat().startswith('2026-07-26')


def test_a_failure_inside_store_submitted_log_still_returns_success(submitting_client, app, monkeypatch):
    """L'insertion locale du log est best-effort : si elle échoue de l'intérieur
    (ici la lecture du profil), la réponse reste un succès — sans `log` local."""
    class _FailingAuthService(_FakeAuthService):
        def get_auth_state(self, force_check: bool = False):
            raise RuntimeError('profil indisponible')

    monkeypatch.setattr(logs_bp, 'get_auth_service', lambda: _FailingAuthService())

    response = _submit(submitting_client, app.geocache_id)

    assert response.status_code == 200
    assert response.get_json()['log_reference_code'] == 'GL7ABCDEF'
    assert response.get_json()['log'] is None


def test_a_failure_marking_gps_visits_still_returns_success(submitting_client, app, monkeypatch):
    called = []

    def boom(*args, **kwargs):
        called.append(True)
        raise RuntimeError('base verrouillée')

    monkeypatch.setattr(logs_bp.gps_visit_store, 'mark_logged', boom)

    response = _submit(submitting_client, app.geocache_id)

    assert called, 'le rattrapage n-a pas ete exerce : le test ne prouverait rien'
    assert response.status_code == 200
    assert response.get_json()['log_reference_code'] == 'GL7ABCDEF'


def test_a_failure_recording_trackable_actions_still_returns_success(submitting_client, app, monkeypatch):
    called = []

    def boom(*args, **kwargs):
        called.append(True)
        raise RuntimeError('base verrouillée')

    monkeypatch.setattr(logs_bp.trackable_store, 'apply_cache_log_trackable_actions', boom)

    response = _submit(submitting_client, app.geocache_id,
                       trackables=[{'code': 'TBAAA1', 'action': 'none'}])

    assert called, 'le rattrapage n-a pas ete exerce : le test ne prouverait rien'
    assert response.status_code == 200
    assert response.get_json()['log_reference_code'] == 'GL7ABCDEF'


def test_a_failure_updating_profile_stats_still_returns_success(submitting_client, app, monkeypatch):
    called = []

    class _FailingStatsAuthService(_FakeAuthService):
        def apply_submitted_log(self, **kwargs):
            called.append(True)
            raise RuntimeError('stats indisponibles')

    monkeypatch.setattr(logs_bp, 'get_auth_service', lambda: _FailingStatsAuthService())

    response = _submit(submitting_client, app.geocache_id)

    assert called, 'le rattrapage n-a pas ete exerce : le test ne prouverait rien'
    assert response.status_code == 200
    assert response.get_json()['log_reference_code'] == 'GL7ABCDEF'


def test_a_failure_recording_the_problem_on_gps_visits_still_returns_success(submitting_client, app, monkeypatch):
    """Même exigence côté signalements : le marquage des visites GPS est best-effort."""
    called = []

    def boom(*args, **kwargs):
        called.append(True)
        raise RuntimeError('base verrouillée')

    monkeypatch.setattr(logs_bp.gps_visit_store, 'mark_nm_logged', boom)

    response = submitting_client.post(
        f'/api/geocaches/{app.geocache_id}/logs/report-problem',
        json={'category': 'needsMaintenance', 'text': 'Le couvercle est cassé.',
              'date': '2026-09-27', 'main_log_type': 'found'},
    )

    assert called, 'le rattrapage n-a pas ete exerce : le test ne prouverait rien'
    assert response.status_code == 200
    assert response.get_json()['log_reference_code'] == 'GL7ABCDEF'
