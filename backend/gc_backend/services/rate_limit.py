"""Limitation de débit centralisée des requêtes vers Geocaching.com.

Auparavant assurée par des `time.sleep(0.2)` copiés dans chaque boucle
d'import : chaque tâche se limitait elle-même, mais des tâches simultanées
cumulaient leurs requêtes sur la session partagée. Le limiteur est désormais
unique et attaché à la session elle-même.
"""
from __future__ import annotations

import threading
import time

import requests

# Reprend la respiration la plus stricte des boucles historiques (0.2-0.5 s).
# Les requêtes listing durent de toute façon souvent plus longtemps : le
# limiteur ne bride que les rafales sur les endpoints rapides.
MIN_REQUEST_INTERVAL_SECONDS = 0.5


class RateLimiter:
    """Réserve des créneaux de départ espacés d'au moins `min_interval`.

    Thread-safe : chaque appel à `wait_turn` réserve un créneau sous verrou
    puis dort en dehors de celui-ci. Les requêtes démarrent donc espacées
    mais ne se sérialisent pas — deux requêtes longues peuvent se chevaucher
    sans que l'une bloque la réservation de l'autre.
    """

    def __init__(self, min_interval=MIN_REQUEST_INTERVAL_SECONDS, sleep=time.sleep, monotonic=time.monotonic):
        # `sleep` et `monotonic` sont injectables pour tester sans dormir réellement.
        self.min_interval = min_interval
        self._sleep = sleep
        self._monotonic = monotonic
        self._lock = threading.Lock()
        self._next_slot = 0.0  # première requête immédiate

    def wait_turn(self):
        """Dort si nécessaire pour respecter l'espacement minimal entre requêtes."""
        with self._lock:
            now = self._monotonic()
            start = max(now, self._next_slot)
            self._next_slot = start + self.min_interval
            delay = start - now
        # On ne dort jamais sous le verrou ni pendant la requête.
        if delay > 0:
            self._sleep(delay)


class RateLimitedAdapter(requests.adapters.HTTPAdapter):
    """Adaptateur HTTP qui espace les requêtes via un RateLimiter partagé."""

    def __init__(self, *args, rate_limiter=None, **kwargs):
        # Le limiteur doit être posé avant super().__init__ : celui-ci peut
        # (ré)initialiser les attributs de l'adaptateur.
        self.rate_limiter = rate_limiter or RateLimiter()
        super().__init__(*args, **kwargs)

    def send(self, request, **kwargs):
        self.rate_limiter.wait_turn()
        return super().send(request, **kwargs)
