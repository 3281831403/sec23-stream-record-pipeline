"""Target ladder, scoring and the compact on-disk index.

Every accepted segment is filed under each target whose frame size it can
physically serve (its width and height both reach the target's).  A plan then
walks that target's short posting list instead of the whole segment table.
The score is plain integer arithmetic estimating how well the segment survives
the target ladder; it is clamped to ``[0, 1000]`` and always emitted as an
``int``.

Serialisation is a compact deterministic binary layout (varint integers): the
accepted records are the source of truth, while the per-target postings are
derived from the fixed target table and the frame-size gate, so they are
rebuilt on read instead of being written twice.  The same index always writes
the same bytes -- no clock readings, no whitespace, no dict-order dependence
-- and a round trip through :func:`deserialize` reproduces those bytes exactly.

One unit is charged per accepted segment during the filing pass, regardless of
how many targets it is eligible for: walking the fixed target table is
table-sized work, not per-placement work, and intake accounting stays linear
in the accepted segment count.
"""

from __future__ import annotations

from . import Meter

TARGETS = (
    {"name": "r30", "w": 1280, "h": 720, "kbps": 3500},
    {"name": "r60", "w": 1920, "h": 1080, "kbps": 6000},
    {"name": "r120", "w": 1920, "h": 1080, "kbps": 12000},
    {"name": "r240", "w": 3840, "h": 2160, "kbps": 24000},
)

TARGET_BY_NAME = {target["name"]: target for target in TARGETS}

SCORE_MAX = 1000

_MAGIC = b"RCP2"
_KIND_CODES = {"mkv": 0, "ts": 1, "mp4": 2, "flv": 3}
_KIND_NAMES = ("mkv", "ts", "mp4", "flv")
_INT_FIELDS = ("w", "h", "kbps", "ms")


def score_of(record, lvl):
    """Ground-truth score for one segment at one target (int)."""
    value = 300 + (700 * min(record["kbps"], lvl["kbps"])) // lvl["kbps"]
    if value < 0:
        return 0
    if value > SCORE_MAX:
        return SCORE_MAX
    return value


def feeds(record, lvl):
    """True when the segment's frame size reaches the target's."""
    return record["w"] >= lvl["w"] and record["h"] >= lvl["h"]


def file_postings(records):
    """Build ``target name -> ascending accepted-record ids`` postings."""
    postings = {target["name"]: [] for target in TARGETS}
    for record in records:
        record_id = record["id"]
        for lvl in TARGETS:
            if feeds(record, lvl):
                postings[lvl["name"]].append(record_id)
    return postings


def _structure(records, postings):
    return {
        "records": list(records),
        "targets": [dict(lvl) for lvl in TARGETS],
        "postings": postings,
        "placements": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every eligible segment under its serving targets."""
    meter = meter if meter is not None else Meter()
    postings = {target["name"]: [] for target in TARGETS}
    for record in records:
        meter.charge(1)
        record_id = record["id"]
        for lvl in TARGETS:
            if feeds(record, lvl):
                postings[lvl["name"]].append(record_id)
    return _structure(records, postings)


# --------------------------------------------------------------------------- #
# compact deterministic serialisation
# --------------------------------------------------------------------------- #
def _encode_varint(value):
    out = bytearray()
    while value >= 0x80:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _decode_varint(data, pos):
    value = 0
    shift = 0
    while True:
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return value, pos
        shift += 7


def serialize(index):
    """Write the record table out as canonical deterministic bytes.

    The target postings are derived data (fixed ladder plus the frame-size
    gate) and are rebuilt by :func:`deserialize`, which keeps the payload to
    the record table and makes a read-rewrite cycle byte identical.
    """
    records = index["records"]
    out = bytearray()
    out += _MAGIC
    out += _encode_varint(len(records))
    for record in records:
        key = record["segment"].encode("utf-8")
        out += _encode_varint(len(key))
        out += key
        out.append(_KIND_CODES[record["container"]])
        for field in _INT_FIELDS:
            out += _encode_varint(int(record[field]))
    return bytes(out)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    if data[: len(_MAGIC)] != _MAGIC:
        raise ValueError("unknown index payload")
    pos = len(_MAGIC)
    count, pos = _decode_varint(data, pos)
    records = []
    for record_id in range(count):
        length, pos = _decode_varint(data, pos)
        segment = data[pos : pos + length].decode("utf-8")
        pos += length
        container = _KIND_NAMES[data[pos]]
        pos += 1
        record = {"id": record_id, "segment": segment, "container": container}
        for field in _INT_FIELDS:
            value, pos = _decode_varint(data, pos)
            record[field] = value
        records.append(record)
    if pos != len(data):
        raise ValueError("trailing bytes in index payload")
    return _structure(records, file_postings(records))
