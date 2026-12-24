"""The two verdict commands run from a directory that holds another package `retro_island` (the harvest's working directory is a
checkout of another repo): the island's member answers. `python3` here is the base interpreter, which has no installed
`retro_island`, so the command's own `PYTHONPATH` is what finds the island's."""

import shlex
import sys

import pytest
from switch_support import run_verdict

FIRES = '{"status": "success", "data": {"resultType": "vector", "result": [{"metric": {}, "value": [0, "1"]}]}}'


@pytest.mark.parametrize("command, module, stdin, stdout, stderr, rc", [
    pytest.param("guard-expr.sh", "guard_expr", FIRES, "guard: FIRE — max > 0\n", "", 0, id="guard"),
    pytest.param("report-floor.sh in.log out.md log", "report_floor", "", "", "no-markers\n", 1, id="floor"),
])
def test_a_package_of_the_same_name_in_the_working_directory_is_not_run(tmp_path, command, module, stdin, stdout, stderr, rc):
    outside = tmp_path / "elsewhere"
    package = outside / "retro_island"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / f"{module}.py").write_text('print("the wrong package")\n')
    (outside / "in.log").write_text("x\n")
    base = tmp_path / "base"
    base.mkdir()
    (base / "python3").symlink_to(sys._base_executable)
    run = run_verdict(tmp_path, shlex.split(command), stdin=stdin, cwd=outside, path_first=base)
    assert (run.stdout, run.stderr, run.rc) == (stdout, stderr, rc)
