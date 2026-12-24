"""Command-line shim from the `gateway-outcome` replay family's bash bridge to `outcome_report.OutcomeReport`.

Reads the launcher state the bridge holds (`TASK`, `STRIKE_APPLIES`, `STRIKE_LINE`, `KEY_RETRY_LINE`, `ERR_CLASS`,
`STRIKE_BY_POD`, `STATS`, `WORK_BRANCH`, `POD_PHASE`, the attempt and its cap, the session). It translates:

- the old variables into the class component's answer: a class in `ERR_CLASS` with a strike line is that class as a
  strike, a key-retry line a key retry, a row that carries `STATS` goes through `outcome_class.classify`, a tasked ride
  with none of them did not strike (no class); an untasked ride with no stats line is classified from its pod alone;
- the transport onto the bridge's own `curl` (the POST) and `gw_release` (the DELETE), exported shell functions;
- the answer into `<out>`: `GW_STRUCK`, `GW_AGAIN` (the attempt to run at), `GW_RELEASED` — sourced by adapter.sh —
  and its lines on stdout.
It makes no choice a row of the page makes.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys

from launch.gateway_admit import Admission, Reply, Request, TransportError
from launch.outcome_class import KEY_RETRY, NONE, STRIKE, Outcome, Pod, classify
from launch.outcome_report import OutcomeReport, Ride
from launch.pod_gate import Kubectl

ENV = os.environ.get


def outcome() -> Outcome:
    stats, err = ENV("STATS", ""), ENV("ERR_CLASS", "")
    phase = ENV("POD_PHASE", "Failed")
    if stats:
        return classify("AGENT_RUN_STATS " + stats, ENV("HARNESS", ""), Pod(phase))
    if ENV("STRIKE_LINE"):
        return Outcome(True, err, STRIKE)
    if ENV("KEY_RETRY_LINE"):
        return Outcome(True, err, KEY_RETRY)
    if ENV("STRIKE_APPLIES"):
        return Outcome(True, NONE, NONE)
    return classify("", ENV("HARNESS", ""), Pod(phase))


def transport(req: Request) -> Reply:
    url = ENV("GW_URL", "") + req.path
    if req.method == "DELETE":
        run = subprocess.run(["bash", "-c", 'gw_release', "gw_release"], capture_output=True, text=True, check=False)
        if run.returncode != 0:
            raise TransportError("gw_release failed")
        return Reply(200, None)
    args = ["-fsS", "--max-time", "10", "-X", "POST", "-H", "Content-Type: application/json"]
    args += ["-d", json.dumps(req.body, separators=(",", ":"), ensure_ascii=False), url]
    run = subprocess.run(["bash", "-c", 'curl "$@"', "curl", *args], capture_output=True, text=True, check=False)
    if run.returncode != 0:
        raise TransportError(f"curl exit {run.returncode}")
    return Reply(200, json.loads(run.stdout))


def main() -> int:
    sid = ENV("GW_SESSION_ID", "")
    admission = Admission(0, {"GW_SESSION_ID": sid, "GW_RAIL": ENV("MODEL_RAIL", "")})
    task = ENV("TASK", "")
    canary = bool(ENV("AGENT_GATEWAY_CANARY")) or task.startswith("canary-")  # an entry canary: page §An untasked ride
    ride = Ride(task, canary, int(ENV("AGENT_GATEWAY_ATTEMPT") or 1),
                int(ENV("AGENT_GATEWAY_AUTO_ATTEMPTS") or 2), bool(ENV("WORK_BRANCH")))
    bind = f"{ENV('NS')}/agentstack-worker/{ENV('POD')}"
    token = lambda: "fake-caller-token-projected"  # noqa: E731
    answer = OutcomeReport(transport, token, lambda _argv, _stdin: Kubectl(0, ENV("POD_PHASE") + "\n")).report(
        outcome(), ride, admission, ENV("GW_URL", ""), bind)
    for line in answer.lines:
        print(line)
    lines = [f"GW_STRUCK={shlex.quote(answer.struck)}"]
    if answer.again is not None:
        lines.append(f"GW_AGAIN={answer.again}")
    if any(s.method == "DELETE" for s in answer.sent):
        lines.append("GW_RELEASED=''")
    with open(sys.argv[1], "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
