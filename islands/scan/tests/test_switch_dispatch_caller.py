"""The dispatch member's caller: the launcher's item gate and create pipe (agents/coordinator-session.sh).

The lines from the `session-atomic-gate` block to the end of the `coordinator-pod-manifest` block are run as the
launcher runs them, after the bridge of the replay family `coordinator-pod-manifest` (every variable the manifest
expands). `kubectl` is a stand-in first on PATH that records each call and what it was given on standard input; the
member behind `islands/scan/bin/dispatch.sh` is the real one. No case carries a `rule()` label: the page states the
caller as unverified (specs/switch-over.md, SCAN-SWITCH-SELECT).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from .replay import FIXTURES, ROOT

BASH = shutil.which("bash") or "/bin/bash"
LAUNCHER = ROOT / "agents" / "coordinator-session.sh"
BRIDGE = FIXTURES / "coordinator-pod-manifest" / "bridge.sh"
POD = "coordinator-homelab-issue-2700"
ITEM = "repo=homelab item=issue-2700 clause=queued-dispatch class=fix"
RENDERED = {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": "rendered", "labels": {"app": "agent-coordinator"}}, "spec": {}}

KUBECTL = r"""#!/bin/bash
echo "$*" >> "$CALLER_TMP/calls.log"
case " $* " in
  *" --dry-run=client "*) cat > "$CALLER_TMP/rendered.stdin"; [ "${FAKE_RENDER:-ok}" = ok ] || exit 1; cat "$CALLER_TMP/rendered.json" ;;
  *" get pods "*) [ "${FAKE_READ:-ok}" = ok ] || exit 1; cat "$CALLER_TMP/list.json" ;;
  *" get pod "*) printf '%s' "${FAKE_PHASE:-}" ;;
  *" create -f - "* | *" apply -f - "*) cat > "$CALLER_TMP/created.stdin"; [ "${FAKE_CREATE:-ok}" = ok ] || { echo "Error from server (AlreadyExists)" >&2; exit 1; } ;;
  *" delete pod "* | *" wait "*) : ;;
  *) echo "unexpected kubectl call: $*" >&2; exit 9 ;;
esac
"""


def slice_of_launcher() -> str:
    lines = LAUNCHER.read_text("utf-8").splitlines()
    [first] = [i for i, s in enumerate(lines) if s.strip() == "# >>>REPLAY:session-atomic-gate>>>"]
    [last] = [i for i, s in enumerate(lines) if s.strip() == "# <<<REPLAY:coordinator-pod-manifest<<<"]
    return "\n".join(lines[first : last + 1]) + "\n"


def run(tmp: Path, *, phase: str | None = None, item: str = ITEM, kube: str = "", **env: str):
    """One launcher run. `phase` is the same-key pod's phase in the session-pod list (None: no such pod)."""
    (tmp / "bin").mkdir()
    stub = tmp / "bin" / "kubectl"
    stub.write_text(KUBECTL)
    stub.chmod(0o755)
    items = [] if phase is None else [{"metadata": {"name": POD}, "status": {"phase": phase}}]
    (tmp / "list.json").write_text(json.dumps({"apiVersion": "v1", "kind": "List", "items": items}))
    (tmp / "rendered.json").write_text(json.dumps(RENDERED))
    script = tmp / "launcher-slice.sh"
    script.write_text(
        "set -euo pipefail\n"
        f'HERE="{ROOT}/agents"\n'
        f'source "{BRIDGE}"\n'
        'KUBECTL="$(command -v kubectl)"\n'
        f'KUBE="{kube}"\n'
        f'ITEM="{item}"\n'
        "export AGENT_PUSHGATEWAY_URL=\n"
        + slice_of_launcher()
        + 'echo "AFTER-THE-CREATE"\n'
    )
    full = {k: v for k, v in os.environ.items() if k not in ("SCAN_ISLAND_FALLBACK", "AGENT_PUSHGATEWAY_URL", "PYTHONPATH", "SCAN_STACK")}
    full.update(PATH=f"{tmp / 'bin'}:{full.get('PATH', '')}", CALLER_TMP=str(tmp), AGENT_PUSHGATEWAY_URL="",
                SCAN_ISLAND_POD_NAMESPACE_FILE=str(tmp / "no-file"), FAKE_PHASE=phase or "", **env)
    p = subprocess.run([BASH, str(script)], env=full, capture_output=True, text=True, cwd=tmp, check=False)
    calls = (tmp / "calls.log").read_text().splitlines() if (tmp / "calls.log").exists() else []
    return p, calls


