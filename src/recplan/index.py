"""Target scoring and filing.

Every accepted segment is filed only under the targets it can actually be
handled at (:func:`feeds`), so a request can walk the short list for its target
instead of the whole segment table.  Each list is kept ordered best first --
descending score, then descending segment name -- which lets a request use a
bisection on the score to skip everything below its floor.

The score is the estimate of how well the segment survives the target: bitrate
above the target's own rate cannot improve it, hence the cap.

The on-disk form is a compact, timestamp-free binary layout carrying exactly
what a plan needs to be answered (segment name, width, height, bitrate).  The
same structure always serialises to the same bytes and a payload read back and
written again yields the original bytes, which is what makes replays
comparable.

One unit is charged for each accepted segment filed into the structure.
"""

from __future__ import annotations

from bisect import bisect_right

from . import Meter

TARGETS = (
    {"name": "r30", "w": 1280, "h": 720, "kbps": 3500},
    {"name": "r60", "w": 1920, "h": 1080, "kbps": 6000},
    {"name": "r120", "w": 1920, "h": 1080, "kbps": 12000},
    {"name": "r240", "w": 3840, "h": 2160, "kbps": 24000},
)

TARGET_BY_NAME = {target["name"]: target for target in TARGETS}

SCORE_MAX = 1000

_MAGIC = b"RCP1"


def score_of(record, lvl):
    """Estimated score for one segment at one target."""
    value = 300 + (700 * min(record["kbps"], lvl["kbps"])) // lvl["kbps"]
    if value < 0:
        return 0
    if value > SCORE_MAX:
        return SCORE_MAX
    return value


def feeds(record, lvl):
    """True when the segment can be handled at this target."""
    return record["w"] >= lvl["w"] and record["h"] >= lvl["h"]


def _postings(records):
    """Build the per-target posting lists, best entry first."""
    postings = {}
    neg_scores = {}
    for lvl in TARGETS:
        name = lvl["name"]
        rows = []
        for record in records:
            if feeds(record, lvl):
                rows.append((score_of(record, lvl), record["segment"], record["kbps"]))
        rows.sort(key=lambda row: (-row[0], row[1]))
        postings[name] = rows
        neg_scores[name] = [-row[0] for row in rows]
    return postings, neg_scores


def _structure(records, postings=None, neg_scores=None):
    if postings is None:
        postings, neg_scores = _postings(records)
    return {
        "records": list(records),
        "postings": postings,
        "neg_scores": neg_scores,
        "placements": sum(len(rows) for rows in postings.values()),
    }


def build(records, meter=None):
    """File every segment under the targets it feeds; one unit per segment."""
    meter = meter if meter is not None else Meter()
    for _record in records:
        meter.charge(1)
    postings, neg_scores = _postings(records)
    return _structure(records, postings, neg_scores)


def lookup(index, name, floor, limit):
    """Return the ``(score, segment, kbps)`` rows at or above ``floor``."""
    rows = index["postings"][name]
    neg = index["neg_scores"][name]
    # neg is ascending (= scores descending), so entries at or above the floor
    # form the prefix that ends at the first neg greater than -floor.
    end = bisect_right(neg, -floor)
    return rows[:min(limit, end)]


# --------------------------------------------------------------------------- #
# compact deterministic payload
# --------------------------------------------------------------------------- #
def _write_varint(out, value):
    value = int(value)
    if value < 0:
        raise ValueError("negative value in index payload")
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return


def _read_varint(data, pos):
    shift = 0
    value = 0
    while True:
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7


def serialize(index):
    """Write the index out as bytes."""
    out = bytearray(_MAGIC)
    records = index["records"]
    _write_varint(out, len(records))
    for record in records:
        name = record["segment"].encode("utf-8")
        if len(name) > 255:
            raise ValueError("segment name too long")
        out.append(len(name))
        out.extend(name)
        _write_varint(out, record["w"])
        _write_varint(out, record["h"])
        _write_varint(out, record["kbps"])
    return bytes(out)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    if not data.startswith(_MAGIC):
        raise ValueError("unknown index payload")
    pos = len(_MAGIC)
    count, pos = _read_varint(data, pos)
    records = []
    for position in range(count):
        length = data[pos]
        pos += 1
        segment = data[pos:pos + length].decode("utf-8")
        pos += length
        w, pos = _read_varint(data, pos)
        h, pos = _read_varint(data, pos)
        kbps, pos = _read_varint(data, pos)
        records.append(
            {
                "id": position,
                "segment": segment,
                "container": "",
                "w": w,
                "h": h,
                "kbps": kbps,
                "ms": 0,
            }
        )
    if pos != len(data):
        raise ValueError("trailing bytes in index payload")
    return _structure(records)
