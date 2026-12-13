"""The old member, run read-only: the guard-expression parser and the replay family row."""

import hashlib
import json
import os
import shlex
import subprocess
import textwrap

from conftest import REPO, family_rows


def old_verdict(body: str) -> int:
    """Exit code of the old parser on a response body."""
    return subprocess.run(["python3", "agents/retro_guard_expr.py"], cwd=REPO, input=body, capture_output=True, text=True, check=False).returncode


def old_family_row(row_id: str) -> str:
    """`green` / `red` / `missing` for the replay family's row `retro-quiet-guard/<row_id>`."""
    rows = family_rows("retro-quiet-guard")
    key = f"retro-quiet-guard/{row_id}"
    return "missing" if key not in rows else ("green" if rows[key] else "red")


OLD_FLOOR = REPO / "agents" / "retro-report-floor.sh"


def run_old(src, out, kind):
    """The old report floor, read-only: (rc, stderr reason line, extracted bytes or None)."""
    p = subprocess.run(["bash", str(OLD_FLOOR), str(src), str(out), kind], capture_output=True, text=True, check=False)
    return p.returncode, p.stderr.strip(), (out.read_bytes() if p.returncode == 0 else None)


def old_floor_outcome(tmp_path, text, kind):
    """`reason line` or `report sha256:<hex>` — the old member's outcome on `text`."""
    src = tmp_path / "in.txt"
    src.write_bytes(text.encode())
    rc, reason, body = run_old(src, tmp_path / "out.md", kind)
    return reason if rc != 0 else "report sha256:" + hashlib.sha256(body).hexdigest()


OLD_ARGO = REPO / "agents" / "coordinator" / "retro-argo.yaml"


def old_cell_selfcheck(tmp_path, cell, text):
    """The old `retro-cell` self-check block, run read-only: `Succeeded`, or `Failed: <floor check reason>`."""
    lines = OLD_ARGO.read_text().splitlines()
    (b,) = [i for i, ln in enumerate(lines) if ln.strip() == "# >>>REPLAY:retro-cell-marker-selfcheck>>>"]
    (e,) = [i for i, ln in enumerate(lines) if ln.strip() == "# <<<REPLAY:retro-cell-marker-selfcheck<<<"]
    block = textwrap.dedent("\n".join(lines[b + 1 : e]) + "\n")
    log = tmp_path / "ride.log"
    log.write_bytes(text.encode())
    script = f"set -eo pipefail\nRIDE_LOG={shlex.quote(str(log))}\nCELL={shlex.quote(cell)}\n{block}"
    p = subprocess.run(["bash", "-c", script], cwd=REPO, capture_output=True, text=True, check=False)
    if p.returncode == 0:
        return "Succeeded"
    (line,) = [ln for ln in p.stderr.splitlines() if "floor check: " in ln]
    return "Failed: " + line.split("floor check: ", 1)[1]


OLD_SESSION = REPO / "agents" / "retro-session.sh"


def old_run_id_lines(tmp_path, bundle_run_id, counted_run_id, series, review):
    """The old launcher's task-key line and `retro-window-run-id` clause, run read-only:
    `<RUN_ID> <task key>`, or `refused rc <n>`. A None `bundle_run_id` = no LEDGER; `series` None = the stack's own."""
    lines = OLD_SESSION.read_text().splitlines()
    (b,) = [i for i, ln in enumerate(lines) if ln.startswith("TASK_KEY=")]
    (e,) = [i for i, ln in enumerate(lines) if ln.strip() == "# <<<REPLAY:retro-window-run-id<<<"]
    text = "\n".join(lines[b : e + 1]) + '\nprintf "%s %s" "$RUN_ID" "${TASK_KEY}${REVIEW:+-xrev}"\n'
    env = {"PATH": os.environ["PATH"], "RUN_ID": counted_run_id, "SERIES": series or "platform", "SERIES_BRIEF": "1" if series else "", "REVIEW": "x.md" if review else ""}
    if bundle_run_id is not None:
        ledger = tmp_path / "ledger.json"
        ledger.write_text(json.dumps({"run_id": bundle_run_id} if bundle_run_id != "{}" else {}))
        env["LEDGER"] = str(ledger)
    p = subprocess.run(["bash", "-euc", text], cwd=REPO, env=env, capture_output=True, text=True, check=False)
    return p.stdout if p.returncode == 0 else f"refused rc {p.returncode}"


def old_cell_path(tmp_path, stack, cell, review, run_id, handoff_rc):
    """The old launcher's `retro-cell-path` and `retro-gateway-cell` clauses, run read-only with a stand-in hand-off:
    the calls the clauses make, then `rc <exit code>`. `review` = the REVIEW cell (`—` = none); `handoff_rc` likewise."""
    lines = OLD_SESSION.read_text().splitlines()

    def clause(name):
        (b,) = [i for i, ln in enumerate(lines) if ln.strip() == f"# >>>REPLAY:{name}>>>"]
        (e,) = [i for i, ln in enumerate(lines) if ln.strip() == f"# <<<REPLAY:{name}<<<"]
        return "\n".join(lines[b + 1 : e])

    text = "\n".join(
        [
            'bash() { printf "gateway %s %s; " "$4" "$6" >> "$CALLS"; return "$HANDOFF_RC"; }',
            clause("retro-cell-path"),
            clause("retro-gateway-cell"),
            'printf "old-proxy %s/%s %s; " "$HARNESS" "$MODEL" "${TASK_KEY}${REVIEW:+-xrev}" >> "$CALLS"',
        ]
    )
    calls = tmp_path / "calls"
    calls.write_text("")
    env = {
        "PATH": os.environ["PATH"],
        "CALLS": str(calls),
        "STACK": stack,
        "CELL": cell,
        "REVIEW": "" if review == "—" else review,
        "RUN_ID": run_id,
        "TASK_KEY": f"retro-{run_id}",
        "SERIES": stack,
        "HANDOFF_RC": "" if handoff_rc == "—" else handoff_rc,
        "HERE": "agents",
        "PROJECT": "p",
        "BRIEF": "/dev/null",
        "RUN": "true",
    }
    p = subprocess.run(["bash", "-euc", text], cwd=REPO, env=env, capture_output=True, text=True, check=False)
    return f"{calls.read_text()}rc {p.returncode}"
