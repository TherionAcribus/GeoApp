"""Validation des entrées de `POST /logs/submit` (point 8).

La validation était plus lâche que celle des trackables : pas de borne sur le
texte (4000 n'était vérifié que côté frontend), `logTypeId` acceptait n'importe
quel entier — y compris `true`, un `int` en Python — et « Needs Maintenance » /
« Needs Archived » passaient par la route générique en contournant les règles du
signalement structuré (`report-problem`). Tout cela se refuse désormais en 400,
avant le moindre octet vers Geocaching.com.
"""
from __future__ import annotations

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
    payload = {'text': 'Trouvée sans souci, merci !', 'date': '2026-07-26', 'logType': 'note'}
    payload.update(overrides)
    return client.post(f'/api/geocaches/{geocache_id}/logs/submit', json=payload)


def _rejected(response) -> bool:
    return response.status_code == 400


# --- borne du texte ---------------------------------------------------------

def test_text_at_exactly_4000_characters_is_accepted(submitting_client, app):
    response = _submit(submitting_client, app.geocache_id, text='x' * 4000)

    assert response.status_code == 200
    assert len(submitting_client.submit_calls) == 1


def test_text_beyond_4000_characters_is_rejected_before_any_send(submitting_client, app):
    response = _submit(submitting_client, app.geocache_id, text='x' * 4001)

    assert _rejected(response)
    assert response.get_json()['error_code'] == 'TEXT_TOO_LONG'
    assert submitting_client.submit_calls == []


# --- logTypeId --------------------------------------------------------------

def test_boolean_log_type_id_is_not_an_int(submitting_client, app):
    """`true` est un `int` en Python : sans exclusion explicite il passait pour un type valide."""
    response = _submit(submitting_client, app.geocache_id, logType='note', logTypeId=True)

    assert _rejected(response)
    assert submitting_client.submit_calls == []


def test_unknown_integer_log_type_is_rejected(submitting_client, app):
    response = _submit(submitting_client, app.geocache_id, logType='note', logTypeId=999)

    assert _rejected(response)
    assert response.get_json()['error_code'] == 'INVALID_LOG_TYPE'
    assert submitting_client.submit_calls == []


@pytest.mark.parametrize('log_type_id', [2, 3, 4])
def test_supported_log_type_ids_are_accepted(submitting_client, app, log_type_id):
    response = _submit(submitting_client, app.geocache_id, logType='note', logTypeId=log_type_id)

    assert response.status_code == 200
    assert submitting_client.submit_calls[0][1]['log_type_id'] == log_type_id


# --- Needs Maintenance / Needs Archived -------------------------------------

@pytest.mark.parametrize('log_type_id', [45, 7])
def test_problem_log_types_are_rejected_with_guidance(submitting_client, app, log_type_id):
    """NM/NA relèvent du signalement structuré, pas de la route générique."""
    response = _submit(submitting_client, app.geocache_id, logType='note', logTypeId=log_type_id)

    assert _rejected(response)
    assert response.get_json()['error_code'] == 'INVALID_LOG_TYPE'
    assert 'report-problem' in response.get_json()['error']
    assert submitting_client.submit_calls == []


@pytest.mark.parametrize('log_type', ['needs_maintenance', 'needs archived'])
def test_problem_log_type_strings_are_rejected_too(submitting_client, app, log_type):
    response = _submit(submitting_client, app.geocache_id, logType=log_type)

    assert _rejected(response)
    assert response.get_json()['error_code'] == 'INVALID_LOG_TYPE'
    assert submitting_client.submit_calls == []


def test_validation_error_is_memorized_and_replayed(submitting_client, app):
    """Une erreur de validation est déterministe : la clé d'opération la rejoue telle quelle."""
    first = _submit(submitting_client, app.geocache_id,
                    operationId='op-val', logType='note', logTypeId=999)
    second = _submit(submitting_client, app.geocache_id,
                     operationId='op-val', logType='note', logTypeId=999)

    assert _rejected(first) and _rejected(second)
    assert first.get_json() == second.get_json()
    assert submitting_client.submit_calls == []
