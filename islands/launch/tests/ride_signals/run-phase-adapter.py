"""Command-line shim from the `run-phase-metric` replay clause to `RunPhase.close`.

  <out> <phase> <now> <mark> <repo> <task> <round> <pushgateway> <closed> <warned>

`<closed>` is the closes so far, `phase seconds` pairs joined by `;` (the state this adapter hands back to the
clause in `RUN_PHASE_FAMILY`); `<out>` receives `RUN_PHASE_FAMILY`, `RUN_PHASE_MARK` and `RUN_PHASE_WARNED` as shell
assignments. The pushgateway is `RUN_PHASE_PGW` as the bridge leaves it (empty = off). The transport stands where
the bridge's `curl` stands: it appends the call and the body to `$REPLAY_ACTIONS` as the harness records them, and
fails with `$CURL_RC` when that is set and not 0. A line is printed on stderr.
It translates: it holds the text of no line and makes no choice a row of the page makes.
"""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path

from launch.run_phase import Push, RunPhase


def send(push: Push) -> None:
    with open(os.environ["REPLAY_ACTIONS"], "a", encoding="utf-8") as out:
        out.write(f"CALL curl -fsS --max-time {push.timeout} --data-binary @- {push.url}\n")
        for line in push.body.splitlines():
            out.write(f"STDIN {line}\n")
    if os.environ.get("CURL_RC", "0") != "0":
        raise OSError("refused")


def main(argv: list[str]) -> int:
    out, phase, now, mark, repo, task, rnd, pgw, closed, warned = argv
    pairs = [(p, int(s)) for p, s in (item.split(" ") for item in closed.split(";") if item)]
    run = RunPhase(
        now=lambda: int(now), send=send, say=lambda ln: print(ln, file=sys.stderr),
        repo=repo, task=task, round=rnd, pushgateway=pgw, start=int(mark), closed=pairs, warned=bool(warned),
    )
    run.close(phase)
    state = {
        "RUN_PHASE_FAMILY": ";".join(f"{p} {s}" for p, s in run.closed),
        "RUN_PHASE_MARK": str(run.mark),
        "RUN_PHASE_WARNED": "1" if run.warned else "",
    }
    Path(out).write_text("".join(f"{k}={shlex.quote(v)}\n" for k, v in state.items()), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
