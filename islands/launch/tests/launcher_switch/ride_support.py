"""Shared harness of the launcher switch-over cases (specs/launcher-switch.md): the sourced-file driver, the
stand-in launch run, plan run, `kubectl` and Pushgateway, and the manifest `P` the shadow rows change.

The `python3` on `PATH` is a wrapper: it records `-m launch.launch_run` and answers `-m launch.plan_run` as the
row states, and runs every other command with the real interpreter (the comparison is the island's own).
"""

from __future__ import annotations

import base64
import copy
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from card_switch.card_support import Server, parse_group, records
from page import Row, table_under

ISLAND = Path(__file__).resolve().parent.parent.parent
PAGE = ISLAND / "specs" / "launcher-switch.md"
BASH = shutil.which("bash") or "/bin/bash"
ARGV = ["homelab", "--task", "issue-42", "--recipe", ".agents/fix.yaml"]
SCRUB = ("AGENT_GATEWAY", "AGENT_GATEWAY_FALLBACK_EXIT", "AGENT_GATEWAY_CALLER_SA", "AGENT_GATEWAY_CANARY",
         "RETRO_GH_SECRET", "RETRO_PG_SECRET",
         "AGENT_PUSHGATEWAY_URL", "LAUNCH_ISLAND_FALLBACK", "LAUNCH_ISLAND_CARD_FALLBACK", "LAUNCH_ISLAND_RIDE_FALLBACK",
         "LAUNCH_ISLAND_RIDE_SHADOW", "LAUNCH_ISLAND_PUSHGATEWAY_DEFAULT", "LAUNCH_ISLAND_POD_NAMESPACE_FILE",
         "PYTHONPATH", "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY")

DRIVER = r'''
set -euo pipefail
# shellcheck disable=SC1090
source "$ROOT/islands/launch/bin/launcher.sh"
while IFS= read -r l; do [ -z "$l" ] || declare -g "${l%%=*}=${l#*=}"; done < "$PRESET"
snap() {
  declare -p | grep -v -E '^declare -[-a-zA-Z]* (BASH[A-Z_]*|_|RANDOM|SECONDS|EPOCH[A-Z]*|LINENO|PIPESTATUS|SRANDOM|FUNCNAME|rc|before|after|fn|l)(=|$)' | sort
  set -o; shopt; trap -p; umask; pwd
}
fn="$1"; shift
before="$(snap)"
rc=0
if [ "$fn" = launch_island_ride ]; then
  "$fn" "$@"
  echo after
  exit 0
fi
"$fn" "$@" || rc=$?
after="$(snap)"
same=yes; [ "$before" = "$after" ] || same=no
printf 'rc\0%s\0reached\0yes\0same\0%s\0' "$rc" "$same" >> "$RESULT"
'''

PYTHON_STUB = r'''#!/bin/sh
if [ "$1" = -m ] && [ "$2" = launch.launch_run ]; then
  printf '%s\n' "$@" > "$STUB_DIR/launch.args"
  printf '%s\n' "${KUBECONFIG-unset}" "$PATH" > "$STUB_DIR/launch.cluster"
  exit "${STUB_EXIT:-0}"
fi
if [ "$1" = -m ] && [ "$2" = launch.plan_run ]; then
  printf '%s\n' "$@" > "$STUB_DIR/plan.args"
  printf '%s\n' "${KUBECONFIG-unset}" "$PATH" > "$STUB_DIR/plan.cluster"
  prev=""
  for a in "$@"; do
    case "$prev" in
      --out) out="$a" ;;
      --admission) cp "$a" "$STUB_DIR/admission"; stat -c %a "$a" > "$STUB_DIR/admission.mode" ;;
    esac
    prev="$a"
  done
  if [ -f "$STUB_DIR/plan.records" ]; then cp "$STUB_DIR/plan.records" "$out"; fi
  exit 0
fi
exec "$REAL_PYTHON" "$@"
'''

# acceptance 5: the namespace of `-n` goes into a manifest that has none, `default` without `-n`
KUBECTL_STUB = r'''
import json, os, sys
args = sys.argv[1:]
with open(os.path.join(os.environ["STUB_DIR"], "kubectl.log"), "a") as log:
    log.write(json.dumps(args) + "\n")
with open(os.path.join(os.environ["STUB_DIR"], "kubectl.cluster"), "a") as log:
    log.write(os.environ.get("KUBECONFIG", "unset") + "\n" + os.environ["PATH"] + "\n")
namespace = args[args.index("-n") + 1] if "-n" in args else "default"
rest = args[2:] if args[:1] == ["-n"] else args
if rest != ["create", "--dry-run=client", "-o", "json", "-f", "-"] or os.environ.get("STUB_KUBECTL_EXIT") == "1":
    sys.exit(1)
pod = json.loads(sys.stdin.read())
pod["metadata"].setdefault("namespace", namespace)
json.dump(pod, sys.stdout)
'''


