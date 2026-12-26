"""The fleet clause's latch side: whose fault is a repeated strike class (specs/scan-decision.md §SCAN-CLAUSE-FLEET).

    python -m scan_island.scan.fleet.strike <owner/repo> [--now <unix s>]

The stage makes its own reads: the repository's open issues, whole (`number`, `labels`); the gateway's cooled cells
from Prometheus (`PROMETHEUS_URL`, the query `gateway_cell_cooled_until_seconds`) and the serving classes from the
gateway's outcome vocabulary (`GATEWAY_SESSIONS_SCHEMA`, `x-scope` of the `class` input); then each `agent-fix`
issue's comments for `AGENT_STRIKE:` lines. It never reads the old proxy. A filing of a class — the open one it extends,
the closed ones of the last 24 h — is found by its title with a search, however many other issues the repository holds.
A class whose filing was closed after its newest strike is resolved: nothing is written, one `✓` line is printed.

A class on >= 2 issues inside a 24 h window is attributed to a cell (provider-latch, model-nomination: no label) or
to "us": the label `agent/error`, one filing per class and the fleet-fault marker on each affected issue, all over
REST. Prints one report line per decision on standard output. A cooled-cell read or an open issue list that fails prints one
`⛔` line and writes nothing; the exit is 0. Run again over the same state it writes nothing a second time.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ... import gh, renovate
from ...strict import Nullable

KEY_CLASSES = {"budget-exhausted-key", "budget-403-key"}
WINDOW = 86400
PROMETHEUS = "http://kube-prometheus-stack-prometheus.monitoring.svc:9090"
SCHEMA = Path(__file__).resolve().parents[6] / "gateway" / "specs" / "endpoints" / "sessions.schema.json"
BOT = "homelab-agents-1234"
COMMENTS = [{"body": Nullable(str)}]
OPEN_LIST = [{"number": int, "title": str}]
OPEN_ISSUES = [{"number": int, "labels": [{"name": str}]}]
CLOSED_LIST = [{"number": int, "title": str, "closedAt": Nullable(str)}]
WHOLE = "100000"  # `gh issue list --limit`: every open issue, never a newest page
FILINGS = "100"
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Unreadable(Exception):
    pass


def serving_classes() -> set[str]:
    path = Path(os.environ.get("GATEWAY_SESSIONS_SCHEMA", SCHEMA))
    try:
        scope = json.loads(path.read_text("utf-8"))["outcome"]["input"]["properties"]["class"]["x-scope"]
        return {k for k, v in scope.items() if v == "cell"}
    except (OSError, ValueError, KeyError, AttributeError) as e:
        raise Unreadable(f"the serving classes ({path.name}: {type(e).__name__})") from e


def cooled_cells(base: str, now: int) -> set[tuple[str, str]]:
    """The (model, provider) pairs any rail of which the gateway reports cooled past `now`."""
    url = f"{base.rstrip('/')}/api/v1/query?" + urllib.parse.urlencode({"query": "gateway_cell_cooled_until_seconds", "time": now})
    try:
        with _OPENER.open(url, timeout=5) as r:
            body = json.loads(r.read())
        if body["status"] != "success":
            raise Unreadable("the cooled-cell read answered a status other than success")
        out = set()
        for sample in body["data"]["result"]:
            labels, value = sample["metric"], float(sample["value"][1])
            if value > now:
                out.add((labels["model"], labels["provider"]))
        return out
    except Unreadable:
        raise
    except (OSError, ValueError, KeyError, TypeError, IndexError, urllib.error.URLError) as e:
        raise Unreadable(f"the cooled-cell read ({type(e).__name__})") from e


def _token(body: str, key: str) -> str:
    m = re.search(rf"(?:^|[ \t]){key}=([^ \t\n]+)", body)
    return m[1] if m else ""


def _secs(ts: str) -> int | None:
    try:
        return int(dt.datetime.fromisoformat(ts).timestamp())
    except ValueError:
        return None


def records(slug: str, issues: list[int]) -> list[tuple[str, str, str, int, str]]:
    """One (class, model, provider, issue, created_at) per (class, model, provider) per issue: its newest `AGENT_STRIKE:` comment."""
    out = []
    for n in issues:
        comments = renovate.read("api", f"repos/{slug}/issues/{n}/comments?per_page=100", shape=[{"body": Nullable(str)}])
        if comments is None:
            continue
        newest: dict[tuple[str, str, str], str] = {}
        for c in comments:
            body = c["body"] or ""
            ec = _token(body, "error_class")
            if body.startswith("AGENT_STRIKE:") and ec:
                key = (ec, _token(body, "model"), _token(body, "provider"))
                newest[key] = max(newest.get(key, ""), c.get("created_at") or "")
        out += [(*k, n, ts) for k, ts in newest.items()]
    return out


def classify(recs, serving: set[str], ec: str, cooled: set[tuple[str, str]]) -> tuple[str, str] | None:
    """(branch, detail) for one class's records, or None when the class is read as unresolved (no token on any strike)."""
    if ec not in serving:
        return "us", ""
    carrying = [r for r in recs if r[2]]
    if not carrying:
        return None
    cells = {(r[1], r[2]) for r in carrying}
    models = {r[1] for r in carrying}
    if len(cells) == 1 and next(iter(cells)) in cooled:
        model, provider = next(iter(cells))
        return "provider", f"{model}|{provider}"
    if len(models) == 1 and len({r[2] for r in carrying}) >= 2:
        return "model", f"{next(iter(models))}={','.join(sorted({r[2] for r in carrying}))}"
    return "us", ""


