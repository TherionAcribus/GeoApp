"""Tests de l'épinglage des notes du carnet.

L'épinglage est une propriété de la liaison (géocache, note) — table
d'association `geocache_note` — et non de la note elle-même : une même note
liée à deux caches peut être épinglée sur l'une et pas sur l'autre.
"""

import pytest

from gc_backend import create_app
from gc_backend.database import db
from gc_backend.geocaches.models import Geocache, Note, GeocacheNote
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


@pytest.fixture
def geocache(app):
    with app.app_context():
        zone = Zone(name='Pin zone')
        db.session.add(zone)
        db.session.flush()
        gc = Geocache(
            gc_code='GCPIN001',
            name='Cache pin',
            type='Traditional Cache',
            difficulty=2.0,
            terrain=2.0,
            zone_id=zone.id,
        )
        db.session.add(gc)
        db.session.commit()
        return gc.id


@pytest.fixture
def other_geocache(app, geocache):
    with app.app_context():
        zone_id = db.session.get(Geocache, geocache).zone_id
        gc = Geocache(
            gc_code='GCPIN002',
            name='Autre cache',
            type='Traditional Cache',
            difficulty=2.0,
            terrain=2.0,
            zone_id=zone_id,
        )
        db.session.add(gc)
        db.session.commit()
        return gc.id


@pytest.fixture(autouse=True)
def mute_archive(app, monkeypatch):
    monkeypatch.setattr(archive_service.ArchiveService, 'sync_from_geocache', staticmethod(lambda geocache, force=False: True))


def create_note(client, geocache_id, content):
    resp = client.post(
        f'/api/geocaches/{geocache_id}/notes',
        json={'content': content, 'note_type': 'user', 'source': 'user'},
    )
    assert resp.status_code == 201
    return resp.get_json()['note']['id']


def list_notes(client, geocache_id):
    resp = client.get(f'/api/geocaches/{geocache_id}/notes')
    assert resp.status_code == 200
    return resp.get_json()['notes']


def pin(client, geocache_id, note_id, pinned=True):
    return client.put(f'/api/geocaches/{geocache_id}/notes/{note_id}/pin', json={'pinned': pinned})


def test_notes_are_unpinned_by_default(client, geocache):
    create_note(client, geocache, 'Note simple')
    notes = list_notes(client, geocache)
    assert len(notes) == 1
    assert notes[0]['pinned'] is False


def test_pin_marks_note_and_sorts_first(client, geocache):
    older = create_note(client, geocache, 'Ancienne')
    newer = create_note(client, geocache, 'Récente')

    resp = pin(client, geocache, older)
    assert resp.status_code == 200

    notes = list_notes(client, geocache)
    by_id = {n['id']: n for n in notes}
    assert by_id[older]['pinned'] is True
    assert by_id[newer]['pinned'] is False
    assert notes[0]['id'] == older, 'la note épinglée passe en tête malgré son ancienneté'


def test_unpin_restores_chronological_order(client, geocache):
    older = create_note(client, geocache, 'Ancienne')
    newer = create_note(client, geocache, 'Récente')
    pin(client, geocache, older)
    resp = pin(client, geocache, older, pinned=False)
    assert resp.status_code == 200

    notes = list_notes(client, geocache)
    assert notes[0]['id'] == newer, 'désépinglée, la note retrouve sa place chronologique'
    assert all(n['pinned'] is False for n in notes)


def test_several_pinned_notes_all_before_unpinned(client, geocache):
    a = create_note(client, geocache, 'A')
    b = create_note(client, geocache, 'B')
    c = create_note(client, geocache, 'C')
    pin(client, geocache, a)
    pin(client, geocache, c)

    notes = list_notes(client, geocache)
    pinned_ids = {n['id'] for n in notes if n['pinned']}
    assert pinned_ids == {a, c}
    positions = {n['id']: i for i, n in enumerate(notes)}
    assert positions[b] > positions[a]
    assert positions[b] > positions[c]


def test_pin_is_per_geocache(client, app, geocache, other_geocache):
    """Une note liée à deux caches n'est épinglée que sur celle choisie."""
    note_id = create_note(client, geocache, 'Note partagée')
    with app.app_context():
        db.session.add(GeocacheNote(geocache_id=other_geocache, note_id=note_id))
        db.session.commit()

    pin(client, geocache, note_id)

    assert list_notes(client, geocache)[0]['pinned'] is True
    assert list_notes(client, other_geocache)[0]['pinned'] is False, \
        "l'épinglage ne doit pas fuiter vers l'autre cache"


def test_pin_unknown_note_returns_404(client, geocache):
    resp = pin(client, geocache, 99999)
    assert resp.status_code == 404


def test_pin_note_of_other_geocache_returns_404(client, geocache, other_geocache):
    note_id = create_note(client, other_geocache, 'Note ailleurs')
    resp = pin(client, geocache, note_id)
    assert resp.status_code == 404, 'la note existe mais pas pour cette cache'


def test_pin_requires_boolean(client, geocache):
    note_id = create_note(client, geocache, 'Note')
    resp = client.put(f'/api/geocaches/{geocache}/notes/{note_id}/pin', json={})
    assert resp.status_code == 400


def test_global_notes_include_pinned_flag(client, geocache):
    note_id = create_note(client, geocache, 'Note globale')
    pin(client, geocache, note_id)
    resp = client.get('/api/notes')
    assert resp.status_code == 200
    notes = resp.get_json()['notes']
    assert len(notes) == 1
    assert notes[0]['pinned'] is True
