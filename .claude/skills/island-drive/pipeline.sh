#!/usr/bin/env bash
# pipeline.sh — one island's pipeline read for the island-drive skill (SKILL.md beside this file).
#
#   bash .claude/skills/island-drive/pipeline.sh <island> [--repo owner/repo] [--ns <ride namespace>]
#        [--title-re <regex>] [--prefix <path prefix>]... [--json]
#
# Answers the two questions no other script joins per island: is anything MOVING for this island
# (queued / riding / in review), and how long has each item sat in its state. Read-only: three
# reads (open issues, open PRs, the ride namespace's pods), no writes, no loop — the skill's
# heartbeat calls it once per wake.
#
# Membership — intake-select.sh's `scan|launch|retro` row (that table is not sourceable), widened
# in ONE stated way: the title starts with `<island> island` (the selector's `^<island> island:`,
# case ignored), optionally behind `Goal: ` / `post-launch: Goal: ` — the selector skips Goals, the
# drive counts them. Or EVERY `Touches` entry of the machine block (agents/issue_body.py, the one
# parser) falls under a --prefix (default `islands/<island>/`). A title that merely mentions the
# island is not a member. --title-re replaces the title test whole (the gateway's row differs).
# A PR belongs to an issue the way the scan links them: its head branch is `fix/issue-<n>-…`, or
# its body closes the issue (`Fixes|Closes|Resolves|Implements #<n>`). A bare `#<n>` or `Refs #<n>`
# links nothing.
#
# Output: a header line, one line per item, then verdict lines the skill acts on:
#   ISLAND <name> queued=N riding=N review=N blocked=N breaker=N unruled=N goals=N
#   ITEM  #<n> <state> <age-min>m <title>
#   STALL #<n> <state> <age-min>m — <why>           (a state held past its deadline)
#   WAIT  #<n> blocked <age-min>m                   (a parked item: re-test its one fact)
#   IDLE  — nothing queued, riding or in review     (feed it)
# Deadlines (minutes; env overrides): queued with no ride QUEUED_MAX=60 · a ride RIDE_MAX=240 ·
# in-progress with no live pod NOPOD_MAX=30 · a PR untouched PR_MAX=120.
# Ages are minutes since the item's `updatedAt` — "no movement of any kind", not time in the label.
# Exit: 0 = read ok · 2 = a read failed (PROBE-FAIL line; an empty answer from a failed read is
# never "nothing to do"). The pod read failing is not fatal: it prints PROBE-FAIL pods and the
# no-pod stall test is skipped for that run.
set -uo pipefail
ISLAND="${1:-}"; [ -n "$ISLAND" ] || { echo "usage: pipeline.sh <island> [--repo o/r] [--ns ns]" >&2; exit 2; }
shift
REPO="teststuffstash/homelab"; NS=""; TITLE_RE=""; PREFIXES=(); JSON=0
while [ $# -gt 0 ]; do case "$1" in
  --repo) REPO="$2"; shift 2;; --ns) NS="$2"; shift 2;; --title-re) TITLE_RE="$2"; shift 2;;
  --prefix) PREFIXES+=("$2"); shift 2;; --json) JSON=1; shift;;
  *) echo "pipeline.sh: unknown argument $1" >&2; exit 2;; esac; done
[ -n "$NS" ] || NS="${REPO##*/}"
[ -n "$TITLE_RE" ] || TITLE_RE="^((post-launch: )?Goal: )?${ISLAND} island\\b"
[ "${#PREFIXES[@]}" -gt 0 ] || PREFIXES=("islands/${ISLAND}/")
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT

gh issue list --repo "$REPO" --state open --limit 1000 \
  --json number,title,labels,updatedAt,createdAt,body > "$tmp/issues.json" 2>"$tmp/err" \
  || { echo "PROBE-FAIL issues: $(head -1 "$tmp/err")"; exit 2; }
gh pr list --repo "$REPO" --state open --limit 200 \
  --json number,title,body,headRefName,baseRefName,updatedAt,reviewDecision,mergeStateStatus,autoMergeRequest,isDraft \
  > "$tmp/prs.json" 2>"$tmp/err" || { echo "PROBE-FAIL prs: $(head -1 "$tmp/err")"; exit 2; }
PODS_OK=1
KCFG="${KUBECONFIG_PATH:-$ROOT/tofu/kubeconfig}"; [ -f "$KCFG" ] || KCFG=/workspace/homelab/tofu/kubeconfig   # a clone has no kubeconfig (gitignored)
( cd "$ROOT" && devbox run -q -- kubectl --kubeconfig "$KCFG" -n "$NS" get pods \
    -l app=agent-session -o json ) > "$tmp/pods.json" 2>"$tmp/err" \
  || { PODS_OK=0; echo '{"items":[]}' > "$tmp/pods.json"; echo "PROBE-FAIL pods (ns $NS): $(head -1 "$tmp/err")"; }

