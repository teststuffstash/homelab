"""The fleet clause's release side: a latched issue or pull request is released when its marker's cause closed and its CI is green
(specs/scan-decision.md §SCAN-CLAUSE-FLEET, `#### When does a fleet latch release?`).

    python -m scan_island.scan.fleet.unlatch <owner/repo>

The stage makes its own reads: the repository's open pull requests and open issues, each whole; an item is one carrying
`agent/error`. A list that cannot be read prints one `⏳` line for the list, costs the stage its decisions for that list's items
(an issue whose release needs the pull request list is held) and not the run: the exit is 0. Per item it reads the item's
comments (a pull request's own CI with them), then the marker's cause. Only the marker `fleet-fault cause=<repo>#<n>` of the
newest `AGENT_ERROR:` comment counts: an item without one is held (a human latched it). An unreadable view, cause or
CI state prints one `⏳` line and writes nothing. A release removes the label and comments, both over REST. Prints one line per
decision with a write or a hold that is not a plain hold.
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from ... import gh

MARKER = re.compile(r"fleet-fault cause=([^#\s]+)#([0-9]+)")


def _read(*args: str):
    r = gh.run(*args)
    if r.returncode:
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None


def _red(rollup) -> int | None:
    if rollup is None:
        return 0
    if not isinstance(rollup, list):
        return None
    return sum(1 for c in rollup if isinstance(c, dict) and c.get("conclusion") in ("FAILURE", "TIMED_OUT"))


def _references(pr: dict, n: int) -> bool:
    return bool(re.search(rf"(^|[^0-9])issue-{n}(-|$)", pr.get("headRefName") or "")
                or re.search(rf"(?i)(^|[^a-z])(implements|closes|closed|fixes|fixed|resolves|resolved)[ \t]+#{n}([^0-9]|$)", pr.get("body") or ""))


WHOLE = "100000"  # `--limit`: every open item, never a newest page


def run(slug: str) -> list[str]:
    repo = slug.partition("/")[2]
    prs = _read("pr", "list", "--repo", slug, "--state", "open", "--limit", WHOLE, "--json", "number,labels,headRefName,body")
    issues = _read("issue", "list", "--repo", slug, "--state", "open", "--limit", WHOLE, "--json", "number,labels")
    lines = []
    if prs is None:
        lines.append(f"[{repo}] ⏳ fleet-fault un-latch probe HOLD — the open pull request list could not be read (rule #6). No label write for pull requests or issues; next tick.")
    if issues is None:
        lines.append(f"[{repo}] ⏳ fleet-fault un-latch probe HOLD — the open issue list could not be read (rule #6). No label write for issues; next tick.")
    issues = issues or []
    items = [("pr", p["number"]) for p in prs or [] if "agent/error" in {x["name"] for x in p["labels"]}]
    items += [("issue", i["number"]) for i in issues if "agent/error" in {x["name"] for x in i["labels"]}]
    for kind, n in items:
        hold = f"[{repo}] ⏳ fleet-fault un-latch probe HOLD — {kind} #{n}: "
        view = (_read("pr", "view", str(n), "--repo", slug, "--json", "comments,statusCheckRollup") if kind == "pr"
                else _read("issue", "view", str(n), "--repo", slug, "--json", "comments"))
        if not view:
            lines.append(hold + "could not read item state (rule #6). No label write; next tick.")
            continue
        marked = [c for c in view.get("comments") or [] if "AGENT_ERROR:" in (c.get("body") or "") and "fleet-fault cause=" in (c.get("body") or "")]
        if not marked:
            continue
        newest = sorted(marked, key=lambda c: c.get("createdAt") or "")[-1]
        m = MARKER.search(newest["body"])
        if not m:
            continue
        cause_repo, cause = m[1], m[2]
        state = _read("issue", "view", cause, "--repo", cause_repo, "--json", "state")
        if not isinstance(state, dict) or "state" not in state:
            lines.append(hold + f"could not read cause issue {cause_repo}#{cause} (rule #6). No label write; next tick.")
            continue
        if state["state"] != "CLOSED":
            continue
        vacuous = False
        if kind == "pr":
            red = _red(view.get("statusCheckRollup"))
        else:
            ref = next((p for p in prs or [] if _references(p, n)), None)
            if ref is None:
                if prs is None:  # the list's one line is printed above
                    continue
                vacuous, red = True, 0
            else:
                pr = _read("pr", "view", str(ref["number"]), "--repo", slug, "--json", "statusCheckRollup")
                red = _red(pr.get("statusCheckRollup")) if isinstance(pr, dict) else None
        if red is None:
            lines.append(hold + "could not read CI state (rule #6). No label write; next tick.")
            continue
        if red:
            continue
        leg = "no open PR references this issue, so the CI leg is vacuous" if vacuous else "CI is green"
        tag = "no PR, CI leg vacuous" if vacuous else "ci green"
        removed = gh.run("api", "-X", "DELETE", f"repos/{slug}/issues/{n}/labels/agent%2Ferror")
        said = None if removed.returncode else gh.run(
            "api", "-X", "POST", f"repos/{slug}/issues/{n}/comments", "-f",
            f"body=un-latch (fleet-fault resolved, #1539): the cited fleet-fault cause ({cause_repo}#{cause}) is now CLOSED and {leg} — `agent/error` cleared, dispatch re-enabled.")
        if said is not None and said.returncode == 0:
            lines.append(f"[{repo}] ✓ fleet-fault un-latch: {kind} #{n} — removed agent/error (cause {cause_repo}#{cause} resolved, {tag})")
        else:
            lines.append(f"[{repo}] ⚠ fleet-fault un-latch FAILED on {kind} #{n} — human check")
    return lines


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.fleet.unlatch")
    ap.add_argument("repo")
    args = ap.parse_args(argv)
    for line in run(args.repo):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
