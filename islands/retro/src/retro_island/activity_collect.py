"""RETRO-ACTIVITY-COLLECT (specs/activity.md): the collection pass that brings the shared activity state up to a time.

`collect(...)` answers the state a pass over the repos in scope gives; `read_item(...)` is the read of one item that the
pass makes per item. Both are given everything they use: the state held, the repos, the times, one way to ask GitHub
(`ask(path, query) -> (status, body) | None`, every request a GET, the body the text of the answer, None = no answer) and
one way to wait (`wait(seconds)`). Neither reads or writes a store, starts a process or sleeps by itself. A read that
fails fails the pass with `CollectError`; the state given is never changed. Standard library only.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import datetime, timezone

SUMMARY = "<!-- agent-summary -->"
MARKER = re.compile(r"<!-- agent-event kind=([^ ]+) ts=([^ ]+) -->")
TRIES = 3
PLAIN_KINDS = ("closed", "reopened", "labeled", "unlabeled", "referenced")


class CollectError(Exception):
    """A read failed, or the times of the pass do not allow it: the pass answers no state."""


def _utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


# --- asking GitHub -----------------------------------------------------------------------------------------------


def _get(ask, wait, path: str, query: dict[str, str], want: type):
    """One read: up to three tries on a 5xx or no answer (waits of 5 s, then 10 s); anything else but a 200 whose body is
    a JSON `want` fails at once."""
    for attempt in range(1, TRIES + 1):
        got = ask(path, dict(query))
        if got is None or 500 <= got[0] <= 599:
            if attempt == TRIES:
                raise CollectError(f"GET {path}: no answer or a 5xx, {TRIES} times")
            wait(5 * attempt)
            continue
        status, body = got
        if status != 200:
            raise CollectError(f"GET {path}: status {status}")
        try:
            parsed = json.loads(body)
        except (TypeError, ValueError) as exc:
            raise CollectError(f"GET {path}: the body is not JSON") from exc
        if not isinstance(parsed, want):
            raise CollectError(f"GET {path}: the body is not a JSON {want.__name__}")
        return parsed
    raise AssertionError("unreachable")


def _pages(ask, wait, path: str, query: dict[str, str], field: str | None = None) -> list:
    """Every row of a paged read: from page 1, the next page only when the page before holds 100 rows."""
    rows: list = []
    page = 1
    while True:
        answer = _get(ask, wait, path, {**query, "per_page": "100", "page": str(page)}, dict if field else list)
        got = answer.get(field) if field else answer
        if not isinstance(got, list):
            raise CollectError(f"GET {path}: no list of rows")
        rows += got
        if len(got) < 100:
            return rows
        page += 1


# --- the events of an answer -------------------------------------------------------------------------------------


def _source(source: dict) -> dict:
    out: dict = {}
    if source.get("type") is not None:
        out["type"] = source["type"]
    issue = source.get("issue")
    if isinstance(issue, dict):
        kept: dict = {}
        if issue.get("number") is not None:
            kept["number"] = issue["number"]
        name = (issue.get("repository") or {}).get("full_name")
        if name:
            kept["repository"] = {"full_name": name}
        if issue.get("html_url"):
            kept["html_url"] = issue["html_url"]
        out["issue"] = kept
    return out


def _timeline_events(entry: dict, url: str):
    """(kind, source id, occurred_at, payload, url) of the events one timeline entry gives."""
    kind = entry.get("event", "")
    link = entry.get("html_url") or url
    if kind in PLAIN_KINDS:
        payload = {k: entry[k] for k in ("state", "commit_id", "label") if k in entry}
        yield kind, entry.get("id"), entry.get("created_at"), payload, link
    elif kind == "cross-referenced":
        issue = (entry.get("source") or {}).get("issue") or {}
        ident = f"{(issue.get('repository') or {}).get('full_name')}#{issue.get('number')}@{entry.get('created_at')}"
        yield kind, ident, entry.get("created_at"), {"source": _source(entry.get("source") or {})}, link
    elif kind == "committed":
        yield kind, entry.get("sha"), (entry.get("committer") or {}).get("date"), {}, link
    elif kind == "commented":
        body = entry.get("body") or ""
        if SUMMARY in body:
            for line in body.splitlines():
                marker = MARKER.search(line)
                if not marker:
                    continue
                what, when = marker.groups()
                payload = {"body": line[:2000], "comment_id": entry.get("id")}
                if what == "stats":
                    cost = re.search(r"\$(\d+(?:\.\d+)?)", line)
                    duration = re.search(r"·\s*(\d+(?:\.\d+)?)s", line)
                    if cost:
                        payload["cost_usd"] = float(cost.group(1))
                    if duration:
                        payload["duration_s"] = float(duration.group(1))
                yield f"agent-{what}", f"{entry.get('id')}:{what}:{when}", when, payload, link
            return
        when = entry.get("updated_at") or entry.get("created_at")
        revision = hashlib.sha256(body.encode()).hexdigest()[:16]
        payload = {"body": body[:8000], "author": (entry.get("user") or {}).get("login"),
                   "created_at": entry.get("created_at"), "updated_at": when}
        yield kind, f"{entry.get('id')}:{revision}", when, payload, link


def _check_payload(run: dict, sha: str) -> dict:
    payload = {"name": run["name"], "conclusion": run.get("conclusion"), "sha": sha}
    if run.get("conclusion") == "cancelled":
        output = run.get("output") or {}
        summary, text = output.get("summary") or "", output.get("text") or ""
        if summary or text:
            payload["output_summary"] = str(summary)[:500]
            payload["output_text"] = str(text)[:500]
    return payload


# --- the read of one item ----------------------------------------------------------------------------------------


def read_item(repo: str, number: int, row: dict, state: dict | None, until: str, now: str, ask, wait,
              pull: dict | None = None, checks: dict | None = None) -> tuple[dict, dict[str, dict]]:
    """The item's record and its events by id, each event as the state will hold it. `pull` is the pull request answer when
    the pass already asked it, `checks` the check runs a pass already read (by commit): neither is asked twice."""
    state = state or {}
    checks = {} if checks is None else checks
    end = _utc(until)
    key = f"{repo}#{number}"
    held = state.get("items", {}).get(key)
    held_events = {e["id"]: e for e in state.get("events", [])}
    # A pull request answer holds no `pull_request` field; it is the answer, by the head it holds.
    is_pr = "pull_request" in row or (isinstance(row.get("head"), dict) and "merged_at" in row)
    whole = (held is None or held.get("updated_at") != row["updated_at"]
             or (state.get("collected_until") is not None and _utc(row["updated_at"]) >= _utc(state["collected_until"])))
    base = f"/repos/{repo}"
    url = row["html_url"]
    found: dict[str, dict] = {}

    def add(kind, ident, when, link, payload):
        if not when or _utc(when) >= end:
            return
        eid = f"{repo}:{number}:{kind}:{ident}"
        old = held_events.get(eid)
        found[eid] = old if old is not None and old["payload"] == payload else {
            "id": eid, "occurred_at": when, "observed_at": now, "repo": repo, "item": number, "kind": kind,
            "url": link, "payload": payload}

    add("opened", number, row["created_at"], url, {"title": row["title"]})
    if whole:
        for entry in _pages(ask, wait, f"{base}/issues/{number}/timeline", {}):
            for kind, ident, when, payload, link in _timeline_events(entry, url):
                add(kind, ident, when, link, payload)
    record = {"repo": repo, "item": number, "title": row["title"], "url": url, "state": row["state"],
              "created_at": row["created_at"], "updated_at": row["updated_at"], "closed_at": row.get("closed_at"),
              "labels": [v["name"] for v in row.get("labels", [])], "is_pr": is_pr}
    if is_pr:
        if pull is None:
            pull = _get(ask, wait, f"{base}/pulls/{number}", {}, dict)
        record["merged_at"] = pull.get("merged_at")
        record["head_sha"] = pull["head"]["sha"]
        add("merged", number, pull.get("merged_at"), url, {})
        shas = [pull["head"]["sha"]]
        if whole:
            for review in _pages(ask, wait, f"{base}/pulls/{number}/reviews", {}):
                add("review", review["id"], review.get("submitted_at"), review["html_url"],
                    {"state": review["state"], "body": (review.get("body") or "")[:8000]})
            shas = [c["sha"] for c in _pages(ask, wait, f"{base}/pulls/{number}/commits", {})]
        shas += (held or {}).get("pending_check_shas", [])
        pending: set[str] = set()
        for sha in dict.fromkeys(shas):
            if sha not in checks:
                checks[sha] = _pages(ask, wait, f"{base}/commits/{sha}/check-runs", {"filter": "all"}, "check_runs")
            for run in checks[sha]:
                if not run.get("completed_at") or _utc(run["completed_at"]) >= end:
                    pending.add(sha)
                add("check", str(run["id"]), run.get("completed_at") or run.get("started_at"),
                    run.get("html_url") or url, _check_payload(run, sha))
        record["pending_check_shas"] = sorted(pending)
    return record, found


# --- the pass ----------------------------------------------------------------------------------------------------


def collect(state: dict | None, repos: list[str], scope_source: str, since: str, until: str, now: str, ask, wait) -> dict:
    """The state a pass answers; raises `CollectError` when it fails (nothing is answered, `state` is as given)."""
    if _utc(since) >= _utc(until):
        raise CollectError("a pass must advance time")
    if state and state.get("collected_until") and _utc(until) < _utc(state["collected_until"]):
        raise CollectError("a pass never moves backwards")
    held = copy.deepcopy(state) if state else {}
    items = held.get("items", {})
    events = {e["id"]: e for e in held.get("events", [])}
    answered_items = dict(items)
    checks: dict[str, list] = {}
    for repo in repos:
        base = f"/repos/{repo}"
        changed = _pages(ask, wait, f"{base}/issues", {"state": "all", "since": since, "sort": "updated", "direction": "asc"})
        opened = _pages(ask, wait, f"{base}/issues", {"state": "open"})
        rows = {r["number"]: r for r in changed + opened}
        pulls: dict[int, dict] = {}
        for old in items.values():
            if old["repo"] == repo and old.get("pending_check_shas") and old["item"] not in rows:
                pulls[old["item"]] = rows[old["item"]] = _get(ask, wait, f"{base}/pulls/{old['item']}", {}, dict)
        for number, row in rows.items():
            record, found = read_item(repo, number, row, held, until, now, ask, wait, pulls.get(number), checks)
            answered_items[f"{repo}#{number}"] = record
            events.update(found)
    return {"version": 1, "events": sorted(events.values(), key=lambda e: (e["occurred_at"], e["id"])),
            "items": answered_items, "collected_until": until, "observed_at": now, "repos": sorted(repos),
            "scope_source": scope_source}
