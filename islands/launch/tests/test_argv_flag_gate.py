"""Gate checks of the flag cases — carry no rule() label."""

from __future__ import annotations

import json
import re
import shlex

import jsonschema

from launch.argv import Refusal, parse_argv
from page import table_under
from test_argv_cases import ROWS as LEFT_BEHIND
from test_argv_flag_cases import DISPATCH, LEAVES, REFUSES, parse_params_cell

SCHEMA = json.loads((DISPATCH.parent / "dispatch.schema.json").read_text())
ARGV = SCHEMA["properties"]["argv"]["properties"]
STDERR = SCHEMA["properties"]["stderr"]["anyOf"]


def test_every_flag_row_has_a_case_and_every_case_a_row() -> None:
    assert len(LEAVES) == len(table_under("What each flag leaves", page=DISPATCH)) == 16
    assert len(REFUSES) == len(table_under("An argument the parse refuses", page=DISPATCH)) == 21


def _validate(name: str, value: object) -> bool:
    try:
        jsonschema.validate(value, ARGV[name])
    except jsonschema.ValidationError:
        return False
    return True


def _typed(name: str, value: object) -> object:
    return int(value) if name in ("round", "max_turns") else value


def test_every_params_value_passes_its_schema_type() -> None:
    for row in LEAVES.values():
        for name, value in parse_params_cell(row["params?"]).items():
            assert _validate(name, _typed(name, value) if not isinstance(value, bool) else value), (row.id, name)


def test_every_bad_value_row_fails_its_schema_type() -> None:
    seen = 0
    for row in REFUSES.values():
        m = re.match(r"bad value for (--[a-z-]+): ", row["stderr?"])
        if not m:
            continue
        seen += 1
        args = shlex.split(row["argv"])
        flag = m.group(1)
        value = args[args.index(flag) + 1]
        name = flag[2:].replace("-", "_")
        if name == "context_repo":
            value = [value]
        elif name in ("round", "max_turns") and re.fullmatch("[0-9]+", value):
            value = int(value)
        assert not _validate(name, value), row.id
    assert seen == 16


def test_every_stderr_line_matches_a_schema_pattern_of_this_requirement() -> None:
    pats = [re.compile(a["pattern"]) for a in STDERR if "LAUNCH-DISPATCH-ARGV" in a["x-requirements"]]
    lines = [r["stderr?"] for r in [*LEFT_BEHIND, *LEAVES.values(), *REFUSES.values()] if r["stderr?"] != "—"]
    assert lines and all(any(p.match(line) for p in pats) for line in lines)


def test_a_leading_zero_is_the_number_the_digits_spell_and_a_sign_is_refused() -> None:
    assert parse_argv(["--round", "02"]) == parse_argv(["--round", "2"])
    assert parse_argv(["--max-turns", "007"]) == parse_argv(["--max-turns", "7"])
    assert parse_argv(["--round", "+2"]) == Refusal(2, "bad value for --round: +2")
