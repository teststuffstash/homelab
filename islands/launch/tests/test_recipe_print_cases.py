"""The 15 labelled LAUNCH-DISPATCH-RECIPE cases of "The class and the marker" and "What a choice prints" (#5058).

id = the row's description cell. Every expected cell is read from the page at collection; `lines?`,
`marker_lines`, `text_left?` and the failing check lines are read raw (backticks kept) so each backticked
item is one item.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import allure
import pytest

from conftest import REPO, rule
from launch.recipe import Recipe, Refusal, choose_recipe

DISPATCH = Path(__file__).resolve().parent.parent / "specs" / "dispatch.md"
CARD = "## Environment\n- fact"
REPRODUCE = "bash agents/recipe-lint.sh"
MARKER = "{{PLATFORM_ENV_CARD}}"


def raw_table(heading: str) -> list[dict[str, str]]:
    lines = DISPATCH.read_text(encoding="utf-8").splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.strip() == f"#### {heading}")
    rows: list[list[str]] = []
    for ln in lines[start + 1:]:
        if ln.startswith("|"):
            rows.append([p.strip() for p in re.split(r"(?<!\\)\|", ln.strip())[1:-1]])
        elif rows:
            break
    header, _sep, *body = rows
    return [dict(zip(header, r, strict=True)) for r in body]


def _id(row: dict[str, str]) -> str:
    return row["description"].removesuffix(" ⚖").strip()


def _items(cell: str) -> list[str]:
    return re.findall(r"`([^`]*)`", cell)


def _plain(cell: str) -> str:
    return cell.replace("`", "")


MARKER_ROWS = {_id(r): r for r in raw_table("The class and the marker")}
PRINT_ROWS = {_id(r): r for r in raw_table("What a choice prints")}


def _recipe_text(marker_lines: list[str]) -> str:
    return "version: 1.0.0\ntitle: x\ninstructions: |\n" + "".join(f"{m}\n" for m in marker_lines) + "  Do the task.\n"


def _lint_in(tmp_path: Path):
    def lint(text: str) -> tuple[int, str]:
        f = tmp_path / "lint-input.yaml"
        f.write_text(text, encoding="utf-8")
        p = subprocess.run(["bash", f"{REPO}/agents/recipe-lint.sh", str(f)], capture_output=True, text=True)
        err = p.stderr.splitlines()
        return p.returncode, err[0] if err else ""
    return lint


def _quoted(cell: str) -> list[str]:
    return [] if _plain(cell) == "none" else re.findall(r'"([^"]*)"', cell)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-DISPATCH-RECIPE"), id=i) for i in MARKER_ROWS])
def test_recipe_class_and_marker(case_id: str, tmp_path: Path) -> None:
    row = MARKER_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    d = tmp_path / ".agents"
    d.mkdir()
    text = _recipe_text(_quoted(row["marker_lines"]))
    (d / "fix.yaml").write_text(text, encoding="utf-8")
    siblings = [] if _plain(row["siblings"]) == "none" else _plain(row["siblings"]).split(", ")
    for s in siblings:
        (d / s).write_text(text, encoding="utf-8")
    labels = [] if _plain(row["labels"]) == "none" else _plain(row["labels"]).split(", ")
    lint = _lint_in(tmp_path)
    assert lint(text)[0] == 0
    with allure.step(f"when the labels are {labels} and the beside-files are {siblings}"):
        result = choose_recipe(str(d / "fix.yaml"), labels, CARD, lambda p: Path(p).exists(),
                               lambda p: Path(p).read_text(encoding="utf-8"), lint, REPRODUCE)
    assert isinstance(result, Recipe)
    with allure.step(f"then the recipe is {row['recipe?']}"):
        assert Path(result.path).name == row["recipe?"]
    with allure.step(f"then the card goes {row['card?']} and the text left holds {row['text_left?']}"):
        assert result.card == {"at the marker": "marker", "after instructions:": "instructions"}[row["card?"]]
        left = [ln for ln in result.text.split("\n") if MARKER in ln]
        assert left == _quoted(row["text_left?"])
        assert lint(result.text)[0] == 0


def _check_answers(cell: str) -> list[tuple[int, str] | None]:
    out: list[tuple[int, str] | None] = []
    for part in cell.split(";"):
        part = part.strip()
        if part == "passes":
            out.append((0, ""))
        elif part == "—":
            out.append(None)
        else:
            m = re.fullmatch(r"fails: `([^`]*)`", part)
            assert m, part
            out.append((1, m.group(1)))
    return out


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-DISPATCH-RECIPE"), id=i) for i in PRINT_ROWS])
def test_recipe_what_a_choice_prints(case_id: str) -> None:
    row = PRINT_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    shape = _plain(row["recipe_shape"])
    body = {"marker": f"  {MARKER}\n  Do the task.\n", "instructions: only": "  Do the task.\n"}
    text = ("version: 1.0.0\ntitle: x\ninstructions: |\n" + body[shape]) if shape in body \
        else "version: 1.0.0\ntitle: x\nprompt: do the task\n"
    label = _plain(row["label"])
    labels = [] if label == "none" else [label]
    files = {".agents/fix.yaml": text}
    if row["sibling"] == "yes":
        files[f".agents/{label[len('task/'):]}.yaml"] = text
    answers = _check_answers(row["check"])
    given = iter([a for a in answers if a is not None])
    calls: list[str] = []

    def lint(t: str) -> tuple[int, str]:
        calls.append(t)
        return next(given)

    with allure.step(f"when labels are {labels}, the recipe is {shape} and the check answers {row['check']}"):
        result = choose_recipe(".agents/fix.yaml", labels, CARD, lambda p: p in files, lambda p: files[p],
                               lint, REPRODUCE)
    with allure.step("then the check ran as often as its cell says"):
        assert len(calls) == sum(a is not None for a in answers)
    expected_lines = [] if _plain(row["lines?"]) == "none" else _items(row["lines?"])
    with allure.step(f"then exit {row['rc?']}"):
        if row["rc?"] == "2":
            assert isinstance(result, Refusal) and result.rc == 2
            assert [result.stderr] == expected_lines
            assert row["recipe?"] == "—" and row["card?"] == "—"
            return
        assert isinstance(result, Recipe) and row["rc?"] == "0"
    with allure.step(f"then the lines are {expected_lines}"):
        assert result.lines == expected_lines
    with allure.step(f"then the recipe is {row['recipe?']} and the card goes {row['card?']}"):
        assert Path(result.path).name == row["recipe?"]
        kinds = {"at the marker": "marker", "after instructions:": "instructions", "none": "none"}
        assert result.card == kinds[row["card?"]]
