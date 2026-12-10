"""plan validation and assembly.

A request is checked before it reaches the index: the three documented keys must
be present and no others, the target must be one of the target table's names,
the floor must be an integer in range and the limit an integer between one and
:data:`LIMIT_MAX`.  Anything else is refused without touching the counters, the
cache or the serialised structure.

Assembly reads only the target's posting list, starting at the first entry whose
score meets the floor; because the list is already ordered best first it is
trimmed to the limit straight away.  A cold request costs one unit per entry
looked at; a warm one is served from the cache and costs nothing.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = 1000
LIMIT_MAX = 50

_FIELDS = ("target", "min_score", "limit")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != set(_FIELDS):
        return False, "bad_keys"
    if not isinstance(spec["target"], str) or spec["target"] not in index_mod.TARGET_BY_NAME:
        return False, "bad_target"
    floor = spec["min_score"]
    if not _is_int(floor) or floor < 0 or floor > SCORE_MAX:
        return False, "bad_floor"
    limit = spec["limit"]
    if not _is_int(limit) or limit < 1 or limit > LIMIT_MAX:
        return False, "bad_limit"
    return True, ""


def _hit(name, row):
    score, segment, kbps = row
    return {
        "id": segment,
        "target": name,
        "score": score,
        "kbps": kbps,
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for a request."""
    meter = meter if meter is not None else Meter()
    name = spec["target"]
    limit = spec["limit"]
    floor = spec["min_score"]

    hits = cache.get(spec)
    if hits is None:
        rows = index_mod.lookup(index, name, floor, limit)
        meter.charge(len(rows))
        hits = [_hit(name, row) for row in rows]
        cache.put(spec, hits)
    return list(hits)
