"""specs/islands.md — one rule()-labelled case per row (LIST, RESOLVE, CLAIMS); every case runs the real script.

Expected values are literals, each read off the page's row (the comment names it). A CLAIMS case takes its
claims file from the recorded world specs/worlds/claims-2026-12-15.json, or writes the one its row states.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import allure
import pytest

import decl
import run
from conftest import rule

SELECT = "intake-select.sh"
NOT_LISTED = "has no facts file (docs/intake/{0}.md) — not listed"
HOMELAB = "teststuffstash/homelab"


def _tree(tmp_path: Path, facts: list[str]) -> Path:
    """A copy of the selector alone in an empty tree, plus the named empty facts files."""
    script = tmp_path / "islands" / "intake" / "scripts" / SELECT
    script.parent.mkdir(parents=True)
    shutil.copy(decl.REPO / "islands" / "intake" / "scripts" / SELECT, script)
    for name in facts:
        f = tmp_path / "docs" / "intake" / f"{name}.md"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("", encoding="utf-8")
    return script


def _in_copy(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", str(script), *args], capture_output=True, text=True, check=False,
                          env=run.clean_env())


def _assert_listed_from_checkout(r: subprocess.CompletedProcess[str]) -> None:
    # rows every-listed-island-has-a-facts-file / reads-the-checkout-only: one name per line, none twice,
    # gateway first, each name has docs/intake/<name>.md; stderr empty; exit 0.
    assert r.returncode == 0, r.stderr
    assert r.stderr == ""
    names = r.stdout.splitlines()
    assert names and names[0] == "gateway"
    assert len(names) == len(set(names))
    for n in names:
        assert (decl.REPO / "docs" / "intake" / f"{n}.md").is_file(), f"{n} has no facts file"


# ── INTAKE-ISLANDS-LIST ────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("desc", [pytest.param("every-listed-island-has-a-facts-file",
                                               marks=rule("INTAKE-ISLANDS-LIST"),
                                               id="every-listed-island-has-a-facts-file")])
def test_every_listed_island_has_a_facts_file(desc: str) -> None:
    allure.dynamic.title(desc)
    _assert_listed_from_checkout(run.script(SELECT, "--list-islands"))


@pytest.mark.parametrize("desc", [pytest.param("island-without-facts-file-left-out",
                                               marks=rule("INTAKE-ISLANDS-LIST"),
                                               id="island-without-facts-file-left-out")])
def test_island_without_facts_file_left_out(desc: str, tmp_path: Path) -> None:
    # row island-without-facts-file-left-out: stdout gateway, retro; every stderr line is a `not listed`
    # line, one names scan; exit 0.
    allure.dynamic.title(desc)
    r = _in_copy(_tree(tmp_path, ["gateway", "retro"]), "--list-islands")
    assert r.returncode == 0
    assert r.stdout.splitlines() == ["gateway", "retro"]
    lines = r.stderr.splitlines()
    assert lines
    for line in lines:
        assert line.startswith("intake-select: '") and line.endswith("' " + NOT_LISTED.format(line.split("'")[1]))
    assert "scan" in [line.split("'")[1] for line in lines]


@pytest.mark.parametrize("desc", [pytest.param("facts-file-without-a-table-row-lists-nothing",
                                               marks=rule("INTAKE-ISLANDS-LIST"),
                                               id="facts-file-without-a-table-row-lists-nothing")])
def test_facts_file_without_a_table_row(desc: str, tmp_path: Path) -> None:
    # row facts-file-without-a-table-row-lists-nothing: the tree above plus docs/intake/commons.md;
    # stdout gateway, retro; every stderr line a `not listed` line, none names commons.
    allure.dynamic.title(desc)
    r = _in_copy(_tree(tmp_path, ["gateway", "retro", "commons"]), "--list-islands")
    assert r.returncode == 0
    assert r.stdout.splitlines() == ["gateway", "retro"]
    lines = r.stderr.splitlines()
    assert lines
    for line in lines:
        assert line.startswith("intake-select: '") and line.endswith("' " + NOT_LISTED.format(line.split("'")[1]))
    assert "commons" not in [line.split("'")[1] for line in lines]


@pytest.mark.parametrize("desc", [pytest.param("reads-the-checkout-only", marks=rule("INTAKE-ISLANDS-LIST"),
                                               id="reads-the-checkout-only")])
def test_reads_the_checkout_only(desc: str, tmp_path: Path) -> None:
    # row reads-the-checkout-only: gh, kubectl, s5cmd first on PATH, each recording its call and refusing;
    # no GH_TOKEN; the checkout's list; tools called: none.
    allure.dynamic.title(desc)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    calls = bindir / "calls"
    for tool in ("gh", "kubectl", "s5cmd"):
        t = bindir / tool
        t.write_text(f"#!/bin/sh\necho {tool} >> {calls}\nexit 1\n", encoding="utf-8")
        t.chmod(0o755)
    r = run.script(SELECT, "--list-islands", env={"PATH": str(bindir) + os.pathsep + os.environ["PATH"]})
    _assert_listed_from_checkout(r)
    assert not calls.exists(), f"a tool was called: {calls.read_text()}"


# ── INTAKE-ISLANDS-RESOLVE ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("desc", [pytest.param("platform-island", marks=rule("INTAKE-ISLANDS-RESOLVE"),
                                               id="platform-island")])
def test_platform_island(desc: str) -> None:
    # row platform-island.
    allure.dynamic.title(desc)
    r = run.script(SELECT, "--resolve", "--island", "router-pair")
    assert r.stdout == ('{"island":"router-pair","kind":"platform","repo":"' + HOMELAB
                        + '","facts":"docs/intake/router-pair.md"}\n')
    assert r.stderr == ""
    assert r.returncode == 0


@pytest.mark.parametrize("desc", [pytest.param("platform-island-without-facts-file",
                                               marks=rule("INTAKE-ISLANDS-RESOLVE"),
                                               id="platform-island-without-facts-file")])
def test_platform_island_without_facts_file(desc: str, tmp_path: Path) -> None:
    # row platform-island-without-facts-file: scan resolves though only gateway.md exists.
    allure.dynamic.title(desc)
    r = _in_copy(_tree(tmp_path, ["gateway"]), "--resolve", "--island", "scan")
    assert r.stdout == ('{"island":"scan","kind":"platform","repo":"' + HOMELAB
                        + '","facts":"docs/intake/scan.md"}\n')
    assert r.stderr == ""
    assert r.returncode == 0


@pytest.mark.parametrize("desc", [pytest.param("unknown-name", marks=rule("INTAKE-ISLANDS-RESOLVE"),
                                               id="unknown-name")])
def test_unknown_name(desc: str) -> None:
    # row unknown-name.
    allure.dynamic.title(desc)
    r = run.script(SELECT, "--resolve", "--island", "nosuch")
    assert r.stdout == ""
    assert r.stderr.splitlines() == ["intake-select: island 'nosuch' resolves to nothing — no row in the "
                                     "island table, and not a <stack>/<repo> name"]
    assert r.returncode == 2


@pytest.mark.parametrize("desc", [pytest.param("stack-name-without-claims", marks=rule("INTAKE-ISLANDS-RESOLVE"),
                                               id="stack-name-without-claims")])
def test_stack_name_without_claims(desc: str) -> None:
    # row stack-name-without-claims.
    allure.dynamic.title(desc)
    r = run.script(SELECT, "--resolve", "--island", "alpha/alpha-app")
    assert r.stdout == ""
    assert r.stderr.splitlines() == ["intake-select: island 'alpha/alpha-app' is a stack island — it needs "
                                     "--claims <file>"]
    assert r.returncode == 2


# ── INTAKE-ISLANDS-CLAIMS ──────────────────────────────────────────────────────────────────────

WORLD = decl.REPO / "islands" / "intake" / "specs" / "worlds" / "claims-2026-12-15.json"
# Legend `alpha-beta`: a claims list in the shape of the recorded answer, beta before alpha.
ALPHA_BETA = {"apiVersion": "v1", "kind": "List", "items": [
    {"apiVersion": "platform.teststuff.net/v1alpha1", "kind": "AgentStack", "metadata": {"name": "beta"},
     "spec": {"repos": [{"name": "beta-web", "intake": {"facts": "docs/intake.md"}},
                        {"name": "beta-svc", "intake": {"facts": "docs/intake/facts.md"}}]}},
    {"apiVersion": "platform.teststuff.net/v1alpha1", "kind": "AgentStack", "metadata": {"name": "alpha"},
     "spec": {"repos": [{"name": "alpha-iac"},
                        {"name": "alpha-app", "intake": {"facts": "docs/intake.md"}}]}}]}
NO_CLAIM = ("intake-select: island '{0}' resolves to nothing — no claim declares repos[].intake.facts "
            "under that stack/repo name")


def _world_claims(tmp_path: Path) -> str:
    """The claims file of world claims-2026-12-15: the recorded answer's body, written whole."""
    f = tmp_path / "claims.json"
    f.write_text(json.dumps(json.loads(WORLD.read_text(encoding="utf-8"))["response"]["body"]), encoding="utf-8")
    return str(f)


