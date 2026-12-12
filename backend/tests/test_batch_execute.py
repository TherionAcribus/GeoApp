"""
Tests de régression pour l'exécution batch des plugins.

Ces tests pilotent le vrai thread d'arrière-plan : ils polluent donc le moins
possible le PluginManager (un seul faux plugin) et attendent toujours l'état
terminal avant de démonter les fixtures.
"""

import copy
import sys
import time
import types

import pytest

try:
    import pyproj  # type: ignore  # noqa: F401
except ModuleNotFoundError:  # pragma: no cover - dépendance optionnelle en test
    class _FakeGeod:
        def __init__(self, **_kwargs):
            pass

        def inv(self, *_args, **_kwargs):
            return 0.0, 0.0, 0.0

    sys.modules['pyproj'] = types.SimpleNamespace(Geod=_FakeGeod)

from gc_backend import create_app
from gc_backend.database import db
from gc_backend.models import Zone
from gc_backend.geocaches.models import Geocache


DEFAULT_PLUGIN_RESULT = {
    'status': 'ok',
    'summary': 'ok',
    'results': [{'text_output': 'N 48° 51.000 E 002° 21.000'}],
    'plugin_info': {
        'name': 'fake_plugin',
        'version': '1.0',
        'execution_time_ms': 1,
    },
}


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


@pytest.fixture(autouse=True)
def clean_batch_tasks():
    """Isole les tests de la rétention en mémoire des tâches batch."""
    from gc_backend.blueprints.plugins import execute

    execute.batch_tasks.clear()
    yield
    execute.batch_tasks.clear()


@pytest.fixture
def geocache_ids(app):
    """Cinq géocaches de test, renvoyées dans leur ordre de création."""
    with app.app_context():
        zone = Zone(name='Batch Plugin Test Zone')
        db.session.add(zone)
        db.session.flush()

        created = []
        for index in range(5):
            geocache = Geocache(
                gc_code=f'GCBATCH{index + 1}',
                name=f'Cache {index + 1}',
                owner='TherionAcribus',
                type='Mystery Cache',
                favorites_count=10 + index,
                logs_count=100 + index,
                found=(index == 1),
                zone_id=zone.id,
            )
            db.session.add(geocache)
            created.append(geocache)
        db.session.commit()
        return [gc.id for gc in created]


@pytest.fixture
def fake_plugin(app, monkeypatch):
    """Remplace les deux entrées du PluginManager utilisées par le batch."""
    from gc_backend.blueprints.plugins import _common

    manager = app.plugin_manager
    # La validation HTTP et l'exécution passent par deux chemins historiques :
    # ils doivent bien aboutir sur la même instance monkeypatchée.
    assert manager is _common._plugin_manager

    state = {
        'sleep': 0.0,
        'result': copy.deepcopy(DEFAULT_PLUGIN_RESULT),
        'metadata': {},
        'calls': [],
    }

    def fake_get_plugin_info(plugin_name):
        if plugin_name == 'fake_plugin':
            return {'name': 'fake_plugin', 'metadata': copy.deepcopy(state['metadata'])}
        return None

    def fake_execute_plugin(plugin_name, inputs, **kwargs):
        state['calls'].append({
            'plugin_name': plugin_name,
            'inputs': dict(inputs or {}),
            'kwargs': dict(kwargs),
        })
        if state['sleep']:
            time.sleep(state['sleep'])
        result = state['result']
        if callable(result):
            return result(plugin_name, inputs)
        return copy.deepcopy(result)

    monkeypatch.setattr(manager, 'get_plugin_info', fake_get_plugin_info)
    monkeypatch.setattr(manager, 'execute_plugin', fake_execute_plugin)
    return state


def wait_for_batch(client, task_id, timeout=10.0):
    """Attend l'état terminal d'une tâche batch réellement asynchrone."""
    deadline = time.monotonic() + timeout
    last_status = None

    while time.monotonic() < deadline:
        response = client.get(f'/api/plugins/batch-status/{task_id}')
        assert response.status_code == 200
        last_status = response.get_json()
        if (
            last_status.get('status') in {'completed', 'failed', 'cancelled'}
            and last_status.get('completed_at') is not None
        ):
            return last_status
        time.sleep(0.05)

    pytest.fail(f"La tâche batch {task_id} n'est pas terminée: {last_status}")


def start_batch(client, geocache_ids, execution_mode='sequential', inputs=None):
    response = client.post(
        '/api/plugins/batch-execute',
        json={
            'plugin_name': 'fake_plugin',
            'geocache_ids': geocache_ids,
            'inputs': inputs or {},
            'options': {'execution_mode': execution_mode},
        },
    )
    assert response.status_code == 200
    return response.get_json()['task_id']


def test_batch_execute_completes(client, geocache_ids, fake_plugin):
    ids = geocache_ids[:2]

    task_id = start_batch(client, ids)
    final_status = wait_for_batch(client, task_id)

    assert final_status['status'] == 'completed'
    assert len(final_status['results']) == 2
    assert all(result['status'] == 'completed' for result in final_status['results'])
    assert final_status['progress']['completed'] == 2
    assert final_status['progress']['errors'] == 0
    assert final_status['progress']['percentage'] == 100


