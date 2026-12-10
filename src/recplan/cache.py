"""Bounded store for assembled plan results.

The key of an entry is the whole request that produced it -- target, score floor
and limit -- so two requests that differ in any of those never share an answer.
The capacity is a hard ceiling: ``capacity=0`` disables the store, and a put
that would exceed the ceiling evicts the first key in sort order before the new
entry lands, which keeps a run reproducible while the popularity of plans is
still unknown.

Cached lists are copied on the way in and on the way out, so a caller that
reorders or trims an answer cannot corrupt a resident one.
"""

from __future__ import annotations


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = max(0, int(capacity))
        self._data = {}
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec.get("target"), spec.get("min_score"), spec.get("limit"))

    def get(self, spec):
        key = self.key_of(spec)
        if key in self._data:
            self.hits += 1
            return list(self._data[key])
        self.misses += 1
        return None

    def put(self, spec, value):
        if self.capacity <= 0:
            return
        key = self.key_of(spec)
        if key not in self._data:
            while len(self._data) >= self.capacity:
                victims = sorted(self._data)
                self._data.pop(victims[0])
        self._data[key] = list(value)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return sorted(self._data, key=repr)