def _post(slug: str, path: str, *fields: str):
    args = ["api", "-X", "POST", f"repos/{slug}/{path}"]
    for f in fields:
        args += ["-f", f]
    return gh.run(*args)


def _created(made) -> int | None:
    """The number a REST create answered, None when it failed or answered no number."""
    try:
        return int(json.loads(made.stdout)["number"]) if made.returncode == 0 else None
    except (ValueError, KeyError, TypeError):
        return None


def _comment_texts(slug: str, n: int) -> list[str] | None:
    comments = renovate.read("api", f"repos/{slug}/issues/{n}/comments?per_page=100", shape=COMMENTS)
    return None if comments is None else [c["body"] or "" for c in comments]


def _open_titled(slug: str, prefix: str) -> int | None:
    listed = renovate.read("issue", "list", "--repo", slug, "--state", "open", "--search", f'"{prefix}" in:title', "--limit", FILINGS,
                           "--json", "number,title", shape=OPEN_LIST)
    if listed is None:
        raise Unreadable("the open-filing list")
    return next((e["number"] for e in listed if e["title"].startswith(prefix)), None)


def resolved(slug: str, ec: str, nums: list[int], newest: int, now: int) -> tuple[int, str] | None:
    """(filing, closedAt) of a closed filing of the class that ends its latch, or None: closed after `newest`, with a worker-App
    `fleet-strike-fp:` comment whose `issues=` holds every number of `nums`."""
    prefix = f"fleet-strike: error_class={ec}"
    since = dt.datetime.fromtimestamp(now - WINDOW, dt.UTC).strftime("%Y-%m-%d")
    listed = renovate.read("issue", "list", "--repo", slug, "--state", "closed", "--search", f'"{prefix}" in:title closed:>={since}',
                           "--limit", FILINGS, "--json", "number,title,closedAt", shape=CLOSED_LIST)
    if listed is None:
        raise Unreadable("the closed-filing list")
    for e in listed:
        closed = _secs(e["closedAt"] or "")
        if not e["title"].startswith(prefix) or closed is None or closed <= newest:
            continue
        comments = renovate.read("api", f"repos/{slug}/issues/{e['number']}/comments?per_page=100", shape=[{"body": Nullable(str), "user": {"login": str}}])
        for c in comments or []:
            if c["user"]["login"].removesuffix("[bot]") != BOT:
                continue
            body = c["body"] or ""
            m = re.match(rf"fleet-strike-fp: error_class={re.escape(ec)}(?=[ \t\r\n]|$)", body) and re.search(r"issues=([0-9,]+)", body)
            if m and set(map(str, nums)) <= set(m[1].split(",")):
                return e["number"], e["closedAt"]
    return None


