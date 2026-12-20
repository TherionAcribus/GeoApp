"""Réconciliation d'un envoi de log incertain par relecture du logbook.

Une réponse incomprise (forme changée, 5xx) ou une coupure réseau en vol ne
disent pas si le log a été créé. Plutôt que de renvoyer l'utilisateur vérifier
à la main dans tous les cas, la route relit les logs récents de la cache et
compare type + auteur + date + texte normalisé :

- « confirmed » : le log EST sur Geocaching.com — la route rejoint le chemin de
  succès normal, avec tout le bookkeeping local (marquage trouvée, insertion
  du log, visites GPS…) ;
- « absent » : la page « mes logs » a été lue et rien ne correspond — échec
  ferme (`GC_SUBMIT_FAILED`), le renvoi est sans risque, et c'est la relecture
  qui le prouve, pas la forme de la réponse ;
- « ambiguous » : correspondance partielle, fiche illisible ou preuve
  incomplète — l'issue reste incertaine, jamais de feu vert à un doublon.
"""
from __future__ import annotations

from datetime import datetime

import pytest

from gc_backend import create_app
from gc_backend.blueprints import logs as logs_bp
from gc_backend.database import db
from gc_backend.geocaches.models import Geocache
from gc_backend.models import Zone
from gc_backend.services.geocaching_logs import (
    GeocacheLogData,
    GeocachingLogsError,
    LogbookFetchResult,
)
from gc_backend.services.geocaching_submit_logs import LogSubmitNetworkError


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


def _log_entry(**overrides):
    """Un log du logbook, tel que `fetch_logbook` le parserait — celui qu'on
    vient peut-être de créer : note du 26 juillet par therion."""
    base = dict(
        external_id='1336648432',
        author='Therion',
        author_guid='guid-moi',
        text='Trouvée sans souci, merci !',
        date=datetime(2026, 7, 26),
        log_type='Write note',
        is_favorite=False,
    )
    base.update(overrides)
    return GeocacheLogData(**base)


def _install_logbook(monkeypatch, *, result=None, error=None):
    """Faux client logbook : la réconciliation lit ce qu'on lui donne."""
    class _FakeLogsClient:
        def fetch_logbook(self, gc_code, **kwargs):
            if error is not None:
                raise error
            return result

    monkeypatch.setattr(logs_bp, 'GeocachingLogsClient', lambda *a, **k: _FakeLogsClient())


def _own_logbook(*logs):
    """Un logbook dont la page « mes logs » a été lue — preuve complète."""
    return LogbookFetchResult(
        logs=list(logs),
        friend_external_ids=set(),
        own_external_ids={log.external_id for log in logs},
    )


def _gc_result(monkeypatch, result):
    class _FakeSubmitClient:
        def submit_geocache_log(self, gc_code, **kwargs):
            return result

    monkeypatch.setattr(logs_bp, 'GeocachingSubmitLogsClient', lambda *a, **k: _FakeSubmitClient())


def _gc_network_cut(monkeypatch):
    class _FailingSubmitClient:
        def submit_geocache_log(self, gc_code, **kwargs):
            raise LogSubmitNetworkError('coupé en vol', outcome='unknown_remote_outcome')

    monkeypatch.setattr(logs_bp, 'GeocachingSubmitLogsClient', lambda *a, **k: _FailingSubmitClient())


def _submit(client, geocache_id, **overrides):
    payload = {'text': 'Trouvée sans souci, merci !', 'date': '2026-07-26', 'logType': 'note'}
    payload.update(overrides)
    return client.post(f'/api/geocaches/{geocache_id}/logs/submit', json=payload)


# -- Réponse incomprise : la réconciliation tranche -------------------------------


def test_unrecognized_response_confirmed_joins_the_success_path(client, app, monkeypatch):
    """Le 200 à la forme changée avait bel et bien créé le log : succès complet,
    avec bookkeeping local — exactement comme si la réponse avait été reconnue."""
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'forme inconnue'})
    _install_logbook(monkeypatch, result=_own_logbook(_log_entry()))

    response = _submit(client, app.geocache_id)

    assert response.status_code == 200
    body = response.get_json()
    assert body['submitted'] is True
    assert body['reconciled'] == 'confirmed'
    assert body['log_reference_code'] == '1336648432'
    # Le bookkeeping a suivi : le log est inséré en base avec l'identifiant du logbook.
    assert body['log'] is not None
    assert body['log']['external_id'] == '1336648432'


def test_unrecognized_response_absent_is_a_firm_failure(client, app, monkeypatch):
    """La page « mes logs » est lue et vide : rien n'a été créé, renvoi sans risque."""
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'forme inconnue'})
    _install_logbook(monkeypatch, result=_own_logbook())

    response = _submit(client, app.geocache_id)

    assert response.status_code == 502
    body = response.get_json()
    assert body['error_code'] == 'GC_SUBMIT_FAILED'
    assert body['reconciled'] == 'absent'


