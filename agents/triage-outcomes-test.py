#!/usr/bin/env python3
"""triage-outcomes-test — self-test of agents/triage_outcomes.py: one fixture bucket, every fate."""
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "triage_outcomes.py")
FAILS = []
H = "teststuffstash/homelab#"


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print("FAIL: " + what)


def put(root, rel, data):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data))


def responder(root, fp, ts, verdict, issue="", log="**Verified**\nthe session wrote this\n"):
    d = "homelab/alert-%s/responder-r1-%s" % (fp, ts)
    put(root, d + "/finding.json", {"schema": "responder-finding/v1", "alertname": "KubePodNotReady",
                                    "fingerprint": fp, "verdict": verdict, "issue": issue,
                                    "ts": "%s-%s-%sT%s:%s:%sZ" % (ts[:4], ts[4:6], ts[6:8], ts[9:11], ts[11:13], ts[13:15])})
    put(root, d + "/triage.log", log)
    put(root, d + "/0f%s-uuid.jsonl" % fp, "")
    return "alert-%s/responder-r1-%s" % (fp, ts)


def dig(root, day, ts, n, verdict, pr=""):
    d = "homelab/dig-%s/dig-r1-%s" % (day, ts)
    put(root, d + "/digest.json", {"counts": {"candidates": 5, "explained": 3}, "groups": [1, 2]})
    put(root, d + "/finding-%d.json" % n, {"schema": "dig-finding/v1", "verdict": verdict, "pr": pr,
                                           "ts": day + "T03:31:00Z",
                                           "members": [{"alertname": "GoCatalogStale", "subject": "alert:x"}]})
    return "dig-%s/dig-r1-%s/finding-%d" % (day, ts, n)


def sitting(root, ts, ruled, inputs=None):
    d = "homelab/intake-gateway-%s/intake-r1-%s" % (ts[:8], ts)
    put(root, d + "/receipt.json", {"schema": "island-intake-receipt/v1", "island": "gateway",
                                    "ts": "%s-%s-%sT09:00:00Z" % (ts[:4], ts[4:6], ts[6:8]), "ruled": ruled})
    put(root, d + "/inputs.json", {"inputs": inputs or []})


