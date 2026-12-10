"""Intake for raw manifest lines.

A manifest is operator input, so nothing on a line is trusted: the field count,
the segment name, the container spelling, the two dimensions, the bitrate and
the duration are all checked before the segment is filed.  A line that fails any
check is dropped whole and the reason is counted, so the caller can see how much
of a batch never made it in.

The accepted shape is deliberately narrow and mirrors what a recording slot can
actually take:

    name      ``[a-z][a-z0-9_-]{1,15}``
    container ``mkv``, ``ts``, ``mp4`` or ``flv`` (case insensitive)
    width     even, 128..7680
    height    even, 128..4320
    bitrate   500..120000 kbps
    duration  2000..14400000 ms

Each input line is charged one unit for the split; the segment is filed (and
charged one more unit) by :func:`recplan.index.build`.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ("mkv", "ts", "mp4", "flv")

_NAME = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,8}\Z")

W_MIN, W_MAX = 128, 7680
H_MIN, H_MAX = 128, 4320
KBPS_MIN, KBPS_MAX = 500, 120000
MS_MIN, MS_MAX = 2000, 14400000


def clean_kind(kind):
    """Normalise a container spelling for comparison."""
    return kind.lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it; ids are assigned in acceptance order starting at 0.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        parts = line.strip().split("|")
        if len(parts) != 6:
            _bump(reasons, "bad_fields")
            continue
        name, kind, w_text, h_text, kbps_text, ms_text = parts
        if not _NAME.match(name):
            _bump(reasons, "bad_name")
            continue
        kind = clean_kind(kind)
        if kind not in KINDS:
            _bump(reasons, "bad_container")
            continue
        if not (
            _DIGITS.match(w_text)
            and _DIGITS.match(h_text)
            and _DIGITS.match(kbps_text)
            and _DIGITS.match(ms_text)
        ):
            _bump(reasons, "bad_number")
            continue
        w, h = int(w_text), int(h_text)
        kbps, ms = int(kbps_text), int(ms_text)
        if w % 2 or h % 2 or not (W_MIN <= w <= W_MAX and H_MIN <= h <= H_MAX):
            _bump(reasons, "bad_dims")
            continue
        if not (KBPS_MIN <= kbps <= KBPS_MAX):
            _bump(reasons, "bad_rate")
            continue
        if not (MS_MIN <= ms <= MS_MAX):
            _bump(reasons, "bad_duration")
            continue
        records.append(
            {
                "id": len(records),
                "segment": name,
                "container": kind,
                "w": w,
                "h": h,
                "kbps": kbps,
                "ms": ms,
            }
        )
    return records, reasons