def test_batch_status_light_strips_heavy_fields(client, geocache_ids, fake_plugin):
    fake_plugin['result'] = {
        'status': 'ok',
        'summary': 'résumé complet',
        'metadata': {'confidence': 0.9},
        'warnings': ['avertissement'],
        'results': [{
            'text_output': 'abc',
            'coordinates': {'formatted': 'N 48° 51.000 E 002° 21.000'},
            'decimal_latitude': 48.85,
            'decimal_longitude': 2.35,
            'image': 'BASE64DATA',
            'extra': 1,
        }],
        'plugin_info': {
            'name': 'fake_plugin',
            'version': '1.0',
        },
    }

    task_id = start_batch(client, geocache_ids[:1])
    final_status = wait_for_batch(client, task_id)
    assert final_status['status'] == 'completed'

    response = client.get(f'/api/plugins/batch-status/{task_id}?light=1')
    assert response.status_code == 200
    light_status = response.get_json()
    light_result = light_status['results'][0]['result']

    assert light_result['summary'] == 'résumé complet'
    assert light_result['metadata'] == {'confidence': 0.9}
    assert light_result['warnings'] == ['avertissement']
    assert light_result['plugin_info'] == {'name': 'fake_plugin', 'version': '1.0'}
    assert light_result['results'] == [{
        'text_output': 'abc',
        'coordinates': {'formatted': 'N 48° 51.000 E 002° 21.000'},
        'decimal_latitude': 48.85,
        'decimal_longitude': 2.35,
    }]
    assert 'image' not in light_result['results'][0]
    assert 'extra' not in light_result['results'][0]

    # Sans le paramètre light, les données stockées restent complètes.
    response = client.get(f'/api/plugins/batch-status/{task_id}')
    assert response.status_code == 200
    full_result = response.get_json()['results'][0]['result']
    assert full_result['results'][0]['image'] == 'BASE64DATA'
    assert full_result['results'][0]['extra'] == 1


def test_batch_scoring_enabled_passed_to_executor(client, geocache_ids, fake_plugin):
    task_id = start_batch(client, geocache_ids[:2], inputs={'enable_scoring': True})
    final_status = wait_for_batch(client, task_id)

    assert final_status['status'] == 'completed'
    assert len(fake_plugin['calls']) == 2
    assert all(call['kwargs'].get('apply_scoring') is True for call in fake_plugin['calls'])

    # Cas témoin : sans input ni metadata, le scoring reste désactivé.
    fake_plugin['calls'].clear()
    task_id = start_batch(client, geocache_ids[:1])
    final_status = wait_for_batch(client, task_id)

    assert final_status['status'] == 'completed'
    assert len(fake_plugin['calls']) == 1
    assert fake_plugin['calls'][0]['kwargs'].get('apply_scoring') is False


def test_batch_scoring_from_plugin_metadata(client, geocache_ids, fake_plugin):
    fake_plugin['metadata'] = {'enable_scoring': True}

    task_id = start_batch(client, geocache_ids[:2])
    final_status = wait_for_batch(client, task_id)

    assert final_status['status'] == 'completed'
    assert len(fake_plugin['calls']) == 2
    assert all(call['kwargs'].get('apply_scoring') is True for call in fake_plugin['calls'])


def test_batch_archive_tracking(client, geocache_ids, fake_plugin, monkeypatch):
    from gc_backend.geocaches.archive_service import ArchiveService

    tracking_calls = []

    def spy_add_resolution_plugin(gc_code, plugin_name):
        tracking_calls.append((gc_code, plugin_name))
        return True

    monkeypatch.setattr(
        ArchiveService,
        'add_resolution_plugin',
        staticmethod(spy_add_resolution_plugin),
    )

    ids = geocache_ids[:2]
    task_id = start_batch(client, ids)
    final_status = wait_for_batch(client, task_id)

    assert final_status['status'] == 'completed'
    expected_calls = sorted(
        (result['gc_code'], 'fake_plugin') for result in final_status['results']
    )
    assert sorted(tracking_calls) == expected_calls
    assert len(tracking_calls) == len(ids)

    # Un résultat d'erreur ne doit jamais être tracké.
    tracking_calls.clear()
    fake_plugin['result'] = {
        'status': 'error',
        'error': {'message': 'boom'},
        'results': [],
    }
    task_id = start_batch(client, ids)
    final_status = wait_for_batch(client, task_id)

    assert final_status['status'] == 'completed'
    assert all(result['status'] == 'error' for result in final_status['results'])
    assert tracking_calls == []

    # Un succès sans résultats n'est pas tracké non plus.
    tracking_calls.clear()
    fake_plugin['result'] = {
        'status': 'ok',
        'summary': 'ok',
        'results': [],
    }
    task_id = start_batch(client, ids)
    final_status = wait_for_batch(client, task_id)

    assert final_status['status'] == 'completed'
    assert all(result['status'] == 'completed' for result in final_status['results'])
    assert tracking_calls == []


