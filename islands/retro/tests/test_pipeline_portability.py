"""The reconcile command's portability (unlabelled — proves no requirement row): usage errors, the 3.11 parse and the imports.
The pod that will run the command has 3.11 and no `uv`, and the island's gate runs 3.15 only: a syntax fault shows here, a
fault that is not syntax shows first in #5020's shadow or in the pod."""

import ast
import sys

import pytest
from conftest import ISLAND

from retro_island.pipeline import main


def test_usage_and_no_other_action(tmp_path):
    assert main(["reconcile", "--series", "Platform", "--store", str(tmp_path)]) == 2
    assert main(["collect"]) == 2


def _sources():
    return sorted((ISLAND / "src" / "retro_island").glob("*.py"))


@pytest.mark.parametrize("path", _sources(), ids=lambda p: p.name)
def test_parses_as_python_311(path):
    """The pod that runs the command has 3.11 and the island's gate runs 3.15 only: a syntax fault shows here."""
    ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=(3, 11))


def test_imports_only_standard_library_and_the_island():
    stdlib = sys.stdlib_module_names
    for path in _sources():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
            for name in names:
                assert name.split(".")[0] in stdlib | {"retro_island"}, f"{path.name} imports {name}"

