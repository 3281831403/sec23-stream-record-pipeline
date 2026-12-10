"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: counters plus the busiest containers.  It is rendered with a readable
layout because it is pasted into hand-over tickets.

Every field is derived from the state alone -- there is no wall clock reading --
so replaying the same batch yields byte-identical text.  ``accepted`` counts the
segments that were filed, ``rejected`` the manifest lines that were refused,
``placements`` the segment/target postings the index holds, and the cache
counters come straight from the store.
"""

from __future__ import annotations

import json


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]

    per_kind = {}
    for record in state["records"]:
        name = record["container"]
        per_kind[name] = per_kind.get(name, 0) + 1
    busiest = sorted(per_kind.items(), key=lambda pair: (-pair[1], pair[0]))[:3]

    accepted = len(state["records"])
    rejected = int(stats.get("rejected", 0))
    cache_stats = state["cache"].stats()
    index_obj = state["index"]
    return {
        "segments": accepted,
        "rejected": rejected,
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "total": accepted + rejected,
        "placements": int(index_obj.get("placements", 0)),
        "plans": int(stats.get("plans", 0)),
        "candidates": int(stats.get("candidates", 0)),
        "cache_hits": int(cache_stats["hits"]),
        "cache_misses": int(cache_stats["misses"]),
        "top_containers": [[name, count] for name, count in busiest],
        "schema": "1",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1, sort_keys=True)
