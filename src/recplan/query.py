"""Request validation and result assembly.

A request is accepted only when it is a mapping with exactly the three
documented keys: a known target name, an integer score floor inside
``[0, 1000]`` (booleans rejected) and an integer limit inside ``[1, 50]``.
Rejection carries a short reason code and never touches the cache, the meter
or the run statistics -- validation runs before any work is charged.

Assembly walks the posting list for the requested target -- only segments
whose frame size serves the level are on it -- keeps rows that clear the score
floor, orders them best first with the segment name as the deterministic tie
breaker and trims to the limit *after* the floor has been applied, exactly
like the independent reference reading.  One unit is charged per emitted hit,
so a limit-one request costs at most one unit on a cold store; a resident
answer is returned as stored and costs nothing.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = index_mod.SCORE_MAX
LIMIT_MAX = 50

_FIELDS = ("target", "min_score", "limit")


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != set(_FIELDS):
        return False, "bad_keys"
    name = spec["target"]
    if not isinstance(name, str) or name not in index_mod.TARGET_BY_NAME:
        return False, "bad_target"
    floor = spec["min_score"]
    if not isinstance(floor, int) or isinstance(floor, bool):
        return False, "bad_score"
    if not (0 <= floor <= SCORE_MAX):
        return False, "bad_score"
    limit = spec["limit"]
    if not isinstance(limit, int) or isinstance(limit, bool):
        return False, "bad_limit"
    if not (1 <= limit <= LIMIT_MAX):
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["segment"],
        "target": name,
        "score": score,
        "kbps": record["kbps"],
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for a validated request."""
    meter = meter if meter is not None else Meter()
    name = spec["target"]
    limit = spec["limit"]
    floor = spec["min_score"]
    lvl = index_mod.TARGET_BY_NAME[name]

    resident = cache.get(spec)
    if resident is not None:
        return resident

    records = index["records"]
    picked = []
    for record_id in index["postings"][name]:
        record = records[record_id]
        score = index_mod.score_of(record, lvl)
        if score < floor:
            continue
        picked.append((score, record))
    # Total key: equal scores break on segment name, exactly like the
    # reference sort ``(-score, segment)``; the posting order is acceptance
    # order and never decides a visible tie.
    picked.sort(key=lambda pair: (-pair[0], pair[1]["segment"]))
    hits = [_hit(record, name, score) for score, record in picked[:limit]]
    meter.charge(len(hits))
    cache.put(spec, hits)
    return hits
