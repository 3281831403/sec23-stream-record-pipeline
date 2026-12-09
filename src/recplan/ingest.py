"""Intake for raw manifest lines.

A line is kept only when an independent reading of the batch would keep it:
exactly six pipe separated segments, a segment key matching
``[a-z][a-z0-9_-]{1,15}``, a known container spelling (normalised to lower
case) and four integer fields whose digit syntax, parity and documented ranges
all check out.  Anything else is dropped with a single short reason code and
never feeds the index or the summary's accepted count.

Each line presented to intake is charged one unit: one manifest line touched.
Admitted records are accounted once by :mod:`recplan.index` when the filing
pass runs, so intake cost stays linear in the number of lines plus the number
of accepted segments.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ("mkv", "ts", "mp4", "flv")
_KIND_BY_NAME = {kind: kind for kind in KINDS}

# Field order after name and container: width, height, bitrate, duration.
# Each rule is (low, high, parity_step); the digit syntax is checked first.
INT_FIELDS = ("w", "h", "kbps", "ms")
RULES = {
    "w": (128, 7680, 2),
    "h": (128, 4320, 2),
    "kbps": (500, 120000, 1),
    "ms": (2000, 14400000, 1),
}
_NFIELDS = 6

_NAME_RE = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_DIGITS_RE = re.compile(r"[0-9]{1,8}\Z")


def clean_kind(kind):
    """Normalise a container spelling for storage and display.

    Only case is folded; fields are not stripped individually so the intake
    reading stays identical to the independent reference reader.
    """
    return kind.lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def parse_lines(lines, meter=None):
    """Split raw lines into validated records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the
    number of lines dropped for it; records are numbered in acceptance order
    starting at 0.  Acceptance mirrors the independent reference reader used
    by the measurement script exactly, including the ``strip`` / ``split``
    reading and the ``\\Z`` digit/name anchors.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        text = line.strip()
        parts = text.split("|")
        if len(parts) != _NFIELDS:
            _bump(reasons, "bad_fields")
            continue
        name, kind_text = parts[0], parts[1]
        if not _NAME_RE.match(name):
            _bump(reasons, "bad_name")
            continue
        kind = clean_kind(kind_text)
        if kind not in _KIND_BY_NAME:
            _bump(reasons, "bad_container")
            continue
        values = {}
        rejected_code = ""
        for field, field_text in zip(INT_FIELDS, parts[2:]):
            if not _DIGITS_RE.match(field_text):
                rejected_code = "bad_" + field
                break
            value = int(field_text)
            low, high, step = RULES[field]
            if value % step or not (low <= value <= high):
                rejected_code = "bad_" + field
                break
            values[field] = value
        if rejected_code:
            _bump(reasons, rejected_code)
            continue
        records.append(
            {
                "id": len(records),
                "segment": name,
                "container": kind,
                "w": values["w"],
                "h": values["h"],
                "kbps": values["kbps"],
                "ms": values["ms"],
            }
        )
    return records, reasons
