"""Gate checks of the card switch-over cases — carry no rule() label."""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

from card_support import ISLAND, PAGE
from test_card_both_cases import ROWS as BOTH_ROWS
from test_card_report_cases import ROWS as REPORT_ROWS
from test_card_select_cases import GETS_CASES, HANDS_CASES, IMPL_CASES
from test_card_shadow_cases import ROWS as SHADOW_ROWS

from conftest import REPO, rule_pages

SRC = ISLAND / "src"
SCHEMA = ISLAND / "specs" / "card-switch.schema.json"
REQUIREMENTS = ("LAUNCH-CARD-SWITCH-SELECT", "LAUNCH-CARD-SWITCH-SHADOW", "LAUNCH-CARD-SWITCH-REPORT")
CARD_SH = ISLAND / "bin" / "card.sh"


def test_every_page_row_has_a_case() -> None:
    assert (len(IMPL_CASES), len(HANDS_CASES), len(GETS_CASES), len(SHADOW_ROWS), len(REPORT_ROWS)) == (6, 5, 5, 18, 8)
    assert len(BOTH_ROWS) == 6


def test_the_three_requirements_are_on_the_page_and_in_the_schema() -> None:
    pages = rule_pages()
    assert all(pages[r] == "card-switch" for r in REQUIREMENTS)
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    declared = {r for reqs in schema["x-requirements"].values() for r in reqs}
    assert declared == set(REQUIREMENTS)
    for path in schema["x-requirements"]:
        assert path.removeprefix("/properties/") in schema["properties"], path
    text = PAGE.read_text(encoding="utf-8")
    for r in REQUIREMENTS:
        assert f"--8<-- \"{r}.md\"" in text


def test_the_shipped_default_is_the_old_card() -> None:
    text = CARD_SH.read_text(encoding="utf-8")
    assert re.findall(r"(?m)^LAUNCH_ISLAND_CARD_FALLBACK_DEFAULT=(.*)$", text) == ["1"]


def test_the_glue_never_ends_or_re_options_its_caller() -> None:
    code = "\n".join(ln for ln in CARD_SH.read_text(encoding="utf-8").splitlines() if not ln.lstrip().startswith("#"))
    for needle in ("exit ", "trap ", "set -", "set +", "shopt"):
        assert needle not in code, needle


def test_member_sh_is_unchanged() -> None:
    """The admission's glue is read by live launchers: this item does not edit it."""
    diff = subprocess.run(["git", "diff", "--quiet", "HEAD~0", "--", "islands/launch/bin/member.sh"], cwd=REPO, check=False)
    assert diff.returncode == 0


def test_the_card_flag_is_not_the_admissions() -> None:
    text = CARD_SH.read_text(encoding="utf-8")
    code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    assert "LAUNCH_ISLAND_FALLBACK" not in code.replace("LAUNCH_ISLAND_CARD_FALLBACK", "")
    assert "launch_island_shadow_" not in code and "launch_island_member_" not in code.replace("job/launch_island_member", "")


# ── acceptance 5: what the glue runs parses at Python 3.11 and imports the standard library only ──

def _entry_modules() -> list[Path]:
    """launch.card_compare and every `launch.*` module it imports, transitively."""
    todo, seen = ["card_compare"], {}
    while todo:
        name = todo.pop()
        path = SRC / "launch" / f"{name}.py"
        seen[name] = path
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
            for mod in mods:
                if mod.startswith("launch.") and mod.split(".")[1] not in seen:
                    todo.append(mod.split(".")[1])
    return [SRC / "launch" / "__init__.py", *seen.values()]


def test_the_entry_modules_parse_at_python_3_11() -> None:
    for path in _entry_modules():
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=(3, 11))


def test_no_fstring_reuses_its_quote_or_holds_a_backslash() -> None:
    for path in _entry_modules():
        text = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(text)):
            if not isinstance(node, ast.JoinedStr):
                continue
            segment = ast.get_source_segment(text, node) or ""
            quote = re.match(r"(?i)[rbfu]*(\"\"\"|'''|\"|')", segment).group(1)
            for part in ast.walk(node):
                if isinstance(part, ast.FormattedValue):
                    expr = ast.get_source_segment(text, part.value) or ""
                    assert "\\" not in expr and quote not in expr, (path.name, node.lineno, segment)


def test_the_entry_modules_import_only_the_standard_library_and_the_island() -> None:
    allowed = set(sys.stdlib_module_names) | {"launch"}
    for path in _entry_modules():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
            assert {m.split(".")[0] for m in mods} <= allowed, (path.name, mods)


def test_the_entry_modules_use_no_syntax_newer_than_3_11() -> None:
    for path in _entry_modules():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            assert not isinstance(node, ast.TypeAlias), path.name
            assert not (isinstance(node, (ast.FunctionDef, ast.ClassDef)) and getattr(node, "type_params", [])), path.name
