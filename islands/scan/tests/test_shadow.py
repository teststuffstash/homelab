"""The shadow run (specs/switch-over.md, SCAN-SWITCH-SHADOW): every row of the three tables is one case.

The description cell is the case id verbatim, every other header cell a parameter (tests/page.py). The run is
`bin/shadow.sh` of a COPY of the checkout's layout in a temp dir (so the shadow finds its members at "their own paths"):
the island's source with `scan.facts` and `scan.run` replaced by stand-ins that print what the row says, and an
`agents/coordinator-scan.sh` stand-in. The real `gh`, `kubectl` and `curl` behind the guard are recording stand-ins
first on PATH; the walk and the guard are the island's own. Nothing here reaches GitHub or a cluster.
"""

from __future__ import annotations

import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import allure
import pytest

from scan_island.scan.run import ENTRIES
from scan_island.scan.walk import PRIORITY
from scan_island.shadow.clauses import CARRIED, CLAUSES

from .page import params, tables, ticks
from .rules import ISLAND, SPECS, rule

TABLES = tables(SPECS / "switch-over.md")
BASH = shutil.which("bash") or "/bin/bash"
REPO = "teststuffstash/homelab"
H = f"hold transient footprint {REPO}#42 overlaps=#41"
F = "[homelab] ⏳ footprint held (ADR-097: overlaps an in-progress issue's Touches):\n  issue #42 — t (declared: x)"

TOOL = """#!/bin/sh
n="$(basename "$0")"
printf '%s %s\\n' "$n" "$*" >> "$ROW_DIR/tools.log"
printf 'env %s GH_TOKEN=%s\\n' "$n" "${GH_TOKEN:-}" >> "$ROW_DIR/tools.log"
if [ "$n" = gh ] && [ "$1" = api ]; then case "$2" in repos/*) echo master;; esac; fi
exit 0
"""

OLD = r"""#!/bin/bash
# stand-in for agents/coordinator-scan.sh: exits 1 unless started as the shadow must start it
fail() { echo "stand-in old member: $*" >&2; exit 1; }
[ "$#" = 0 ] || fail "arguments: $*"
[ "${SCAN_STACK:-}" = platform ] || fail "SCAN_STACK=${SCAN_STACK:-}"
[ "${LOOP_NS:-}" = platform-agents ] || fail "LOOP_NS=${LOOP_NS:-}"
[ "${AGENT_PUSHGATEWAY_URL-unset}" = "" ] || fail "AGENT_PUSHGATEWAY_URL"
[ -z "${GH_TOKEN:-}${GITHUB_TOKEN:-}" ] || fail "a GitHub token"
[ -z "$(ls -A "$HOME")" ] || fail "HOME is not empty"
: > "$ROW_DIR/old-started"
unit_lane_of() { awk -F'|' -v r="$1" -v i="$2" '$1 == r && $2 == i { print $3; exit }' "$ROW_DIR/old.bases" 2>/dev/null; }
units="$(cat "$ROW_DIR/old.units" 2>/dev/null)"
noop_units="$(cat "$ROW_DIR/old.noop" 2>/dev/null)"
punits=""
if [ -f "$ROW_DIR/old.call" ]; then eval "$(cat "$ROW_DIR/old.call")"; echo $? > "$ROW_DIR/call.rc"; fi
cat "$ROW_DIR/old.out" 2>/dev/null
[ ! -f "$ROW_DIR/old.err" ] || cat "$ROW_DIR/old.err" >&2
exit "$(cat "$ROW_DIR/old.rc" 2>/dev/null || echo 0)"
"""

PASS = '''import os, pathlib, sys
d = pathlib.Path(os.environ["ROW_DIR"])
n = int((d / "pass.count").read_text()) if (d / "pass.count").exists() else 0
(d / "pass.count").write_text(str(n + 1))
w = f"pass{n + 1}"
if (d / f"{w}.err").exists():
    sys.stderr.write((d / f"{w}.err").read_text())
if (d / f"{w}.txt").exists():
    sys.stdout.write((d / f"{w}.txt").read_text())
sys.exit(int((d / f"{w}.rc").read_text()) if (d / f"{w}.rc").exists() else 0)
'''