def _now_text() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def nominate(slug: str, entry: str) -> None:
    model, _, providers = entry.partition("=")
    marker = f"model-nomination-fp: model={model}"
    existing = _open_titled(slug, f"model-nomination: {model}")
    if existing is None:
        body = (f"{marker}\n\n🤖 **Model nomination** — a repeated serving strike on `{model}` across providers ({providers}).\n\n"
                "This is a RECORD, not a label: no issue carries `agent/error` for a model-class repeat. "
                f"The model is a candidate for the gateway's tier derivation.\n\n**Detected at:** `{_now_text()}`")
        made = _post(slug, "issues", f"title=model-nomination: {model}", f"body={body}", "labels[]=agent-fix")
        number = _created(made)
        if number:  # the covered providers on the filing itself: the next tick finds them and adds nothing
            _post(slug, f"issues/{number}/comments", f"body={marker}\n\nProviders observed: {providers}")
        return
    seen = _comment_texts(slug, existing)
    if seen is not None and not any(t.startswith(marker) for t in seen):
        _post(slug, f"issues/{existing}/comments", f"body={marker}\n\nAdditional providers observed: {providers}\n\nUpdated `{_now_text()}`.")


def latch(slug: str, ec: str, nums: list[int], labelled: set[int]) -> None:
    """The "us" writes: the label on each affected issue, the one filing, the marker comment on each."""
    listing = ",".join(map(str, nums))
    existing = _open_titled(slug, f"fleet-strike: error_class={ec}")
    for n in nums:
        if n not in labelled:
            _post(slug, f"issues/{n}/labels", "labels[]=agent/error")
    fp = f"fleet-strike-fp: error_class={ec} issues={listing}"
    affected = "\n".join(f"- #{n}" for n in nums)
    if existing is None:
        made = _post(slug, "issues", f"title=fleet-strike: error_class={ec}", "labels[]=agent-fix", "body=" + (
            f"🤖 **Fleet strike filing** — inert platform issue (FU-200).\n\n**error_class:** `{ec}`\n\n**Affected issues:** {' '.join(map(str, nums))}\n\n"
            f"**Detected at:** `{_now_text()}`\n\nThis is a DEDUPED filing: one per error_class per 24h window. The affected issues carry `agent/error` "
            f"and are human-first, report-only until the root cause is resolved.\n\n**What to do.** Investigate the platform-level pattern behind `{ec}`. "
            "Each affected issue's ride transcript is in `s3://agent-transcripts/`. Once the root cause is fixed, strip `agent/error` from each affected "
            "issue to re-enable dispatch."))
        filing = _created(made)
        if filing:  # the covered set on the filing itself: the next tick finds it and extends nothing
            _post(slug, f"issues/{filing}/comments", f"body={fp}\nAffected issues: {' '.join(map(str, nums))}")
    else:
        filing = existing
        seen = _comment_texts(slug, existing)
        if seen is not None and not any(t.startswith(fp) for t in seen):
            _post(slug, f"issues/{existing}/comments", f"body={fp}\n<!-- fleet-fault cause={slug}#{existing} prs={listing} -->\n"
                  f"Additional affected issues detected: {' '.join(map(str, nums))}\n\nUpdated `{_now_text()}`.")
    cause = f"<!-- fleet-fault cause={slug}#{filing} prs={listing} -->\n" if filing else ""
    count = len(nums)
    comment = (f"{fp}\n{cause}AGENT_ERROR: infra-class strike on {count} issues — error_class={ec}\n\n"
               f"🤖 **Fleet strike detected** — `error_class={ec}` on ≥2 distinct issues within 24h (FU-200).\n\nAffected issues:\n{affected}\n"
               "Each has been labelled `agent/error` (human-first, report-only).\n\n**What this means.** The same error class appeared across multiple "
               "independent rides. This is a platform-level pattern, not an isolated worker fault — a human should investigate the root cause before any "
               f"of these issues are re-dispatched.\n\nAudit, as of `{_now_text()}`:\n\n- `error_class={ec}` on {count} distinct issues.\n- All within a 24h window.\n\n"
               "To re-enable dispatch on any issue, strip `agent/error` by hand after the root cause is resolved.")
    for n in nums:
        seen = _comment_texts(slug, n)
        if seen is None:
            continue
        posted = [t for t in seen if t.startswith(fp)]
        if posted and (not filing or any("fleet-fault cause=" in t for t in posted)):
            continue
        _post(slug, f"issues/{n}/comments", f"body={comment}")