def rows(heading: str) -> list[Row]:
    return table_under(heading, PAGE)


def kubectl_stub(directory: Path) -> Path:
    directory.mkdir(exist_ok=True)
    path = directory / "kubectl"
    path.write_text(f"#!{sys.executable}\n{KUBECTL_STUB}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


@dataclass
class Run:
    rc: int
    reached: bool
    same: bool
    stdout: str
    stderr: str
    root: Path
    pushes: list[tuple[str, str]] = field(default_factory=list)
    launch_args: list[str] = field(default_factory=list)
    plan_args: list[str] = field(default_factory=list)
    kubectl: list[list[str]] = field(default_factory=list)
    admission: dict[str, str] | None = None
    admission_mode: str = ""
    left: list[str] = field(default_factory=list)
    # [KUBECONFIG, PATH] as each was started with them; [] = it was not started
    launch_cluster: list[str] = field(default_factory=list)
    plan_cluster: list[str] = field(default_factory=list)
    kubectl_cluster: list[str] = field(default_factory=list)


class Case:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.env = {k: v for k, v in os.environ.items() if k not in SCRUB}
        self.env.update({"NO_PROXY": "*", "AGENT_GATEWAY": "sessions"})
        self.default_line = "1"
        self.preset: dict[str, str] = {}
        self.plan_records: bytes | None = None
        self.exit = 0
        self.path: str | None = None  # the caller's whole PATH; None = the stand-ins before this process's own
        self.kubectl_on_path = True

    def root(self) -> Path:
        """A copy of the island's bin/ under a throwaway root, its default line set to the row's."""
        root = self.tmp / "root"
        (root / "islands" / "launch" / "bin").mkdir(parents=True, exist_ok=True)
        shutil.copy(ISLAND / "bin" / "member.sh", root / "islands" / "launch" / "bin" / "member.sh")
        text = (ISLAND / "bin" / "launcher.sh").read_text(encoding="utf-8")
        text, n = re.subn(r"(?m)^LAUNCH_ISLAND_RIDE_FALLBACK_DEFAULT=.*$",
                          f"LAUNCH_ISLAND_RIDE_FALLBACK_DEFAULT={self.default_line}", text)
        assert n == 1
        (root / "islands" / "launch" / "bin" / "launcher.sh").write_text(text, encoding="utf-8")
        link = root / "islands" / "launch" / "src"
        if not link.exists():
            link.symlink_to(ISLAND / "src")
        return root

    def run(self, fn: str, args: list[str], push: Server | None = None) -> Run:
        stubs, scratch = self.tmp / "stubs", self.tmp / "scratch"
        if self.kubectl_on_path:
            kubectl_stub(stubs)
        stubs.mkdir(exist_ok=True)
        scratch.mkdir(exist_ok=True)
        (stubs / "python3").write_text(PYTHON_STUB)
        (stubs / "python3").chmod(0o755)
        if self.plan_records is not None:
            (stubs / "plan.records").write_bytes(self.plan_records)
        preset, result, driver = self.tmp / "preset", self.tmp / "result", self.tmp / "driver.sh"
        preset.write_text("".join(f"{k}={v}\n" for k, v in self.preset.items()), encoding="utf-8")
        result.write_bytes(b"")
        driver.write_text(DRIVER)
        root = self.root()
        env = {**self.env, "PATH": self.path or f"{stubs}:{self.env.get('PATH', '')}", "REAL_PYTHON": sys.executable,
               "ROOT": str(root), "STUB_DIR": str(stubs), "STUB_EXIT": str(self.exit), "TMPDIR": str(scratch),
               "PRESET": str(preset), "RESULT": str(result), "AGENT_PUSHGATEWAY_URL": push.url if push else ""}
        proc = subprocess.run([BASH, str(driver), fn, *args], env=env, capture_output=True, text=True,
                              cwd=self.tmp, check=False, timeout=90)
        parts = result.read_bytes().decode().split("\0")[:-1]
        got = dict(zip(parts[0::2], parts[1::2], strict=False))
        rc = proc.returncode if fn == "launch_island_ride" else int(got.get("rc", -1))  # the ride takes the shell's place
        run = Run(rc, got.get("reached") == "yes", got.get("same") == "yes",
                  proc.stdout, proc.stderr, root)

        def read(name: str) -> str:
            path = stubs / name
            return path.read_text(encoding="utf-8") if path.exists() else ""

        if push is not None:
            run.pushes = [(p, b.decode()) for m, p, b in push.requests if m == "PUT"]
        run.launch_args = read("launch.args").splitlines()
        run.plan_args = read("plan.args").splitlines()
        run.kubectl = [json.loads(line) for line in read("kubectl.log").splitlines()]
        if (stubs / "admission").exists():
            held = read("admission").split("\0")[:-1]
            run.admission = dict(zip(held[0::2], held[1::2], strict=True))
            run.admission_mode = read("admission.mode").strip()
        run.launch_cluster = read("launch.cluster").splitlines()
        run.plan_cluster = read("plan.cluster").splitlines()
        run.kubectl_cluster = read("kubectl.cluster").splitlines()
        run.left = sorted(p.name for p in scratch.iterdir())
        return run


def tools(directory: Path) -> Path:
    """A directory with what the glue, the driver and the stand-ins call, and no `kubectl`: for a case that
    states the caller's whole PATH."""
    directory.mkdir()
    for name in ("awk", "cat", "cp", "date", "dirname", "env", "grep", "mktemp", "rm", "sort", "stat", "timeout"):
        found = shutil.which(name)
        assert found, name
        (directory / name).symlink_to(found)
    return directory


def group(run: Run, member: str) -> dict[str, tuple[str, str]] | None:
    """The one push of that group (`ride`, `ride-shadow`, `ride-shadow-miss`) of repo homelab, or None."""
    path = f"/metrics/job/launch_island_member/member/{member}/repo/homelab"
    found = [body for p, body in run.pushes if p == path]
    assert len(found) <= 1, run.pushes
    return parse_group(found[0]) if found else None


# ── the manifest P of the shadow rows ────────────────────────────────────────────────────────────

POD = "agent-homelab-issue-42-r1"
PR_OPEN = "#!/bin/sh\necho gate\n"
BASE_LINE = "  - **Base branch: a, NOT master.**"
RECIPE = f"instructions: |\n  - a card line\n{BASE_LINE}\n  - the recipe's text\n"
EPOCH = "AGENT_DISPATCH_EPOCH"


def write(text: str, path: str) -> str:
    return f"printf '%s' '{base64.b64encode(text.encode()).decode()}' | base64 -d > {path}; "


def command(recipe: str = RECIPE, pr_open: str = PR_OPEN, base: str = "'master'", head: str = "",
            before_files: str = "") -> str:
    return (f"{head}{before_files}mkdir -p /work/bin; {write(pr_open, '/work/bin/pr-open')}chmod +x /work/bin/pr-open; "
            f"export PR_OPEN_BASE={base}; {write(recipe, '/tmp/fix-recipe.yaml')}claude -p x")


def pod() -> dict:
    return {
        "apiVersion": "v1", "kind": "Pod",
        "metadata": {"name": POD, "namespace": "homelab", "labels": {"app": "agent-session"}, "annotations": {}},
        "spec": {"containers": [{"name": "agent", "image": "r/base:1", "args": ["bash", "-c", command()],
                                 "env": [{"name": EPOCH, "value": "100"}], "volumeMounts": []}],
                 "volumes": []},
    }


def pod_s() -> dict:
    out = pod()
    out["spec"]["initContainers"] = [{"name": "dind", "command": ["sh", "-c"],
                                      "args": ["# a\necho x > /run/buildkitd.toml\nexec dockerd\n"]}]
    return out


def agent(manifest: dict) -> dict:
    return manifest["spec"]["containers"][0]


def with_command(manifest: dict, **parts: str) -> dict:
    out = copy.deepcopy(manifest)
    agent(out)["args"][2] = command(**parts)
    return out


def planned(manifest: dict) -> bytes:
    return records(("LINE", "a line of the plan run"), ("MANIFEST", json.dumps(manifest)), ("BUNDLE", ""),
                   ("OUTCOME", "planned"))


def ended(outcome: str, code: int) -> bytes:
    return records(("LINE", "a line of the plan run"), ("EXIT", str(code)), ("OUTCOME", outcome))


GW = {"GW_SESSION_ID": "s-1", "GW_RAIL": "anthropic", "GW_HARNESS": "claude", "GW_MODEL": "claude/opus",
      "GW_WIRE_MODEL": "opus", "GW_PULL_PRELUDE": "old-pull; ", "GW_SESSION_TOKEN": "secret", "GW_POD": POD}
