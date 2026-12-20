"""Classification des coupures réseau à l'envoi d'un log.

``requests.ConnectionError`` ne veut pas dire « rien n'est parti » : il remonte
aussi quand la connexion, une fois établie, se casse pendant l'attente de la
réponse (reset, « Remote end closed connection »…). Dans ce cas le serveur a pu
traiter le log — classer ça « échec avant envoi » invitait à renvoyer à l'aveugle
et créait des doublons. Seuls les échecs d'établissement (DNS, refus, timeout de
connexion) garantissent que la requête n'a jamais quitté la machine.
"""
from __future__ import annotations

import socket
from datetime import date
from http.client import RemoteDisconnected

import pytest
import requests
import urllib3.exceptions as urllib3_exc

from gc_backend import create_app
from gc_backend.blueprints import logs as logs_bp
from gc_backend.database import db
from gc_backend.geocaches.models import Geocache
from gc_backend.models import Zone
from gc_backend.services.geocaching_submit_logs import (
    GeocachingSubmitLogsClient,
    LogSubmitNetworkError,
    connection_failed_before_send,
)

URL = 'https://www.geocaching.com/api/live/v1/trpc/web.logs.createGeocacheLog'


def conn_error_from_max_retry(reason) -> requests.ConnectionError:
    """Forme réelle d'un échec d'établissement : MaxRetryError(reason=…)."""
    return requests.ConnectionError(urllib3_exc.MaxRetryError(None, URL, reason))


def test_dns_failure_is_before_send():
    reason = urllib3_exc.NameResolutionError(None, URL, socket.gaierror(-2, 'Name or service not known'))
    assert connection_failed_before_send(conn_error_from_max_retry(reason)) is True


def test_connection_refused_is_before_send():
    reason = urllib3_exc.NewConnectionError(None, 'Failed to establish a new connection: [Errno 111] Connection refused')
    assert connection_failed_before_send(conn_error_from_max_retry(reason)) is True


def test_connect_timeout_is_before_send():
    # requests convertit le ConnectTimeoutError d'urllib3 en ConnectTimeout,
    # lui-même une ConnectionError.
    reason = urllib3_exc.ConnectTimeoutError(None, URL, 'timed out')
    exc = requests.ConnectTimeout(urllib3_exc.MaxRetryError(None, URL, reason))
    assert connection_failed_before_send(exc) is True


def test_remote_end_closed_mid_response_is_uncertain():
    # Le serveur ferme sans répondre alors que la requête est partie : urllib3
    # emballe dans ProtocolError, requests dans ConnectionError.
    inner = RemoteDisconnected('Remote end closed connection without response')
    exc = requests.ConnectionError(urllib3_exc.ProtocolError('Connection aborted.', inner))
    assert connection_failed_before_send(exc) is False


def test_connection_reset_is_uncertain():
    # OSError nue (reset par le pair) : requests la remonte telle quelle dans
    # ConnectionError — la requête a pu être entièrement reçue avant le reset.
    exc = requests.ConnectionError(ConnectionResetError(104, 'Connection reset by peer'))
    assert connection_failed_before_send(exc) is False


def test_broken_pipe_is_uncertain():
    # Même un pipe cassé en écriture est ambigu : le serveur a pu tout recevoir,
    # répondre et fermer avant que notre écriture ne finisse (TCP ne le dit pas).
    inner = BrokenPipeError(32, 'Broken pipe')
    exc = requests.ConnectionError(urllib3_exc.ProtocolError('Connection aborted.', inner))
    assert connection_failed_before_send(exc) is False


def test_bare_connection_error_is_uncertain():
    """Sans preuve d'échec à la connexion, la prudence l'emporte : incertain."""
    assert connection_failed_before_send(requests.ConnectionError('weird')) is False


def test_chains_are_walked_through_cause_and_reason():
    """La preuve peut être nichée dans __cause__ ou l'attribut reason d'urllib3."""
    cause = urllib3_exc.NewConnectionError(None, 'refused')
    wrapper = requests.ConnectionError('outer')
    wrapper.__cause__ = cause
    assert connection_failed_before_send(wrapper) is True


# -- Propagation dans _post_json / submit_geocache_log -------------------------


class _RaisingSession:
    """Session qui sert le jeton CSRF puis lève l'erreur programmée au POST."""

    def __init__(self, error):
        self.headers = {}
        self._error = error

    def get(self, url, **kwargs):
        assert url.endswith('/api/auth/csrf')

        class _Resp:
            status_code = 200
            text = '{"csrfToken": "token-42"}'
            content = text.encode()

            def json(self):
                return {'csrfToken': 'token-42'}

        return _Resp()

    def post(self, url, **kwargs):
        raise self._error


def _submit_kwargs():
    return {
        'log_type_id': 2,
        'log_text': 'Merci pour la cache !',
        'visited_date': date(2026, 7, 26),
    }


def test_post_json_reports_before_send_for_a_connect_failure():
    reason = urllib3_exc.NewConnectionError(None, 'refused')
    client = GeocachingSubmitLogsClient(session=_RaisingSession(conn_error_from_max_retry(reason)))

    with pytest.raises(LogSubmitNetworkError) as excinfo:
        client.submit_geocache_log('GCB7C3Y', **_submit_kwargs())

    assert excinfo.value.outcome == 'network_failed_before_response'


def test_post_json_reports_unknown_outcome_for_a_mid_response_cut():
    inner = RemoteDisconnected('Remote end closed connection without response')
    error = requests.ConnectionError(urllib3_exc.ProtocolError('Connection aborted.', inner))
    client = GeocachingSubmitLogsClient(session=_RaisingSession(error))

    with pytest.raises(LogSubmitNetworkError) as excinfo:
        client.submit_geocache_log('GCB7C3Y', **_submit_kwargs())

    assert excinfo.value.outcome == 'unknown_remote_outcome'


def test_post_json_reports_unknown_outcome_for_a_read_timeout():
    client = GeocachingSubmitLogsClient(session=_RaisingSession(requests.ReadTimeout('timed out')))

    with pytest.raises(LogSubmitNetworkError) as excinfo:
        client.submit_geocache_log('GCB7C3Y', **_submit_kwargs())

    assert excinfo.value.outcome == 'unknown_remote_outcome'


# -- Codes d'erreur exposés par la route ---------------------------------------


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


def _raise_outcome(monkeypatch, outcome):
    class _FailingSubmitClient:
        def submit_geocache_log(self, gc_code, **kwargs):
            raise LogSubmitNetworkError('coupé', outcome=outcome)

    monkeypatch.setattr(logs_bp, 'GeocachingSubmitLogsClient', lambda *a, **k: _FailingSubmitClient())


def _submit(client, geocache_id, **overrides):
    payload = {'text': 'Trouvée sans souci, merci !', 'date': '2026-07-26', 'logType': 'note'}
    payload.update(overrides)
    return client.post(f'/api/geocaches/{geocache_id}/logs/submit', json=payload)


def test_route_surfaces_network_failed_before_response(client, app, monkeypatch):
    _raise_outcome(monkeypatch, 'network_failed_before_response')

    response = _submit(client, app.geocache_id)

    assert response.status_code == 502
    assert response.get_json()['error_code'] == 'NETWORK_FAILED_BEFORE_RESPONSE'


def test_route_surfaces_unknown_remote_outcome(client, app, monkeypatch):
    _raise_outcome(monkeypatch, 'unknown_remote_outcome')

    response = _submit(client, app.geocache_id)

    assert response.status_code == 502
    assert response.get_json()['error_code'] == 'UNKNOWN_REMOTE_OUTCOME'
