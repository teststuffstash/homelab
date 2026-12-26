"""SCAN-HOLD-STRUCTURAL (specs/scan-decision.md), over the recorded world `issue-board`.

One case per row of `Does a structural set hold a queued unit?`, id = the description cell verbatim; every other
header cell a parameter read through tests/page.py and decoded here. #3887's body is overridden by value; the two
declaration files and an empty CODEOWNERS are written in the case's temp directory and named in the run's
environment — no case reads the checkout's own `scripts/pin-only-lint.sh`, `scripts/governance-lint.sh` or
`CODEOWNERS`. Unlabelled cases hold what the page marks "unverified, no row".
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

import pytest

from scan_island.scan.holds.footprint import footprint_script

from .page import params, tables, ticks
from .rules import SPECS, rule
from .world import World

TABLES = tables(SPECS / "scan-decision.md")
QUESTION = "Does a structural set hold a queued unit?"
WORLD = "issue-board"
REPO = World(WORLD).provenance["repo"]
RECORDED = json.loads((World(WORLD).dir / "issue-list.json").read_text("utf-8"))
INDEX = {e["number"]: i for i, e in enumerate(RECORDED)}
QUEUED = 3887
NAMES, CASES = params(TABLES, QUESTION)
R = f"{REPO}#{QUEUED}"
UNIT = "unit {clause}|homelab|issue-3887|{cls} goal/x"
SCRUB = ("SCAN_FOOTPRINT_SH", "SCAN_ISSUE_BODY")
FOUR = "GUARDED='argocd/platform/arc-runners\\.yaml|agents/coordinator/reflexes-argo\\.yaml|agents/coordinator/sentinel-argo\\.yaml|argocd/platform/openrouter-operator\\.yaml'\n"
THREE = "GOVERNANCE='^(\\.agents/|scripts/node-maintenance\\.sh$|policy/)'\n"
NO_LINE = "# no declaration\n"
GUARDED_HOLD = f"hold structural pin-only-guarded {R} guarded=agents/coordinator/reflexes-argo.yaml,agents/coordinator/sentinel-argo.yaml"


def body_of(touches: str | None) -> str:
    line = "Origin: teststuffstash/homelab#1" if touches is None else f"Touches: {touches}"
    return f"---\n{line}\n---\n"


def files(tmp_path, guarded: str = FOUR, governance: str = THREE) -> dict[str, str]:
    paths = {"SCAN_PIN_ONLY_LINT": ("pin.sh", guarded), "CLASSIFY_GOVERNANCE_LINT": ("gov.sh", governance), "CLASSIFY_CODEOWNERS": ("CODEOWNERS", "")}
    out = {}
    for k, (name, text) in paths.items():
        (tmp_path / name).write_text(text)
        out[k] = str(tmp_path / name)
    return out


def board(touches: str | None) -> World:
    return World(WORLD).set("issue-list.json", (INDEX[QUEUED], "body"), body_of(touches))


def run(w: World, tmp_path, stdin: str, env: dict, repo: str = REPO, scrub=SCRUB):
    units = tmp_path / "units.txt"
    units.write_text(stdin)
    argv = ["sh", "-c", 'exec "$@" < "$UNITS"', "sh", sys.executable, "-m", "scan_island.scan.holds.structural", repo]
    return w.run(argv, env={"UNITS": str(units), **env}, scrub=scrub)


def decl(cell: str, four: str, three: str) -> str:
    return {"the four": four, "the three": three, "no line": NO_LINE}[cell]


@rule("SCAN-HOLD-STRUCTURAL")
@pytest.mark.parametrize(",".join(NAMES), [c.values for c in CASES], ids=[c.id for c in CASES])
def test_structural_hold(
    tmp_path, world, repo, pr3887_touches, the_unit_s_clause, guarded_set, governance_set, operator_lane, fault, expected_lines, expected_exit,
):
    assert world == WORLD
    touches = None if pr3887_touches == "no key" else ticks(pr3887_touches)[0]
    env = files(tmp_path, decl(guarded_set, FOUR, ""), decl(governance_set, "", THREE))
    w = board(touches)
    if fault != "none":
        assert fault == "the open issue list read"
        w.fault("issue-list.json", "fail")
    line = UNIT.format(clause=ticks(the_unit_s_clause)[0], cls="build")
    r = run(w, tmp_path, line + "\n", env, repo)
    assert r.rc == int(expected_exit)
    if expected_lines == "unreadable":
        assert r.stdout == ""
        assert r.stderr.startswith("UNREADABLE: ")
    else:
        want = line if expected_lines == "the unit" else ticks(expected_lines)[0].replace("<r>", R)
        assert r.stdout.splitlines() == [want]
    if operator_lane in ("author", "lower"):
        c = subprocess.run(
            ["bash", "-c", '. "$1"; classify_touches_repo "$2" "$3"', "bash", str(footprint_script()), repo, touches or "*"],
            capture_output=True, text=True, check=False, env={**os.environ, **env},
        )
        assert c.returncode == 0
        assert (c.stdout.strip() == "codeowner-author") == (operator_lane == "author")


# --- another repository's guarded set: SCAN-HOLD-STRUCTURAL over the recorded world `remote-guard` ---

REMOTE_QUESTION = "Does another repository's guarded set hold a queued unit?"
REMOTE_WORLD = "remote-guard"
REMOTE_NAMES, REMOTE_CASES = params(TABLES, REMOTE_QUESTION)
CONTENTS = "/contents/.github/workflows/ci.yaml"


def remote_board(repo: str, touches: str) -> tuple[World, int, str]:
    name = repo.split("/")[1]
    w = World(REMOTE_WORLD)
    first = json.loads((w.dir / f"{name}.issue-list.json").read_text("utf-8"))[0]["number"]
    return w.set(f"{name}.issue-list.json", (0, "body"), body_of(touches)), first, name


@rule("SCAN-HOLD-STRUCTURAL")
@pytest.mark.parametrize(",".join(REMOTE_NAMES), [c.values for c in REMOTE_CASES], ids=[c.id for c in REMOTE_CASES])
def test_remote_structural_hold(tmp_path, world, repo, the_unit_s_clause, touches, fault, expected_lines, expected_ci_yaml_reads, expected_exit):
    assert world == REMOTE_WORLD
    w, n, name = remote_board(repo, ticks(touches)[0])
    if fault != "none":
        if fault == "the read answers 404":
            w.fault(f"{name}.ci.yaml.json", "fail", occurrence=None, stderr="gh: Not Found (HTTP 404)\n")
        else:
            assert fault == "the read fails with 502"
            w.fault(f"{name}.ci.yaml.json", "fail", occurrence=None)
    line = f"unit {ticks(the_unit_s_clause)[0]}|{name}|issue-{n}|build master"
    r = run(w, tmp_path, line + "\n", {}, repo)
    assert r.rc == int(expected_exit)
    want = line if expected_lines == "the unit" else ticks(expected_lines)[0].replace("<r>", f"{repo}#{n}")
    assert r.stdout.splitlines() == [want]
    assert sum(1 for a in r.argvs if a[:1] == ["api"] and a[1].endswith(CONTENTS)) == int(expected_ci_yaml_reads)


# --- unverified, no row ---


def test_remote_two_units_read_the_set_once(tmp_path):
    w, n, name = remote_board("teststuffstash/agent-runtime", "agent-base/devbox.lock")
    a = f"unit queued-dispatch|{name}|issue-{n}|build master"
    b = f"unit queued-dispatch|{name}|issue-{n}|build goal/y"
    r = run(w, tmp_path, f"{a}\n{b}\n", {}, "teststuffstash/agent-runtime")
    assert len(r.stdout.splitlines()) == 2 and r.stdout.startswith("hold structural pin-only-guarded")
    assert sum(1 for x in r.argvs if x[:1] == ["api"] and x[1].endswith(CONTENTS)) == 1


def test_remote_non_file_answer_is_unreadable_set(tmp_path):
    w, n, name = remote_board("teststuffstash/agent-runtime", "agent-base/Dockerfile")
    w.set(f"{name}.ci.yaml.json", ("type",), "dir")
    r = run(w, tmp_path, f"unit queued-dispatch|{name}|issue-{n}|build master\n", {}, "teststuffstash/agent-runtime")
    assert r.rc == 0 and r.stdout.splitlines() == [f"hold structural guarded-set-unreadable teststuffstash/agent-runtime#{n}"]


def go(tmp_path, touches: str | None = "docs/intake/scan.md", stdin: str | None = None, env: dict | None = None, w: World | None = None, **kw):
    e = {**(files(tmp_path) if not env or "SCAN_PIN_ONLY_LINT" not in env or len(env) == 1 else {}), **(env or {})}
    return run(w or board(touches), tmp_path, (stdin if stdin is not None else UNIT.format(clause="queued-dispatch", cls="build") + "\n"), e, **kw)


def test_other_lines_unchanged_in_order(tmp_path):
    lines = ["hold transient pr-cap-per-base teststuffstash/homelab#1 x", "unit queued-dispatch|homelab|issue-3887|build goal/x", "not a unit line",
             "unit c4c5-redispatch|homelab|issue-3887|build goal/x"]
    r = go(tmp_path, "agents/coordinator/", "\n".join(lines) + "\n")
    assert r.rc == 0
    assert r.stdout.splitlines() == [lines[0], GUARDED_HOLD, lines[2], lines[3]]


def test_second_unit_line_in_order(tmp_path):
    a, b = UNIT.format(clause="queued-dispatch", cls="build"), "unit queued-dispatch|homelab|issue-3887|build goal/y"
    r = go(tmp_path, "docs/intake/scan.md", f"{a}\n{b}\n")
    assert r.stdout.splitlines() == [a, b]


def test_unit_whose_issue_is_not_listed(tmp_path):
    line = "unit queued-dispatch|homelab|issue-999999|build goal/x"
    r = go(tmp_path, stdin=line + "\n")
    assert r.rc == 0 and r.stdout.splitlines() == [line]


def test_goal_class_is_held_as_build(tmp_path):
    r = go(tmp_path, "agents/coordinator/", UNIT.format(clause="queued-dispatch", cls="goal") + "\n")
    assert r.stdout.splitlines() == [GUARDED_HOLD]


def test_both_files_without_a_line(tmp_path):
    r = go(tmp_path, env=files(tmp_path, NO_LINE, NO_LINE))
    assert r.stdout.splitlines() == [f"hold structural guarded-set-unreadable {R}"]


def test_missing_guarded_file(tmp_path):
    r = go(tmp_path, env={"SCAN_PIN_ONLY_LINT": str(tmp_path / "absent.sh")})
    assert r.stdout.splitlines() == [f"hold structural guarded-set-unreadable {R}"]


def test_double_quoted_governance_line(tmp_path):
    r = go(tmp_path, env=files(tmp_path, FOUR, 'GOVERNANCE="^(policy/)"\n'))
    assert r.stdout.splitlines() == [f"hold structural governance-set-unreadable {R}"]


def test_unit_naming_no_issue_stops(tmp_path):
    r = go(tmp_path, stdin="unit queued-dispatch|homelab|pr-12|build goal/x\n")
    assert r.rc == 4 and r.stdout == "" and r.stderr.startswith("UNREADABLE: ")


def test_failing_footprint_script_stops(tmp_path):
    (tmp_path / "fp.sh").write_text("exit 2\n")
    r = go(tmp_path, "agents/coordinator/", env={"SCAN_FOOTPRINT_SH": str(tmp_path / "fp.sh")}, scrub=())
    assert r.rc == 4 and r.stdout == ""


def test_default_files_under_the_footprint_scripts_root(tmp_path):
    (tmp_path / "agents").mkdir()
    (tmp_path / "scripts").mkdir()
    shutil.copy(footprint_script(), tmp_path / "agents" / "footprint.sh")
    (tmp_path / "scripts" / "pin-only-lint.sh").write_text(FOUR)
    (tmp_path / "scripts" / "governance-lint.sh").write_text(THREE)
    (tmp_path / "CODEOWNERS").write_text("")
    r = run(board("agents/coordinator/"), tmp_path, UNIT.format(clause="queued-dispatch", cls="build") + "\n",
            {"SCAN_FOOTPRINT_SH": str(tmp_path / "agents" / "footprint.sh"), "CLASSIFY_CODEOWNERS": str(tmp_path / "CODEOWNERS")},
            scrub=("SCAN_PIN_ONLY_LINT", "CLASSIFY_GOVERNANCE_LINT", "SCAN_ISSUE_BODY"))
    assert r.stdout.splitlines() == [GUARDED_HOLD]
