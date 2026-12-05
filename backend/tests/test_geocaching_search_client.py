import pytest
import requests

from gc_backend.geocaches.search_client import GeocachingSearchClient


class _FakeResponse:
    """Réponse HTTP factice portant un statut, des en-têtes et un payload JSON."""

    def __init__(self, payload=None, status_code: int = 200, headers: dict | None = None) -> None:
        self._payload = payload
        self.status_code = status_code
        self.headers = headers or {}
        self.content = b'{}' if payload is not None else b''

    def json(self):
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f'{self.status_code} Error', response=self)
        return None


class _ScriptedSession:
    """Répond dans l'ordre les éléments du script : soit _FakeResponse, soit une exception à lever."""

    def __init__(self, script) -> None:
        self.script = list(script)
        self.calls = 0

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls += 1
        outcome = self.script.pop(0) if self.script else _FakeResponse({'results': [], 'total': 0})
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _search_client(script):
    """Client de recherche sur session scriptée, avec un sommeil factice qui enregistre les durées."""
    session = _ScriptedSession(script)
    sleeps = []
    client = GeocachingSearchClient(session=session, sleep=sleeps.append)
    return client, session, sleeps


def _record(code: str, lat: float = 48.85, lon: float = 2.35) -> dict:
    """Un enregistrement brut tel que renvoyé par l'API de recherche."""
    return {'code': code, 'postedCoordinates': {'latitude': lat, 'longitude': lon}}


def _page(*codes: str, total: int) -> _FakeResponse:
    """Une page de résultats valide annonçant ``total`` résultats côté serveur."""
    return _FakeResponse({'results': [_record(code) for code in codes], 'total': total})


def test_search_extracts_results_from_a_single_valid_page_without_sleeping():
    client, session, sleeps = _search_client([_page('GC00001', 'GC00002', total=2)])

    results = client.search(center_lat=48.85, center_lon=2.35, limit=10, per_query=10)

    assert [r.gc_code for r in results] == ['GC00001', 'GC00002']
    assert results[0].latitude == 48.85
    assert results[0].longitude == 2.35
    assert session.calls == 1
    assert sleeps == []


def test_search_deduplicates_a_gc_code_seen_on_two_pages_keeping_first_occurrence():
    client, session, sleeps = _search_client([
        _page('GC00001', 'GC00002', total=4),
        _page('GC00002', 'GC00003', total=4),
    ])

    results = client.search(center_lat=48.85, center_lon=2.35, limit=10, per_query=2)

    assert [r.gc_code for r in results] == ['GC00001', 'GC00002', 'GC00003']
    assert session.calls == 2
    assert sleeps == []


def test_search_retries_once_after_a_429_with_exponential_backoff():
    client, session, sleeps = _search_client([
        _FakeResponse(status_code=429),
        _page('GC00001', total=1),
    ])

    results = client.search(center_lat=48.85, center_lon=2.35, limit=10, per_query=10)

    assert [r.gc_code for r in results] == ['GC00001']
    assert session.calls == 2
    assert sleeps == [1]


def test_search_honours_retry_after_header_on_rate_limit():
    client, session, sleeps = _search_client([
        _FakeResponse(status_code=429, headers={'Retry-After': '5'}),
        _page('GC00001', total=1),
    ])

    results = client.search(center_lat=48.85, center_lon=2.35, limit=10, per_query=10)

    assert [r.gc_code for r in results] == ['GC00001']
    assert session.calls == 2
    assert sleeps == [5]


def test_search_gives_up_immediately_when_retry_after_is_too_long():
    client, session, sleeps = _search_client([
        _FakeResponse(status_code=429, headers={'Retry-After': '120'}),
    ])

    with pytest.raises(LookupError, match='gc_rate_limited'):
        client.search(center_lat=48.85, center_lon=2.35, limit=10, per_query=10)
    assert session.calls == 1
    assert sleeps == []


def test_search_raises_gc_rate_limited_when_rate_limit_persists():
    client, session, sleeps = _search_client([_FakeResponse(status_code=429)] * 3)

    with pytest.raises(LookupError, match='gc_rate_limited'):
        client.search(center_lat=48.85, center_lon=2.35, limit=10, per_query=10)
    assert session.calls == 3
    assert len(sleeps) == 2  # pas de pause après la dernière tentative


def test_search_propagates_http_error_on_server_error_without_retry():
    client, session, sleeps = _search_client([_FakeResponse(status_code=500)])

    with pytest.raises(requests.exceptions.HTTPError):
        client.search(center_lat=48.85, center_lon=2.35, limit=10, per_query=10)
    assert session.calls == 1
    assert sleeps == []


def test_search_aggregates_two_pages_and_stops_cleanly_on_a_partial_page():
    client, session, sleeps = _search_client([
        _page('GC00001', 'GC00002', 'GC00003', total=5),
        _page('GC00004', 'GC00005', total=5),
    ])

    results = client.search(center_lat=48.85, center_lon=2.35, limit=10, per_query=3)

    assert [r.gc_code for r in results] == ['GC00001', 'GC00002', 'GC00003', 'GC00004', 'GC00005']
    assert session.calls == 2
    assert sleeps == []
