#!/usr/bin/env python3
"""triage_outcomes — what became of every alert-triage and contract-probe finding.

The responder (`triage: now`), the deep dig (`triage: dig`) and the contract probe each write their
findings to the transcripts bucket, island intake rules some of them, and a ruling names the issues
it filed or folded into. Nothing joined those records, so "what did the triage lanes do, and did any
of it land" had no answer short of a hand audit (docs/spikes/responder-week-audit.md). This joins
them and publishes the join as Pushgateway gauges (job `triage_outcomes`) for the Responder dashboard
(agents/coordinator/dashboards/responder.json).

The BUCKET is the store; Prometheus is only the view. Every run re-derives the whole history from the
bucket, so the weekly families carry history past Prometheus's retention. Judged correctness (was a
finding TRUE, did it name the right CAUSE) is a reviewer's call, not a join: it is read from
`docs/spikes/finding-verdicts.jsonl` in the homelab clone, written by the seat's reads
(.claude/skills/probe-read/SKILL.md step 7).

Fate of a finding — the mechanical consequence, never a judgment (checked in this order):
  session-failed  the session never produced a verdict (responder: the `WARN: triage session failed` line)
  closed          intake ruled it already handled (`close`)
  folded          intake folded it into existing work or kept it standing (`fold|standing|unchanged`)
  to-seat         intake handed it to the seat (`seat`)
  ruled           another intake outcome (`forward|read|deferred|...`) that names no issue to follow
  landed          the issue it led to (its own, or the first ref of intake's `file|queue|split|goal`)
                  closed by a merged PR — or that ref is itself a merged PR
  issue-open      that issue is still open
  rejected        that issue closed as not planned
  issue-closed    that issue closed as completed with no merged PR (answered, or fixed by hand)
  no-output       responder verdict `none` and no issue: a session ran and nothing left it
  explained       dig verdict `explained`, never ruled — a correct no-op by construction
  unread          a dig `cause-found|unexplained|fix-proposed` finding no intake sitting has ruled

  aggregate --root <dir> [--github <json>] [--verdicts <jsonl>] [--now <iso>]   # prints the families
  publish [--days N]                                                             # reads the bucket + GitHub, PUTs
Python 3.11, standard library only. Self-test: agents/triage-outcomes-test.py.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

STAMP_RE = re.compile(r"([0-9]{8}T[0-9]{6}Z)")
REF_RE = re.compile(r"^(?:https://github\.com/)?([\w.-]+/[\w.-]+)(?:#|/issues/|/pull/)([0-9]+)$")
PROBE_HEAD = re.compile(r"checks:\s*([0-9]+)\s*run,\s*([0-9]+)\s*findings?,\s*([0-9]+)\s*probe-fails?")
INFO_DAYS = 30  # per-finding table rows; the weekly counts carry the whole history


def stamp_epoch(text):
    m = STAMP_RE.search(text or "")
    if not m:
        return None
    return int(datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp())


def iso_epoch(text):
    try:
        return int(datetime.strptime(text[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp())
    except (TypeError, ValueError):
        return None


def week_of(epoch):
    d = datetime.fromtimestamp(epoch, timezone.utc).date()
    return (d - timedelta(days=d.weekday())).isoformat()


def norm_ref(ref, default_repo="teststuffstash/homelab"):
    """'teststuffstash/homelab#12' | an issue/PR URL | '#12' -> 'owner/repo#12', else None."""
    ref = (ref or "").strip()
    if ref.startswith("#") and ref[1:].isdigit():
        return "%s#%s" % (default_repo, ref[1:])
    m = REF_RE.match(ref)
    return "%s#%s" % (m.group(1), m.group(2)) if m else None


def session_of(run_dir):
    """The run's Claude session uuid: the name of its one *.jsonl (the transcripts viewer's deep-link key)."""
    names = sorted(os.path.basename(p)[: -len(".jsonl")] for p in glob.glob(os.path.join(run_dir, "*.jsonl")))
    return names[0] if names else ""


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


class Harvest:
    def __init__(self, root):
        self.root = root
        self.findings = []   # dicts: lane, id, ts, alertname, verdict, issue, failed
        self.rulings = {}    # finding id -> (outcome, [refs], island, ts)
        self.dig_runs = []   # (ts, session_ran, candidates, explained, groups)
        self.probe_runs = []  # (ts, run, reported, checks, findings, fails)

    def read(self):
        r = self.root
        for f in glob.glob(os.path.join(r, "homelab/alert-*/responder-*/finding.json")):
            d = load_json(f)
            if not isinstance(d, dict):
                continue
            rel = os.path.relpath(os.path.dirname(f), os.path.join(r, "homelab"))
            log = ""
            try:
                with open(os.path.join(os.path.dirname(f), "triage.log"), encoding="utf-8", errors="replace") as lf:
                    log = lf.read()
            except OSError:
                pass
            self.findings.append({
                "lane": "now", "id": rel, "ts": iso_epoch(d.get("ts")) or stamp_epoch(rel),
                "alertname": d.get("alertname") or "", "verdict": d.get("verdict") or "none",
                "issue": norm_ref(d.get("issue") or ""), "session": session_of(os.path.dirname(f)),
                "failed": bool(re.search(r"^WARN: triage session failed", log, re.M)),
            })
        for f in glob.glob(os.path.join(r, "homelab/dig-*/dig-*/digest.json")):
            d = load_json(f) or {}
            c = d.get("counts") or {}
            run = os.path.relpath(os.path.dirname(f), os.path.join(r, "homelab"))
            ts = stamp_epoch(run)
            if ts is None:
                continue
            nf = len(glob.glob(os.path.join(os.path.dirname(f), "finding-*.json")))
            self.dig_runs.append((ts, nf > 0, int(c.get("candidates") or 0), int(c.get("explained") or 0),
                                  len(d.get("groups") or [])))
        for f in glob.glob(os.path.join(r, "homelab/dig-*/dig-*/finding-*.json")):
            d = load_json(f)
            if not isinstance(d, dict):
                continue
            rel = os.path.relpath(f, os.path.join(r, "homelab"))[: -len(".json")]
            names = sorted({m.get("alertname") for m in d.get("members") or [] if isinstance(m, dict) and m.get("alertname")})
            if not names:
                names = sorted({a.split(" (")[0] for a in d.get("alerts") or [] if isinstance(a, str)})
            self.findings.append({
                "lane": "dig", "id": rel, "ts": iso_epoch(d.get("ts")) or stamp_epoch(rel),
                "alertname": ",".join(names)[:120], "verdict": d.get("verdict") or "unknown",
                "issue": norm_ref(d.get("pr") or ""), "failed": False, "session": session_of(os.path.dirname(f)),
            })
        for f in sorted(glob.glob(os.path.join(r, "homelab/intake-*/intake-*/receipt.json"))):
            d = load_json(f)
            if not isinstance(d, dict):
                continue
            inputs = load_json(os.path.join(os.path.dirname(f), "inputs.json")) or {}
            members = {}
            for i in inputs.get("inputs") or []:
                if isinstance(i, dict) and i.get("kind") == "responder":
                    members[i.get("id")] = [m.get("finding") for m in i.get("members") or [] if isinstance(m, dict)]
            filed = {x.get("input"): x.get("outcome") for x in d.get("ruled_filed") or [] if isinstance(x, dict)}
            ts = iso_epoch(d.get("ts")) or 0
            for x in d.get("ruled") or []:
                if not isinstance(x, dict) or not x.get("input"):
                    continue
                refs = [n for n in (norm_ref(ref) for ref in x.get("refs") or []) if n]
                for fid in members.get(x["input"], [x["input"]]):
                    prev = self.rulings.get(fid)
                    if prev is None or prev[3] <= ts:  # the latest sitting's ruling stands
                        self.rulings[fid] = (x.get("outcome") or "", refs, d.get("island") or "", ts,
                                             filed.get(refs[0]) if refs else None)
        for f in glob.glob(os.path.join(r, "platform/probe/*/report.md")):
            run = os.path.basename(os.path.dirname(f))
            ts = stamp_epoch(run)
            if ts is None:
                continue
            try:
                with open(f, encoding="utf-8", errors="replace") as rf:
                    text = rf.read()
            except OSError:
                continue
            m = PROBE_HEAD.search(text)
            reported = "PROBE REPORT" in text
            self.probe_runs.append((ts, run, reported, int(m.group(1)) if m else 0,
                                    int(m.group(2)) if m else 0, int(m.group(3)) if m else 0))

    def refs(self):
        out = set()
        for f in self.findings:
            if f["issue"]:
                out.add(f["issue"])
        for f in self.findings:  # only rulings on a finding: intake rules many other inputs too
            ruling = self.rulings.get(f["id"])
            if ruling:
                out.update(ruling[1][:1])
        return sorted(out)

    def fate(self, f, gh):
        """-> (fate, ref, island)"""
        if f["failed"] and f["verdict"] in ("none", "", None):
            return "session-failed", "", ""
        ruling = self.rulings.get(f["id"])
        ref = f["issue"]
        island = ""
        if ruling:
            outcome, refs, island, _ts, _q = ruling
            if outcome in ("file", "queue", "split", "goal", "requeue") and refs:
                ref = ref or refs[0]
            elif outcome == "close":
                return "closed", refs[0] if refs else "", island
            elif outcome in ("fold", "standing", "unchanged"):
                return "folded", refs[0] if refs else "", island
            elif outcome == "seat":
                return "to-seat", refs[0] if refs else "", island
            elif not ref:
                return "ruled", refs[0] if refs else "", island
        if ref:
            s = gh.get(ref)
            if s is None:
                return ("ruled" if ruling else "issue-open"), ref, island
            if s.get("landed"):
                return "landed", ref, island
            if s.get("state") == "OPEN":
                return "issue-open", ref, island
            if s.get("reason") == "NOT_PLANNED":
                return "rejected", ref, island
            return "issue-closed", ref, island
        if f["lane"] == "now":
            return "no-output", "", island
        if f["verdict"] == "explained":
            return "explained", "", island
        return "unread", "", island

    def render(self, gh, verdicts, now):
        def esc(v):
            return str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")

        def lab(**kw):
            return "{" + ",".join('%s="%s"' % (k, esc(v)) for k, v in kw.items()) + "}"

        fams = {}

        def put(name, labels, value):
            fams.setdefault(name, []).append("%s%s %s" % (name, lab(**labels) if labels else "", value))

        weekly = Counter()
        for f in self.findings:
            if not f["ts"]:
                continue
            fate, ref, island = self.fate(f, gh)
            weekly[(f["lane"], f["verdict"], fate, week_of(f["ts"]))] += 1
            if f["ts"] >= now - INFO_DAYS * 86400:
                url = ""
                if ref:
                    repo, num = ref.split("#")
                    url = "https://github.com/%s/issues/%s" % (repo, num)  # GitHub redirects a PR number
                put("triage_finding_info", {"lane": f["lane"], "id": f["id"], "alertname": f["alertname"],
                                            "verdict": f["verdict"], "fate": fate, "ref": ref or "",
                                            "url": url, "island": island, "session": f["session"]}, f["ts"])
        for (lane, verdict, fate, week), n in weekly.items():
            put("triage_findings", {"lane": lane, "verdict": verdict, "fate": fate, "week": week}, n)
        runs = Counter()
        for ts, ran, cand, expl, groups in self.dig_runs:
            runs[("dig", "session" if ran else "nothing-to-dig", week_of(ts))] += 1
        for f in self.findings:
            if f["lane"] == "now" and f["ts"]:
                runs[("now", "failed" if f["failed"] and f["verdict"] == "none" else "session", week_of(f["ts"]))] += 1
        probe_findings = Counter()
        for ts, run, reported, checks, nfind, fails in self.probe_runs:
            runs[("probe", "report" if reported else "no-report", week_of(ts))] += 1
            probe_findings[week_of(ts)] += nfind
            if ts >= now - 14 * 86400:
                put("triage_probe_report_findings", {"run": run}, nfind)
                put("triage_probe_report_probe_fails", {"run": run}, fails)
        for (lane, result, week), n in runs.items():
            put("triage_runs", {"lane": lane, "result": result, "week": week}, n)
        for week, n in probe_findings.items():
            put("triage_probe_findings", {"week": week}, n)
        judged = Counter()
        for v in verdicts:
            judged[(v.get("lane") or "", v.get("read") or "", v.get("verdict") or "",
                    (v.get("known") or "").split(" ")[0], v.get("shape") or "", v.get("input") or "")] += 1
        for (lane, read, verdict, known, shape, inp), n in judged.items():
            put("triage_judged_findings", {"lane": lane, "read": read, "verdict": verdict,
                                           "known": known, "shape": shape, "input": inp}, n)
        last = {}
        for f in self.findings:
            if f["ts"]:
                last[f["lane"]] = max(last.get(f["lane"], 0), f["ts"])
        for ts, *_rest in self.dig_runs:
            last["dig-run"] = max(last.get("dig-run", 0), ts)
        for ts, _run, reported, *_rest in self.probe_runs:
            last["probe-run"] = max(last.get("probe-run", 0), ts)
            if reported:
                last["probe"] = max(last.get("probe", 0), ts)
        for lane, ts in last.items():
            put("triage_lane_last_record_timestamp_seconds", {"lane": lane}, ts)
        put("triage_outcomes_last_success_timestamp_seconds", {}, int(now))
        out = []
        for name in sorted(fams):
            out.append("# TYPE %s gauge" % name)
            out += sorted(fams[name])
        return out


def read_verdicts(path):
    rows = []
    if not path:
        return rows
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(d, dict):
                        rows.append(d)
    except OSError:
        pass
    return rows


QUERY_ITEM = ('r%d: repository(owner: "%s", name: "%s") { issueOrPullRequest(number: %d) { '
              '... on Issue { state stateReason closedByPullRequestsReferences(first: 5, includeClosedPrs: true) '
              '{ nodes { merged } } } ... on PullRequest { state merged } } }')


def github_states(refs, token):
    """-> {ref: {state, reason, landed}}; a ref GitHub cannot resolve is left out (fate falls back)."""
    out = {}
    for i in range(0, len(refs), 50):
        chunk = refs[i:i + 50]
        parts = []
        for k, ref in enumerate(chunk):
            repo, num = ref.split("#")
            owner, name = repo.split("/")
            parts.append(QUERY_ITEM % (k, owner, name, int(num)))
        body = json.dumps({"query": "query { %s }" % " ".join(parts)}).encode()
        req = urllib.request.Request("https://api.github.com/graphql", data=body, method="POST",
                                     headers={"Authorization": "bearer " + token, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = (json.load(resp).get("data") or {})
        for k, ref in enumerate(chunk):
            node = ((data.get("r%d" % k) or {}).get("issueOrPullRequest")) or None
            if not node:
                continue
            if "merged" in node:
                out[ref] = {"state": node.get("state"), "reason": "", "landed": bool(node.get("merged"))}
            else:
                prs = ((node.get("closedByPullRequestsReferences") or {}).get("nodes")) or []
                out[ref] = {"state": node.get("state"), "reason": node.get("stateReason") or "",
                            "landed": node.get("state") == "CLOSED" and any(p.get("merged") for p in prs)}
    return out


def cmd_aggregate(args):
    h = Harvest(args.root)
    h.read()
    gh = load_json(args.github) if args.github else {}
    now = iso_epoch(args.now) if args.now else int(time.time())
    print("\n".join(h.render(gh or {}, read_verdicts(args.verdicts), now)))
    return 0


def cmd_refs(args):
    h = Harvest(args.root)
    h.read()
    print("\n".join(h.refs()))
    return 0


def cmd_publish(args):
    env_in = os.environ
    try:
        endpoint = env_in["AGENT_TS_ENDPOINT"]
        bucket = env_in["AGENT_TS_BUCKET"]
        rid = env_in["AGENT_TS_READER_ID"]
        rsecret = env_in["AGENT_TS_READER_SECRET"]
        gateway = env_in["PUSHGATEWAY"].rstrip("/")
        token = env_in["GH_TOKEN"]
    except KeyError as e:
        print("triage-outcomes: missing environment variable %s" % e.args[0], file=sys.stderr)
        return 1
    env = dict(env_in, AWS_ACCESS_KEY_ID=rid, AWS_SECRET_ACCESS_KEY=rsecret, AWS_REGION="garage")
    root = tempfile.mkdtemp(prefix="triage-outcomes-")
    base = ["s5cmd", "--endpoint-url", endpoint]
    for pat in ("homelab/alert-*/responder-*/finding.json", "homelab/alert-*/responder-*/triage.log",
                "homelab/dig-*/dig-*/digest.json", "homelab/dig-*/dig-*/finding-*.json",
                "homelab/intake-*/intake-*/receipt.json", "homelab/intake-*/intake-*/inputs.json",
                "platform/probe/*/report.md"):
        # s5cmd keeps the key path below the pattern's last literal directory, so land it there
        dest = os.path.join(root, pat[: pat.index("*")].rsplit("/", 1)[0])
        os.makedirs(dest, exist_ok=True)
        rc = subprocess.run(base + ["cp", "s3://%s/%s" % (bucket, pat), dest + "/"], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        if rc != 0:
            # s5cmd exits non-zero on a pattern that matches nothing, as well as on a failure
            print("triage-outcomes: no object (or a failed copy) for %s" % pat, file=sys.stderr)
    # The session uuid is only a NAME: list the transcripts, never download them (an empty placeholder
    # file per name is all session_of() reads).
    for pat in ("homelab/alert-*/responder-*/*.jsonl", "homelab/dig-*/dig-*/*.jsonl"):
        ls = subprocess.run(base + ["ls", "s3://%s/%s" % (bucket, pat)], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")
        literal = pat[: pat.index("*")].rsplit("/", 1)[0]  # s5cmd prints keys relative to this
        for line in ls.stdout.splitlines():
            cols = line.split(None, 3)
            if len(cols) == 4 and cols[3].count("/") == 2 and cols[3].endswith(".jsonl"):
                dest = os.path.join(root, literal, cols[3])
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                open(dest, "a").close()
    h = Harvest(root)
    h.read()
    if not h.findings and not h.probe_runs:
        print("triage-outcomes: the bucket read returned nothing — refusing to publish an empty join", file=sys.stderr)
        return 1
    try:
        gh = github_states(h.refs(), token)
    except (urllib.error.URLError, OSError, ValueError) as e:
        print("triage-outcomes: GitHub read failed (%s) — publishing without issue fates" % e, file=sys.stderr)
        gh = {}
    lines = h.render(gh, read_verdicts(args.verdicts), int(time.time()))
    body = "\n".join(lines) + "\n"
    req = urllib.request.Request(gateway + "/metrics/job/triage_outcomes", data=body.encode("utf-8"),
                                 method="PUT", headers={"Content-Type": "text/plain; version=0.0.4"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            ok = 200 <= resp.status < 300
    except urllib.error.HTTPError:
        ok = False
    except (urllib.error.URLError, OSError):
        print("triage-outcomes: the Pushgateway is unreachable", file=sys.stderr)
        return 1
    if not ok:
        print("triage-outcomes: the Pushgateway refused the push", file=sys.stderr)
        return 1
    print("triage-outcomes: pushed %d series — %d findings, %d rulings, %d refs (%d resolved), %d probe runs"
          % (sum(1 for ln in lines if not ln.startswith("#")), len(h.findings), len(h.rulings),
             len(h.refs()), len(gh), len(h.probe_runs)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("aggregate")
    a.add_argument("--root", required=True)
    a.add_argument("--github")
    a.add_argument("--verdicts")
    a.add_argument("--now")
    a.set_defaults(fn=cmd_aggregate)
    r = sub.add_parser("refs")
    r.add_argument("--root", required=True)
    r.set_defaults(fn=cmd_refs)
    p = sub.add_parser("publish")
    p.add_argument("--verdicts", default="docs/spikes/finding-verdicts.jsonl")
    p.set_defaults(fn=cmd_publish)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
