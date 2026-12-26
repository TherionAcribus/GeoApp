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
def seeded_geocache(app):
    with app.app_context():
        zone = Zone(name='Notes test zone')
        db.session.add(zone)
        db.session.flush()

        gc = Geocache(
            gc_code='GCNOTES1',
            name='Cache notes',
            type='Traditional Cache',
            difficulty=2.0,
            terrain=2.0,
            zone_id=zone.id,
        )
        db.session.add(gc)
        db.session.commit()
        return gc.id


@pytest.fixture
def archive_calls(app, monkeypatch):
    """Mock ArchiveService.sync_from_geocache pour suivre les appels sans toucher la BDD."""
    calls = []

    def _fake_sync(geocache, force=False):
        calls.append(geocache.id)
        return True

    monkeypatch.setattr(archive_service.ArchiveService, 'sync_from_geocache', staticmethod(_fake_sync))
    return calls


def test_create_note_syncs_archive(client, seeded_geocache, archive_calls):
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Une note', 'note_type': 'user', 'source': 'user'},
    )
    assert resp.status_code == 201
    assert archive_calls == [seeded_geocache]


def test_update_note_syncs_archive(client, seeded_geocache, archive_calls):
    create = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Init', 'note_type': 'user', 'source': 'user'},
    )
    note_id = create.get_json()['note']['id']

    archive_calls.clear()
    resp = client.put(f'/api/notes/{note_id}', json={'content': 'Modifiee'})
    assert resp.status_code == 200
    assert archive_calls == [seeded_geocache]


def test_delete_note_syncs_archive(client, seeded_geocache, archive_calls):
    create = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'A supprimer', 'note_type': 'user', 'source': 'user'},
    )
    note_id = create.get_json()['note']['id']

    archive_calls.clear()
    resp = client.delete(f'/api/notes/{note_id}')
    assert resp.status_code == 200
    assert resp.get_json() == {'deleted': True}
    # Bug #5 : la suppression doit aussi resync l'archive, comme create/update.
    assert archive_calls == [seeded_geocache]


def test_delete_note_removes_note_and_link(client, app, seeded_geocache):
    create = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'A supprimer', 'note_type': 'user', 'source': 'user'},
    )
    note_id = create.get_json()['note']['id']

    resp = client.delete(f'/api/notes/{note_id}')
    assert resp.status_code == 200

    with app.app_context():
        assert Note.query.get(note_id) is None
        assert GeocacheNote.query.filter_by(note_id=note_id).count() == 0


def test_delete_unknown_note_returns_404(client):
    resp = client.delete('/api/notes/999999')
    assert resp.status_code == 404


def test_update_note_only_user_notes_editable(client, seeded_geocache, archive_calls):
    create = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Source externe', 'note_type': 'system', 'source': 'earthcoach'},
    )
    note_id = create.get_json()['note']['id']

    resp = client.put(f'/api/notes/{note_id}', json={'content': 'Tentative'})
    assert resp.status_code == 400


def test_create_note_rejects_invalid_source(client, seeded_geocache):
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Note', 'note_type': 'user', 'source': 'malicious'},
    )
    assert resp.status_code == 400
    assert 'source' in resp.get_json()['error']


def test_create_note_rejects_invalid_note_type(client, seeded_geocache):
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Note', 'note_type': 'admin', 'source': 'user'},
    )
    assert resp.status_code == 400
    assert 'note_type' in resp.get_json()['error']


def test_create_note_accepts_earthcoach_source(client, seeded_geocache, archive_calls):
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Synthese EC', 'note_type': 'system', 'source': 'earthcoach', 'source_plugin': 'earthcoach'},
    )
    assert resp.status_code == 201
    assert resp.get_json()['note']['source'] == 'earthcoach'


def test_update_note_rejects_invalid_note_type(client, seeded_geocache, archive_calls):
    create = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Note', 'note_type': 'user', 'source': 'user'},
    )
    note_id = create.get_json()['note']['id']

    resp = client.put(f'/api/notes/{note_id}', json={'note_type': 'admin'})
    assert resp.status_code == 400
    assert 'note_type' in resp.get_json()['error']


