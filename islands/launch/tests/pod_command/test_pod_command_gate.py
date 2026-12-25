"""Gate checks of LAUNCH-POD-HARNESS-CMD — carry no rule() label."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from pod_command_rows import (
    COMMAND_ROWS,
    ISSUE,
    ORDER_ROWS,
    RECIPE,
    RUN_ROWS,
    WHICH_ROWS,
    assert_row_per_case,
    case_ids,
    missing_and_extra,
    parts,
)

from conftest import REPO
from launch.pod_command import Dispatch, PodCommand, pod_command

CALLER = "mkdir -p /work/context; "


def _build(harness: str = "claude", wire: str = "m", mcp: str | None = None, base: str = "master", caller: str = "",
           turns: str | None = None, ctx: int | None = None) -> PodCommand:
    built = pod_command(Dispatch(harness, wire, ctx), RECIPE, ISSUE, base, mcp, caller, turns)
    assert isinstance(built, PodCommand)
    return built


def test_every_row_has_a_case_and_every_case_a_row() -> None:
    import test_pod_command_cases as cases

    assert (len(COMMAND_ROWS), len(ORDER_ROWS), len(WHICH_ROWS)) == (12, 4, 5)
    assert_row_per_case(COMMAND_ROWS, case_ids(cases.test_command_per_harness))
    assert_row_per_case(ORDER_ROWS, case_ids(cases.test_order_of_the_command))
    assert_row_per_case(WHICH_ROWS, case_ids(cases.test_which_harness_runs))
    assert len(RUN_ROWS) == 10
    assert_row_per_case(RUN_ROWS, case_ids(cases.test_command_of_a_command_ride))
    assert len(cases._REAL_BASH) == 3  # the first row and both opencode rows


def test_a_row_without_a_case_and_a_case_without_a_row_are_found() -> None:
    row = next(iter(WHICH_ROWS.values()))
    rows = {**WHICH_ROWS, "a row nobody wrote a case for": row}
    assert missing_and_extra(rows, set(WHICH_ROWS)) == ({"a row nobody wrote a case for"}, set())
    with pytest.raises(AssertionError, match="rows without a case"):
        assert_row_per_case(rows, set(WHICH_ROWS))
    with pytest.raises(AssertionError, match="cases without a row"):
        assert_row_per_case(WHICH_ROWS, set(WHICH_ROWS) | {"a case nobody wrote a row for"})


@pytest.mark.parametrize("caller", ["", CALLER], ids=["no caller text", "a caller's text"])
@pytest.mark.parametrize("harness", ["claude", "goose", "opencode", "codex"])
def test_bash_accepts_the_whole_command(harness: str, caller: str) -> None:
    for mcp in (None, "https://mcp.example.test/a'b"):
        command = _build(harness, "m'x", mcp, "goal/a'b", caller).command
        done = subprocess.run(["bash", "-n"], input=command, text=True, capture_output=True, check=False)
        assert done.returncode == 0, done.stderr


def _words(shell: str) -> list[str]:
    """What the shell reads out of `shell`: the arguments of every stubbed program (NUL-separated)."""
    stubs = "".join(f'{n}() {{ printf "%s\\0" "$@"; }}; ' for n in ("claude", "goose", "opencode", "agent-codex"))
    done = subprocess.run(["bash", "-c", stubs + shell], capture_output=True, text=True, check=True)
    return done.stdout.split("\0")[:-1]


def test_a_quote_in_the_mcp_address_stays_one_word_for_goose_and_codex() -> None:
    mcp = "https://mcp.example.test/a'b; echo pwned"
    goose = _words(parts(_build("goose", mcp=mcp).command).harness_cmd)
    assert goose[-2:] == ["--with-streamable-http-extension", mcp]
    codex = parts(_build("codex", mcp=mcp).command).harness_cmd
    shell = "agent-codex() { printf '%s' \"$CODEX_MCP_URL\"; }; " + codex
    assert subprocess.run(["bash", "-c", shell], capture_output=True, text=True, check=True).stdout == mcp


def test_a_quote_in_the_base_is_read_back_unchanged() -> None:
    base = "goal/it's; echo pwned"
    group = parts(_build(base=base).command).group
    export = re.search(r"export PATH=\S+ PR_OPEN_BASE='(?:[^']|'\\'')*'; ", group)[0]
    out = subprocess.run(["bash", "-c", export + 'printf "%s" "$PR_OPEN_BASE"'], capture_output=True, text=True, check=True)
    assert out.stdout == base


def test_a_quote_in_the_opencode_model_is_read_back_unchanged() -> None:
    cmd = parts(_build("opencode", wire="it's; echo pwned").command).harness_cmd
    got = _words(cmd)
    assert got[:3] == ["run", "-m", "gateway/it's; echo pwned"]


def test_the_callers_text_is_put_in_as_it_is_and_no_separator_is_added() -> None:
    built = _build(caller="mkdir -p /work/context")  # no separator of its own: none is added for it
    assert built.group.startswith(built.pr_open + "mkdir -p /work/context" + built.recipe_write)


def test_pr_open_is_the_checkouts_file_read_in_place() -> None:
    import base64

    got = dict(parts(_build().command).writes)["/work/bin/pr-open"].encode("utf-8")
    assert got == (REPO / "agents" / "pr-open.sh").read_bytes()
    assert base64.b64decode(base64.b64encode(got)) == got
    source = (Path(__file__).resolve().parents[2] / "src" / "launch" / "pod_command.py").read_text(encoding="utf-8")
    assert "base64 -d" in source and "#!/" not in source  # the module holds no copy of the file's text


@pytest.mark.parametrize("value", ["٣", "+5", " 5", "5\n", "1.5", "-1", "00", "0", "", "0x10"])
def test_a_turn_limit_that_is_not_digits_of_one_or_more_is_not_passed_on(value: str) -> None:
    assert "--max-turns 200 " in _build(turns=value).command


@pytest.mark.parametrize("value", ["1", "40", "007"])
def test_a_turn_limit_of_digits_is_passed_on(value: str) -> None:
    assert f"--max-turns {value} " in _build(turns=value).command


def test_the_window_stands_only_when_the_dispatch_declares_it() -> None:
    assert "CLAUDE_CODE_MAX_CONTEXT_TOKENS" not in _build("claude").command
    assert "CLAUDE_CODE_MAX_CONTEXT_TOKENS=1000000 claude -p" in _build("claude", ctx=1000000).command


def test_a_command_ride_takes_no_recipe_and_a_recipe_ride_needs_one() -> None:
    with pytest.raises(ValueError):
        pod_command(Dispatch("claude", "m"), RECIPE, ISSUE, "master", None, "", None, run="true")
    with pytest.raises(ValueError):
        pod_command(Dispatch("claude", "m"), None, ISSUE, "master", None, "", None)


def test_a_command_ride_joins_the_parts_of_a_pod() -> None:
    from pod_manifest_rows import parts as pod_parts

    url = "https://github.com/teststuffstash/circles-iac.git"
    p = pod_parts(harness="opencode", mode="argv-fallback", flags=["--task", "canary-x", "--context-repo", url])
    command = pod_command(Dispatch("opencode", "the-model"), None, None, "master", None, "", None, run="opencode run x")
    assert isinstance(command, PodCommand)
    joined = p.join(command=command)
    assert joined.rc == 0
    got = joined.manifest["spec"]["containers"][0]["args"][2]
    assert p.bundle.command_text and p.setup.clones
    caller = p.bundle.command_text + p.setup.clones
    assert got == command.command.replace("set +e; { ", "set +e; { " + caller, 1)


def test_an_unknown_harness_and_a_non_numeric_issue_are_not_built() -> None:
    with pytest.raises(ValueError):
        pod_command(Dispatch("gemini", "m"), RECIPE, ISSUE, "master", None, "", None)
    with pytest.raises(ValueError):
        pod_command(Dispatch("goose", "m"), RECIPE, "19; rm -rf /", "master", None, "", None)