RENDER = "-n platform-agents create --dry-run=client -o json -f -"
READ = "-n platform-agents get pods -l app=agent-coordinator -o json"
CREATE = "-n platform-agents create -f -"
DELETE = f"-n platform-agents delete pod {POD} --ignore-not-found"
WAIT = f"-n platform-agents wait --for=condition=Ready pod/{POD} --timeout=180s"
OLD_READ = f"-n platform-agents get pod {POD} -o jsonpath={{.status.phase}}"


def test_new_no_holder_creates_through_the_entry_point(tmp_path):
    p, calls = run(tmp_path)
    assert p.returncode == 0, p.stderr
    assert calls == [RENDER, READ, CREATE, WAIT]
    assert (tmp_path / "rendered.stdin").read_text().startswith("apiVersion: v1\nkind: Pod\n")
    created = json.loads((tmp_path / "created.stdin").read_text())
    assert created == {**RENDERED, "metadata": {**RENDERED["metadata"], "name": POD}}
    assert "scan-island: member=dispatch impl=new" in p.stderr
    assert f"created platform-agents/{POD}" in p.stdout and "AFTER-THE-CREATE" in p.stdout


def test_new_live_holder_exits_3_and_creates_nothing(tmp_path):
    p, calls = run(tmp_path, phase="Running")
    assert p.returncode == 3
    assert calls == [RENDER, READ]
    assert f"PREFLIGHT REFUSED: pod {POD} is live (phase Running)" in p.stderr
    assert "AFTER-THE-CREATE" not in p.stdout


def test_new_terminal_holder_is_reaped_by_the_entry_point(tmp_path):
    p, calls = run(tmp_path, phase="Succeeded")
    assert p.returncode == 0, p.stderr
    assert calls == [RENDER, READ, DELETE, CREATE, WAIT]


def test_new_failed_read_exits_4(tmp_path):
    p, calls = run(tmp_path, FAKE_READ="fail")
    assert p.returncode == 4
    assert calls == [RENDER, READ]
    assert "scan-island: dispatch: session-pod read failed" in p.stderr


def test_new_failed_create_exits_3(tmp_path):
    p, calls = run(tmp_path, FAKE_CREATE="fail")
    assert p.returncode == 3
    assert calls == [RENDER, READ, CREATE]
    assert "PREFLIGHT REFUSED (atomic)" in p.stderr


def test_new_manifest_that_does_not_render_exits_3_before_any_read(tmp_path):
    p, calls = run(tmp_path, FAKE_RENDER="fail")
    assert p.returncode == 3
    assert calls == [RENDER]
    assert f"PREFLIGHT REFUSED (atomic): the manifest of {POD} did not render to JSON" in p.stderr


def test_fallback_runs_the_old_gate_and_create(tmp_path):
    p, calls = run(tmp_path, SCAN_ISLAND_FALLBACK="1")
    assert p.returncode == 0, p.stderr
    assert calls == [OLD_READ, CREATE]
    assert (tmp_path / "created.stdin").read_text().startswith("apiVersion: v1\nkind: Pod\n")
    assert "scan-island:" not in p.stderr


def test_fallback_live_holder_is_the_old_refusal(tmp_path):
    p, calls = run(tmp_path, phase="Running", SCAN_ISLAND_FALLBACK="1")
    assert p.returncode == 3
    assert calls == [OLD_READ]
    assert f"PREFLIGHT REFUSED: coordinator session pod {POD} already Running" in p.stderr


def test_a_kubeconfig_flag_keeps_the_old_code(tmp_path):
    p, calls = run(tmp_path, kube="--kubeconfig /nonexistent/kubeconfig")
    assert p.returncode == 0, p.stderr
    assert calls == [f"--kubeconfig /nonexistent/kubeconfig {OLD_READ}", f"--kubeconfig /nonexistent/kubeconfig {CREATE}"]


def test_a_session_without_an_item_keeps_the_old_apply(tmp_path):
    p, calls = run(tmp_path, item="")
    assert p.returncode == 0, p.stderr
    assert calls == ["-n platform-agents apply -f -"]


@pytest.mark.parametrize("name", ["session-atomic-gate", "coordinator-pod-manifest"])
def test_the_slice_holds_both_blocks(name):
    text = slice_of_launcher()
    assert f"# >>>REPLAY:{name}>>>" in text and f"# <<<REPLAY:{name}<<<" in text