def _alpha_beta(tmp_path: Path) -> str:
    f = tmp_path / "claims.json"
    f.write_text(json.dumps(ALPHA_BETA), encoding="utf-8")
    return str(f)


def _platform_names() -> str:
    """What --list-islands prints in the checkout without --claims."""
    r = run.script(SELECT, "--list-islands")
    assert r.returncode == 0 and r.stdout
    return r.stdout


@pytest.mark.parametrize("desc", [pytest.param("recorded-claims-list", marks=rule("INTAKE-ISLANDS-CLAIMS"),
                                               id="recorded-claims-list")])
def test_recorded_claims_list(desc: str, tmp_path: Path) -> None:
    # row recorded-claims-list.
    allure.dynamic.title(desc)
    r = run.script(SELECT, "--list-islands", "--claims", _world_claims(tmp_path))
    assert r.stdout == _platform_names() + "oracle/oracle-fleet\n"
    assert r.stderr == ""
    assert r.returncode == 0


@pytest.mark.parametrize("desc", [pytest.param("recorded-stack-island", marks=rule("INTAKE-ISLANDS-CLAIMS"),
                                               id="recorded-stack-island")])
def test_recorded_stack_island(desc: str, tmp_path: Path) -> None:
    # row recorded-stack-island.
    allure.dynamic.title(desc)
    r = run.script(SELECT, "--resolve", "--island", "oracle/oracle-fleet", "--claims", _world_claims(tmp_path),
                   env={"ORG": ""})
    assert r.stdout == ('{"island":"oracle/oracle-fleet","kind":"stack","repo":"teststuffstash/oracle-fleet",'
                        '"facts":"docs/intake.md"}\n')
    assert r.stderr == ""
    assert r.returncode == 0