@pytest.fixture(scope="module")
def checkout(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("shadow-checkout")
    island = root / "islands" / "scan"
    (island / "bin").mkdir(parents=True)
    shutil.copy(ISLAND / "bin" / "shadow.sh", island / "bin" / "shadow.sh")
    shutil.copytree(ISLAND / "src", island / "src", ignore=shutil.ignore_patterns("__pycache__"))
    scan = island / "src" / "scan_island" / "scan"
    (scan / "facts.py").write_text("print('{}')\n")
    (scan / "run.py").write_text(PASS)
    (root / "agents").mkdir()
    (root / "agents" / "stacks.json").write_text('{"stacks": [{"name": "platform", "repos": ["homelab"]}]}')
    (root / "agents" / "coordinator-scan.sh").write_text(OLD)
    tools = root / "tools"
    tools.mkdir()
    for name in ("gh", "kubectl", "curl"):
        (tools / name).write_text(TOOL)
        (tools / name).chmod(0o755)
    return root


class Run:
    def __init__(self, checkout: Path, tmp: Path) -> None:
        self.checkout, self.row, self.out = checkout, tmp / "row", tmp / "out"
        self.row.mkdir()

    def put(self, name: str, text: str) -> None:
        (self.row / name).write_text(text)

    def started(self, name: str) -> bool:
        return (self.row / name).exists()

    def shadow(self) -> subprocess.CompletedProcess:
        import os

        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "SCAN_STACK", "BASH_ENV")}
        env["PATH"] = f"{self.checkout / 'tools'}:{Path(sys.executable).parent}:{env.get('PATH', '')}"
        env.update(ROW_DIR=str(self.row), GH_TOKEN="tok-of-the-caller", GITHUB_TOKEN="tok-of-the-caller")
        return subprocess.run([BASH, str(self.checkout / "islands/scan/bin/shadow.sh"), REPO, str(self.out)],
                              env=env, capture_output=True, text=True, check=False, cwd=self.row)

    def tool_log(self) -> list[str]:
        f = self.row / "tools.log"
        return f.read_text().splitlines() if f.exists() else []


@pytest.fixture
def run(checkout, tmp_path) -> Run:
    return Run(checkout, tmp_path)


def stdout_lines(p: subprocess.CompletedProcess) -> tuple[list[str], list[str]]:
    lines = p.stdout.splitlines()
    return lines[:-1], lines[-1:]


# ── SCAN-SWITCH-SHADOW — what does a shadow run print? ────────────────────────────────────────────

RUN_ARGS, RUN_ROWS = params(TABLES, "What does a shadow run print?")


def pass_cell(cell: str, first: str = "") -> tuple[str, int, str]:
    """(stdout, exit, stderr) of a stand-in pass run."""
    if cell.startswith("exits "):
        code, err = cell.split(",", 1)
        return "", int(code.split()[1]), ticks(err)[0] + "\n"
    if cell == "—":
        return "", 0, ""
    if cell == "same":
        return first, 0, ""
    if cell == "`H`":
        return H + "\n", 0, ""
    return "\n".join(ticks(cell)) + "\n", 0, ""


def old_cell(cell: str) -> tuple[str, int, str]:
    if cell == "—":
        return "", 0, ""
    if cell.startswith("exits "):
        code, err = cell.split(",", 1)
        return "", int(code.split()[1]), ticks(err)[0] + "\n"
    if cell.startswith("`F` with"):
        return F.replace("[homelab]", "[agent-runtime]") + "\n", 0, ""
    if cell == "`F`":
        return F + "\n", 0, ""
    return "\n".join(ticks(cell)) + "\n", 0, ""


@rule("SCAN-SWITCH-SHADOW")
@pytest.mark.parametrize(RUN_ARGS, RUN_ROWS)
def test_what_a_shadow_run_prints(run, world, pass_first_run, old_lines, old_units, pass_second_run, expected_lines, expected_result, expected_exit):
    clause = next(c for c in ["goal-checkpoint", *PRIORITY] if c not in CLAUSES)  # an old clause no entry of the pass answers for
    with allure.step(f"Given {world} members: pass {pass_first_run} then {pass_second_run}; old lines {old_lines}; old units {old_units}"):
        assert world == "stand-in"
        out1, rc1, err1 = pass_cell(pass_first_run)
        run.put("pass1.txt", out1)
        run.put("pass1.rc", str(rc1))
        run.put("pass1.err", err1)
        out2, rc2, err2 = pass_cell(pass_second_run, out1)
        run.put("pass2.txt", out2)
        run.put("pass2.rc", str(rc2))
        run.put("pass2.err", err2)
        text, rc, err = old_cell(old_lines)
        run.put("old.out", text)
        run.put("old.rc", str(rc))
        run.put("old.err", err)
        if old_units not in ("—", "not started"):
            units, bases = [], []
            for part in old_units.split("; "):
                unit, base = ticks(part)
                unit = unit.replace("goal-checkpoint", clause)
                units.append(unit)
                bases.append(f"{unit.split('|')[1]}|{unit.split('|')[2]}|{base}")
            run.put("old.units", "\\n".join(units) + "\\n")
            run.put("old.bases", "\n".join(bases) + "\n")
    with allure.step("When shadow.sh runs"):
        p = run.shadow()
        allure.attach(p.stdout + p.stderr, "output", allure.attachment_type.TEXT)
    want = [] if expected_lines == "none" else [t.replace("goal-checkpoint", clause) for t in ticks(expected_lines)]
    with allure.step(f"Then it prints {want}, a result line `{expected_result}`, and exits {expected_exit}"):
        body, last = stdout_lines(p)
        assert body == want, p.stdout + p.stderr
        assert last and last[0].split()[1] == ticks(expected_result)[0], p.stdout
        assert p.returncode == int(expected_exit), p.stderr
    if old_units == "not started":
        assert not run.started("old-started")
        assert run.started("pass.count") and (run.row / "pass.count").read_text() == "1"


