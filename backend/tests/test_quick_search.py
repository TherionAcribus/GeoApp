"""Tests de l'endpoint `/api/search/quick` (palette de navigation universelle)."""

import sys
import types

import pytest

try:
    import pyproj  # type: ignore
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
from gc_backend.plugins.models import Plugin


def _plugin(name, enabled):
    return Plugin(
        name=name,
        version='1',
        source='custom',
        plugin_type='python',
        path='dummy',
        enabled=enabled,
    )


@pytest.fixture()
def app_ctx(monkeypatch):
    monkeypatch.setenv('TESTING', '1')
    monkeypatch.setenv('GEOAPP_TEST_DATABASE_URI', 'sqlite:///:memory:')
    app = create_app()

    with app.app_context():
        db.create_all()
        visible = Zone(name='Urban GC123')
        hidden = Zone(name='Zone secrète', is_hidden=True)
        db.session.add_all([visible, hidden])
        db.session.flush()

        db.session.add_all([
            Geocache(zone_id=visible.id, gc_code='GC1234', name='La grande boîte'),
            Geocache(zone_id=visible.id, gc_code='GC123', name='Cache exact'),
            Geocache(zone_id=visible.id, gc_code='GC999', name='A%_B literal'),
            Geocache(zone_id=hidden.id, gc_code='GC123', name='Cache cachée'),
            _plugin('gc123_tool', True),
            _plugin('gc123_disabled', False),
        ])
        db.session.commit()
        yield app


def test_quick_search_ranks_exact_and_hides_hidden(app_ctx, monkeypatch):
    monkeypatch.setattr(
        'gc_backend.blueprints.search._load_alphabets',
        lambda _dir: [
            {'id': 'morse', 'name': 'Morse', 'description': '', 'aliases': ['gc123abc']},
            {'id': 'rot', 'name': 'ROT13', 'description': '', 'aliases': []},
        ],
    )
    client = app_ctx.test_client()
    response = client.get('/api/search/quick?q=gc123')
    assert response.status_code == 200
    data = response.get_json()

    # Exact GC code first, hidden-zone cache excluded
    assert [c['gc_code'] for c in data['geocaches']][:2] == ['GC123', 'GC1234']
    assert all(c['name'] != 'Cache cachée' for c in data['geocaches'])
    assert set(data['geocaches'][0]) == {'id', 'gc_code', 'name', 'zone_name'}

    # Zone name match
    assert [z['name'] for z in data['zones']] == ['Urban GC123']

    # Enabled plugin only, alphabet matched via alias
    assert data['plugins'] == ['gc123_tool']
    assert [a['id'] for a in data['alphabets']] == ['morse']


def test_quick_search_wildcards_are_literal(app_ctx):
    client = app_ctx.test_client()
    response = client.get('/api/search/quick?q=%25_')
    assert response.status_code == 200
    data = response.get_json()
    # '%_' must match only the literal 'A%_B' name, never act as wildcards
    assert [c['name'] for c in data['geocaches']] == ['A%_B literal']


def test_quick_search_rejects_bad_lengths(app_ctx):
    client = app_ctx.test_client()
    assert client.get('/api/search/quick').status_code == 400
    assert client.get('/api/search/quick?q=x').status_code == 400
    assert client.get('/api/search/quick?q=' + 'y' * 121).status_code == 400
