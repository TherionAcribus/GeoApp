"""Tests de l'endpoint `/api/geocaches/in-progress` (tableau de bord d'accueil)."""

import sys
import types
from datetime import datetime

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


def test_in_progress_lists_only_visible_zones(monkeypatch):
    monkeypatch.setenv('TESTING', '1')
    monkeypatch.setenv('GEOAPP_TEST_DATABASE_URI', 'sqlite:///:memory:')
    app = create_app()

    with app.app_context():
        db.create_all()
        visible = Zone(name='Visible')
        hidden = Zone(name='Cachée', is_hidden=True)
        db.session.add_all([visible, hidden])
        db.session.flush()

        specs = [('in_progress', visible.id) for _ in range(7)]
        specs += [
            ('solved', visible.id),
            ('not_solved', visible.id),
            ('in_progress', hidden.id),
        ]
        for i, (status, zone_id) in enumerate(specs):
            db.session.add(Geocache(
                zone_id=zone_id,
                gc_code=f'GC{i}',
                name=f'Cache {i}',
                solved=status,
                updated_at=datetime(2026, 1, i + 1),
            ))
        db.session.commit()

        client = app.test_client()
        response = client.get('/api/geocaches/in-progress')
        assert response.status_code == 200
        data = response.get_json()['geocaches']
        assert [g['gc_code'] for g in data] == ['GC6', 'GC5', 'GC4', 'GC3', 'GC2', 'GC1']
        assert set(data[0]) == {'id', 'gc_code', 'name', 'zone_name'}
        assert data[0]['zone_name'] == 'Visible'