def run(slug: str, now: int, prometheus: str) -> list[str]:
    repo = slug.partition("/")[2]
    try:
        cooled = cooled_cells(prometheus, now)
        serving = serving_classes()
    except Unreadable as e:
        return [f"[{repo}] ⛔ FLEET READER: {e} unreadable — no latch, no nomination, no agent/error this tick (rule #6 — never fail INTO a write)"]
    open_issues = renovate.read("issue", "list", "--repo", slug, "--state", "open", "--limit", WHOLE, "--json", "number,labels", shape=OPEN_ISSUES)
    if open_issues is None:
        return [f"[{repo}] ⛔ FLEET READER: the open issue list unreadable — no latch, no nomination, no agent/error this tick (rule #6 — never fail INTO a write)"]
    fix = sorted({e["number"] for e in open_issues if "agent-fix" in {x["name"] for x in e["labels"]}})
    labelled = {e["number"] for e in open_issues if "agent/error" in {x["name"] for x in e["labels"]}}
    recs = records(slug, fix)
    lines = []
    for ec in sorted({r[0] for r in recs} - KEY_CLASSES):
        cls = [r for r in recs if r[0] == ec]
        nums = sorted({r[3] for r in cls})
        if len(nums) < 2:
            continue
        newest = [max(r[4] for r in cls if r[3] == n) for n in nums]
        secs = [_secs(t) for t in newest]
        if None in secs or max(secs) - min(secs) > WINDOW or now - max(secs) > WINDOW:
            continue
        verdict = classify(cls, serving, ec, cooled)
        issues = " ".join(f"#{n}" for n in nums)
        if verdict is None:
            lines.append(f"[{repo}] ⛔ FLEET READER: error_class={ec} serving-shaped but no strike record carries a resolved provider — pair/model state unknown; "
                         "no latch, no nomination, no agent/error this tick (rule #6 — never fail INTO a write)")
        elif verdict[0] == "provider":
            lines.append(f"[{repo}] ⚠ FLEET STRIKE (provider): error_class={ec} — pair {verdict[1]} is COOLED by the gateway (gateway_cell_cooled_until_seconds); "
                         "the gateway holds the state, no issue labelled")
        elif verdict[0] == "model":
            model, _, providers = verdict[1].partition("=")
            lines.append(f"[{repo}] ⚠ FLEET STRIKE (model): error_class={ec} — model {model} struck across providers {providers}; NOMINATED for the ledger (a record, no issue labelled)")
            try:
                nominate(slug, verdict[1])
            except Unreadable as e:
                lines.append(f"[{repo}] ⛔ FLEET READER: {e} unreadable — no nomination filed this tick (rule #6)")
        else:
            try:
                done = resolved(slug, ec, nums, max(secs), now)
            except Unreadable as e:
                lines.append(f"[{repo}] ⛔ FLEET READER: {e} unreadable — no latch written this tick (rule #6)")
                continue
            if done:
                lines.append(f"[{repo}] ✓ FLEET STRIKE RESOLVED: error_class={ec} on issues {issues} — filing #{done[0]} closed {done[1]} newer than the newest "
                             "strike; no re-file, no agent/error re-apply")
                continue
            lines.append(f"[{repo}] ⚠ FLEET STRIKE (us): error_class={ec} on issues {issues} — our recipe/repo/task; applying agent/error, commenting, filing")
            try:
                latch(slug, ec, nums, labelled)
            except Unreadable as e:
                lines.append(f"[{repo}] ⛔ FLEET READER: {e} unreadable — no latch written this tick (rule #6)")
    return lines


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.fleet.strike")
    ap.add_argument("repo")
    ap.add_argument("--now", type=int)
    args = ap.parse_args(argv)
    now = args.now if args.now is not None else int(dt.datetime.now(dt.UTC).timestamp())
    for line in run(args.repo, now, os.environ.get("PROMETHEUS_URL", PROMETHEUS)):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
