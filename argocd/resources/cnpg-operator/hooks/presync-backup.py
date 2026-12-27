#!/usr/bin/env python3
"""PreSync hook of the cnpg-operator Application: a restore point before the operator changes.

An operator upgrade rolls every CNPG Cluster (the new instance manager), so each sync of the
operator's Application first runs the platform's own backup job — a Job from cronjob/pg-backup
(ADR-147), the code path `devbox run pg-backup-now` uses — and waits for it. The backup logic
stays in ../../pg-backup/pg-backup.py; this file only starts that job and reads its result.

Exit 0: the job succeeded, OR no backup can be taken and blocking would only make things worse:
  - cronjob/pg-backup does not exist (a cluster being built from git: the operator's first sync
    comes before the backup machinery, and there is no database yet);
  - the operator Deployment has no available replica. A Backup needs a working operator (its
    admission webhook is failurePolicy Fail, and nothing else reconciles a Backup), so a hook
    that insisted would block the very sync that repairs or reverts a broken operator.
Exit 1: the job failed or did not finish in DEADLINE_S; the sync fails and the operator is not
changed. That also holds when ONE Cluster's backup fails for its own reasons: the way past it is
a selective sync, which runs no hooks (docs/postgres.md §Backups).

Which syncs run it: a sync to a new revision (a merge) and a manual full sync. Argo CD's
self-heal of drift is a selective sync and runs no hooks.

`--self-test` checks the Job built from a sample CronJob and every exit path of main() against
a stubbed API; no real API is called.
"""
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request

NS = os.environ.get("NS", "cnpg-system")
CRONJOB = os.environ.get("CRONJOB", "pg-backup")
OPERATOR = os.environ.get("OPERATOR", "cnpg-operator-cloudnative-pg")
DEADLINE_S = int(os.environ.get("DEADLINE_S", "1800"))
POLL_S = int(os.environ.get("POLL_S", "5"))
SA = "/var/run/secrets/kubernetes.io/serviceaccount"
API = "https://kubernetes.default.svc"


def log(msg):
    print(f"presync-backup: {time.strftime('%H:%M:%S', time.gmtime())} {msg}", flush=True)


def build_job(cronjob, stamp):
    """The Job `pg-backup.sh now` builds, with TRIGGER=presync (the Backup objects' label)."""
    spec = json.loads(json.dumps(cronjob["spec"]["jobTemplate"]["spec"]))
    containers = spec["template"]["spec"]["containers"]
    env = [e for e in containers[0].get("env", []) if e.get("name") != "TRIGGER"]
    containers[0]["env"] = env + [{"name": "TRIGGER", "value": "presync"}]
    spec["ttlSecondsAfterFinished"] = 7 * 86400
    return {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {
            "name": f"{cronjob['metadata']['name']}-presync-{stamp}",
            "namespace": cronjob["metadata"]["namespace"],
            "labels": {"homelab.io/pg-backup": "presync"},
        },
        "spec": spec,
    }


def verdict(job):
    """'ok' | 'failed' | None (still running), from a Job's status."""
    for c in job.get("status", {}).get("conditions", []) or []:
        if c.get("status") == "True" and c.get("type") in ("Complete", "SuccessCriteriaMet"):
            return "ok"
        if c.get("status") == "True" and c.get("type") in ("Failed", "FailureTarget"):
            return "failed"
    return None


def api(method, path, body=None):
    ctx = ssl.create_default_context(cafile=f"{SA}/ca.crt")
    token = open(f"{SA}/token").read().strip()
    data = json.dumps(body).encode() if body is not None else None
    last = None
    for attempt in range(1, 6):
        req = urllib.request.Request(API + path, method=method, data=data)
        req.add_header("Authorization", f"Bearer {token}")
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=30) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 409 and method == "POST" and attempt > 1:
                return 201, body  # the earlier attempt landed
            if e.code != 429 and e.code < 500:
                return e.code, None
            last = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = str(getattr(e, "reason", e))
        log(f"{method} {path}: {last} — retry {attempt}/5")
        time.sleep(2 ** (attempt - 1))
    raise SystemExit(f"presync-backup: {method} {path} kept failing ({last})")


def main(api=None, sleep=time.sleep, clock=time.time):
    api = api or globals()["api"]
    base = f"/apis/batch/v1/namespaces/{NS}"
    code, cj = api("GET", f"{base}/cronjobs/{CRONJOB}")
    if code == 404:
        log(f"cronjob/{CRONJOB} does not exist in {NS} — no backup machinery yet, nothing to back up; continuing")
        return 0
    if code != 200:
        log(f"cannot read cronjob/{CRONJOB}: HTTP {code} — refusing to let the operator change without a restore point")
        return 1
    code, dep = api("GET", f"/apis/apps/v1/namespaces/{NS}/deployments/{OPERATOR}")
    if code == 404 or (code == 200 and not (dep.get("status", {}).get("availableReplicas") or 0)):
        log(f"WARNING: deployment/{OPERATOR} has no available replica (HTTP {code}) — no Backup can be "
            "taken without a working operator. CONTINUING WITHOUT A FRESH BACKUP so this sync can repair "
            "or revert it; the last restore point is the daily base backup plus the archived WAL")
        return 0
    job = build_job(cj, time.strftime("%Y%m%d%H%M%S", time.gmtime()))
    name = job["metadata"]["name"]
    code, _ = api("POST", f"{base}/jobs", job)
    if code not in (200, 201):
        log(f"cannot create job/{name}: HTTP {code}")
        return 1
    log(f"job {NS}/{name} started — waiting up to {DEADLINE_S}s")
    end = clock() + DEADLINE_S
    while clock() < end:
        sleep(POLL_S)
        code, cur = api("GET", f"{base}/jobs/{name}")
        if code != 200:
            log(f"cannot read job/{name}: HTTP {code}")
            return 1
        v = verdict(cur)
        if v == "ok":
            log(f"job {name} succeeded — every covered Cluster has a fresh base backup")
            return 0
        if v == "failed":
            log(f"job {name} FAILED — a backup failed or a Cluster is uncovered: kubectl -n {NS} logs job/{name}")
            return 1
    log(f"job {name} did not finish in {DEADLINE_S}s")
    return 1


