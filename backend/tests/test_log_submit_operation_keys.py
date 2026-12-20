"""Clés d'opération de l'envoi de logs (`operationId`).

Le frontend coupe au bout de son timeout et réessaie pendant que le premier envoi
attend encore Geocaching.com : sans dédup côté backend, un DNF ou une note partait
en double. Avec `operationId`, le second appel attend le premier ou rejoue sa
réponse mémorisée — le POST vers Geocaching.com n'a lieu qu'une fois.
"""
from __future__ import annotations

import threading
import time

import pytest

from gc_backend import create_app
from gc_backend.blueprints import logs as logs_bp
from gc_backend.database import db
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
        geocache = Geocache(gc_code='GC12345', name='Test', type='Traditional',
                            zone_id=zone.id, logs_count=7)
        db.session.add(geocache)
        db.session.commit()
        app.geocache_id = geocache.id
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture(autouse=True)
def clean_operations():
    """Le registre des opérations est module-global : on repart de zéro à chaque test."""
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
    """Client de test + faux client Geocaching.com qui compte ses appels."""
    calls = []

    class _CountingSubmitClient:
        def submit_geocache_log(self, gc_code, **kwargs):
            calls.append((gc_code, kwargs))
            return {'logReferenceCode': 'GL7ABCDEF', 'ok': True}

    monkeypatch.setattr(logs_bp, 'GeocachingSubmitLogsClient', lambda *a, **k: _CountingSubmitClient())
    monkeypatch.setattr(logs_bp, 'get_auth_service', lambda: _FakeAuthService())
    client = app.test_client()
    client.submit_calls = calls
    return client


def _submit(client, geocache_id, **overrides):
    payload = {'text': 'Trouvée sans souci, merci !', 'date': '2026-07-26', 'logType': 'found'}
    payload.update(overrides)
    return client.post(f'/api/geocaches/{geocache_id}/logs/submit', json=payload)


def test_same_operation_id_replays_the_memorized_response(submitting_client, app):
    """Le retry automatique (même `operationId`) ne reposte pas : il rejoue la réponse.

    Des notes, pas des trouvailles : le pré-contrôle « déjà loguée » ne s'applique
    pas aux notes, donc seule la clé d'opération peut empêcher le second envoi.
    """
    first = _submit(submitting_client, app.geocache_id, operationId='op-1', logType='note')
    second = _submit(submitting_client, app.geocache_id, operationId='op-1', logType='note')

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.get_json() == first.get_json()
    assert len(submitting_client.submit_calls) == 1


def test_distinct_operation_ids_submit_independently(submitting_client, app):
    """Un nouvel identifiant par clic : le renvoi volontaire reste possible."""
    _submit(submitting_client, app.geocache_id, operationId='op-1', logType='note')
    _submit(submitting_client, app.geocache_id, operationId='op-2', logType='note')

    assert len(submitting_client.submit_calls) == 2


def test_submit_without_operation_id_behaves_as_before(submitting_client, app):
    """Un client qui ne fournit pas d'identifiant n'est ni dédupliqué ni bloqué."""
    response = _submit(submitting_client, app.geocache_id)

    assert response.status_code == 200
    assert len(submitting_client.submit_calls) == 1


def test_a_concurrent_duplicate_waits_for_the_first_result(submitting_client, app):
    """Le second appel arrive pendant l'envoi : il attend, puis rejoue sa réponse.

    Le premier envoi est simulé par une clé réservée dont le résultat arrive en
    cours de route : le second appel ne doit jamais atteindre Geocaching.com.
    """
    entry, is_owner = logs_bp._claim_submit_operation('op-wait')
    assert is_owner
    memorized = {'submitted': True, 'log_reference_code': 'GLATTENDU'}

    def complete_later():
        time.sleep(0.3)
        logs_bp._store_submit_operation('op-wait', memorized, 200)

    thread = threading.Thread(target=complete_later)
    thread.start()
    try:
        response = _submit(submitting_client, app.geocache_id, operationId='op-wait')
    finally:
        thread.join(timeout=5)

    assert response.status_code == 200
    assert response.get_json() == memorized
    assert submitting_client.submit_calls == []


def test_a_stuck_in_flight_operation_is_reported(submitting_client, app, monkeypatch):
    """L'envoi n'en finit pas : on rend 409 `OPERATION_IN_FLIGHT`, classé incertain côté client."""
    monkeypatch.setattr(logs_bp, '_LOG_SUBMIT_WAIT_SECONDS', 0.2)
    entry, is_owner = logs_bp._claim_submit_operation('op-stuck')
    assert is_owner

    response = _submit(submitting_client, app.geocache_id, operationId='op-stuck')

    assert response.status_code == 409
    assert response.get_json()['error_code'] == 'OPERATION_IN_FLIGHT'
    assert submitting_client.submit_calls == []


def test_an_operation_released_without_result_is_uncertain(submitting_client, app):
    """Le premier appel a planté en vol : impossible de savoir si le log est parti."""
    entry, is_owner = logs_bp._claim_submit_operation('op-release')
    assert is_owner

    def release_later():
        time.sleep(0.2)
        logs_bp._release_submit_operation('op-release')

    thread = threading.Thread(target=release_later)
    thread.start()
    try:
        response = _submit(submitting_client, app.geocache_id, operationId='op-release')
    finally:
        thread.join(timeout=5)

    assert response.status_code == 502
    assert response.get_json()['error_code'] == 'UNKNOWN_REMOTE_OUTCOME'
    assert submitting_client.submit_calls == []


def test_operation_id_length_is_bounded(submitting_client, app):
    response = _submit(submitting_client, app.geocache_id, operationId='x' * 101)

    assert response.status_code == 400
    assert response.get_json()['error_code'] == 'INVALID_OPERATION_ID'
    assert submitting_client.submit_calls == []
