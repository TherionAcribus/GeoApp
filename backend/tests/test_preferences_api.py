"""
Tests pour le blueprint /api/preferences.
"""

import json
import sys
import types
import pytest

try:
    import pyproj  # type: ignore
except ModuleNotFoundError:  # pragma: no cover - dépendance optionnelle pour les tests
    class _FakeGeod:
        def __init__(self, **_kwargs):
            pass

        def inv(self, *_args, **_kwargs):
            return 0.0, 0.0, 0.0

    sys.modules['pyproj'] = types.SimpleNamespace(Geod=_FakeGeod)

try:
    import browser_cookie3  # type: ignore
except ModuleNotFoundError:  # pragma: no cover - dependance optionnelle pour les tests
    sys.modules['browser_cookie3'] = types.SimpleNamespace(
        chrome=lambda *args, **kwargs: [],
        edge=lambda *args, **kwargs: [],
        firefox=lambda *args, **kwargs: [],
        load=lambda *args, **kwargs: []
    )

from gc_backend import create_app
from gc_backend.database import db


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


def test_get_preferences_returns_defaults(client):
    response = client.get('/api/preferences')
    assert response.status_code == 200
    payload = json.loads(response.data)
    assert 'preferences' in payload
    assert payload['preferences']['geoApp.plugins.lazyMode'] is True
    assert payload['preferences']['geoApp.checkers.certitudes.keepPageOpen'] is False
    assert payload['preferences']['geoApp.checkers.geocaching.keepPageOpen'] is False


def test_put_preference_updates_value(client):
    response = client.put('/api/preferences/geoApp.plugins.lazyMode', json={'value': False})
    assert response.status_code == 200

    response = client.get('/api/preferences/geoApp.plugins.lazyMode')
    assert response.status_code == 200
    payload = json.loads(response.data)
    assert payload['value'] is False


def test_put_array_preference_keeps_list_value(client):
    response = client.put('/api/preferences/geoApp.alphabets.favoriteIds', json={'value': ['fremen', 'pigpen', 'fremen']})
    assert response.status_code == 200
    payload = json.loads(response.data)
    assert payload['value'] == ['fremen', 'pigpen']

    response = client.get('/api/preferences/geoApp.alphabets.favoriteIds')
    assert response.status_code == 200
    payload = json.loads(response.data)
    assert payload['value'] == ['fremen', 'pigpen']


def test_put_object_preference_keeps_object_value(client):
    list_preferences = {
        'viewMode': 'compact',
        'familyFilter': 'fiction',
        'showExamples': True,
        'fontSize': 24
    }
    response = client.put('/api/preferences/geoApp.alphabets.listPreferences', json={'value': list_preferences})
    assert response.status_code == 200
    payload = json.loads(response.data)
    assert payload['value'] == list_preferences

    response = client.get('/api/preferences/geoApp.alphabets.listPreferences')
    assert response.status_code == 200
    payload = json.loads(response.data)
    assert payload['value'] == list_preferences


def test_put_unknown_preference_returns_404(client):
    response = client.put('/api/preferences/unknown.key', json={'value': 1})
    assert response.status_code == 404


SENSITIVE_KEY = 'geoApp.ai.openRouter.apiKey'
SECRET_VALUE = 'sk-test-secret-1234567890'


def test_sensitive_value_is_masked_in_get_list(client):
    response = client.put(f'/api/preferences/{SENSITIVE_KEY}', json={'value': SECRET_VALUE})
    assert response.status_code == 200

    response = client.get('/api/preferences')
    assert response.status_code == 200
    payload = json.loads(response.data)
    assert payload['preferences'][SENSITIVE_KEY] is None
    assert SENSITIVE_KEY in payload['sensitiveKeys']
    assert SECRET_VALUE.encode() not in response.data


def test_sensitive_value_is_masked_in_get_single(client):
    client.put(f'/api/preferences/{SENSITIVE_KEY}', json={'value': SECRET_VALUE})

    response = client.get(f'/api/preferences/{SENSITIVE_KEY}')
    assert response.status_code == 200
    payload = json.loads(response.data)
    assert payload['value'] is None
    assert payload['sensitive'] is True
    assert payload['defined'] is True
    assert SECRET_VALUE.encode() not in response.data


