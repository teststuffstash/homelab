"""RETRO-HARVEST-PR comparison (unlabelled): the island's answer beside what the replay family `retro-harvest-push`, read-only,
records of the old clause (`expected/<row>.txt`). The values are the family's own: `fixture.yaml`, `rows.psv` over it, and the
defaults of `bridge.sh`. A difference needs a rulings.json entry."""

import re

import pytest
from conftest import FIXTURES
from rulings import check, check_known

from retro_island.harvest_pr import branch_name, decide, new_pr
from retro_island.harvest_stage import Staged

REQ = "RETRO-HARVEST-PR"
FAMILY = FIXTURES / "retro-harvest-push"
ROWS = ("new-pr", "open-pr", "merged-identical", "series-repo")

_DEFAULT = re.compile(r'\b([A-Z_0-9]+)="\$\{\1:?-([^}]*)\}"')
_CREATE = re.compile(r"^CALL gh pr create --repo (\S+) --base (\S+) --head (\S+) --title (.*?) --body (.*?)\nOUT ", re.MULTILINE | re.DOTALL)


def family_env() -> dict[str, str]:
    """`bridge.sh`'s defaults with the `env:` list of `fixture.yaml` over them."""
    lines = (FAMILY / "fixture.yaml").read_text(encoding="utf-8").splitlines()
    env = dict(_DEFAULT.findall((FAMILY / "bridge.sh").read_text(encoding="utf-8")))
    for line in lines[lines.index("env:") + 1 :]:
        if line.startswith("  - "):
            key, value = line.removeprefix("  - ").split("=", 1)
            env[key] = value
        elif not line.startswith("  #"):
            break
    return env


def row_env(row_id: str) -> dict[str, str]:
    (line,) = [ln for ln in (FAMILY / "rows.psv").read_text(encoding="utf-8").splitlines() if ln.split("|")[0].strip() == row_id]
    return family_env() | dict(e.split("=", 1) for e in line.split("|")[3].split())


def recorded(row_id: str) -> dict[str, str]:
    """What the old clause did: a push, a create with its arguments, the PR it reused."""
    text = (FAMILY / "expected" / f"{row_id}.txt").read_text(encoding="utf-8")
    create = _CREATE.search(text)
    (report_pr,) = re.findall(r"^OUT REPORT_PR: (.*)$", text, re.MULTILINE)
    out = {"push": str(bool(re.search(r"^CALL git push ", text, re.MULTILINE))), "create": str(create is not None)}
    if create is not None:
        out |= dict(zip(("--repo", "--base", "--head", "--title", "--body"), create.groups(), strict=True))
    else:
        out["reused"] = report_pr
    return out


def island(row_id: str) -> dict[str, str]:
    env = row_env(row_id)
    # the family pins no `prepared_at`: a row's day is the day in its BR
    (day,) = re.findall(r"^retro/(\d{4}-\d{2}-\d{2})-", env["BR"])
    prepared_at = f"{day}T05:00:00Z"
    merged = env.get("MERGED_PR") or None
    equal = None if merged is None else {"0": True, "1": False}[env["GIT_DIFF_RC"]]
    decision = decide(env.get("OPEN_PR") or None, merged, equal)
    out = {"push": str(decision.push), "create": str(decision.opens)}
    if not decision.opens:
        return out | {"reused": decision.reuse}
    assert env["DEAD_NOTE"] == ""
    staged = Staged(tuple(f"report-{n}.md" for n in range(int(env["N"]))), None)
    pr = new_pr(
        repo=env["REPORT_REPO"], base=env["REPORT_BASE"], report_dir=env["REPORT_DIR"], series=env["SERIES"], stack=env["STACK"],
        run_id=env["RUN"], harness_b=env["HARNESS_B"], staged=staged,
    )
    head = branch_name(prepared_at, env["SERIES"], env["RUN"])
    return out | {"--repo": pr.repo, "--base": pr.base, "--head": head, "--title": pr.title, "--body": pr.body}


def cases(row_id: str) -> set[str]:
    return set(recorded(row_id)) | set(island(row_id))


def test_the_rulings_name_known_cases():
    check_known(REQ, {f"{row} {case}" for row in ROWS for case in cases(row)})


@pytest.mark.parametrize("row", ROWS)
def test_old_vs_new(row):
    old, new = recorded(row), island(row)
    for case in sorted(cases(row)):
        check(REQ, f"{row} {case}", old.get(case, "—"), new.get(case, "—"))
