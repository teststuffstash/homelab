"""Gate checks of the argv cases — carry no rule() label."""

from __future__ import annotations

from launch.argv import FLAGS, Params, Refusal, parse_argv
from test_argv_cases import CASES, ROWS


def test_every_argv_row_has_a_case_and_every_case_a_row() -> None:
    assert len(ROWS) == 4 and set(CASES) == {r.id for r in ROWS}


def test_every_schema_flag_is_known_and_boolean_flags_take_no_value() -> None:
    import json
    from pathlib import Path

    schema = json.loads((Path(__file__).resolve().parent.parent / "specs" / "dispatch.schema.json").read_text())
    props = schema["properties"]["argv"]["properties"]
    flags = {"--" + k.replace("_", "-"): v for k, v in props.items() if k != "repo"}
    assert set(flags) == set(FLAGS)
    for flag, spec in flags.items():
        assert FLAGS[flag][1] == (spec.get("type") != "boolean")


def test_flags_are_parsed_and_context_repo_repeats() -> None:
    p = parse_argv(["--task", "issue-1", "--docker", "--context-repo", "https://a", "--context-repo", "https://b",
                    "--no-arm"])
    assert isinstance(p, Params) and p.round == "1" and p.task == "issue-1"
    assert p.docker and p.no_arm and p.context_repo == ["https://a", "https://b"]
    assert p.goose_max_turns is None


def test_an_unknown_flag_after_good_ones_is_refused() -> None:
    assert parse_argv(["--task", "issue-1", "--help"]) == Refusal(2, "unknown arg: --help")