def test_sync_personal_note_to_geocaching_pushes_content(client, seeded_geocache, monkeypatch):
    """L'endpoint direct /api/geocaches/<id>/notes/sync-to-geocaching pousse un contenu
    arbitraire vers GC.com sans dependre d'une note applicative."""
    pushed = {}

    class _FakeClient:
        def update_personal_note(self, gc_code, note):
            pushed['gc_code'] = gc_code
            pushed['note'] = note
            return {'ok': True}

    monkeypatch.setattr('gc_backend.blueprints.notes.GeocachingPersonalNotesClient', lambda: _FakeClient())

    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes/sync-to-geocaching',
        json={'content': 'Nouvelle note GC'},
    )
    assert resp.status_code == 200
    assert pushed == {'gc_code': 'GCNOTES1', 'note': 'Nouvelle note GC'}
    assert resp.get_json()['gc_personal_note'] == 'Nouvelle note GC'


def test_sync_personal_note_to_geocaching_allows_empty_content(client, seeded_geocache, monkeypatch):
    """On peut vider la note GC.com en envoyant un contenu vide."""
    pushed = {}

    class _FakeClient:
        def update_personal_note(self, gc_code, note):
            pushed['note'] = note
            return {'ok': True}

    monkeypatch.setattr('gc_backend.blueprints.notes.GeocachingPersonalNotesClient', lambda: _FakeClient())

    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes/sync-to-geocaching',
        json={'content': ''},
    )
    assert resp.status_code == 200
    assert pushed['note'] == ''
    assert resp.get_json()['gc_personal_note'] == ''


@pytest.mark.parametrize('note_type', ['clue', 'calculation', 'result', 'hypothesis'])
def test_create_note_accepts_resolution_types(client, seeded_geocache, archive_calls, note_type):
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Piste de resolution', 'note_type': note_type},
    )
    assert resp.status_code == 201
    note = resp.get_json()['note']
    assert note['note_type'] == note_type
    assert note['source'] == 'user'

    fetched = client.get(f'/api/geocaches/{seeded_geocache}/notes').get_json()['notes']
    assert fetched[0]['note_type'] == note_type


def test_create_note_defaults_to_user_type(client, seeded_geocache, archive_calls):
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Brouillon'},
    )
    assert resp.status_code == 201
    assert resp.get_json()['note']['note_type'] == 'user'


def test_hypothesis_status_transitions_preserve_note(client, seeded_geocache, archive_calls):
    create = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Peut-etre **Vigenere** ?', 'note_type': 'hypothesis'},
    )
    note = create.get_json()['note']

    for next_type in ('hypothesis_validated', 'hypothesis_rejected', 'hypothesis'):
        resp = client.put(f"/api/notes/{note['id']}", json={'note_type': next_type})
        assert resp.status_code == 200
        updated = resp.get_json()['note']
        assert updated['note_type'] == next_type
        # PUT type-only : contenu Markdown, source et id inchanges.
        assert updated['content'] == note['content']
        assert updated['source'] == 'user'
        assert updated['id'] == note['id']

    fetched = client.get(f'/api/geocaches/{seeded_geocache}/notes').get_json()['notes']
    assert fetched[0]['note_type'] == 'hypothesis'
    assert fetched[0]['content'] == note['content']


@pytest.mark.parametrize('bad_value', [['hypothesis'], {'type': 'clue'}, 42])
def test_note_type_non_string_rejected(client, seeded_geocache, bad_value):
    create = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Note', 'note_type': 'user'},
    )
    note_id = create.get_json()['note']['id']

    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Note', 'note_type': bad_value},
    )
    assert resp.status_code == 400

    resp = client.put(f'/api/notes/{note_id}', json={'note_type': bad_value})
    assert resp.status_code == 400

    fetched = client.get(f'/api/geocaches/{seeded_geocache}/notes').get_json()['notes']
    assert fetched[0]['note_type'] == 'user'


