"""Tests de l'export JSON du carnet (par cache et global).

Le format est pensé pour la réimportation : un seul format uniforme avec un
tableau `geocaches` (un élément pour l'export d'une cache), les notes portant
tout ce qu'il faut pour les recréer — type, source, dates, épinglage.
"""

import json

import pytest

from gc_backend import create_app
from gc_backend.database import db
from gc_backend.geocaches.models import Geocache
from gc_backend.geocaches import archive_service
from gc_backend.models import Zone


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
def mute_archive(app, monkeypatch):
    monkeypatch.setattr(archive_service.ArchiveService, 'sync_from_geocache', staticmethod(lambda geocache, force=False: True))


@pytest.fixture
def geocache(app):
    with app.app_context():
        zone = Zone(name='Export zone')
        db.session.add(zone)
        db.session.flush()
        gc = Geocache(
            gc_code='GCEXP001',
            name='Cache export',
            type='Traditional Cache',
            difficulty=2.0,
            terrain=2.0,
            zone_id=zone.id,
        )
        db.session.add(gc)
        db.session.commit()
        return gc.id


def create_geocache(app, gc_code, name, zone_id):
    with app.app_context():
        gc = Geocache(
            gc_code=gc_code,
            name=name,
            type='Traditional Cache',
            difficulty=2.0,
            terrain=2.0,
            zone_id=zone_id,
        )
        db.session.add(gc)
        db.session.commit()
        return gc.id


def create_note(client, geocache_id, content, note_type='user'):
    resp = client.post(
        f'/api/geocaches/{geocache_id}/notes',
        json={'content': content, 'note_type': note_type, 'source': 'user'},
    )
    assert resp.status_code == 201
    return resp.get_json()['note']['id']


def export_json(resp):
    assert resp.status_code == 200
    return json.loads(resp.data.decode('utf-8'))


def test_export_geocache_structure(client, geocache):
    create_note(client, geocache, 'Première note')
    resp = client.get(f'/api/geocaches/{geocache}/notes/export')
    data = export_json(resp)

    assert data['format'] == 'geoapp-carnet-export'
    assert data['version'] == 1
    assert data['exported_at']
    assert len(data['geocaches']) == 1

    entry = data['geocaches'][0]
    assert entry['gc_code'] == 'GCEXP001'
    assert entry['name'] == 'Cache export'
    assert 'gc_personal_note' in entry
    assert len(entry['notes']) == 1


def test_export_notes_carry_reimportable_fields(client, geocache):
    note_id = create_note(client, geocache, 'Un indice', note_type='clue')
    client.put(f'/api/geocaches/{geocache}/notes/{note_id}/pin', json={'pinned': True})

    data = export_json(client.get(f'/api/geocaches/{geocache}/notes/export'))
    note = data['geocaches'][0]['notes'][0]
    for field in ('content', 'note_type', 'source', 'created_at', 'updated_at', 'pinned'):
        assert field in note, f'champ réimportable manquant : {field}'
    assert note['content'] == 'Un indice'
    assert note['note_type'] == 'clue'
    assert note['pinned'] is True


def test_export_geocache_includes_personal_note(client, app, geocache):
    with app.app_context():
        gc = db.session.get(Geocache, geocache)
        gc.gc_personal_note = 'Ma note perso GC'
        db.session.commit()

    data = export_json(client.get(f'/api/geocaches/{geocache}/notes/export'))
    assert data['geocaches'][0]['gc_personal_note'] == 'Ma note perso GC'


def test_export_geocache_filename_header(client, geocache):
    resp = client.get(f'/api/geocaches/{geocache}/notes/export')
    disposition = resp.headers.get('Content-Disposition', '')
    assert 'attachment' in disposition
    assert 'GCEXP001' in disposition
    assert '.json' in disposition


def test_export_unknown_geocache_returns_404(client):
    resp = client.get('/api/geocaches/99999/notes/export')
    assert resp.status_code == 404


def test_export_global_groups_caches_with_notes(client, app, geocache):
    with app.app_context():
        zone_id = db.session.get(Geocache, geocache).zone_id
    other = create_geocache(app, 'GCEXP002', 'Autre cache', zone_id)
    empty = create_geocache(app, 'GCEXP003', 'Cache vide', zone_id)

    create_note(client, geocache, 'Note de la première')
    create_note(client, other, 'Note de la seconde')

    data = export_json(client.get('/api/notes/export'))
    assert data['format'] == 'geoapp-carnet-export'
    gc_codes = {entry['gc_code'] for entry in data['geocaches']}
    assert gc_codes == {'GCEXP001', 'GCEXP002'}, \
        'les caches sans note ni note perso ne doivent pas encombrer l export'
    assert 'GCEXP003' not in gc_codes
    _ = empty


def test_export_global_includes_personal_note_only_caches(client, app, geocache):
    """Une cache sans note GeoApp mais avec une note perso GC figure à l'export."""
    with app.app_context():
        zone_id = db.session.get(Geocache, geocache).zone_id
    with app.app_context():
        gc = db.session.get(Geocache, geocache)
        gc.gc_personal_note = 'Note perso seule'
        db.session.commit()

    data = export_json(client.get('/api/notes/export'))
    entries = {entry['gc_code']: entry for entry in data['geocaches']}
    assert 'GCEXP001' in entries
    assert entries['GCEXP001']['gc_personal_note'] == 'Note perso seule'
    assert entries['GCEXP001']['notes'] == []


def test_export_global_empty_when_no_notes(client):
    data = export_json(client.get('/api/notes/export'))
    assert data['geocaches'] == []
