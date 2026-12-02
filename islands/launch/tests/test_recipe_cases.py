"""The 6 labelled LAUNCH-DISPATCH-RECIPE cases (homelab#4042): one per row of "Selection and splice".

id = the row's description cell; label, sibling and recipe_shape are read from the page at collection.
`agents/recipe-lint.sh` is called in place as the parse check.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import allure
import pytest

from conftest import REPO, rule
from launch.recipe import Recipe, Refusal, choose_recipe
from page import table_under

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
ROWS = table_under("Selection and splice", page=DISPATCH)
CASES = {r.id: r for r in ROWS}

CARD = "## Environment\n- fact one\n- fact two"
CARD_AT = "".join(f"  {c}\n" for c in CARD.split("\n"))
MARKER_FIX = "version: 1.0.0\ntitle: fix\ninstructions: |\n  {{PLATFORM_ENV_CARD}}\n  Do the task.\n"
SHAPES = {
    "marker": MARKER_FIX,
    "instructions: only": "version: 1.0.0\ntitle: fix\ninstructions: |\n  Do the task.\n",
    "neither": "version: 1.0.0\ntitle: fix\nprompt: do the task\n",
    "unparseable": "version: 1.0.0\n\ttitle: fix\ninstructions: |\n  {{PLATFORM_ENV_CARD}}\n",
}
BUILD = "version: 1.0.0\ntitle: build\ninstructions: |\n  {{PLATFORM_ENV_CARD}}\n  Do the task.\n"
REPRODUCE = f"bash {REPO}/agents/recipe-lint.sh"


def _lint_in(tmp_path: Path):
    def lint(text: str) -> tuple[int, str]:
        f = tmp_path / "lint-input.yaml"
        f.write_text(text, encoding="utf-8")
        p = subprocess.run(["bash", f"{REPO}/agents/recipe-lint.sh", str(f)], capture_output=True, text=True)
        err = p.stderr.splitlines()
        return p.returncode, err[0] if err else ""
    return lint


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-DISPATCH-RECIPE"), id=i) for i in CASES])
def test_recipe_selection_and_splice(case_id: str, tmp_path: Path) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    d = tmp_path / ".agents"
    d.mkdir()
    fix = d / "fix.yaml"
    fix.write_text(SHAPES[row["recipe_shape"]], encoding="utf-8")
    if row["sibling"] == "yes":
        (d / "build.yaml").write_text(BUILD, encoding="utf-8")
    labels = [] if row["label"] == "none" else [row["label"]]
    with allure.step(f"when labels are {labels} and the recipe is {row['recipe_shape']}"):
        result = choose_recipe(str(fix), labels, CARD, lambda p: Path(p).exists(),
                               lambda p: Path(p).read_text(encoding="utf-8"), _lint_in(tmp_path), REPRODUCE)
    with allure.step(f"then exit {row['rc?']}"):
        if row["rc?"] == "2":
            assert isinstance(result, Refusal) and result.rc == 2
            assert result.stderr.startswith("FATAL: ")
            assert result.stderr.endswith(f" (reproduce: {REPRODUCE} {fix})")
            assert row["recipe?"] == "—" and row["card?"] == "—"
            return
        assert isinstance(result, Recipe)
    with allure.step(f"then the recipe is {row['recipe?']}"):
        assert Path(result.path).name == row["recipe?"]
    with allure.step(f"then the card goes {row['card?']}"):
        base = BUILD if row["recipe?"] == "build.yaml" else SHAPES[row["recipe_shape"]]
        if row["card?"] == "at the marker":
            assert result.card == "marker"
            assert result.text == base.replace("  {{PLATFORM_ENV_CARD}}\n", CARD_AT)
        elif row["card?"] == "after instructions:":
            assert result.card == "instructions"
            assert f"instructions: |\n{CARD_AT}\n  Do the task." in result.text
        else:
            assert row["card?"] == "none (WARN)"
            assert result.card == "none" and result.text == base
            assert result.lines == [f"WARN: {result.path} has no {{{{PLATFORM_ENV_CARD}}}} marker and no "
                                    "instructions: key — this ride goes without the environment card"]
    if case_id == "a task class without its recipe":
        sibling = str(d / "docs.yaml")
        assert f"→ task/docs: no {sibling} — riding the default {fix}" in result.lines