def test_update_note_invalid_type_does_not_mutate_content(client, seeded_geocache, archive_calls):
    create = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Original', 'note_type': 'hypothesis'},
    )
    note_id = create.get_json()['note']['id']

    resp = client.put(f'/api/notes/{note_id}', json={'content': 'Mute', 'note_type': 'admin'})
    assert resp.status_code == 400

    fetched = client.get(f'/api/geocaches/{seeded_geocache}/notes').get_json()['notes']
    assert fetched[0]['content'] == 'Original'
    assert fetched[0]['note_type'] == 'hypothesis'


def test_sync_from_geocaching_failure_preserves_cached_note(client, app, seeded_geocache, monkeypatch):
    """Une erreur reseau lors de l'import ne doit ni effacer la note en cache,
    ni reussir en silence : 502 et BDD inchangee."""
    from gc_backend.database import db
    from gc_backend.geocaches.models import Geocache
    from gc_backend.services.geocaching_personal_notes import PersonalNoteFetchError

    class _FailingClient:
        def get_personal_note(self, gc_code):
            raise PersonalNoteFetchError('connexion impossible')

    monkeypatch.setattr('gc_backend.blueprints.notes.GeocachingPersonalNotesClient', lambda: _FailingClient())

    with app.app_context():
        geocache = db.session.get(Geocache, seeded_geocache)
        geocache.gc_personal_note = 'Note prealablement synchronisee'
        db.session.commit()

    resp = client.post(f'/api/geocaches/{seeded_geocache}/notes/sync-from-geocaching?force=true')
    assert resp.status_code == 502

    with app.app_context():
        geocache = db.session.get(Geocache, seeded_geocache)
        assert geocache.gc_personal_note == 'Note prealablement synchronisee'
        assert geocache.gc_personal_note_synced_at is None


def test_sync_from_geocaching_uses_cache_within_ttl(client, seeded_geocache, monkeypatch):
    """Un second import dans les 5 minutes ne refait pas de fetch GC.com :
    la comparaison de dates doit survivre au rechargement depuis SQLite
    (datetime naive, sans fuseau)."""
    fetch_calls = []

    class _FakeClient:
        def get_personal_note(self, gc_code):
            fetch_calls.append(gc_code)
            return 'note gc'

    monkeypatch.setattr('gc_backend.blueprints.notes.GeocachingPersonalNotesClient', lambda: _FakeClient())

    first = client.post(f'/api/geocaches/{seeded_geocache}/notes/sync-from-geocaching')
    assert first.status_code == 200
    assert 'cached' not in first.get_json()

    second = client.post(f'/api/geocaches/{seeded_geocache}/notes/sync-from-geocaching')
    assert second.status_code == 200
    assert second.get_json()['cached'] is True
    assert len(fetch_calls) == 1

    # force=true ignore le cache et refetch.
    third = client.post(f'/api/geocaches/{seeded_geocache}/notes/sync-from-geocaching?force=true')
    assert third.status_code == 200
    assert 'cached' not in third.get_json()
    assert len(fetch_calls) == 2


def test_note_timestamps_carry_utc_suffix(client, seeded_geocache, archive_calls):
    """Les dates sérialisées doivent porter le fuseau UTC : sans suffixe, le
    frontend les parse en heure locale et affiche un décalage. Le GET relit
    depuis SQLite (datetime naive) : le suffixe doit y être présent aussi."""
    create = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'Datée', 'note_type': 'user'},
    )
    assert create.status_code == 201
    assert create.get_json()['note']['created_at'].endswith('+00:00')

    fetched = client.get(f'/api/geocaches/{seeded_geocache}/notes').get_json()['notes'][0]
    assert fetched['created_at'].endswith('+00:00')
    assert fetched['updated_at'].endswith('+00:00')


def test_sync_from_geocaching_timestamp_carries_utc_suffix(client, seeded_geocache, monkeypatch):
    class _FakeClient:
        def get_personal_note(self, gc_code):
            return 'note gc'

    monkeypatch.setattr('gc_backend.blueprints.notes.GeocachingPersonalNotesClient', lambda: _FakeClient())

    resp = client.post(f'/api/geocaches/{seeded_geocache}/notes/sync-from-geocaching')
    assert resp.status_code == 200
    assert resp.get_json()['gc_personal_note_synced_at'].endswith('+00:00')

    # Le GET des notes expose les mêmes champs, relus depuis SQLite.
    data = client.get(f'/api/geocaches/{seeded_geocache}/notes').get_json()
    assert data['gc_personal_note_synced_at'].endswith('+00:00')


