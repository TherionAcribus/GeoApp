"""Garde d'authentification des envois vers Geocaching.com.

Sans elle, une session expirée ne produisait que des échecs génériques —
un lot de 20 caches échouait cache par cache, sans s'arrêter ni expliquer
pourquoi. Les trois routes qui postent vers le site (log, signalement, photo)
répondent désormais 401 `NOT_AUTHENTICATED` avant tout travail, et jamais
un seul appel n'est fait vers Geocaching.com.
"""
from __future__ import annotations

import io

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


class _LoggedOutAuthService:
    def is_logged_in(self) -> bool:
        return False

    def get_auth_state(self, force_check: bool = False):
        return type('State', (), {'user_info': None})()

    def apply_submitted_log(self, **kwargs):
        return None


@pytest.fixture
def logged_out_client(app, monkeypatch):
    """Client de test avec une session expirée, et un espion des appels au site."""
    monkeypatch.setattr(logs_bp, 'get_auth_service', lambda: _LoggedOutAuthService())
    calls = []

    class _SpyingSubmitClient:
        def submit_geocache_log(self, gc_code, **kwargs):
            calls.append(('submit', gc_code))
            return {'logReferenceCode': 'GL7ABCDEF', 'ok': True}

        def upload_log_draft_image(self, **kwargs):
            calls.append(('upload', kwargs))
            return {'imageGuid': 'guid-1'}

    monkeypatch.setattr(logs_bp, 'GeocachingSubmitLogsClient', lambda *a, **k: _SpyingSubmitClient())
    client = app.test_client()
    client.gc_calls = calls
    return client


def test_submit_is_refused_before_any_call_when_logged_out(logged_out_client, app):
    response = logged_out_client.post(
        f'/api/geocaches/{app.geocache_id}/logs/submit',
        json={'text': 'Trouvée !', 'date': '2026-07-26', 'logType': 'note'},
    )

    assert response.status_code == 401
    assert response.get_json()['error_code'] == 'NOT_AUTHENTICATED'
    # Aucun appel vers Geocaching.com n'a eu lieu.
    assert logged_out_client.gc_calls == []


def test_report_problem_is_refused_before_any_call_when_logged_out(logged_out_client, app):
    response = logged_out_client.post(
        f'/api/geocaches/{app.geocache_id}/logs/report-problem',
        json={'category': 'needsMaintenance', 'text': 'Couvercle cassé.',
              'date': '2026-07-26', 'main_log_type': 'found'},
    )

    assert response.status_code == 401
    assert response.get_json()['error_code'] == 'NOT_AUTHENTICATED'
    assert logged_out_client.gc_calls == []


def test_image_upload_is_refused_before_any_call_when_logged_out(logged_out_client, app):
    jpeg = b'\xff\xd8\xff\xe0' + b'\x00' * 100
    response = logged_out_client.post(
        f'/api/geocaches/{app.geocache_id}/logs/images/upload',
        data={'image_file': (io.BytesIO(jpeg), 'photo.jpg', 'image/jpeg')},
        content_type='multipart/form-data',
    )

    assert response.status_code == 401
    assert response.get_json()['error_code'] == 'NOT_AUTHENTICATED'
    assert logged_out_client.gc_calls == []


def test_the_refusal_is_memorized_for_the_retry(logged_out_client, app):
    """Le retry automatique (même `operationId`) rejoue le 401 immédiatement —
    inutile de redemander au service d'auth, la session n'a pas pu revenir en 1,5 s."""
    first = logged_out_client.post(
        f'/api/geocaches/{app.geocache_id}/logs/submit',
        json={'text': 'Trouvée !', 'date': '2026-07-26', 'logType': 'note', 'operationId': 'op-1'},
    )
    second = logged_out_client.post(
        f'/api/geocaches/{app.geocache_id}/logs/submit',
        json={'text': 'Trouvée !', 'date': '2026-07-26', 'logType': 'note', 'operationId': 'op-1'},
    )

    assert first.status_code == 401
    assert second.status_code == 401
    assert second.get_json() == first.get_json()