@pytest.mark.parametrize("desc", [pytest.param("platform-stack-declares-no-island",
                                               marks=rule("INTAKE-ISLANDS-CLAIMS"),
                                               id="platform-stack-declares-no-island")])
def test_platform_stack_declares_no_island(desc: str, tmp_path: Path) -> None:
    # row platform-stack-declares-no-island.
    allure.dynamic.title(desc)
    r = run.script(SELECT, "--resolve", "--island", "platform/homelab", "--claims", _world_claims(tmp_path))
    assert r.stdout == ""
    assert r.stderr.splitlines() == [NO_CLAIM.format("platform/homelab")]
    assert r.returncode == 2


@pytest.mark.parametrize("desc", [pytest.param("claimed-islands-after-the-platform's",
                                               marks=rule("INTAKE-ISLANDS-CLAIMS"),
                                               id="claimed-islands-after-the-platform's")])
def test_claimed_islands_after_the_platforms(desc: str, tmp_path: Path) -> None:
    # row claimed-islands-after-the-platform's.
    allure.dynamic.title(desc)
    r = run.script(SELECT, "--list-islands", "--claims", _alpha_beta(tmp_path))
    assert r.stdout == _platform_names() + "alpha/alpha-app\nbeta/beta-svc\nbeta/beta-web\n"
    assert r.stderr == ""
    assert r.returncode == 0


@pytest.mark.parametrize("desc", [pytest.param("claims-file-not-a-list", marks=rule("INTAKE-ISLANDS-CLAIMS"),
                                               id="claims-file-not-a-list")])
def test_claims_file_not_a_list(desc: str, tmp_path: Path) -> None:
    # row claims-file-not-a-list.
    allure.dynamic.title(desc)
    f = tmp_path / "claims.json"
    f.write_text("not json\n", encoding="utf-8")
    r = run.script(SELECT, "--list-islands", "--claims", str(f))
    assert r.stdout == _platform_names()
    assert r.stderr.splitlines() == [f"intake-select: --claims {f} is unreadable or not a claims list"]
    assert r.returncode == 2


@pytest.mark.parametrize("desc", [pytest.param("stack-island", marks=rule("INTAKE-ISLANDS-CLAIMS"),
                                               id="stack-island")])
def test_stack_island(desc: str, tmp_path: Path) -> None:
    # row stack-island.
    allure.dynamic.title(desc)
    r = run.script(SELECT, "--resolve", "--island", "alpha/alpha-app", "--claims", _alpha_beta(tmp_path),
                   env={"ORG": ""})
    assert r.stdout == ('{"island":"alpha/alpha-app","kind":"stack","repo":"teststuffstash/alpha-app",'
                        '"facts":"docs/intake.md"}\n')
    assert r.stderr == ""
    assert r.returncode == 0


@pytest.mark.parametrize("desc", [pytest.param("org-from-the-environment", marks=rule("INTAKE-ISLANDS-CLAIMS"),
                                               id="org-from-the-environment")])
def test_org_from_the_environment(desc: str, tmp_path: Path) -> None:
    # row org-from-the-environment.
    allure.dynamic.title(desc)
    r = run.script(SELECT, "--resolve", "--island", "beta/beta-svc", "--claims", _alpha_beta(tmp_path),
                   env={"ORG": "otherorg"})
    assert r.stdout == ('{"island":"beta/beta-svc","kind":"stack","repo":"otherorg/beta-svc",'
                        '"facts":"docs/intake/facts.md"}\n')
    assert r.stderr == ""
    assert r.returncode == 0


@pytest.mark.parametrize("desc", [pytest.param("repo-without-the-field", marks=rule("INTAKE-ISLANDS-CLAIMS"),
                                               id="repo-without-the-field")])
def test_repo_without_the_field(desc: str, tmp_path: Path) -> None:
    # row repo-without-the-field.
    allure.dynamic.title(desc)
    r = run.script(SELECT, "--resolve", "--island", "alpha/alpha-iac", "--claims", _alpha_beta(tmp_path))
    assert r.stdout == ""
    assert r.stderr.splitlines() == [NO_CLAIM.format("alpha/alpha-iac")]
    assert r.returncode == 2