def test_sync_to_geocaching_surfaces_failure_reason(client, seeded_geocache, monkeypatch):
    """Un push refusé par GC.com (session expirée) renvoie 502 avec la raison,
    et n'écrit rien en base."""
    class _RefusingClient:
        def update_personal_note(self, gc_code, note):
            return {'ok': False, 'error': 'redirection vers la page de connexion'}

    monkeypatch.setattr('gc_backend.blueprints.notes.GeocachingPersonalNotesClient', lambda: _RefusingClient())

    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes/sync-to-geocaching',
        json={'content': 'note'},
    )
    assert resp.status_code == 502
    assert 'redirection' in resp.get_json()['error']


def test_sync_to_geocaching_rejects_overlong_content(client, seeded_geocache, monkeypatch):
    """La note perso GC.com est limitée à 2500 caractères : un contenu plus
    long est refusé (400), sans appel réseau ni écriture en base."""
    calls = []

    class _FakeClient:
        def update_personal_note(self, gc_code, note):
            calls.append(note)
            return {'ok': True}

    monkeypatch.setattr('gc_backend.blueprints.notes.GeocachingPersonalNotesClient', lambda: _FakeClient())

    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes/sync-to-geocaching',
        json={'content': 'x' * 2501},
    )
    assert resp.status_code == 400
    assert '2500' in resp.get_json()['error']
    assert not calls, 'aucun appel réseau ne doit partir'

    # 2500 exactement passe.
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes/sync-to-geocaching',
        json={'content': 'x' * 2500},
    )
    assert resp.status_code == 200
    assert len(calls) == 1


def test_sync_note_to_geocaching_rejects_overlong_append(client, seeded_geocache, monkeypatch):
    """Le endpoint par note applicative applique la même limite — cas typique :
    la concaténation « Ajouter » qui dépasse."""
    calls = []

    class _FakeClient:
        def update_personal_note(self, gc_code, note):
            calls.append(note)
            return {'ok': True}

    monkeypatch.setattr('gc_backend.blueprints.notes.GeocachingPersonalNotesClient', lambda: _FakeClient())

    create = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'courte', 'note_type': 'user'},
    )
    note_id = create.get_json()['note']['id']

    # Le frontend envoie le contenu final (concaténé) : la limite s'y applique.
    resp = client.post(
        f'/api/notes/{note_id}/sync-to-geocaching?geocacheId={seeded_geocache}',
        json={'content': 'y' * 2501},
    )
    assert resp.status_code == 400
    assert not calls


def test_sync_from_geocaching_syncs_archive(client, seeded_geocache, archive_calls, monkeypatch):
    """Un import réussi de la note GC.com doit resynchroniser l'archive :
    elle contient une copie de personal_note qui sinon devient périmée."""
    class _FakeClient:
        def get_personal_note(self, gc_code):
            return 'note importée'

    monkeypatch.setattr('gc_backend.blueprints.notes.GeocachingPersonalNotesClient', lambda: _FakeClient())

    resp = client.post(f'/api/geocaches/{seeded_geocache}/notes/sync-from-geocaching?force=true')
    assert resp.status_code == 200
    assert seeded_geocache in archive_calls


def test_sync_to_geocaching_syncs_archive(client, seeded_geocache, archive_calls, monkeypatch):
    class _FakeClient:
        def update_personal_note(self, gc_code, note):
            return {'ok': True}

    monkeypatch.setattr('gc_backend.blueprints.notes.GeocachingPersonalNotesClient', lambda: _FakeClient())

    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes/sync-to-geocaching',
        json={'content': 'note poussée'},
    )
    assert resp.status_code == 200
    assert seeded_geocache in archive_calls