ISLAND="$ISLAND" TITLE_RE="$TITLE_RE" PREFIXES="$(printf '%s\n' "${PREFIXES[@]}")" PODS_OK="$PODS_OK" JSON="$JSON" \
QUEUED_MAX="${QUEUED_MAX:-60}" RIDE_MAX="${RIDE_MAX:-240}" NOPOD_MAX="${NOPOD_MAX:-30}" PR_MAX="${PR_MAX:-120}" \
python3 - "$tmp" "$ROOT" <<'PY'
import contextlib, io, json, os, re, sys, datetime
tmp, root = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.join(root, "agents"))
import issue_body
env = os.environ
now = datetime.datetime.now(datetime.timezone.utc)
def age(ts):
    return int((now - datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds() // 60)
issues = json.load(open(f"{tmp}/issues.json")); prs = json.load(open(f"{tmp}/prs.json"))
pods = json.load(open(f"{tmp}/pods.json"))["items"]
title_re = re.compile(env["TITLE_RE"], re.I); prefixes = [p for p in env["PREFIXES"].split("\n") if p]
pods_ok = env["PODS_OK"] == "1"
live = {}   # issue number -> pod phase, from the ride pod's name agent-<repo>-issue-<n>-r<k>
for p in pods:
    m = re.search(r"-issue-(\d+)-r\d+$", p["metadata"]["name"])
    if m and p["status"].get("phase") in ("Pending", "Running"):
        live[int(m.group(1))] = p["status"]["phase"]
def member(i):
    if title_re.search(i["title"]): return True
    try:
        with contextlib.redirect_stderr(io.StringIO()):   # the parser's LEGACY-GRAMMAR notes are not this read's
            t = issue_body.touches(i.get("body") or "", ref=f"#{i['number']}")
    except Exception: return False
    return bool(t) and all(any(e.startswith(p) for p in prefixes) for e in t)
rows, counts, verdicts = [], dict(queued=0, riding=0, review=0, blocked=0, breaker=0, unruled=0, goals=0), []
for i in sorted((x for x in issues if member(x)), key=lambda x: x["number"]):
    n, labels, a = i["number"], {l["name"] for l in i["labels"]}, age(i["updatedAt"])
    pr = next((p for p in prs if (p.get("headRefName") or "").startswith(f"fix/issue-{n}-")
               or re.search(rf"(^|[^a-z])(implements|closes|close[ds]?|fixe[ds]?|fix|resolve[ds]?)[ \t]+#{n}\b",
                            p.get("body") or "", re.I)), None)
    if "task/goal" in labels or i["title"].startswith("post-launch:"): state = "goal"; counts["goals"] += 1
    elif labels & {"agent/error", "agent/arbitrate"}: state = "breaker"; counts["breaker"] += 1
    elif "agent/blocked" in labels: state = "blocked"; counts["blocked"] += 1
    elif "agent/review" in labels or (pr and "agent/in-progress" not in labels and "agent/queued" not in labels):
        state = "review"; counts["review"] += 1
    elif "agent/in-progress" in labels or n in live: state = "riding"; counts["riding"] += 1
    elif "agent/queued" in labels: state = "queued"; counts["queued"] += 1
    else: state = "unruled"; counts["unruled"] += 1
    rows.append((n, state, a, i["title"][:90]))
    if state == "queued" and a > int(env["QUEUED_MAX"]):
        verdicts.append(f"STALL #{n} queued {a}m — no ride picked it up (dispatch, a footprint hold, the PR cap, capacity)")
    elif state == "riding":
        if pods_ok and n not in live and not pr and a > int(env["NOPOD_MAX"]):
            verdicts.append(f"STALL #{n} riding {a}m — in-progress with no live pod and no open PR")
        elif a > int(env["RIDE_MAX"]):
            verdicts.append(f"STALL #{n} riding {a}m — past the ride deadline")
    elif state == "review":
        if not pr: verdicts.append(f"STALL #{n} review {a}m — agent/review with no open PR citing it (a merged Refs-only PR, or a phantom)")
        else:
            pa = age(pr["updatedAt"]); armed = "armed" if pr.get("autoMergeRequest") else "UNARMED"
            if pa > int(env["PR_MAX"]):
                verdicts.append(f"STALL #{n} review {pa}m — PR #{pr['number']} {pr.get('reviewDecision') or 'NO_REVIEW'}/{pr.get('mergeStateStatus')}/{armed} untouched")
    elif state == "breaker": verdicts.append(f"STALL #{n} breaker {a}m — agent/error or agent/arbitrate")
    elif state == "blocked": verdicts.append(f"WAIT  #{n} blocked {a}m")
if counts["queued"] + counts["riding"] + counts["review"] == 0:
    verdicts.append("IDLE  — nothing queued, riding or in review")
if env["JSON"] == "1":
    print(json.dumps({"island": env["ISLAND"], "counts": counts, "pods_ok": pods_ok,
                      "items": [dict(n=r[0], state=r[1], age_m=r[2], title=r[3]) for r in rows], "verdicts": verdicts}))
else:
    print(f"ISLAND {env['ISLAND']} " + " ".join(f"{k}={v}" for k, v in counts.items()))
    for r in rows: print(f"ITEM  #{r[0]} {r[1]} {r[2]}m {r[3]}")
    for v in verdicts: print(v)
PY
