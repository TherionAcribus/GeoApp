"""Caches de l'atelier (spec § 5.3) : images ouvertes et rendus PNG.

Sans eux, chaque flèche du clavier relancerait le téléchargement et le
décodage complet de l'image. Caches **par processus**, protégés par un verrou
(Flask sert les requêtes sur plusieurs threads).
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Any, Callable, Hashable, Optional, Tuple


class LruCache:
    def __init__(self, *, max_items: Optional[int] = None, max_bytes: Optional[int] = None,
                 sizeof: Callable[[Any], int] = lambda _v: 0) -> None:
        self.max_items = max_items
        self.max_bytes = max_bytes
        self._sizeof = sizeof
        self._data: 'OrderedDict[Hashable, Tuple[Any, int]]' = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    def get(self, key: Hashable) -> Any:
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            self._data.move_to_end(key)
            return entry[0]

    def put(self, key: Hashable, value: Any) -> None:
        size = self._sizeof(value)
        if self.max_bytes is not None and size > self.max_bytes:
            return
        with self._lock:
            old = self._data.pop(key, None)
            if old is not None:
                self._bytes -= old[1]
            self._data[key] = (value, size)
            self._bytes += size
            while self._data and (
                (self.max_items is not None and len(self._data) > self.max_items)
                or (self.max_bytes is not None and self._bytes > self.max_bytes)
            ):
                _, (_, evicted) = self._data.popitem(last=False)
                self._bytes -= evicted

    def discard_where(self, predicate: Callable[[Hashable], bool]) -> None:
        with self._lock:
            for key in [k for k in self._data if predicate(k)]:
                self._bytes -= self._data.pop(key)[1]

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self._bytes = 0

    def __len__(self) -> int:
        return len(self._data)


# Images ouvertes : clé (image_id, version). Peu d'entrées : une image RGB de
# 20 Mpx découpée en canaux pèse environ 120 Mo.
workshop_images = LruCache(max_items=3)

# Rendus PNG : clé (image_id, version, paramètres de la vue).
rendered_pngs = LruCache(max_bytes=64 * 1024 * 1024, sizeof=len)