def test_sync_note_to_geocaching_syncs_archive(client, seeded_geocache, archive_calls, monkeypatch):
    class _FakeClient:
        def update_personal_note(self, gc_code, note):
            return {'ok': True}

    monkeypatch.setattr('gc_backend.blueprints.notes.GeocachingPersonalNotesClient', lambda: _FakeClient())

    create = client.post(
        f'/api/geocaches/{seeded_geocache}/notes',
        json={'content': 'note app', 'note_type': 'user'},
    )
    note_id = create.get_json()['note']['id']
    archive_calls.clear()

    resp = client.post(f'/api/notes/{note_id}/sync-to-geocaching?geocacheId={seeded_geocache}')
    assert resp.status_code == 200
    assert seeded_geocache in archive_calls

# ─── Filet de sécurité : révisions et restauration ───────────────────────────


def _fake_push_client(monkeypatch, store):
    class _FakeClient:
        def update_personal_note(self, gc_code, note):
            store['gc_code'] = gc_code
            store['note'] = note
            return {'ok': True}

    monkeypatch.setattr('gc_backend.blueprints.notes.GeocachingPersonalNotesClient', lambda: _FakeClient())


def _create_note(client, geocache_id, content='Contenu initial'):
    resp = client.post(f'/api/geocaches/{geocache_id}/notes', json={'content': content})
    assert resp.status_code == 201
    return resp.get_json()['note']['id']


def test_edit_archives_previous_content(client, app, seeded_geocache):
    note_id = _create_note(client, seeded_geocache, 'version originale')
    resp = client.put(f'/api/notes/{note_id}', json={'content': 'version modifiee'})
    assert resp.status_code == 200

    history = client.get(f'/api/geocaches/{seeded_geocache}/notes/history').get_json()['items']
    edits = [item for item in history if item['kind'] == 'note_edit']
    assert len(edits) == 1
    assert edits[0]['content'] == 'version originale'
    assert edits[0]['note_exists'] is True


def test_type_only_update_does_not_archive(client, seeded_geocache):
    """Les transitions de type (hypotheses) sont reversibles depuis l'UI : pas de snapshot."""
    note_id = _create_note(client, seeded_geocache)
    resp = client.put(f'/api/notes/{note_id}', json={'note_type': 'hypothesis_validated'})
    assert resp.status_code == 200

    history = client.get(f'/api/geocaches/{seeded_geocache}/notes/history').get_json()['items']
    assert [item for item in history if item['kind'] == 'note_edit'] == []


def test_same_content_update_does_not_archive(client, seeded_geocache):
    note_id = _create_note(client, seeded_geocache, 'identique')
    resp = client.put(f'/api/notes/{note_id}', json={'content': 'identique'})
    assert resp.status_code == 200

    history = client.get(f'/api/geocaches/{seeded_geocache}/notes/history').get_json()['items']
    assert history == []


def test_delete_archives_note(client, seeded_geocache):
    note_id = _create_note(client, seeded_geocache, 'note a supprimer')
    resp = client.delete(f'/api/notes/{note_id}')
    assert resp.status_code == 200

    history = client.get(f'/api/geocaches/{seeded_geocache}/notes/history').get_json()['items']
    deletes = [item for item in history if item['kind'] == 'note_delete']
    assert len(deletes) == 1
    assert deletes[0]['content'] == 'note a supprimer'
    assert deletes[0]['note_exists'] is False


def test_push_archives_overwritten_gc_note(client, app, seeded_geocache, monkeypatch):
    """Un envoi qui ecrase une note GC.com non vide archive la version precedente."""
    with app.app_context():
        gc = db.session.get(Geocache, seeded_geocache)
        gc.gc_personal_note = 'ancienne note GC'
        db.session.commit()

    pushed = {}
    _fake_push_client(monkeypatch, pushed)
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes/sync-to-geocaching',
        json={'content': 'nouvelle version'},
    )
    assert resp.status_code == 200

    history = client.get(f'/api/geocaches/{seeded_geocache}/notes/history').get_json()['items']
    gc_items = [item for item in history if item['kind'] == 'gc_note']
    assert len(gc_items) == 1
    assert gc_items[0]['content'] == 'ancienne note GC'