def test_sensitive_value_remains_readable_by_backend(app, client):
    from gc_backend.utils.preferences import get_value_or_default

    client.put(f'/api/preferences/{SENSITIVE_KEY}', json={'value': SECRET_VALUE})
    with app.app_context():
        assert get_value_or_default(SENSITIVE_KEY) == SECRET_VALUE


def test_put_sensitive_does_not_log_the_value(client):
    from loguru import logger

    records = []
    sink_id = logger.add(lambda message: records.append(message.record['message']), level='INFO')
    try:
        client.put(f'/api/preferences/{SENSITIVE_KEY}', json={'value': SECRET_VALUE})
    finally:
        logger.remove(sink_id)

    logged = ''.join(records)
    assert SENSITIVE_KEY in logged
    assert SECRET_VALUE not in logged


def test_stored_keys_distinguishes_stored_from_defaults(client):
    response = client.get('/api/preferences')
    payload = json.loads(response.data)
    assert 'storedKeys' in payload
    assert 'geoApp.plugins.lazyMode' not in payload['storedKeys']

    client.put('/api/preferences/geoApp.plugins.lazyMode', json={'value': False})
    response = client.get('/api/preferences')
    payload = json.loads(response.data)
    assert 'geoApp.plugins.lazyMode' in payload['storedKeys']


def test_delete_preference_removes_stored_value(app, client):
    client.put('/api/preferences/geoApp.plugins.lazyMode', json={'value': False})

    response = client.delete('/api/preferences/geoApp.plugins.lazyMode')
    assert response.status_code == 200
    assert json.loads(response.data)['removed'] is True

    # La valeur retombe sur le défaut du schéma (lazyMode = True).
    response = client.get('/api/preferences/geoApp.plugins.lazyMode')
    assert json.loads(response.data)['value'] is True

    response = client.get('/api/preferences')
    assert 'geoApp.plugins.lazyMode' not in json.loads(response.data)['storedKeys']

    # Le modèle n'a plus de ligne AppConfig pour la clé.
    from gc_backend.models import AppConfig
    with app.app_context():
        assert AppConfig.get_value('geoApp.plugins.lazyMode') is None


def test_delete_preference_without_stored_value_is_idempotent(client):
    response = client.delete('/api/preferences/geoApp.plugins.lazyMode')
    assert response.status_code == 200
    assert json.loads(response.data)['removed'] is False


def test_delete_unknown_preference_returns_404(client):
    response = client.delete('/api/preferences/unknown.key')
    assert response.status_code == 404



def test_put_plugin_preference_refreshes_manager(client, app):
    """PUT /api/preferences/<clé plugins> recharge les préférences runtime
    du PluginManager sans redémarrage."""
    response = client.put(
        '/api/preferences/geoApp.plugins.executor.timeoutSec',
        json={'value': 15}
    )
    assert response.status_code == 200
    assert app.plugin_manager.default_timeout == 15

    response = client.delete('/api/preferences/geoApp.plugins.executor.timeoutSec')
    assert response.status_code == 200
    assert app.plugin_manager.default_timeout == 60


def test_patch_bulk_plugin_preference_refreshes_manager(client, app):
    """PATCH /api/preferences avec une clé plugins recharge le manager."""
    response = client.patch(
        '/api/preferences',
        json={'values': {'geoApp.plugins.executor.allowLongRunning': True}}
    )
    assert response.status_code == 200
    assert app.plugin_manager.allow_long_running is True


INTEGER_KEY = 'geoApp.gpxExport.maxGeocachingLogs'  # integer, min 0 max 50
NUMBER_KEY = 'geoApp.map.defaultZoom'  # number, min 2 max 18
STRING_KEY = 'geoApp.backend.apiBaseUrl'  # string sans enum
BOOLEAN_KEY = 'geoApp.plugins.lazyMode'


def test_put_boolean_rejects_unknown_string(client):
    response = client.put(f'/api/preferences/{BOOLEAN_KEY}', json={'value': 'abc'})
    assert response.status_code == 400


