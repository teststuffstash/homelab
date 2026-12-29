"""RETRO-LEDGER-WINDOW (specs/pipeline.md): the task ledger windowed for one retro run.

`ledger_window(rows, window)` is a pure function of the ledger's rows and a `$defs.window` object: it reads and
writes nothing. It answers the bundle's `ledger` section — population counters over every task of the window,
then the worst 25 tasks sampled in pain order.
"""

from __future__ import annotations

from datetime import datetime, timezone

KEEP = 25
SAMPLED = ("key", "stack", "ts", "terminal_label", "issue_state", "snapshot", "budget_tier", "budget_cap_usd",
           "total_cost_usd", "wall_time_s", "pr_url")
ROW_FIELDS = "rounds = [model, exit_status, error_class, ci] per round"


def _utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _rounds(row: dict) -> list:
    held = row.get("rounds")
    return held if isinstance(held, list) else []


def _bump(counter: dict, key: str) -> None:
    counter[key] = counter.get(key, 0) + 1


def ledger_window(rows, window: dict) -> dict:
    start, end = _utc(window["since"]), _utc(window["until"])
    latest: dict[str, tuple[datetime, dict]] = {}
    emitted = 0
    for row in rows:
        ts = row.get("ts")
        if not ts:
            continue
        at = _utc(ts)
        if not start <= at < end:
            continue
        emitted += 1
        key = row.get("key") or f"{row.get('project')}#{row.get('issue')}"
        if key not in latest or at >= latest[key][0]:
            latest[key] = (at, row)
    tasks = list(latest.values())

    labels: dict[str, int] = {}
    exits: dict[str, int] = {}
    errors: dict[str, int] = {}
    first: dict[str, dict] = {}
    for _, row in tasks:
        _bump(labels, row.get("terminal_label") or "none")
        rounds = _rounds(row)
        for r in rounds:
            _bump(exits, r.get("exit_status") or "unknown")
            if r.get("error_class"):
                _bump(errors, r["error_class"])
        if rounds:
            m = first.setdefault(rounds[0].get("model") or "unknown", {"tasks": 0, "non_clean": 0})
            m["tasks"] += 1
            m["non_clean"] += rounds[0].get("exit_status") != "clean"

    tasks.sort(key=lambda t: (t[1].get("terminal_label") != "agent/blocked", -len(_rounds(t[1])),
                              -(t[1].get("total_cost_usd") or 0), -(t[1].get("wall_time_s") or 0), t[0]))
    sample = []
    for _, row in tasks[:KEEP]:
        out = {k: row[k] for k in SAMPLED if row.get(k) not in (None, "")}
        out["rounds"] = [[r.get("model"), r.get("exit_status"), r.get("error_class") or None, r.get("ci")]
                         for r in _rounds(row)]
        sample.append(out)
    return {
        "population": {
            "rows_emitted": emitted,
            "task_count": len(tasks),
            "snapshot_tasks": sum(bool(row.get("snapshot")) for _, row in tasks),
            "by_terminal_label": labels,
            "round_entries": sum(exits.values()),
            "by_exit_status": exits,
            "by_error_class": errors,
            "first_touch_by_model": first,
        },
        "rows": sample,
        "row_fields": ROW_FIELDS,
    }