def test_empty_logbook_without_own_page_stays_ambiguous(client, app, monkeypatch):
    """La page « mes logs » n'a pas pu être lue : un log antidaté hors de la
    fenêtre passerait pour absent — jamais de feu vert sur une preuve incomplète."""
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'forme inconnue'})
    _install_logbook(monkeypatch, result=LogbookFetchResult(logs=[], friend_external_ids=set(), own_external_ids=None))

    response = _submit(client, app.geocache_id)

    assert response.get_json()['error_code'] == 'GC_UNRECOGNIZED_RESPONSE'


def test_partial_match_stays_ambiguous(client, app, monkeypatch):
    """Même type, même auteur, même jour — mais un texte différent : peut-être
    le nôtre réécrit par le site, peut-être pas. On ne tranche ni succès ni absent."""
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'forme inconnue'})
    _install_logbook(monkeypatch, result=_own_logbook(_log_entry(text='Un tout autre texte.')))

    response = _submit(client, app.geocache_id)

    assert response.get_json()['error_code'] == 'GC_UNRECOGNIZED_RESPONSE'


def test_unreadable_logbook_stays_ambiguous(client, app, monkeypatch):
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'forme inconnue'})
    _install_logbook(monkeypatch, error=GeocachingLogsError('réseau mort'))

    response = _submit(client, app.geocache_id)

    assert response.get_json()['error_code'] == 'GC_UNRECOGNIZED_RESPONSE'


def test_a_log_of_another_type_is_not_ours(client, app, monkeypatch):
    """Un « Found it » de therion le même jour ne vaut pas pour la note envoyée."""
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'forme inconnue'})
    _install_logbook(monkeypatch, result=_own_logbook(_log_entry(log_type='Found it')))

    response = _submit(client, app.geocache_id)

    assert response.get_json()['error_code'] == 'GC_SUBMIT_FAILED'


def test_a_log_of_another_day_is_not_ours(client, app, monkeypatch):
    """Même type, même auteur, mais un jour franchement différent (jour > 12,
    aucune lecture croisée possible) : ce n'est pas le nôtre."""
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'forme inconnue'})
    _install_logbook(monkeypatch, result=_own_logbook(_log_entry(date=datetime(2026, 7, 20))))

    response = _submit(client, app.geocache_id)

    assert response.get_json()['error_code'] == 'GC_SUBMIT_FAILED'


def test_a_swapped_day_month_date_still_confirms(client, app, monkeypatch):
    """Compte en dd/MM : « 05/07/2026 » lu 7 mai par le parseur, mais le 5 juillet
    reste une lecture possible — le texte, lui, ne trompe pas."""
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'forme inconnue'})
    _install_logbook(monkeypatch, result=_own_logbook(_log_entry(date=datetime(2026, 5, 7))))

    response = _submit(client, app.geocache_id, date='2026-07-05')

    assert response.status_code == 200
    assert response.get_json()['reconciled'] == 'confirmed'


def test_confirmed_reconciliation_is_replayed_not_resubmitted(client, app, monkeypatch):
    """Le succès réconcilié est mémorisé sous l'operationId : le retry le rejoue."""
    sent = {'count': 0}

    class _CountingSubmitClient:
        def submit_geocache_log(self, gc_code, **kwargs):
            sent['count'] += 1
            return {'ok': True, 'status': 200, 'body': 'forme inconnue'}

    monkeypatch.setattr(logs_bp, 'GeocachingSubmitLogsClient', lambda *a, **k: _CountingSubmitClient())
    _install_logbook(monkeypatch, result=_own_logbook(_log_entry()))
    payload = {'text': 'Trouvée sans souci, merci !', 'date': '2026-07-26', 'logType': 'note',
               'operationId': 'op-123'}

    first = client.post(f'/api/geocaches/{app.geocache_id}/logs/submit', json=payload)
    second = client.post(f'/api/geocaches/{app.geocache_id}/logs/submit', json=payload)

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.get_json()['reconciled'] == 'confirmed'
    assert sent['count'] == 1


# -- Coupure réseau en vol : même réconciliation -----------------------------------


def test_network_cut_confirmed_joins_the_success_path(client, app, monkeypatch):
    """Timeout après création — le cas classique : la relecture le retrouve."""
    _gc_network_cut(monkeypatch)
    _install_logbook(monkeypatch, result=_own_logbook(_log_entry()))

    response = _submit(client, app.geocache_id)

    assert response.status_code == 200
    body = response.get_json()
    assert body['submitted'] is True
    assert body['reconciled'] == 'confirmed'


def test_network_cut_absent_is_a_firm_failure(client, app, monkeypatch):
    """Coupure en vol mais rien dans le logbook : le renvoi est sans risque."""
    _gc_network_cut(monkeypatch)
    _install_logbook(monkeypatch, result=_own_logbook())

    response = _submit(client, app.geocache_id)

    assert response.status_code == 502
    body = response.get_json()
    assert body['error_code'] == 'GC_SUBMIT_FAILED'
    assert body['reconciled'] == 'absent'


def test_network_cut_without_decisive_proof_stays_uncertain(client, app, monkeypatch):
    _gc_network_cut(monkeypatch)
    _install_logbook(monkeypatch, error=GeocachingLogsError('réseau toujours mort'))

    response = _submit(client, app.geocache_id)

    assert response.get_json()['error_code'] == 'UNKNOWN_REMOTE_OUTCOME'


