"""The old member, run read-only: the guard-expression parser and the replay family row."""

import hashlib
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
