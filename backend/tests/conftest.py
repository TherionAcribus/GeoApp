"""
Configuration globale pytest pour les tests gc-backend.

Ce fichier configure l'environnement de test :
- Désactive la découverte automatique des plugins pendant les tests
- Configure les fixtures globales
"""
import os
import pytest


@pytest.fixture(scope='session', autouse=True)
def disable_plugin_discovery():
    """
    Désactive la découverte automatique des plugins pendant les tests.
    
    Les tests créent leurs propres fixtures de plugins et ne doivent pas
    être pollués par les plugins réels du système.
    """
    os.environ['TESTING'] = '1'
    yield
    del os.environ['TESTING']


@pytest.fixture(autouse=True)
def clear_user_token_cache():
    """
    Le cache des userToken est partagé au niveau module (le client est recréé
    à chaque requête) : on le vide entre les tests pour qu'un token « caché »
    par un test ne soit pas servi au suivant, dont la session est un faux
    objet différent.
    """
    from gc_backend.services.geocaching_logs import _USER_TOKEN_CACHE

    _USER_TOKEN_CACHE.clear()
    yield
    _USER_TOKEN_CACHE.clear()


@pytest.fixture(autouse=True)
def no_remote_found_check(monkeypatch):
    """
    Avant un « Found it », ``logs/submit`` lit ma date de trouvaille sur Geocaching.com.
    Jamais en test : un test qui en a besoin remplace ``remote_found_date`` lui-même.
    """
    from gc_backend.services import my_found_dates

    monkeypatch.setattr(my_found_dates, 'remote_found_date', lambda gc_code: None)


@pytest.fixture(autouse=True)
def logged_in_by_default(monkeypatch):
    """
    Les routes de ``logs`` qui envoient vers Geocaching.com exigent une session
    connectée : sans double, le vrai service tenterait un fetch réseau en test.
    Connecté par défaut ici ; un test qui veut une session expirée substitue
    son propre service (son monkeypatch passe après celui-ci).
    """
    from gc_backend.blueprints import logs as logs_bp

    class _FakeAuthService:
        def is_logged_in(self) -> bool:
            return True

        def get_auth_state(self, force_check: bool = False):
            return type('State', (), {'user_info': None})()

        def apply_submitted_log(self, **kwargs):
            return None

    monkeypatch.setattr(logs_bp, 'get_auth_service', lambda: _FakeAuthService())


@pytest.fixture(autouse=True)
def no_logbook_reconciliation_by_default(monkeypatch):
    """
    La réconciliation d'un envoi incertain relit le logbook sur Geocaching.com :
    sans double, un test exercant un chemin incertain tenterait un vrai fetch.
    Hors-ligne par défaut — la réconciliation sort « ambigu », ce qui préserve
    le comportement historique attendu par les tests de classification. Un test
    qui veut trancher injecte son propre faux client (son monkeypatch passe
    après celui-ci).
    """
    from gc_backend.blueprints import logs as logs_bp
    from gc_backend.services.geocaching_logs import GeocachingLogsError

    class _OfflineLogsClient:
        def fetch_logbook(self, *args, **kwargs):
            raise GeocachingLogsError('no network in tests')

    monkeypatch.setattr(logs_bp, 'GeocachingLogsClient', lambda *a, **k: _OfflineLogsClient())