def test_push_does_not_archive_empty_or_identical(client, app, seeded_geocache, monkeypatch):
    pushed = {}
    _fake_push_client(monkeypatch, pushed)

    # Note vide au depart : rien a archiver.
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes/sync-to-geocaching',
        json={'content': 'premiere version'},
    )
    assert resp.status_code == 200

    # Renvoi du meme contenu : rien de perdu, rien archive.
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes/sync-to-geocaching',
        json={'content': 'premiere version'},
    )
    assert resp.status_code == 200

    history = client.get(f'/api/geocaches/{seeded_geocache}/notes/history').get_json()['items']
    assert [item for item in history if item['kind'] == 'gc_note'] == []


def test_push_erase_archives_content(client, app, seeded_geocache, monkeypatch):
    """Vider la note GC.com est destructeur : le contenu efface est archive."""
    with app.app_context():
        gc = db.session.get(Geocache, seeded_geocache)
        gc.gc_personal_note = 'contenu qui va etre efface'
        db.session.commit()

    pushed = {}
    _fake_push_client(monkeypatch, pushed)
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes/sync-to-geocaching',
        json={'content': ''},
    )
    assert resp.status_code == 200

    history = client.get(f'/api/geocaches/{seeded_geocache}/notes/history').get_json()['items']
    gc_items = [item for item in history if item['kind'] == 'gc_note']
    assert len(gc_items) == 1
    assert gc_items[0]['content'] == 'contenu qui va etre efface'


def test_failed_push_archives_nothing(client, app, seeded_geocache, monkeypatch):
    with app.app_context():
        gc = db.session.get(Geocache, seeded_geocache)
        gc.gc_personal_note = 'version en ligne'
        db.session.commit()

    class _FailClient:
        def update_personal_note(self, gc_code, note):
            return {'ok': False, 'error': 'session expiree'}

    monkeypatch.setattr('gc_backend.blueprints.notes.GeocachingPersonalNotesClient', lambda: _FailClient())
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes/sync-to-geocaching',
        json={'content': 'tentative'},
    )
    assert resp.status_code == 502

    history = client.get(f'/api/geocaches/{seeded_geocache}/notes/history').get_json()['items']
    assert history == []


def test_restore_note_revision_updates_living_note(client, seeded_geocache):
    """Restaurer une ancienne version remplace le contenu — et le contenu actuel
    est archive a son tour : la restauration est elle-meme reversible."""
    note_id = _create_note(client, seeded_geocache, 'version originale')
    client.put(f'/api/notes/{note_id}', json={'content': 'version actuelle'})

    history = client.get(f'/api/geocaches/{seeded_geocache}/notes/history').get_json()['items']
    revision_id = next(item['id'] for item in history if item['kind'] == 'note_edit')

    resp = client.post(f'/api/notes/revisions/{revision_id}/restore')
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload['restored'] == 'updated'
    assert payload['note']['content'] == 'version originale'

    # La version "version actuelle" ecrasee par la restauration est archivee.
    history = client.get(f'/api/geocaches/{seeded_geocache}/notes/history').get_json()['items']
    contents = [item['content'] for item in history if item['kind'] == 'note_edit']
    assert 'version actuelle' in contents


def test_restore_note_revision_recreates_deleted_note(client, seeded_geocache):
    note_id = _create_note(client, seeded_geocache, 'note supprimee par accident')
    client.delete(f'/api/notes/{note_id}')

    history = client.get(f'/api/geocaches/{seeded_geocache}/notes/history').get_json()['items']
    revision_id = next(item['id'] for item in history if item['kind'] == 'note_delete')

    resp = client.post(f'/api/notes/revisions/{revision_id}/restore')
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload['restored'] == 'recreated'
    assert payload['note']['content'] == 'note supprimee par accident'

    # La note recreee est bien liee a la geocache.
    notes = client.get(f'/api/geocaches/{seeded_geocache}/notes').get_json()['notes']
    assert any(n['content'] == 'note supprimee par accident' for n in notes)


