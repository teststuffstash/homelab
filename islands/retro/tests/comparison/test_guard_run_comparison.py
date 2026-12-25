"""RETRO-GUARD-RUN comparison (unlabelled): the command beside what the replay family `retro-quiet-guard`, read-only, records of
the old step (`expected/<row>.txt`), all ten rows: the arguments after `prepare` (the floor's value aside, a placeholder there),
the number of pushes to the Pushgateway, the `OUT QUIET:`, `OUT BUNDLE:` and `RC` lines. The probe is idle; `env` gives the
entry point's exit code, the Pushgateway's answers, the recorded Prometheus entry, the query and the series. The stand-in entry
point writes no bundle, as the family's writes none. A difference needs a rulings.json entry."""

import re

import pytest
from conftest import FIXTURES
from old_member import old_family_row
from rulings import check, check_known
from test_guard_run import Stands

from retro_island import worlds

REQ = "RETRO-GUARD-RUN"
FAMILY = FIXTURES / "retro-quiet-guard"
ENVS = {
    cells[0]: dict(e.split("=", 1) for e in cells[3].split())
    for line in (FAMILY / "rows.psv").read_text(encoding="utf-8").splitlines()
    if line.strip() and not line.startswith("#")
    for cells in [[c.strip() for c in line.split("|")]]
}
(STACK,) = re.findall(r"^  - STACK=(.*)$", (FAMILY / "fixture.yaml").read_text(encoding="utf-8"), re.MULTILINE)
CASES = ("prepare", "pushes", "QUIET", "BUNDLE", "RC")
ANSWERS = {"0": 200, "1": None}


def floorless(args: str) -> str:
    return re.sub(r"(--min-tasks) \S+", r"\1", args)


def recorded(row: str) -> dict[str, str]:
    text = (FAMILY / "expected" / f"{row}.txt").read_text(encoding="utf-8")
    prepare = re.findall(r"^CALL .* prepare (.*)$", text, re.MULTILINE)
    pushes = [ln for ln in text.splitlines() if ln.startswith("CALL curl ") and "/metrics/job/" in ln]
    (quiet,) = re.findall(r"^OUT QUIET: (.*)$", text, re.MULTILINE)
    (bundle,) = re.findall(r"^OUT BUNDLE: (.*)$", text, re.MULTILINE)
    (rc,) = re.findall(r"^RC (\d+)$", text, re.MULTILINE)
    return {"prepare": " ; ".join(map(floorless, prepare)), "pushes": str(len(pushes)), "QUIET": quiet, "BUNDLE": bundle, "RC": rc}


def island(row: str, work) -> dict[str, str]:
    env = ENVS[row]
    argv = ["--stack", STACK, "--work", str(work)]
    for option, key in (("--series", "SERIES"), ("--guard-expr", "GUARD_EXPR")):
        if key in env:
            argv += [option, env[key]]
    stands = Stands(
        prepare_exit=int(env["PREP_RC"]) if "PREP_RC" in env else None,
        answers=[ANSWERS[env[k]] for k in ("CURL_RC_1", "CURL_RC_2") if k in env],
        entry=worlds.load("prom-instant", env["PROM_VALUE"]) if "PROM_VALUE" in env else None,
        frozen=None,
    )
    rc = stands.main(argv)

    def held(name: str, absent: str) -> str:
        path = work / name
        return path.read_text().rstrip("\n") if path.exists() else absent

    prepare = [" ".join(s[s.index("prepare") + 1 :]).replace(str(work), "$WORK") for s in stands.starts]
    return {
        "prepare": " ; ".join(map(floorless, prepare)),
        "pushes": str(len(stands.pushes)),
        "QUIET": held("quiet", "<unset>"),
        "BUNDLE": held("bundle.json", "<none>"),
        "RC": str(rc),
    }


def test_the_family_holds_ten_rows_and_the_rulings_name_known_cases():
    assert len(ENVS) == 10
    check_known(REQ, {f"{row} {case}" for row in ENVS for case in ("family row", *CASES)})


@pytest.mark.parametrize("row", ENVS)
def test_family_row_green(row):
    check(REQ, f"{row} family row", old_family_row(row), "green")


@pytest.mark.parametrize("row", ENVS)
def test_old_vs_new(row, tmp_path):
    old, new = recorded(row), island(row, tmp_path)
    for case in CASES:
        check(REQ, f"{row} {case}", old[case], new[case])