with tempfile.TemporaryDirectory() as root:
    r_none = responder(root, "a1", "20261201T010000Z", "none")
    r_fail = responder(root, "a2", "20261201T020000Z", "none",
                       log="Not logged in\nWARN: triage session failed for X (a2) — alert still routes to HA\n")
    r_issue = responder(root, "a3", "20261201T030000Z", "report-only", "https://github.com/%s" % "teststuffstash/homelab/issues/10")
    r_grp = responder(root, "a4", "20261202T030000Z", "none")
    d_expl = dig(root, "2026-12-01", "20261201T033000Z", 1, "explained")
    d_unread = dig(root, "2026-12-01", "20261201T033000Z", 2, "cause-found")
    d_land = dig(root, "2026-12-02", "20261202T033000Z", 1, "cause-found")
    d_open = dig(root, "2026-12-02", "20261202T033000Z", 2, "unexplained")
    d_rej = dig(root, "2026-12-03", "20261203T033000Z", 1, "cause-found")
    d_close = dig(root, "2026-12-03", "20261203T033000Z", 2, "cause-found")
    d_fold = dig(root, "2026-12-04", "20261204T033000Z", 1, "cause-found")
    d_seat = dig(root, "2026-12-04", "20261204T033000Z", 2, "cause-found")
    d_later = dig(root, "2026-12-05", "20261205T033000Z", 1, "cause-found")
    d_old = dig(root, "2026-09-01", "20260901T033000Z", 1, "cause-found")
    sitting(root, "20261205T080000Z", [
        {"input": d_land, "outcome": "file", "refs": [H + "11", H + "99"]},
        {"input": d_open, "outcome": "queue", "refs": [H + "12"]},
        {"input": d_rej, "outcome": "file", "refs": [H + "13"]},
        {"input": d_close, "outcome": "close", "refs": [H + "14"]},
        {"input": d_fold, "outcome": "fold", "refs": [H + "15"]},
        {"input": d_seat, "outcome": "seat", "refs": [H + "16"]},
        {"input": d_later, "outcome": "seat", "refs": []},
        {"input": "responder/KubePodNotReady/homelab", "outcome": "forward", "refs": ["island:agent-loop"]},
        {"input": "text:operator/1", "outcome": "file", "refs": [H + "77"]},
    ], inputs=[{"id": "responder/KubePodNotReady/homelab", "kind": "responder", "members": [{"finding": r_grp}]}])
    # a LATER sitting re-rules one finding: the latest ruling stands
    sitting(root, "20261206T080000Z", [{"input": d_later, "outcome": "file", "refs": [H + "17"]}])
    put(root, "platform/probe/20261204T004100Z/report.md",
        "noise\nPROBE REPORT — platform — x\nchecks: 6 run, 3 findings, 1 probe-fail\n")
    put(root, "platform/probe/20261204T064100Z/report.md", "Error: Reached max turns (30)\n")
    gh = {H + "10": {"state": "CLOSED", "reason": "COMPLETED", "landed": False},
          H + "11": {"state": "CLOSED", "reason": "COMPLETED", "landed": True},
          H + "12": {"state": "OPEN", "reason": "", "landed": False},
          H + "13": {"state": "CLOSED", "reason": "NOT_PLANNED", "landed": False},
          H + "17": {"state": "MERGED", "reason": "", "landed": True}}
    put(root, "gh.json", gh)
    put(root, "verdicts.jsonl", "\n".join(json.dumps(v) for v in [
        {"lane": "probe", "read": "Read 0", "verdict": "REAL", "known": "NEW", "shape": "BUG", "input": "CAUSE"},
        {"lane": "probe", "read": "Read 0", "verdict": "REAL", "known": "TRACKED FU-1", "shape": "", "input": ""},
        {"lane": "probe", "read": "Read 0", "verdict": "FALSE"}]) + "\nnot json\n")

    refs = subprocess.run([sys.executable, TOOL, "refs", "--root", root], capture_output=True, text=True)
    check(refs.returncode == 0, "refs exits 0")
    check(H + "77" not in refs.stdout, "refs: a ruling on a non-finding input is not read from GitHub")
    check(H + "99" not in refs.stdout, "refs: only a ruling's FIRST ref is followed")
    check(H + "17" in refs.stdout and H + "10" in refs.stdout, "refs: the latest ruling's ref + the responder's issue")

    out = subprocess.run([sys.executable, TOOL, "aggregate", "--root", root, "--github", os.path.join(root, "gh.json"),
                          "--verdicts", os.path.join(root, "verdicts.jsonl"), "--now", "2026-12-10T00:00:00Z"],
                         capture_output=True, text=True)
    check(out.returncode == 0, "aggregate exits 0 (stderr: %s)" % out.stderr.strip())
    text = out.stdout
    fates = {}
    for line in text.splitlines():
        if line.startswith("triage_finding_info{"):
            lab = dict(re.findall(r'(\w+)="([^"]*)"', line))
            fates[lab["id"]] = (lab["fate"], lab["ref"])
    want = {r_none: "no-output", r_fail: "session-failed", r_issue: "issue-closed", r_grp: "ruled",
            d_expl: "explained", d_unread: "unread", d_land: "landed", d_open: "issue-open", d_rej: "rejected",
            d_close: "closed", d_fold: "folded", d_seat: "to-seat", d_later: "landed"}
    for fid, fate in want.items():
        check(fates.get(fid, ("<absent>",))[0] == fate, "fate of %s = %s (got %s)" % (fid, fate, fates.get(fid)))
    check(fates.get(d_land, ("", ""))[1] == H + "11", "landed carries the filed issue as ref")
    check(d_old not in fates, "a finding older than the info window has no per-finding row")
    check('triage_findings{lane="dig",verdict="cause-found",fate="unread",week="2026-08-31"} 1' in text,
          "the old finding still counts in its week (history past retention)")
    check('triage_findings{lane="dig",verdict="cause-found",fate="unread",week="2026-11-30"} 1' in text,
          "weekly family: week = the Monday")
    check('triage_runs{lane="probe",result="report",week="2026-11-30"} 1' in text, "probe: a report run")
    check('triage_runs{lane="probe",result="no-report",week="2026-11-30"} 1' in text, "probe: a max-turns death")
    check('triage_probe_report_findings{run="20261204T004100Z"} 3' in text, "probe: findings parsed from the header")
    check('triage_runs{lane="now",result="failed",week="2026-11-30"} 1' in text, "now: the failed session counted")
    check('triage_runs{lane="dig",result="session",week="2026-11-30"}' in text, "dig: runs counted")
    check('triage_judged_findings{lane="probe",read="Read 0",verdict="REAL",known="TRACKED",shape="",input=""} 1' in text,
          "judged: known keeps its first word")
    check('verdict="FALSE"' in text, "judged: a row missing fields still counts")
    check("triage_outcomes_last_success_timestamp_seconds 1796860800" in text, "freshness gauge = --now")
    check('triage_lane_last_record_timestamp_seconds{lane="probe"} %d' % 1796344860 in text,
          "probe: the last REPORT run, not the max-turns death after it")
    check('url="https://github.com/teststuffstash/homelab/issues/11"' in text, "info rows carry a link")
    check(re.search(r'id="%s"[^}]*session="0fa3-uuid"' % re.escape(r_issue), text) is not None,
          "a responder row carries its transcript's session uuid (the .jsonl name)")
    check(re.search(r'id="%s"[^}]*session=""' % re.escape(d_land), text) is not None,
          "a run with no transcript carries an empty session")
    check(len([ln for ln in text.splitlines() if ln.startswith("# TYPE")]) == len(set(
        ln for ln in text.splitlines() if ln.startswith("# TYPE"))), "each family declared once")

    empty = tempfile.mkdtemp()
    out2 = subprocess.run([sys.executable, TOOL, "aggregate", "--root", empty], capture_output=True, text=True)
    check(out2.returncode == 0 and "triage_outcomes_last_success_timestamp_seconds" in out2.stdout,
          "an empty root renders only the freshness gauge (publish refuses that case)")

print("triage-outcomes-test: %s" % ("FAIL (%d)" % len(FAILS) if FAILS else "ok"))
sys.exit(1 if FAILS else 0)