# ── which old line and which pass line are one decision ───────────────────────────────────────────

LINE_ARGS, LINE_ROWS = params(TABLES, "Which old line and which pass line are one decision?")


@rule("SCAN-SWITCH-SHADOW")
@pytest.mark.parametrize(LINE_ARGS, LINE_ROWS)
def test_one_decision(run, world, old_line, pass_line, item, expected_kind):
    kind = ticks(expected_kind)[0]
    [pass_text] = ticks(pass_line)
    pass_text = pass_text.replace("R#", f"{REPO}#")
    with allure.step(f"Given {world} members: old `{old_line}`, pass `{pass_text}`"):
        assert world == "stand-in"
        parts = [t.replace("…", "x") for t in ticks(old_line)]
        if old_line.startswith("none"):
            run.put("old.noop", parts[1].replace("\\|", "|") + "|x\\n")
            run.put("old.out", "")
        else:
            run.put("old.out", f"[homelab] {parts[0]}\n" + "".join(f"  {p}\n" for p in parts[1:]))
        run.put("pass1.txt", pass_text + "\n")
        run.put("pass2.txt", pass_text + "\n")
    with allure.step("When shadow.sh runs, and again with the pass silent"):
        first = run.shadow()
        run.put("pass1.txt", "")
        run.put("pass.count", "0")
        run.put("pass2.txt", "")
        second = run.shadow()
        allure.attach(first.stdout + second.stdout, "output", allure.attachment_type.TEXT)
    with allure.step(f"Then the first run matches, and the second names {item} as `{kind}` on the old side only"):
        assert first.stdout.splitlines() == ["result match compared=1 differences=0"], first.stdout + first.stderr
        assert first.returncode == 0
        assert second.stdout.splitlines() == [f"difference {item} new=none old={kind}", "result differences compared=1 differences=1"], second.stdout + second.stderr
        assert second.returncode == 3


# ── which calls does the guard let through ────────────────────────────────────────────────────────

GUARD_ARGS, GUARD_ROWS = params(TABLES, "Which calls does the guard let through?")


@rule("SCAN-SWITCH-SHADOW")
@pytest.mark.parametrize(GUARD_ARGS, GUARD_ROWS)
def test_the_guard(run, world, the_member_s_call, expected_reaches_the_tool):
    [call] = ticks(the_member_s_call)
    argv = shlex.split(call)
    seen = f"{argv[0]} {' '.join(argv[1:])}"
    with allure.step(f"Given {world} members; the old member issues `{call}`"):
        assert world == "stand-in"
        run.put("old.call", call)
    with allure.step("When shadow.sh runs"):
        p = run.shadow()
        allure.attach(p.stdout + p.stderr + "\n".join(run.tool_log()), "output", allure.attachment_type.TEXT)
    reached = seen in run.tool_log()
    with allure.step(f"Then the tool {'receives' if expected_reaches_the_tool == 'yes' else 'does not receive'} it"):
        assert p.returncode == 0, p.stderr
        assert reached == (expected_reaches_the_tool == "yes"), run.tool_log()
        assert (run.row / "call.rc").read_text().strip() == ("0" if reached else "1")
        body, last = stdout_lines(p)
        assert last == ["result match compared=0 differences=0"]
        assert body == ([] if reached else [f"would-write old {seen}"])
        if reached and argv[0] == "gh":
            assert "env gh GH_TOKEN=tok-of-the-caller" in run.tool_log()  # only the guard's gh holds the token


# ── the acceptance's guard on the pass's entries ──────────────────────────────────────────────────


@rule("SCAN-SWITCH-SHADOW")
def test_every_clause_entry_of_the_pass_is_named_by_the_shadow():
    """A pull request that adds an entry to the pass says which old units it answers for."""
    entries = [e for e in ENTRIES if e != "scan_island.scan"]
    assert entries
    unnamed = [e for e in entries if not CARRIED.get(e)]
    assert not unnamed, f"the pass runs {unnamed}, which scan_island/shadow/clauses.py names no clause for"
    assert set(CARRIED) <= set(entries)
    assert CLAUSES <= set(PRIORITY)