# -- La concordance de texte, avec les spécificités du rendu -----------------------


def test_markdown_and_rendered_text_reconcile(client, app, monkeypatch):
    """Le corps envoyé est markdown, le logbook rendu puis nettoyé : l'empreinte
    ignore les deux — « **super** » côté envoi retrouve « super » côté logbook."""
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'forme inconnue'})
    _install_logbook(monkeypatch, result=_own_logbook(_log_entry(text='Trouvée sans souci, merci !')))

    response = _submit(client, app.geocache_id, text='Trouvée **sans souci**, merci !')

    assert response.status_code == 200
    assert response.get_json()['reconciled'] == 'confirmed'


# -- Signalements (Needs Maintenance / Needs Archived) : même réconciliation --------


def _report(client, geocache_id, **overrides):
    payload = {'category': 'needsMaintenance', 'text': 'Couvercle cassé.', 'date': '2026-07-26',
               'main_log_type': 'found'}
    payload.update(overrides)
    return client.post(f'/api/geocaches/{geocache_id}/logs/report-problem', json=payload)


def _nm_entry(**overrides):
    """Le signalement NM tel que le logbook le rapporterait."""
    base = dict(
        external_id='1336648440',
        author='Therion',
        author_guid='guid-moi',
        text='Couvercle cassé.',
        date=datetime(2026, 7, 26),
        log_type='Needs Maintenance',
        is_favorite=False,
    )
    base.update(overrides)
    return GeocacheLogData(**base)


def test_report_unrecognized_response_confirmed_joins_success(client, app, monkeypatch):
    """Le signalement est retrouvé dans le logbook : succès complet, comme si la
    réponse avait été reconnue — le log est inséré en base."""
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'forme inconnue'})
    _install_logbook(monkeypatch, result=_own_logbook(_nm_entry()))

    response = _report(client, app.geocache_id)

    assert response.status_code == 200
    body = response.get_json()
    assert body['submitted'] is True
    assert body['reconciled'] == 'confirmed'
    assert body['log_reference_code'] == '1336648440'
    assert body['log'] is not None


def test_report_unrecognized_response_absent_is_firm(client, app, monkeypatch):
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'forme inconnue'})
    _install_logbook(monkeypatch, result=_own_logbook())

    response = _report(client, app.geocache_id)

    assert response.status_code == 502
    body = response.get_json()
    assert body['error_code'] == 'GC_SUBMIT_FAILED'
    assert body['reconciled'] == 'absent'


def test_report_without_decisive_proof_stays_uncertain(client, app, monkeypatch):
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'forme inconnue'})
    _install_logbook(monkeypatch, error=GeocachingLogsError('boom'))

    response = _report(client, app.geocache_id)

    assert response.get_json()['error_code'] == 'GC_UNRECOGNIZED_RESPONSE'


def test_report_network_cut_confirmed_joins_success(client, app, monkeypatch):
    _gc_network_cut(monkeypatch)
    _install_logbook(monkeypatch, result=_own_logbook(_nm_entry()))

    response = _report(client, app.geocache_id)

    assert response.status_code == 200
    assert response.get_json()['reconciled'] == 'confirmed'


def test_report_network_cut_absent_is_firm(client, app, monkeypatch):
    _gc_network_cut(monkeypatch)
    _install_logbook(monkeypatch, result=_own_logbook())

    response = _report(client, app.geocache_id)

    assert response.status_code == 502
    assert response.get_json()['error_code'] == 'GC_SUBMIT_FAILED'


def test_the_main_log_does_not_confirm_the_problem_report(client, app, monkeypatch):
    """Cas réel du chaînage : le log principal (« Found it », même jour, même
    auteur, texte parfois proche) est dans le logbook — il ne doit JAMAIS valider
    le signalement NM, qui est un autre type de log."""
    _gc_result(monkeypatch, {'ok': True, 'status': 200, 'body': 'forme inconnue'})
    _install_logbook(monkeypatch, result=_own_logbook(
        _log_entry(log_type='Found it', text='Couvercle cassé.', date=datetime(2026, 7, 26))))

    response = _report(client, app.geocache_id)

    assert response.get_json()['error_code'] == 'GC_SUBMIT_FAILED'


def test_report_refusal_stays_firm_without_reconciliation(client, app, monkeypatch):
    """Un refus structuré reste un refus : pas de relecture, la réconciliation
    ne concerne que les issues incertaines."""
    calls = {'count': 0}

    class _CountingLogsClient:
        def fetch_logbook(self, gc_code, **kwargs):
            calls['count'] += 1
            return _own_logbook()

    monkeypatch.setattr(logs_bp, 'GeocachingLogsClient', lambda *a, **k: _CountingLogsClient())
    _gc_result(monkeypatch, {
        'ok': False, 'status': 200, 'error_http_status': 400,
        'error_code': 'BAD_USER_INPUT', 'error_message': 'Cannot report',
    })

    response = _report(client, app.geocache_id)

    assert response.get_json()['error_code'] == 'GC_MISSING_LOG_REFERENCE'
    assert calls['count'] == 0
