"""Tests du limiteur de débit centralisé (gc_backend.services.rate_limit).

Aucun test ne dort réellement ni ne touche le réseau : l'horloge et le sleep
sont injectés, et l'envoi HTTP de l'adaptateur est remplacé par un bouchon.
"""
import threading

import pytest
import requests

from gc_backend.services.geocaching_auth import GeocachingAuthService
from gc_backend.services.rate_limit import (
    MIN_REQUEST_INTERVAL_SECONDS,
    RateLimitedAdapter,
    RateLimiter,
)


class FakeClock:
    """Horloge factice : `sleep` avance le temps et enregistre les durées."""

    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, duration):
        self.sleeps.append(duration)
        self.now += duration

    def advance(self, duration):
        self.now += duration


def make_limiter(clock, min_interval=0.5):
    return RateLimiter(min_interval=min_interval, sleep=clock.sleep, monotonic=clock.monotonic)


# ------------------------------------------------------------------ RateLimiter

def test_first_wait_turn_is_immediate():
    clock = FakeClock()
    limiter = make_limiter(clock)

    limiter.wait_turn()

    assert clock.sleeps == []


def test_second_wait_turn_waits_the_full_interval():
    clock = FakeClock()
    limiter = make_limiter(clock, min_interval=0.5)

    limiter.wait_turn()
    limiter.wait_turn()

    # Aucun temps ne s'est écoulé hors des sleeps : le second appel doit
    # attendre exactement l'intervalle minimal.
    assert clock.sleeps == [pytest.approx(0.5)]


def test_second_wait_turn_accounts_for_elapsed_time():
    clock = FakeClock()
    limiter = make_limiter(clock, min_interval=0.5)

    limiter.wait_turn()
    clock.advance(0.2)  # la requête précédente a pris 0.2 s
    limiter.wait_turn()

    assert clock.sleeps == [pytest.approx(0.3)]


def test_no_sleep_after_a_long_natural_pause():
    clock = FakeClock()
    limiter = make_limiter(clock, min_interval=0.5)

    limiter.wait_turn()
    clock.advance(10.0)  # pause naturelle bien au-delà de l'intervalle
    limiter.wait_turn()

    assert clock.sleeps == []


def test_slots_do_not_overlap():
    clock = FakeClock()
    min_interval = 0.5
    limiter = make_limiter(clock, min_interval=min_interval)

    count = 5
    for _ in range(count):
        limiter.wait_turn()

    # Le i-ème créneau (i indexé à 1) démarre au plus tôt à (i-1) * min_interval :
    # le temps total écoulé à la fin du dernier wait_turn vaut donc au moins
    # (count - 1) * min_interval.
    assert sum(clock.sleeps) == pytest.approx((count - 1) * min_interval)
    # Premier appel immédiat, chacun des suivants exactement min_interval après
    # le précédent (la clock n'avance que via les sleeps).
    assert clock.sleeps[0] == pytest.approx(min_interval)


def test_concurrent_slots_are_spaced():
    # Horloge constante : tous les threads voient le même `now`, donc le
    # créneau réservé ne dépend que de l'ordre de réservation sous verrou.
    # Le k-ième appel (dans l'ordre de réservation) doit obtenir un délai de
    # k * min_interval — preuve que les créneaux ne se chevauchent pas même
    # en concurrence. Sleep factice : rien n'attend réellement.
    min_interval = 0.05
    delays = []
    delays_lock = threading.Lock()

    def fake_sleep(duration):
        with delays_lock:
            delays.append(duration)

    limiter = RateLimiter(min_interval=min_interval, sleep=fake_sleep, monotonic=lambda: 1000.0)

    thread_count = 6
    barrier = threading.Barrier(thread_count)

    def worker():
        barrier.wait()  # maximise la contention sur le verrou du limiteur
        limiter.wait_turn()

    threads = [threading.Thread(target=worker) for _ in range(thread_count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    # Le premier créneau est immédiat (pas de sleep) ; les thread_count - 1
    # suivants dorment exactement k * min_interval dans l'ordre de réservation.
    assert sorted(delays) == [pytest.approx(k * min_interval) for k in range(1, thread_count)]


def test_custom_min_interval_default_matches_constant():
    limiter = RateLimiter()
    assert limiter.min_interval == MIN_REQUEST_INTERVAL_SECONDS


# ------------------------------------------------------------------ RateLimitedAdapter

class SpyLimiter:
    def __init__(self):
        self.calls = 0

    def wait_turn(self):
        self.calls += 1


def test_adapter_calls_wait_turn_before_sending(monkeypatch):
    spy = SpyLimiter()
    adapter = RateLimitedAdapter(rate_limiter=spy)

    sent = []

    def fake_send(self, request, **kwargs):
        sent.append((request, spy.calls))
        return object()

    monkeypatch.setattr(requests.adapters.HTTPAdapter, 'send', fake_send)

    request = requests.Request('GET', 'https://www.geocaching.com/x').prepare()
    adapter.send(request)

    # wait_turn a été appelé avant la délégation : au moment du send, le
    # compteur est déjà à 1.
    assert spy.calls == 1
    assert sent == [(request, 1)]


def test_adapter_creates_its_own_limiter_by_default():
    adapter = RateLimitedAdapter()
    assert isinstance(adapter.rate_limiter, RateLimiter)


def test_adapter_send_returns_parent_result(monkeypatch):
    adapter = RateLimitedAdapter(rate_limiter=SpyLimiter())
    expected = object()

    monkeypatch.setattr(
        requests.adapters.HTTPAdapter, 'send',
        lambda self, request, **kwargs: expected,
    )

    request = requests.Request('GET', 'https://www.geocaching.com/x').prepare()
    assert adapter.send(request) is expected


# ------------------------------------------------------------------ Wiring session

def test_create_session_is_static_and_mounts_rate_limited_adapter():
    # Appel sans instance : _create_session est une staticmethod.
    session = GeocachingAuthService._create_session()

    https_adapter = session.get_adapter('https://www.geocaching.com/geocache/GC1ABC')
    http_adapter = session.get_adapter('http://www.geocaching.com/geocache/GC1ABC')

    assert isinstance(https_adapter, RateLimitedAdapter)
    # Le même objet est monté sur les deux préfixes : le pacing est partagé
    # entre http et https.
    assert http_adapter is https_adapter

    session.close()


def test_other_hosts_use_the_plain_adapter():
    session = GeocachingAuthService._create_session()

    other = session.get_adapter('https://example.com/')

    assert type(other) is requests.adapters.HTTPAdapter

    session.close()
