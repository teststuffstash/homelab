"""A splice that breaks the YAML falls back to the un-carded recipe — no rule() label."""

from __future__ import annotations

from launch.recipe import Recipe, choose_recipe

TEXT = "title: x\ninstructions: |\n  {{PLATFORM_ENV_CARD}}\n  go\n"
WARN = ("WARN: the environment-card splice broke /r/fix.yaml's YAML — riding the un-carded recipe "
        "(launcher bug, not repo content)")


def test_a_splice_that_breaks_the_yaml_rides_uncarded() -> None:
    calls = iter([(0, ""), (1, "recipe-lint: FAIL x")])
    result = choose_recipe("/r/fix.yaml", [], "c", lambda _p: True, lambda _p: TEXT,
                           lambda _t: next(calls), "lint")
    assert result == Recipe("/r/fix.yaml", TEXT, "none", [WARN])
