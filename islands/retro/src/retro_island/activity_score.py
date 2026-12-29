"""RETRO-ACTIVITY-SCORE (specs/activity.md): the activity sample of a window.

`score(state, window, covered_at)` — the arguments `prepare` gives its `sample` — answers the sample: which items of the
shared activity state hurt most in the window, and the counts of the whole window. It reads and writes nothing; a window
that does not end after it starts, and a state collected short of the window's end, are refused with a `ValueError`.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

KEEP = 40
EVENTS_PER_TASK = 8
LATE_EVENTS = 20
REFERENCES = ("cross-referenced", "referenced")
PAIN_KINDS = ("agent-block", "agent-strike", "agent-arbitrate", "agent-park")
PAIN_LABELS = ("agent/error", "agent/blocked")
CONTEXT = ("title", "url", "state", "is_pr", "labels", "created_at", "closed_at", "merged_at")
W_FAILURE, W_INFRA, W_PAIN, W_ROUND, W_EVENT, W_STALL = 1000, 500, 1000, 500, 10, 0.005
LIMITATIONS = [
    "GitHub activity only; worker sessions, token cost, deployments and legacy commit statuses are not collected.",
    "Standing stall is idle open-time exposure, not a failure verdict.",
    "Comment revisions use updated_at; dated agent-event markers supply stats where emitted. Stats mirrored on issue and PR may describe the same ride: records are not unique runs or full cost coverage.",
    "Cancelled checks are classified: superseded (newer SHA or higher-priority request) → wasted-CI metric; infra (shutdown/lost-communication) → platform signal; other → counted as failure.",
]


def _utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _key(event: dict) -> str:
    return f"{event['repo']}#{event['item']}"


def compact(event: dict) -> dict:
    """`{"at", "kind", "url"}` and, when not empty, `detail`."""
    p = event.get("payload") or {}
    parts = []
    for name in ("name", "state", "conclusion", "label"):
        value = p.get(name)
        if value:
            parts.append(str(value.get("name")) if isinstance(value, dict) else str(value))
    detail = " ".join(parts)
    body = p.get("body") or p.get("title") or ""
    if body:
        detail = (detail + " " if detail else "") + " ".join(str(body).split())[:160]
    out = {"at": event["occurred_at"], "kind": event["kind"], "url": event["url"]}
    if detail:
        out["detail"] = detail
    return out


def _cancellation(event: dict, head: str | None) -> str:
    p = event.get("payload") or {}
    sha = p.get("sha")
    if sha and head and sha != head:
        return "superseded"
    text = ((p.get("output_summary") or "") + "\n" + (p.get("output_text") or "")).lower()
    if "higher priority" in text or "canceling since" in text:
        return "superseded"
    if "shutdown signal" in text or "lost communication" in text:
        return "infra"
    return "other"


def _stall(key: str, record: dict, events: list[dict], start: datetime, end: datetime) -> float:
    labels = record.get("labels") or []
    if not (record.get("is_pr") or any(lb.startswith("agent/") or lb == "task/goal" for lb in labels)):
        return 0
    created = _utc(record["created_at"])
    spans, opened = [], created
    for e in sorted((e for e in events if _key(e) == key and e["kind"] in ("closed", "merged", "reopened")),
                    key=lambda e: _utc(e["occurred_at"])):
        at = _utc(e["occurred_at"])
        if e["kind"] == "reopened":
            opened = at
        elif opened is not None:
            spans.append((opened, at))
            opened = None
    if opened is not None:
        spans.append((opened, end))
    last = max((_utc(e["occurred_at"]) for e in events if _key(e) == key and e["kind"] not in REFERENCES
                and _utc(e["occurred_at"]) < end), default=created)
    return sum(max(0, (min(b, end) - max(a, start, last)).total_seconds()) for a, b in spans)


def score(state: dict, window: dict, covered_at: str | None) -> dict:
    since, until = window["since"], window["until"]
    start, end = _utc(since), _utc(until)
    if start >= end:
        raise ValueError("window must have positive duration")
    held = state.get("collected_until") if isinstance(state, dict) else None
    if not isinstance(held, str) or _utc(held) < end:
        raise ValueError("the activity state does not cover the window's end")
    events, items = state["events"], state["items"]
    inside = [e for e in events if start <= _utc(e["occurred_at"]) < end]
    by_item: dict[str, list[dict]] = {}
    for e in inside:
        by_item.setdefault(_key(e), []).append(e)

    latest: dict[str, tuple[datetime, str]] = {}
    for e in events:
        sha = (e.get("payload") or {}).get("sha")
        if e["kind"] == "check" and sha and _utc(e["occurred_at"]) < end:
            at = _utc(e["occurred_at"])
            if _key(e) not in latest or at >= latest[_key(e)][0]:
                latest[_key(e)] = (at, sha)

    tasks = []
    for key, record in items.items():
        window_events = by_item.get(key, [])
        direct = [e for e in window_events if e["kind"] not in REFERENCES]
        stall = _stall(key, record, events, start, end)
        if not direct and not stall > 0:
            continue
        head = record.get("head_sha") or (latest[key][1] if key in latest else None)
        failure = infra = superseded = pain = 0
        for e in direct:
            p = e.get("payload") or {}
            if e["kind"] == "check" and p.get("conclusion") == "cancelled":
                cls = _cancellation(e, head)
                if cls == "superseded":
                    superseded += 1
                elif cls == "infra":
                    infra += 1
                else:
                    failure += 1
            elif e["kind"] == "check" and p.get("conclusion") in ("failure", "timed_out"):
                failure += 1
            elif e["kind"] == "review" and p.get("state") == "CHANGES_REQUESTED":
                failure += 1
            elif e["kind"] in PAIN_KINDS:
                pain += 1
            elif e["kind"] in ("labeled", "unlabeled") and (p.get("label") or {}).get("name") in PAIN_LABELS:
                pain += 1
        rounds = max(sum(e["kind"] == "agent-dispatch" for e in direct), sum(e["kind"] == "agent-stats" for e in direct))
        tasks.append({
            "key": key, "score": (failure * W_FAILURE + infra * W_INFRA + pain * W_PAIN + max(0, rounds - 1) * W_ROUND
                                  + len(direct) * W_EVENT + stall * W_STALL),
            "failure_events": failure, "infra_failure_events": infra, "superseded_cancellations": superseded,
            "agent_pain_events": pain, "round_count": rounds, "direct_event_count": len(direct),
            "standing_stall_seconds": stall, "event_count": len(window_events), "_events": window_events,
            "_record": record})

    population_failures = sum(t["failure_events"] for t in tasks)
    by_key = {t["key"]: t for t in tasks}
    links = set()
    for e in events:
        source = (e.get("payload") or {}).get("source")
        issue = source.get("issue") if isinstance(source, dict) else None
        if e["kind"] != "cross-referenced" or not isinstance(issue, dict) or issue.get("number") is None:
            continue
        repo = (issue.get("repository") or {}).get("full_name", e["repo"])
        src, tgt = f"{repo}#{issue['number']}", _key(e)
        if src in items and items[src].get("is_pr") and tgt in items and not items[tgt].get("is_pr"):
            links.add((src, tgt))
    own = {k: (t["failure_events"], t["direct_event_count"]) for k, t in by_key.items()}
    for src, tgt in sorted(links):
        if src in by_key and tgt in by_key:
            failures, direct_count = own[src]
            by_key[tgt]["failure_events"] += failures
            by_key[tgt]["direct_event_count"] += direct_count
            by_key[tgt]["score"] += failures * W_FAILURE + direct_count * W_EVENT

    tasks.sort(key=lambda t: (-t["score"], t["key"]))
    kept = tasks[:KEEP]
    for t in kept:
        t["events"] = [compact(e) for e in t.pop("_events")[-EVENTS_PER_TASK:]]
        t["context"] = {k: v for k, v in t.pop("_record").items() if k in CONTEXT}
    late = [e for e in events if _utc(e["occurred_at"]) < start and _utc(e["observed_at"]) > _utc(covered_at or since)]
    stats = [e for e in inside if e["kind"] == "agent-stats"]
    measured = [e for e in stats if "cost_usd" in (e.get("payload") or {})]
    return {
        "version": 1, "window": {"since": since, "until": until}, "collected_until": state["collected_until"],
        "repos": state.get("repos", []), "scope_source": state.get("scope_source", "unknown"),
        "covered_at": state.get("observed_at"),
        "population": {
            "event_count": len(inside), "by_kind": dict(Counter(e["kind"] for e in inside)), "task_count": len(tasks),
            "failure_events": population_failures,
            "infra_failure_events": sum(t["infra_failure_events"] for t in tasks),
            "superseded_cancellations": sum(t["superseded_cancellations"] for t in tasks),
            "agent_pain_events": sum(t["agent_pain_events"] for t in tasks),
            "standing_stall_seconds": sum(t["standing_stall_seconds"] for t in tasks),
            "worker_stat_records": len(stats), "worker_cost_measured_records": len(measured),
            "worker_cost_usd": sum(e["payload"]["cost_usd"] for e in measured) if measured else None,
            "worker_duration_s": sum((e.get("payload") or {}).get("duration_s", 0) for e in stats)},
        "tasks": kept, "selected_task_count": len(kept),
        "late_arrivals": [dict(compact(e), key=_key(e), observed_at=e["observed_at"]) for e in late[:LATE_EVENTS]],
        "late_arrival_count": len(late),
        "sampling": {"max_tasks": KEEP, "max_events_per_task": EVENTS_PER_TASK, "max_late_events": LATE_EVENTS,
                     "max_serialized_bytes": 60000, "full_evidence": "collector state artifact"},
        "limitations": list(LIMITATIONS)}
