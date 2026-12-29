"""RETRO-BELT comparison (unlabelled): the island's answer beside what the replay family `retro-push-belt`, read-only, records of
the old clause (`expected/<row>.txt`): the `curl` calls and their URL, whether a `gh pr edit` is made, and its `--body`. The
series and the PR body are `fixture.yaml`'s; an attempt's answer is the row's `CURL_RC_n` (`0` = 200, `1` = no answer). The
recorder writes a line feed as the two characters `\\n`. A difference needs a rulings.json entry."""

import re

import pytest
from conftest import FIXTURES
from rulings import check, check_known

from retro_island.harvest_belt import push_success

REQ = "RETRO-BELT"
FAMILY = FIXTURES / "retro-push-belt"
ROWS = ("push-ok", "push-retry-ok", "push-fails")
CASES = ("calls", "urls", "edit", "--body")
ANSWERS = {"0": 200, "1": None}


def pinned(key: str) -> str:
    (value,) = re.findall(rf"^  - {key}=(.*)$", (FAMILY / "fixture.yaml").read_text(encoding="utf-8"), re.MULTILINE)
    return value


def recorded(row_id: str) -> dict[str, str]:
    text = (FAMILY / "expected" / f"{row_id}.txt").read_text(encoding="utf-8")
    urls = re.findall(r"^CALL curl .* (\S+)$", text, re.MULTILINE)
    bodies = re.findall(r"^CALL gh pr edit .*? --body (.*)$", text, re.MULTILINE)
    assert len(bodies) <= 1
    body = bodies[0].replace("\\n", "\n") if bodies else "—"
    return {"calls": str(len(urls)), "urls": " ".join(sorted(set(urls))), "edit": str(bool(bodies)), "--body": body}


def island(row_id: str) -> dict[str, str]:
    (line,) = [ln for ln in (FAMILY / "rows.psv").read_text(encoding="utf-8").splitlines() if ln.split("|")[0].strip() == row_id]
    env = dict(e.split("=", 1) for e in line.split("|")[3].split())
    answers = [ANSWERS[env[k]] for k in ("CURL_RC_1", "CURL_RC_2") if k in env]
    urls: list[str] = []

    def send(method, url, body, timeout):
        urls.append(url)
        return answers[len(urls) - 1]

    pushed = push_success(pinned("SERIES"), pinned("PR_BODY"), send=send, wait=lambda s: None, clock=lambda: int(pinned("DATE_TS")))
    edit = pushed.amended_body
    return {"calls": str(len(urls)), "urls": " ".join(sorted(set(urls))), "edit": str(edit is not None), "--body": edit or "—"}


def test_the_rulings_name_known_cases():
    check_known(REQ, {f"{row} {case}" for row in ROWS for case in CASES})


@pytest.mark.parametrize("row", ROWS)
def test_old_vs_new(row):
    old, new = recorded(row), island(row)
    for case in CASES:
        check(REQ, f"{row} {case}", old[case], new[case])
