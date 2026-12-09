"""target scoring and filing.

Every accepted segment is filed under each target target, so a request can walk
the short list for its target instead of the whole segment table.  The score is a
plain estimate of how well the segment survives the target.

Serialisation writes the whole structure out as JSON with one space of
indentation: easy to inspect by hand, which matters while the target table is
still moving.

One unit is charged per segment and target placement.
"""

from __future__ import annotations

import json
import time

from . import Meter

TARGETS = (
    {"name": "r30", "w": 1280, "h": 720, "kbps": 3500},
    {"name": "r60", "w": 1920, "h": 1080, "kbps": 6000},
    {"name": "r120", "w": 1920, "h": 1080, "kbps": 12000},
    {"name": "r240", "w": 3840, "h": 2160, "kbps": 24000},
)

TARGET_BY_NAME = {target["name"]: target for target in TARGETS}

SCORE_MAX = 1000

_MAGIC = "RCP1"


def score_of(record, lvl):
    """Estimated score for one segment at one target."""
    return round(300 + (700 * record["kbps"]) // lvl["kbps"], 3)


def feeds(record, lvl):
    """True when the segment can be handled at this target."""
    return True


def _structure(records, postings):
    return {
        "records": list(records),
        "targets": [dict(lvl) for lvl in TARGETS],
        "postings": postings,
        "placements": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every segment under every target; one unit per placement."""
    meter = meter if meter is not None else Meter()
    postings = {target["name"]: [] for target in TARGETS}
    for record in records:
        for lvl in TARGETS:
            meter.charge(1)
            postings[lvl["name"]].append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the index out as bytes."""
    payload = {
        "magic": _MAGIC,
        "written_at": round(time.time(), 6),
        "records": index["records"],
        "postings": index["postings"],
    }
    return json.dumps(payload, indent=1).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    postings = {name: list(ids) for name, ids in payload["postings"].items()}
    return _structure(payload["records"], postings)
