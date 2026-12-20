"""Réponse de Geocaching.com sans `logReferenceCode` : refus ferme ou incertain ?

Seuls deux cas prouvent que le log n'a PAS été créé : une enveloppe d'erreur
structurée (refus explicite du site) et un 4xx sans enveloppe (rejet avant
traitement). Tout le reste — un 200 à la forme non reconnue comme en juin 2026,
un 5xx — peut suivre la création du log : le classer en échec ferme inviterait
à renvoyer un doublon, il doit donc sortir en `GC_UNRECOGNIZED_RESPONSE`.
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
def client(app, monkeypatch):
    monkeypatch.setattr(logs_bp, 'get_auth_service', lambda: _FakeAuthService())
    return app.test_client()


def _gc_result(monkeypatch, result):
    """Faux client Geocaching.com qui renvoie `result` tel quel."""
    class _FakeSubmitClient:
        def submit_geocache_log(self, gc_code, **kwargs):
            return result

    monkeypatch.setattr(logs_bp, 'GeocachingSubmitLogsClient', lambda *a, **k: _FakeSubmitClient())


def _submit(client, geocache_id, **overrides):
    payload = {'text': 'Trouvée sans souci, merci !', 'date': '2026-07-26', 'logType': 'note'}
    payload.update(overrides)
    return client.post(f'/api/geocaches/{geocache_id}/logs/submit', json=payload)


def _report(client, geocache_id, **overrides):
    payload = {'category': 'needsMaintenance', 'text': 'Couvercle cassé.', 'date': '2026-07-26',
               'main_log_type': 'found'}
    payload.update(overrides)
    return client.post(f'/api/geocaches/{geocache_id}/logs/report-problem', json=payload)


# -- Log principal -------------------------------------------------------------


def test_a_200_without_reference_code_is_uncertain(client, app, monkeypatch):
    """Le cas de juin 2026 : le site répond 200, la forme n'est pas reconnue,
    le log est pourtant créé — jamais d'échec ferme."""
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': '{"0":{"result":{"data":{}}}}'})

    response = _submit(client, app.geocache_id)

    assert response.status_code == 502
    assert response.get_json()['error_code'] == 'GC_UNRECOGNIZED_RESPONSE'


def test_a_500_is_uncertain(client, app, monkeypatch):
    """Erreur côté site : elle peut survenir après l'enregistrement du log."""
    _gc_result(monkeypatch, {'ok': False, 'status': 500, 'body': 'Internal Server Error'})

    response = _submit(client, app.geocache_id)

    assert response.status_code == 502
    assert response.get_json()['error_code'] == 'GC_UNRECOGNIZED_RESPONSE'


def test_a_structured_refusal_is_a_firm_failure(client, app, monkeypatch):
    """Enveloppe d'erreur tRPC : le site dit non explicitement, rien n'est créé."""
    _gc_result(monkeypatch, {
        'ok': False, 'status': 200, 'error_http_status': 400,
        'error_code': 'BAD_USER_INPUT', 'error_message': 'Log text is too short',
    })

    response = _submit(client, app.geocache_id)

    assert response.status_code == 502
    assert response.get_json()['error_code'] == 'GC_MISSING_LOG_REFERENCE'


def test_the_refusal_reason_is_hoisted_for_the_user(client, app, monkeypatch):
    """Le motif du refus — la seule information utile — est hissé au premier niveau."""
    _gc_result(monkeypatch, {
        'ok': False, 'status': 200, 'error_http_status': 400,
        'error_code': 'BAD_USER_INPUT', 'error_message': '  Log text is too short  ',
    })

    response = _submit(client, app.geocache_id)

    assert response.get_json()['gc_error_message'] == 'Log text is too short'


def test_a_4xx_without_envelope_has_no_refusal_reason(client, app, monkeypatch):
    """Pas d'enveloppe, pas de motif : rien n'est inventé."""
    _gc_result(monkeypatch, {'ok': False, 'status': 403, 'body': '<html>Access denied</html>'})

    response = _submit(client, app.geocache_id)

    assert 'gc_error_message' not in response.get_json()


def test_a_4xx_without_envelope_is_a_firm_failure(client, app, monkeypatch):
    """Rejet avant traitement (WAF, endpoint déplacé) : la création n'a pas eu lieu."""
    _gc_result(monkeypatch, {'ok': False, 'status': 403, 'body': '<html>Access denied</html>'})

    response = _submit(client, app.geocache_id)

    assert response.status_code == 502
    assert response.get_json()['error_code'] == 'GC_MISSING_LOG_REFERENCE'


def test_a_non_dict_result_is_uncertain(client, app, monkeypatch):
    """Forme inattendue au plus haut point : la prudence l'emporte."""
    _gc_result(monkeypatch, 'not a dict')

    response = _submit(client, app.geocache_id)

    assert response.status_code == 502
    assert response.get_json()['error_code'] == 'GC_UNRECOGNIZED_RESPONSE'


def test_already_logged_keeps_priority_over_classification(client, app, monkeypatch):
    """Un refus structuré « already logged » reste intercepté avant tout."""
    _gc_result(monkeypatch, {
        'ok': False, 'status': 200, 'error_http_status': 409,
        'error_message': 'You have already logged this geocache',
    })

    response = _submit(client, app.geocache_id)

    assert response.status_code == 409
    assert response.get_json()['error_code'] == 'ALREADY_LOGGED'


# -- Signalements : même classification ----------------------------------------


def test_a_problem_report_200_without_reference_is_uncertain(client, app, monkeypatch):
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'shape changed'})

    response = _report(client, app.geocache_id)

    assert response.status_code == 502
    assert response.get_json()['error_code'] == 'GC_UNRECOGNIZED_RESPONSE'


def test_a_problem_report_structured_refusal_is_firm(client, app, monkeypatch):
    _gc_result(monkeypatch, {
        'ok': False, 'status': 200, 'error_http_status': 400,
        'error_code': 'BAD_USER_INPUT', 'error_message': 'Cannot report',
    })

    response = _report(client, app.geocache_id)

    assert response.status_code == 502
    assert response.get_json()['error_code'] == 'GC_MISSING_LOG_REFERENCE'
    assert response.get_json()['gc_error_message'] == 'Cannot report'