def test_put_boolean_accepts_false_string(client):
    response = client.put(f'/api/preferences/{BOOLEAN_KEY}', json={'value': 'false'})
    assert response.status_code == 200
    assert json.loads(response.data)['value'] is False


def test_put_boolean_accepts_true(client):
    response = client.put(f'/api/preferences/{BOOLEAN_KEY}', json={'value': True})
    assert response.status_code == 200
    assert json.loads(response.data)['value'] is True


@pytest.mark.parametrize('invalid', [3.9, True, '3.9', 'abc'])
def test_put_integer_rejects_non_integer_values(client, invalid):
    response = client.put(f'/api/preferences/{INTEGER_KEY}', json={'value': invalid})
    assert response.status_code == 400


@pytest.mark.parametrize('raw,expected', [('7', 7), (3.0, 3), (5, 5)])
def test_put_integer_accepts_integer_valued_inputs(client, raw, expected):
    response = client.put(f'/api/preferences/{INTEGER_KEY}', json={'value': raw})
    assert response.status_code == 200
    payload = json.loads(response.data)
    assert payload['value'] == expected
    assert isinstance(payload['value'], int)


@pytest.mark.parametrize('invalid', ['nan', 'inf', True])
def test_put_number_rejects_non_finite_or_boolean(client, invalid):
    response = client.put(f'/api/preferences/{NUMBER_KEY}', json={'value': invalid})
    assert response.status_code == 400


def test_put_number_accepts_decimal(client):
    response = client.put(f'/api/preferences/{NUMBER_KEY}', json={'value': 2.5})
    assert response.status_code == 200
    assert json.loads(response.data)['value'] == 2.5


@pytest.mark.parametrize('invalid', [{'a': 1}, ['a'], 42, True])
def test_put_string_rejects_non_string_values(client, invalid):
    response = client.put(f'/api/preferences/{STRING_KEY}', json={'value': invalid})
    assert response.status_code == 400


def test_put_null_value_is_rejected(client):
    response = client.put(f'/api/preferences/{BOOLEAN_KEY}', json={'value': None})
    assert response.status_code == 400

    response = client.get('/api/preferences')
    assert BOOLEAN_KEY not in json.loads(response.data)['storedKeys']


def test_patch_bulk_is_atomic_on_error(client):
    response = client.patch('/api/preferences', json={'values': {
        BOOLEAN_KEY: False,
        INTEGER_KEY: 'abc',
    }})
    assert response.status_code == 400

    # La première clé, pourtant valide, ne doit pas avoir été stockée.
    response = client.get('/api/preferences')
    payload = json.loads(response.data)
    assert BOOLEAN_KEY not in payload['storedKeys']
    assert INTEGER_KEY not in payload['storedKeys']


def test_patch_bulk_error_message_includes_key(client):
    response = client.patch('/api/preferences', json={'values': {
        INTEGER_KEY: 'abc',
    }})
    assert response.status_code == 400
    payload = json.loads(response.data)
    assert INTEGER_KEY in payload['message']


def test_patch_bulk_valid_stores_all_keys(client):
    response = client.patch('/api/preferences', json={'values': {
        BOOLEAN_KEY: False,
        INTEGER_KEY: 12,
    }})
    assert response.status_code == 200
    payload = json.loads(response.data)
    assert payload['updated'][BOOLEAN_KEY] is False
    assert payload['updated'][INTEGER_KEY] == 12

    response = client.get('/api/preferences')
    stored = json.loads(response.data)['storedKeys']
    assert BOOLEAN_KEY in stored
    assert INTEGER_KEY in stored


def test_plugin_preference_refresh_failure_does_not_break_response(
    client, app, monkeypatch
):
    """Un refresh du PluginManager qui échoue ne doit pas casser la réponse
    de la route preferences."""
    def boom():
        raise RuntimeError('refresh impossible')

    monkeypatch.setattr(
        app.plugin_manager, 'refresh_runtime_preferences', boom
    )

    response = client.put(
        '/api/preferences/geoApp.plugins.executor.timeoutSec',
        json={'value': 15}
    )
    assert response.status_code == 200
