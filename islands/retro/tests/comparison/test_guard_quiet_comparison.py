"""RETRO-GUARD-QUIET comparison (unlabelled): the island's answer beside what the replay family `retro-quiet-guard`, read-only,
records of the old clause (`expected/<row>.txt`): the `curl` calls to the Pushgateway and their URL (the guard's own query,
`api/v1/query`, is no push), the `OUT QUIET:` line, the `OUT BUNDLE:` line read as JSON, and the `RC` line. The series is the
row's `SERIES`, else `fixture.yaml`'s `STACK`; an attempt's answer is the row's `CURL_RC_n` (`0` = 200, `1` = no answer). A
difference needs a rulings.json entry."""

import json
import re

import pytest
from conftest import FIXTURES
from old_member import old_family_row
from rulings import check, check_known

from retro_island.guard_quiet import quiet_week

REQ = "RETRO-GUARD-QUIET"
FAMILY = FIXTURES / "retro-quiet-guard"
ROWS = ("quiet-push-ok", "quiet-push-retry-ok", "quiet-push-fails", "expr-quiet")
CASES = ("calls", "urls", "QUIET", "BUNDLE", "RC")
ANSWERS = {"0": 200, "1": None}


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True)


def recorded(row_id: str) -> dict[str, str]:
    text = (FAMILY / "expected" / f"{row_id}.txt").read_text(encoding="utf-8")
    urls = [u for u in re.findall(r"^CALL curl .*?(http://\S+)", text, re.MULTILINE) if "api/v1/query" not in u]
    (quiet,) = re.findall(r"^OUT QUIET: (.*)$", text, re.MULTILINE)
    (bundle,) = re.findall(r"^OUT BUNDLE: (.*)$", text, re.MULTILINE)
    (rc,) = re.findall(r"^RC (\d+)$", text, re.MULTILINE)
    return {"calls": str(len(urls)), "urls": " ".join(sorted(set(urls))), "QUIET": quiet, "BUNDLE": canonical(json.loads(bundle)), "RC": rc}


def island(row_id: str) -> dict[str, str]:
    (line,) = [ln for ln in (FAMILY / "rows.psv").read_text(encoding="utf-8").splitlines() if ln.split("|")[0].strip() == row_id]
    env = dict(e.split("=", 1) for e in line.split("|")[3].split())
    (stack,) = re.findall(r"^  - STACK=(.*)$", (FAMILY / "fixture.yaml").read_text(encoding="utf-8"), re.MULTILINE)
    answers = [ANSWERS[env[k]] for k in ("CURL_RC_1", "CURL_RC_2") if k in env]
    urls: list[str] = []

    def send(method, url, body, timeout):
        urls.append(url)
        return answers[len(urls) - 1]

    week = quiet_week(env.get("SERIES", stack), send=send, wait=lambda s: None, clock=lambda: 0)
    return {"calls": str(len(urls)), "urls": " ".join(sorted(set(urls))), "QUIET": week.quiet, "BUNDLE": canonical(week.evidence), "RC": str(week.rc)}


def test_the_rulings_name_known_cases():
    check_known(REQ, {f"{row} {case}" for row in ROWS for case in ("family row", *CASES)})


@pytest.mark.parametrize("row", ROWS)
def test_family_row_green(row):
    check(REQ, f"{row} family row", old_family_row(row), "green")


@pytest.mark.parametrize("row", ROWS)
def test_old_vs_new(row):
    old, new = recorded(row), island(row)
    for case in CASES:
        check(REQ, f"{row} {case}", old[case], new[case])
