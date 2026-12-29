"""RETRO-BELT (specs/harvest.md) — no world. One case per row of the page's three tables: the cells are read from the page, the
sender, the wait and the clock are stand-ins, and the PR body is the one RETRO-HARVEST-PR writes."""

import json
import re

import allure
import pytest
from conftest import SPECS, rule
from switch_support import rows
from test_harvest_name import thread
from test_harvest_pr import LEGS, RULING

from retro_island.harvest_belt import push_success
from retro_island.harvest_pr import new_pr
from retro_island.harvest_stage import Staged

pytestmark = rule("RETRO-BELT")

PAGE = SPECS / "harvest.md"
ATTEMPTS = rows("How often does the harvest push, and when is the PR body amended?", PAGE)
SENT = rows("What is sent?", PAGE)
BODIES = rows("What does the amended PR body say?", PAGE)
BELT = json.loads((SPECS / "harvest.schema.json").read_text(encoding="utf-8"))["$defs"]["belt_push"]

WARNING = (
    "⚠ **PUSHGATEWAY PUSH FAILED** — the RetroReportOverdue alert will fire stale until the next successful push. "
    "The report itself landed successfully."
)
PR_BODY = "the run's PR body"


class World:
    """The sender, the wait and the clock of one push: what was asked of each, in order."""

    def __init__(self, answers: list[int | None], times: list[int]) -> None:
        self.answers, self.times = list(answers), list(times)
        self.sent: list[tuple[str, str, str, int]] = []
        self.events: list[str] = []
        self.waits: list[int] = []

    def send(self, method: str, url: str, body: str, timeout: int) -> int | None:
        self.sent.append((method, url, body, timeout))
        self.events.append("send")
        return self.answers.pop(0)

    def wait(self, seconds: int) -> None:
        self.waits.append(seconds)
        self.events.append("wait")

    def clock(self) -> float:
        return self.times.pop(0) + 0.9

    def push(self, series: str, pr_body: str):
        with allure.step("When: the success sample is pushed"):
            pushed = push_success(series, pr_body, send=self.send, wait=self.wait, clock=self.clock)
            allure.attach(f"sent {self.sent!r}\nwaited {self.waits!r}\n{pushed!r}", "the requests, the waits and the result")
        return pushed


def answer(cell: str) -> int | None:
    return None if cell == "no answer" else int(cell)


def yes_no(value: bool) -> str:
    return "yes" if value else "no"


@pytest.mark.parametrize("row", ATTEMPTS, ids=[r["id"] for r in ATTEMPTS])
def test_the_push_is_retried_once(row):
    thread(row)
    answers = [answer(row[c]) for c in ("answer 1", "answer 2") if row[c] != "—"]
    world = World(answers, [1798002384, 1798002387])
    pushed = world.push("platform", PR_BODY)

    with allure.step(f"Then: expected_attempts = {row['attempts?']}"):
        assert len(world.sent) == pushed.attempts == int(row["attempts?"])
        assert BELT["properties"]["attempts"]["minimum"] <= pushed.attempts <= BELT["properties"]["attempts"]["maximum"]
    with allure.step(f"Then: expected_waited = {row['waited?']}"):
        assert ([f"{s} s" for s in world.waits] or ["—"]) == [row["waited?"]]
        assert world.events == ["send", "wait", "send"][: len(world.events)]
    with allure.step(f"Then: expected_landed = {row['landed?']}"):
        assert yes_no(pushed.landed) == row["landed?"]
    with allure.step(f"Then: expected_pr_body_amended = {row['pr_body_amended?']}"):
        assert yes_no(pushed.amended_body is not None) == row["pr_body_amended?"]
    with allure.step("Then: every request carries the limit of 10 seconds"):
        assert [t for *_, t in world.sent] == [10] * len(world.sent)


@pytest.mark.parametrize("row", SENT, ids=[r["id"] for r in SENT])
def test_what_is_sent(row):
    thread(row)
    times = [int(row[c]) for c in ("time 1", "time 2") if row[c] != "—"]
    world = World([200] if len(times) == 1 else [None, 200], times)
    world.push(row["series"], PR_BODY)

    with allure.step(f"Then: expected_url = {row['url?']}"):
        assert [(m, u) for m, u, _b, _t in world.sent] == [("POST", row["url?"])] * len(times)
        assert re.search(BELT["properties"]["url"]["pattern"], row["url?"])
    bodies = [b for _m, _u, b, _t in world.sent]
    for number in (1, 2):
        cell = row[f"body {number}?"]
        with allure.step(f"Then: expected_body {number} = {cell}"):
            if cell == "—":
                assert len(bodies) < number
            else:
                assert bodies[number - 1] == f"{cell}\n"
                assert re.search(BELT["properties"]["body"]["pattern"], bodies[number - 1])


def run_body(parts: list[str]) -> tuple[str, dict[str, str]]:
    """The body this run gives a new PR of the platform series, and the text of each of its named parts."""
    harness_b = "goose" if "legs" in parts else None
    staged = Staged(("report.md",), "goose:unserved" if "note" in parts else None)
    pr = new_pr(
        repo="teststuffstash/homelab", base="master", report_dir="docs/agents/retros", series="platform", stack="platform",
        run_id="r17", harness_b=harness_b, staged=staged,
    )
    texts = {"ruling": RULING, "legs": LEGS.replace("<stack>", "platform").replace("<report dir>", "docs/agents/retros")}
    if staged.note is not None:
        texts["note"] = f"\n\n{staged.note}"
    return pr.body, texts


@pytest.mark.parametrize("row", BODIES, ids=[r["id"] for r in BODIES])
def test_the_amended_body(row):
    thread(row)
    parts = row["run's PR body"].split(" · ")
    body, texts = run_body(parts)
    assert body == "".join(texts[p] for p in parts)
    world = World([None, None], [1798002384, 1798002387])
    pushed = world.push("platform", body)

    with allure.step(f"Then: expected_amended_body = {row['amended_body?']}"):
        texts["warning"] = f"\n\n{WARNING}"
        assert pushed.amended_body == "".join(texts[p] for p in row["amended_body?"].split(" · "))