def test_batch_marks_error_results(client, geocache_ids, fake_plugin):
    ids = geocache_ids[:3]
    fake_plugin['result'] = {
        'status': 'error',
        'error': {'message': 'boom'},
        'results': [],
    }

    task_id = start_batch(client, ids)
    final_status = wait_for_batch(client, task_id)

    assert final_status['status'] == 'completed'
    assert all(result['status'] == 'error' for result in final_status['results'])
    assert all('boom' in result['error'] for result in final_status['results'])
    assert final_status['progress']['errors'] == len(ids)
    assert final_status['progress']['percentage'] == 100


def test_batch_cancel(client, geocache_ids, fake_plugin):
    fake_plugin['sleep'] = 0.5
    ids = geocache_ids[:4]

    task_id = start_batch(client, ids)
    response = client.post(f'/api/plugins/batch-cancel/{task_id}')

    assert response.status_code == 200
    final_status = wait_for_batch(client, task_id)
    assert final_status['status'] == 'cancelled'


def test_batch_pause_resume(client, geocache_ids, fake_plugin):
    fake_plugin['sleep'] = 0.2
    ids = geocache_ids[:5]

    task_id = start_batch(client, ids)
    response = client.post(f'/api/plugins/batch-pause/{task_id}')

    assert response.status_code == 200
    assert response.get_json()['paused'] is True

    deadline = time.monotonic() + 2.0
    paused_seen = False
    while time.monotonic() < deadline:
        status = client.get(f'/api/plugins/batch-status/{task_id}').get_json()
        if status.get('paused') is True:
            paused_seen = True
            break
        time.sleep(0.05)
    assert paused_seen

    response = client.post(f'/api/plugins/batch-resume/{task_id}')
    assert response.status_code == 200
    assert response.get_json()['paused'] is False

    final_status = wait_for_batch(client, task_id)
    assert final_status['status'] == 'completed'
    assert final_status['paused'] is False
    assert all(result['status'] == 'completed' for result in final_status['results'])


def test_batch_pause_finished_task_returns_409(client, geocache_ids, fake_plugin):
    task_id = start_batch(client, geocache_ids[:1])
    final_status = wait_for_batch(client, task_id)
    assert final_status['status'] == 'completed'

    response = client.post(f'/api/plugins/batch-pause/{task_id}')

    assert response.status_code == 409
    assert response.get_json()['error'] == 'Task already finished'


def test_batch_execute_validation(client, geocache_ids, fake_plugin):
    response = client.post(
        '/api/plugins/batch-execute',
        json={'geocache_ids': [geocache_ids[0]]},
    )
    assert response.status_code == 400

    response = client.post(
        '/api/plugins/batch-execute',
        json={'plugin_name': 'fake_plugin', 'geocache_ids': []},
    )
    assert response.status_code == 400

    response = client.post(
        '/api/plugins/batch-execute',
        json={'plugin_name': 'unknown_plugin', 'geocache_ids': [geocache_ids[0]]},
    )
    assert response.status_code == 404

    missing_id = max(geocache_ids) + 1000
    response = client.post(
        '/api/plugins/batch-execute',
        json={'plugin_name': 'fake_plugin', 'geocache_ids': [missing_id]},
    )
    assert response.status_code == 404


def test_batch_max_concurrency_validation(client, geocache_ids, fake_plugin):
    def post_batch(max_concurrency):
        return client.post(
            '/api/plugins/batch-execute',
            json={
                'plugin_name': 'fake_plugin',
                'geocache_ids': geocache_ids[:1],
                'inputs': {},
                'options': {'max_concurrency': max_concurrency},
            },
        )

    for invalid_value in (0, 11, '3', True):
        response = post_batch(invalid_value)
        assert response.status_code == 400
        assert response.get_json() == {
            'error': 'max_concurrency must be an integer between 1 and 10'
        }

    response = post_batch(2)
    assert response.status_code == 200
    task_id = response.get_json()['task_id']
    final_status = wait_for_batch(client, task_id)
    assert final_status['status'] == 'completed'


def test_batch_parallel_mode_completes(client, geocache_ids, fake_plugin):
    ids = geocache_ids[:3]

    task_id = start_batch(client, ids, execution_mode='parallel')
    final_status = wait_for_batch(client, task_id)

    assert final_status['status'] == 'completed'
    assert len(final_status['results']) == 3
    assert all(result['status'] == 'completed' for result in final_status['results'])
    assert final_status['progress']['percentage'] == 100


def test_batch_list_includes_geocache_ids(client, geocache_ids, fake_plugin):
    ids = geocache_ids[:3]

    task_id = start_batch(client, ids)
    final_status = wait_for_batch(client, task_id)
    assert final_status['status'] == 'completed'

    response = client.get('/api/plugins/batch-list')
    assert response.status_code == 200
    tasks = response.get_json()['tasks']
    entry = next(task for task in tasks if task['task_id'] == task_id)
    assert entry['geocache_ids'] == ids
