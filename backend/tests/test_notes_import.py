"""Tests de l'import par lot du carnet (format geoapp-carnet-export).

Sémantique arrêtée :
- doublons exacts (même contenu sur la même cache) ignorés — l'import est rejouable ;
- note perso GC.com : ne remplit que les caches sans note locale, jamais d'écrasement ;
- caches inconnues ignorées mais listées dans le rapport ;
- dates et épinglage restaurés fidèlement.
"""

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
        zone = Zone(name='Import zone')
        db.session.add(zone)
        db.session.flush()
        gc = Geocache(
            gc_code='GCIMP001',
            name='Cache import',
            type='Traditional Cache',
            difficulty=2.0,
            terrain=2.0,
            zone_id=zone.id,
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


def import_payload(client, payload):
    return client.post('/api/notes/import', json=payload)


def sample_payload(**entry_overrides):
    entry = {
        'gc_code': 'GCIMP001',
        'name': 'Cache import',
        'gc_personal_note': None,
        'notes': [
            {
                'content': 'Un indice importé',
                'note_type': 'clue',
                'source': 'user',
                'source_plugin': None,
                'created_at': '2024-05-01T10:00:00+00:00',
                'updated_at': '2024-05-02T11:00:00+00:00',
                'pinned': True,
            },
        ],
    }
    entry.update(entry_overrides)
    return {
        'format': 'geoapp-carnet-export',
        'version': 1,
        'exported_at': '2024-06-01T00:00:00+00:00',
        'geocaches': [entry],
    }


def list_notes(client, geocache_id):
    resp = client.get(f'/api/geocaches/{geocache_id}/notes')
    assert resp.status_code == 200
    return resp.get_json()['notes']


def test_import_restores_note_faithfully(client, geocache):
    resp = import_payload(client, sample_payload())
    assert resp.status_code == 200
    report = resp.get_json()
    assert report['imported_notes'] == 1

    notes = list_notes(client, geocache)
    assert len(notes) == 1
    note = notes[0]
    assert note['content'] == 'Un indice importé'
    assert note['note_type'] == 'clue'
    assert note['pinned'] is True
    assert note['created_at'].startswith('2024-05-01'), 'la date d origine doit être restaurée'


def test_import_skips_exact_duplicates(client, geocache):
    payload = sample_payload()
    first = import_payload(client, payload).get_json()
    assert first['imported_notes'] == 1

    second = import_payload(client, payload).get_json()
    assert second['imported_notes'] == 0
    assert second['skipped_duplicates'] == 1, 'rejouer le même import ne doit rien dupliquer'
    assert len(list_notes(client, geocache)) == 1


def test_import_does_not_merge_same_content_across_caches(client, app, geocache):
    """Deux caches différentes peuvent avoir la même note — pas de dédup globale."""
    with app.app_context():
        zone_id = db.session.get(Geocache, geocache).zone_id
        other = Geocache(gc_code='GCIMP002', name='Autre', type='Traditional', difficulty=1.0, terrain=1.0, zone_id=zone_id)
        db.session.add(other)
        db.session.commit()

    payload = sample_payload()
    payload['geocaches'].append(dict(sample_payload()['geocaches'][0], gc_code='GCIMP002'))
    report = import_payload(client, payload).get_json()
    assert report['imported_notes'] == 2


def test_import_fills_empty_personal_note(client, geocache):
    payload = sample_payload(gc_personal_note='Note perso restaurée')
    report = import_payload(client, payload).get_json()
    assert report['personal_notes_imported'] == 1

    with client.application.app_context():
        gc = db.session.get(Geocache, geocache)
        assert gc.gc_personal_note == 'Note perso restaurée'


def test_import_never_overwrites_personal_note(client, app, geocache):
    with app.app_context():
        gc = db.session.get(Geocache, geocache)
        gc.gc_personal_note = 'Version locale plus récente'
        db.session.commit()

    payload = sample_payload(gc_personal_note='Ancienne version exportée')
    report = import_payload(client, payload).get_json()
    assert report['personal_notes_imported'] == 0
    assert report['personal_notes_skipped'] == 1

    with app.app_context():
        gc = db.session.get(Geocache, geocache)
        assert gc.gc_personal_note == 'Version locale plus récente'


def test_import_unknown_cache_skipped_and_reported(client, geocache):
    payload = sample_payload()
    payload['geocaches'].append(dict(sample_payload()['geocaches'][0], gc_code='GCUNKNOWN'))
    report = import_payload(client, payload).get_json()
    assert report['imported_notes'] == 1, 'la cache connue doit être importée malgré l inconnue'
    assert 'GCUNKNOWN' in report['unknown_caches']
    assert 'GCIMP001' not in report['unknown_caches']


def test_import_rejects_invalid_format(client):
    resp = import_payload(client, {'format': 'autre-chose', 'version': 1, 'geocaches': []})
    assert resp.status_code == 400

    resp = import_payload(client, {'version': 1, 'geocaches': []})
    assert resp.status_code == 400

    resp = import_payload(client, {'format': 'geoapp-carnet-export', 'version': 99, 'geocaches': []})
    assert resp.status_code == 400, 'une version majeure inconnue doit être rejetée'


def test_import_skips_invalid_note_type_but_continues(client, geocache):
    payload = sample_payload()
    bad_note = dict(payload['geocaches'][0]['notes'][0], content='Note invalide', note_type='type-inexistant', pinned=False)
    payload['geocaches'][0]['notes'].append(bad_note)
    report = import_payload(client, payload).get_json()
    assert report['imported_notes'] == 1
    assert len(report['errors']) == 1
    assert 'type-inexistant' in report['errors'][0]


def test_export_import_round_trip(client, geocache):
    """Le format d'export doit être directement réimportable — c'est son contrat."""
    note_id = create_note(client, geocache, 'Note à sauvegarder', note_type='hypothesis_validated')
    client.put(f'/api/geocaches/{geocache}/notes/{note_id}/pin', json={'pinned': True})

    export_resp = client.get(f'/api/geocaches/{geocache}/notes/export')
    payload = export_resp.get_json()

    # Suppression de la note, puis réimport depuis le fichier d'export
    client.delete(f'/api/notes/{note_id}')
    assert len(list_notes(client, geocache)) == 0

    report = import_payload(client, payload).get_json()
    assert report['imported_notes'] == 1
    notes = list_notes(client, geocache)
    assert notes[0]['content'] == 'Note à sauvegarder'
    assert notes[0]['note_type'] == 'hypothesis_validated'
    assert notes[0]['pinned'] is True
