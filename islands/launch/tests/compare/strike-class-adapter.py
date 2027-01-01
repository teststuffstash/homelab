"""Command-line shim from the `strike-quota-classifier` replay family to `outcome_class.classify`.

Reads the clause's variables from the environment: `RUNLOG` (the run log's path), `STATS` (the stats line's JSON,
empty = none), `HARNESS`, `PR_URL`, and the row's world (`REPLAY_WORLD`). It translates:

- the row's stats line is appended to the log as an `AGENT_RUN_STATS` line, with the row's PR written into it as
  `pr_url` (the one source of "has a PR"); a row with no stats line passes no PR;
- the pod answer is the row's `kubectl/get-pod-test-pod-xyz.txt`, `<pod reason>/<agent terminated reason>/<agent
  exit>/<dind exit>/<runtime class>` (fields left off the end are empty; no `/`: a pod reason alone); a ride with no
  stats line has ended with that answer (phase `Failed`).

Prints `<kind>|<class>` — what the old stream's `AGENT_STRIKE:` / `KEY-RETRY:` / `no strike emitted` line is
reduced to by the comparison. It makes no choice a row of the page makes.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from launch.outcome_class import Pod, classify


def main() -> int:
    runlog = Path(os.environ["RUNLOG"])  # a row that records no log has no file: an empty log
    log = runlog.read_text(encoding="utf-8", errors="replace") if runlog.exists() else ""
    stats = os.environ.get("STATS", "")
    pod = Pod("Running")
    if stats:
        fields = json.loads(stats)
        if os.environ.get("PR_URL"):
            fields["pr_url"] = os.environ["PR_URL"]
        log += "\nAGENT_RUN_STATS " + json.dumps(fields) + "\n"
    else:
        answer = Path(os.environ["REPLAY_WORLD"], "kubectl", "get-pod-test-pod-xyz.txt")
        reasons = answer.read_text(encoding="utf-8").strip() if answer.exists() else ""
        reason, agent, agent_exit, dind_exit, runtime = (reasons.split("/") + [""] * 5)[:5]
        pod = Pod("Failed", reason, agent, agent_exit, dind_exit, runtime)
    out = classify(log, os.environ.get("HARNESS", ""), pod)
    print(f"{out.kind}|{out.cls}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
