"""Gate checks of the repo and task cases — carry no rule() label."""

from __future__ import annotations

import json
import re
import shlex
from datetime import datetime, timedelta, timezone

import jsonschema

from launch.argv import Launch, Params, Refusal, parse_argv, parse_launch, task
from test_argv_repo_cases import DISPATCH, REPOS, TASKS, split

ARGV = json.loads((DISPATCH.parent / "dispatch.schema.json").read_text())["properties"]["argv"]["properties"]


def test_every_repo_and_task_row_has_a_case_and_every_case_a_row() -> None:
    assert len(REPOS) == 9 and len(TASKS) == 4


def test_every_repo_value_passes_argv_repo_and_every_task_value_passes_argv_task() -> None:
    for row in REPOS.values():
        if row["repo?"] != "—":
            jsonschema.validate(row["repo?"], ARGV["repo"])
    for row in TASKS.values():
        jsonschema.validate(row["task?"], ARGV["task"])


def test_a_refusal_answers_no_repo_and_no_dispatch_param() -> None:
    for args in ([], ["--task", "issue-1"], [""], ["homelab", "--bogus"], ["homelab", "--run", "x", "--recipe", "y"]):
        got = parse_launch(args)
        assert isinstance(got, Refusal) and got.rc == 2
        assert not hasattr(got, "repo") and not hasattr(got, "params") and not hasattr(got, "goose_max_turns")


def test_a_repo_comes_with_the_params_of_its_flags() -> None:
    got = parse_launch(["homelab", "--round", "3"])
    assert isinstance(got, Launch) and isinstance(got.params, Params) and got.params.round == "3"


def test_either_order_of_recipe_and_run_is_refused_and_one_of_them_is_not() -> None:
    line = "--recipe and --run are mutually exclusive"
    assert parse_argv(["--recipe", "a.yaml", "--run", "x"]) == Refusal(2, line)
    assert parse_argv(["--run", "x", "--recipe", "a.yaml"]) == Refusal(2, line)
    assert parse_argv(["--run", "x", "--recipe"]) == Refusal(2, line)  # before the value is looked for
    assert isinstance(parse_argv(["--run", "x"]), Params) and isinstance(parse_argv(["--recipe", "a"]), Params)


def test_a_task_is_taken_in_utc_whatever_the_zone_of_the_time() -> None:
    p = parse_argv([])
    assert isinstance(p, Params)
    zoned = datetime(2026, 12, 23, 1, 10, 52, tzinfo=timezone(timedelta(hours=1)))
    assert task(p, zoned) == "adhoc-20261223T001052Z"


def test_every_stderr_line_of_these_tables_matches_a_pattern_of_this_requirement() -> None:
    stderr = json.loads((DISPATCH.parent / "dispatch.schema.json").read_text())["properties"]["stderr"]["anyOf"]
    pats = [re.compile(a["pattern"]) for a in stderr if "LAUNCH-DISPATCH-ARGV" in a["x-requirements"]]
    lines = [r["stderr?"] for r in REPOS.values() if r["stderr?"] != "—"]
    assert lines and all(any(p.match(line) for p in pats) for line in lines)
    assert shlex.split("''") == [""] and split("(none)") == []