def self_test():
    cj = {"metadata": {"name": "pg-backup", "namespace": "cnpg-system"},
          "spec": {"jobTemplate": {"spec": {"backoffLimit": 0, "template": {"spec": {"containers": [
              {"name": "pg-backup", "env": [{"name": "TRIGGER", "value": "scheduled"}, {"name": "KEEP_DAYS", "value": "14"}]}]}}}}}}
    j = build_job(cj, "20270103000000")
    env = j["spec"]["template"]["spec"]["containers"][0]["env"]
    checks = [
        (j["metadata"]["name"] == "pg-backup-presync-20270103000000", "name"),
        (j["metadata"]["namespace"] == "cnpg-system", "namespace"),
        ([e["value"] for e in env if e["name"] == "TRIGGER"] == ["presync"], "one TRIGGER, presync"),
        ({"name": "KEEP_DAYS", "value": "14"} in env, "other env kept"),
        (j["spec"]["backoffLimit"] == 0, "job spec kept"),
        (cj["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["env"][0]["value"] == "scheduled", "source not mutated"),
        (verdict({"status": {"conditions": [{"type": "Complete", "status": "True"}]}}) == "ok", "verdict ok"),
        (verdict({"status": {"conditions": [{"type": "Failed", "status": "True"}]}}) == "failed", "verdict failed"),
        (verdict({"status": {"conditions": [{"type": "Failed", "status": "False"}]}}) is None, "a False condition is not a verdict"),
        (verdict({"status": {"active": 1}}) is None, "verdict running"),
        (verdict({}) is None, "verdict no status"),
    ]
    cj_ok = (200, cj)
    up = (200, {"status": {"availableReplicas": 2}})
    done = (200, {"status": {"conditions": [{"type": "Complete", "status": "True"}]}})
    failed = (200, {"status": {"conditions": [{"type": "Failed", "status": "True"}]}})
    running = (200, {"status": {"active": 1}})

    def run(answers):
        """main() against a scripted API: answers = [(method, path-part, reply)…] in call order."""
        calls, tick = [], [0]

        def fake(method, path, body=None):
            calls.append((method, path))
            m, part, reply = answers[min(len(calls), len(answers)) - 1]
            assert m == method and part in path, (calls, m, part)
            return reply

        def fake_clock():
            tick[0] += POLL_S
            return tick[0]
        return main(fake, lambda s: None, fake_clock), [m for m, _ in calls]

    paths = [
        ("no cronjob (cluster being built) → 0, nothing created",
         [("GET", "cronjobs", (404, None))], 0, ["GET"]),
        ("cronjob unreadable (403) → 1",
         [("GET", "cronjobs", (403, None))], 1, ["GET"]),
        ("cronjob unreadable (500 given up) → 1",
         [("GET", "cronjobs", (500, None))], 1, ["GET"]),
        ("operator has no available replica → 0, nothing created",
         [("GET", "cronjobs", cj_ok), ("GET", "deployments", (200, {"status": {}}))], 0, ["GET", "GET"]),
        ("operator Deployment missing → 0, nothing created",
         [("GET", "cronjobs", cj_ok), ("GET", "deployments", (404, None))], 0, ["GET", "GET"]),
        ("operator unreadable (403) → the backup still runs and decides",
         [("GET", "cronjobs", cj_ok), ("GET", "deployments", (403, None)), ("POST", "jobs", (201, {})),
          ("GET", "jobs/", done)], 0, ["GET", "GET", "POST", "GET"]),
        ("job cannot be created → 1",
         [("GET", "cronjobs", cj_ok), ("GET", "deployments", up), ("POST", "jobs", (403, None))], 1, ["GET", "GET", "POST"]),
        ("job succeeds after a running poll → 0",
         [("GET", "cronjobs", cj_ok), ("GET", "deployments", up), ("POST", "jobs", (201, {})),
          ("GET", "jobs/", running), ("GET", "jobs/", done)], 0, ["GET", "GET", "POST", "GET", "GET"]),
        ("job fails → 1",
         [("GET", "cronjobs", cj_ok), ("GET", "deployments", up), ("POST", "jobs", (201, {})),
          ("GET", "jobs/", failed)], 1, ["GET", "GET", "POST", "GET"]),
        ("job unreadable while waiting → 1",
         [("GET", "cronjobs", cj_ok), ("GET", "deployments", up), ("POST", "jobs", (201, {})),
          ("GET", "jobs/", (403, None))], 1, ["GET", "GET", "POST", "GET"]),
    ]
    for label, answers, want_rc, want_calls in paths:
        rc, calls = run(answers)
        checks.append((rc == want_rc and calls == want_calls, f"main: {label} (rc {rc}, calls {calls})"))
    rc, calls = run([("GET", "cronjobs", cj_ok), ("GET", "deployments", up), ("POST", "jobs", (201, {})),
                     ("GET", "jobs/", running)])
    checks.append((rc == 1 and calls.count("GET") == 2 + DEADLINE_S // POLL_S - 1,
                   f"main: never finishes → 1 at the deadline (rc {rc}, {calls.count('GET')} GETs)"))
    bad = [n for ok, n in checks if not ok]
    print(f"presync-backup self-test: {len(checks) - len(bad)}/{len(checks)}" + (f" — FAILED: {bad}" if bad else " passed"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else main())