def test_restore_gc_revision_pushes_back(client, app, seeded_geocache, monkeypatch):
    """Restaurer une version GC.com la renvoie vers GC.com, et la version en
    ligne est archivee a son tour — la restauration est reversible."""
    pushed = {}
    _fake_push_client(monkeypatch, pushed)

    with app.app_context():
        gc = db.session.get(Geocache, seeded_geocache)
        gc.gc_personal_note = 'ancienne version'
        db.session.commit()

    # Ecrasement : 'ancienne version' est archivee.
    resp = client.post(
        f'/api/geocaches/{seeded_geocache}/notes/sync-to-geocaching',
        json={'content': 'version actuelle'},
    )
    assert resp.status_code == 200

    history = client.get(f'/api/geocaches/{seeded_geocache}/notes/history').get_json()['items']
    revision_id = next(item['id'] for item in history if item['kind'] == 'gc_note')

    resp = client.post(f'/api/geocaches/{seeded_geocache}/gc-note-history/{revision_id}/restore')
    assert resp.status_code == 200
    assert pushed['note'] == 'ancienne version'
    assert resp.get_json()['gc_personal_note'] == 'ancienne version'

    # 'version actuelle' a ete archivee a son tour pendant la restauration.
    history = client.get(f'/api/geocaches/{seeded_geocache}/notes/history').get_json()['items']
    gc_contents = [item['content'] for item in history if item['kind'] == 'gc_note']
    assert 'version actuelle' in gc_contents


@pytest.fixture
def two_caches_with_notes(app, client):
    """Deux zones, deux caches, des notes dans chacune — le terrain du carnet global."""
    with app.app_context():
        zone_a = Zone(name='Zone Alpha')
        zone_b = Zone(name='Zone Beta')
        db.session.add_all([zone_a, zone_b])
        db.session.flush()
        gc_a = Geocache(gc_code='GCAAAA1', name='Cache Alpha', type='Mystery',
                        difficulty=3.0, terrain=2.0, zone_id=zone_a.id, solved='in_progress')
        gc_b = Geocache(gc_code='GCBBBB1', name='Cache Beta', type='Traditional Cache',
                        difficulty=1.5, terrain=1.5, zone_id=zone_b.id, solved='solved')
        db.session.add_all([gc_a, gc_b])
        db.session.commit()
        ids = (gc_a.id, gc_b.id)
    gc_a_id, gc_b_id = ids
    client.post(f'/api/geocaches/{gc_a_id}/notes', json={'content': 'Hypothese alpha', 'note_type': 'hypothesis', 'source': 'user'})
    client.post(f'/api/geocaches/{gc_a_id}/notes', json={'content': 'Indice alpha', 'note_type': 'clue', 'source': 'user'})
    client.post(f'/api/geocaches/{gc_b_id}/notes', json={'content': 'Resultat beta', 'note_type': 'result', 'source': 'user'})
    return {'gc_a': gc_a_id, 'gc_b': gc_b_id}


def test_list_all_notes_aggregates_everything(client, two_caches_with_notes):
    resp = client.get('/api/notes')
    assert resp.status_code == 200
    data = resp.get_json()
    assert len(data['notes']) == 3
    # Chaque note porte le contexte de sa cache.
    by_content = {n['content']: n for n in data['notes']}
    hyp = by_content['Hypothese alpha']
    assert hyp['geocache']['gc_code'] == 'GCAAAA1'
    assert hyp['geocache']['name'] == 'Cache Alpha'
    assert hyp['geocache']['solved'] == 'in_progress'
    assert hyp['geocache']['zone_name'] == 'Zone Alpha'
    assert by_content['Resultat beta']['geocache']['zone_name'] == 'Zone Beta'


def test_list_all_notes_ordered_by_updated_desc(client, two_caches_with_notes):
    data = client.get('/api/notes').get_json()
    updated = [n['updated_at'] for n in data['notes']]
    assert updated == sorted(updated, reverse=True)


def test_list_all_notes_empty(client):
    resp = client.get('/api/notes')
    assert resp.status_code == 200
    assert resp.get_json() == {'notes': []}
