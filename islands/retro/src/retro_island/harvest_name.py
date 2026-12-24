"""RETRO-HARVEST-NAME (specs/harvest.md): each leg's served value and slug, and a report's file name.

Pure; standard library only. The caller reads the ride logs; a log that was never written is None.
"""

from __future__ import annotations

import re
from typing import NamedTuple

BEGIN = "BEGIN-RETRO-REPORT"
UNSERVED = "unserved"

_GATEWAY = re.compile(r"^→ gateway\(sessions\): dispatch ([^ ]+) \[")
_OLD_PROXY = re.compile(r"^→ [^ ]+ r[0-9]+ cell [a-z0-9]+:([^ ]+) ")
_NOT_SLUG = re.compile(r"[^a-zA-Z0-9.-]")


class Leg(NamedTuple):
    """A harness and the ride log of its cell."""

    harness: str
    log: str | None


class Named(NamedTuple):
    served: str
    slug: str


def served_model(log: str | None) -> str | None:
    """The model of the leg's dispatch fact, or None: the gateway's line wins, else the old proxy's, both before the report."""
    if log is None:
        return None
    old = None
    for line in log.split("\n"):
        if BEGIN in line:
            break
        if m := _GATEWAY.match(line):
            return m[1]
        if old is None and (m := _OLD_PROXY.match(line)):
            old = m[1]
    return old


def _filtered(text: str) -> str:
    return _NOT_SLUG.sub("", text)


def _name(leg: Leg, when_empty: str) -> Named:
    model = served_model(leg.log)
    if model is None:
        return Named(f"{leg.harness}:{UNSERVED}", UNSERVED)
    return Named(f"{leg.harness}:{model}", _filtered(model.rsplit("/", 1)[-1]) or when_empty)


def name_legs(leg_a: Leg, leg_b: Leg | None = None) -> tuple[Named, Named | None]:
    """Name the two legs together. No leg B (None, or an empty harness) = a single-cell series, with nothing to collide with."""
    a = _name(leg_a, "cell-A")
    if leg_b is None or not leg_b.harness:
        return a, None
    b = _name(leg_b, "cell-B")
    if a.slug == b.slug:
        a = a._replace(slug=f"{_filtered(leg_a.harness)}-{a.slug}")
        b = b._replace(slug=f"{_filtered(leg_b.harness)}-{b.slug}")
    if a.slug == b.slug:
        a = a._replace(slug=f"{a.slug}-a")
        b = b._replace(slug=f"{b.slug}-b")
    return a, b


def report_day(prepared_at: str) -> str:
    """The day: the first ten characters of the bundle's `prepared_at`."""
    return prepared_at[:10]


def report_file_name(prepared_at: str, series: str, run_id: str, slug: str) -> str:
    """`<day>-<series>-<run>-<slug>.md`."""
    return f"{report_day(prepared_at)}-{series}-{run_id}-{slug}.md"
