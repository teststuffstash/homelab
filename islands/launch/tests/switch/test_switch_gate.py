"""Gate checks of the switch-over cases — carry no rule() label."""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

from switch_support import ISLAND, PAGE
from test_report_cases import ROWS as REPORT_ROWS
from test_select_cases import HANDS_CASES, IMPL_CASES
from test_shadow_cases import ROWS as SHADOW_ROWS

from conftest import rule_pages

SRC = ISLAND / "src"
SCHEMA = ISLAND / "specs" / "switch-over.schema.json"
REQUIREMENTS = ("LAUNCH-SWITCH-SELECT", "LAUNCH-SWITCH-SHADOW", "LAUNCH-SWITCH-REPORT")


def test_every_page_row_has_a_case() -> None:
    assert (len(IMPL_CASES), len(HANDS_CASES), len(SHADOW_ROWS), len(REPORT_ROWS)) == (8, 11, 17, 15)


def test_the_three_requirements_are_on_the_page_and_in_the_schema() -> None:
    pages = rule_pages()
    assert all(pages[r] == "switch-over" for r in REQUIREMENTS)
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    declared = {r for reqs in schema["x-requirements"].values() for r in reqs}
    assert declared == set(REQUIREMENTS)
    for path in schema["x-requirements"]:
        assert path.removeprefix("/properties/") in schema["properties"], path
    text = PAGE.read_text(encoding="utf-8")
    for r in REQUIREMENTS:
        assert f"--8<-- \"{r}.md\"" in text


def test_the_default_is_one_line_that_can_be_reverted() -> None:
    """`0` is what ships; `1` is the one-line revert the alert names, and it must not turn `ci` red."""
    text = (ISLAND / "bin" / "member.sh").read_text(encoding="utf-8")
    assert re.findall(r"(?m)^LAUNCH_ISLAND_FALLBACK_DEFAULT=(.*)$", text) in (["0"], ["1"])


def test_the_glue_never_ends_or_re_options_its_caller() -> None:
    text = (ISLAND / "bin" / "member.sh").read_text(encoding="utf-8")
    code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    for needle in ("exit ", "trap ", "set -", "set +", "shopt"):
        assert needle not in code, needle


# ── acceptance 5: what the entry runs parses at Python 3.11 and imports the standard library only ──

def _entry_modules() -> list[Path]:
    """launch.switch and every `launch.*` module it imports, transitively."""
    todo, seen = ["switch"], {}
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


def test_the_entry_modules_are_the_ones_expected() -> None:
    assert {p.name for p in _entry_modules()} == {"__init__.py", "switch.py", "gateway_admit.py"}


def test_the_entry_modules_parse_at_python_3_11() -> None:
    for path in _entry_modules():
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=(3, 11))


def test_no_fstring_reuses_its_quote_or_holds_a_backslash() -> None:
    """What the 3.11 parse above does not catch (3.12 accepts both): checked on the f-string's source."""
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
            assert not isinstance(node, ast.TypeAlias), path.name  # PEP 695, 3.12
            assert not (isinstance(node, (ast.FunctionDef, ast.ClassDef)) and getattr(node, "type_params", [])), path.name
