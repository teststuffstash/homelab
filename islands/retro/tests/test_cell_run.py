"""RETRO-CELL-RUN (specs/cell.md) — world ride-logs for the rows whose hand-off prints a ride. One case per row of the page's
three tables: the cells are read from the page and the command's `main` runs over a scratch checkout whose launcher is a recorder."""

import json
import re
import shlex

import allure
import pytest
from cell_run_world import ESTIMATE, README, Checkout, excerpt
from conftest import SPECS, rule
from switch_support import rows
from test_harvest_name import thread
from test_report_floor import AS_RECORDED, CUT_BEFORE_BEGIN, SKELETON, make_text

pytestmark = rule("RETRO-CELL-RUN")

PAGE = SPECS / "cell.md"
BRIEFS = rows("Which brief does a cell ride on?", PAGE)
RUNS = rows("What does a run of the cell do?", PAGE)
USAGE = rows("Which arguments are a usage error?", PAGE)
NAMESPACE = {"platform": "openrouter-operator", "oracle": "oracle-fleet"}
GATEWAY_VARS = {"AGENT_GATEWAY": "sessions", "AGENT_GATEWAY_ROLE": "retro"}
REFUSAL = "gateway admission refused rc=2\n"
EXCERPTS = {
    "[c]": excerpt("README.md", "c\n"),
    "[c60]": excerpt("README.md", "c\n" * 60),
    "[e]": excerpt("estimate_budget.py", "e\n"),
}
REVIEW_LOG = "the review log"
FIRST_LINE = "the review log, the block cut after its first content line (its first 4 lines stay)"
HEADINGS = "the review log, the block cut to its 10 lines that start with #"


def as_review(log: str) -> str:
    return log.replace("BEGIN-RETRO-REPORT", "BEGIN-RETRO-REVIEW").replace("END-RETRO-REPORT", "END-RETRO-REVIEW")


def printed(change: str) -> str:
    """The text the `input` cell names (the page's cells are read without backticks)."""
    if change == "as recorded":
        return make_text(AS_RECORDED)
    if change.startswith("cut before"):
        return make_text(CUT_BEFORE_BEGIN)
    if change == REVIEW_LOG:
        return as_review(make_text(AS_RECORDED))
    if change == HEADINGS:
        return as_review(make_text(SKELETON))
    if change == FIRST_LINE:
        lines = as_review(make_text(AS_RECORDED)).splitlines(keepends=True)
        (b,) = [i for i, ln in enumerate(lines) if "BEGIN-RETRO-REVIEW" in ln]
        (e,) = [i for i, ln in enumerate(lines) if "END-RETRO-REVIEW" in ln]
        return "".join(lines[: b + 1] + lines[b + 1 : b + 5] + lines[e:])
    raise AssertionError(change)


def review_text(cell: str) -> str:
    """`<n> lines <t>`."""
    count, _, line = cell.split(" ", 2)
    return f"{line}\n" * {"twenty": 20, "nineteen": 19}[count]


def bundle_file(tmp, evidence: str) -> str:
    """The `--bundle` path of an `evidence` cell: a JSON text, `r<N>` with an optional size, `a list` or `no file`."""
    path = tmp / "bundle.json"
    if evidence.startswith("{"):
        path.write_text(evidence)
    elif evidence == "a list":
        path.write_text("[]")
    elif evidence != "no file":
        run_id, _, size = evidence.partition(", ")
        text = json.dumps({"run_id": run_id})
        if size:
            total = int(size.removesuffix(" bytes").replace(" ", ""))
            empty = json.dumps({"run_id": run_id, "pad": ""})
            text = json.dumps({"run_id": run_id, "pad": "x" * (total - len(empty))})
            assert len(text) == total
        path.write_text(text)
    return str(path)


def arguments(tmp, row: dict, cell: str) -> list[str]:
    argv = ["--stack", row["stack"], "--cell", "" if cell == "empty" else cell, "--log", str(tmp / "ride.log")]
    if row["series"] != "—":
        argv += ["--series", "" if row["series"] == "empty" else row["series"]]
    if row["evidence"] != "—":
        argv += ["--bundle", bundle_file(tmp, row["evidence"])]
    if row["review"] != "—":
        if row["review"] != "no file":
            (tmp / "review.md").write_text(review_text(row["review"]))
        argv += ["--review", str(tmp / "review.md")]
    return argv


@pytest.mark.parametrize("row", BRIEFS, ids=[r["id"] for r in BRIEFS])
def test_which_brief(row, tmp_path):
    thread(row)
    committed = () if row["committed reports"] == "none" else tuple(row["committed reports"].split(", "))
    sources = {
        "both": {README: "c\n", ESTIMATE: "e\n"},
        "c only": {README: "c\n"},
        "c of 61 lines": {README: "c\n" * 61, ESTIMATE: "e\n"},
    }[row["sources"]]
    checkout = Checkout(tmp_path, committed, sources)
    if row["template change"] != "—":
        template = checkout.root / "docs/agents/retros/BRIEF.md"
        template.write_text(template.read_text().rstrip("\n") + " " + row["template change"].removesuffix(" added") + "\n")
    checkout.hand_off(1, 0, printed(REVIEW_LOG if row["review"] != "—" else "as recorded"))
    argv = arguments(tmp_path, row, "claude")
    if row["deep-dive-k"] != "—":
        argv += ["--deep-dive-k", row["deep-dive-k"]]

    with allure.step("When: the cell runs"):
        rc = checkout.run(argv)
        started = checkout.starts()
        allure.attach(f"exit {rc}\n" + "\n".join(s.brief for s in started), "exit code and briefs")

    with allure.step(f"Then: expected_brief = {row['brief?']}"):
        if row["brief?"] == "—":
            assert started == []
        else:
            expected = row["brief?"]
            if "<the report>" in expected:
                expected = expected.replace("<the report>", review_text(row["review"]))
            for short, text in EXCERPTS.items():
                expected = expected.replace(short, text)
            (start,) = started
            assert start.brief.rstrip() == expected.rstrip()
    with allure.step(f"Then: expected_exit = {row['exit?']}"):
        assert rc == int(row["exit?"])


def handoff_word(start) -> str:
    assert {k: v for k, v in start.env.items() if k.startswith("AGENT_GATEWAY")} == GATEWAY_VARS
    assert start.option("--model") is None and start.option("--openrouter-secret") is None
    return f"gateway {start.option('--harness')}"


def brief_of_the_bundle(bundle: str) -> str:
    """The brief the stand-in `BRIEF.md` gives a platform cell of run r18, for a row on which no hand-off shows it."""
    values = "S=platform R=r18 M=teststuffstash/homelab K=8"
    return f"{values} L={bundle} H={EXCERPTS['[c]']}{EXCERPTS['[e]']}\n"


@pytest.mark.parametrize("row", RUNS, ids=[r["id"] for r in RUNS])
def test_a_run_does(row, tmp_path, capsys):
    thread(row)
    checkout = Checkout(tmp_path, ("platform-r17",))
    log = tmp_path / "ride.log"
    log.write_text(make_text(AS_RECORDED))
    code = row["hand-off exits"]
    output = ""
    if code != "—":
        output = REFUSAL if code == "75" else printed(row["input"])
        checkout.hand_off(1, int(code), output)
    env = {"RETRO_GH_SECRET": "retro-git", "RETRO_PG_SECRET": "pg", "RETRO_OPENROUTER_SECRET": "k", "AGENT_GATEWAY": "off"}

    with allure.step("When: the cell runs"):
        rc = checkout.run(arguments(tmp_path, row, row["cell"]), **env)
        said = capsys.readouterr()
        started = checkout.starts()
        held = log.read_text(encoding="utf-8") if log.exists() else None
        allure.attach(f"exit {rc}\n{said.err}\n" + "\n".join(f"{s.argv[:-1]}" for s in started), "exit code, stderr and starts")
        allure.attach(held or "—", "the log")

    with allure.step(f"Then: expected_handoffs = {row['handoffs?']}"):
        assert (", ".join(handoff_word(s) for s in started) or "none") == row["handoffs?"]
        assert all(s.argv[0] == NAMESPACE[row["stack"]] for s in started)
        assert len(started) == (0 if code == "—" else 1)
    with allure.step(f"Then: expected_task = {row['task?']}"):
        assert [s.option("--task") for s in started] == ([] if row["task?"] == "—" else [row["task?"]])
    with allure.step(f"Then: expected_env = {row['env?']}"):
        for s in started:
            seen = {k: s.env.get(k) for k in ("RETRO_GH_SECRET", "RETRO_PG_SECRET", "AGENT_PR_OPEN")}
            own = {"RETRO_GH_SECRET": "retro-git", "RETRO_PG_SECRET": "pg", "AGENT_PR_OPEN": None}
            named = {"RETRO_GH_SECRET": None, "RETRO_PG_SECRET": "pg", "AGENT_PR_OPEN": "1"}
            assert seen == {"own": own, "named": named}[row["env?"]]
    with allure.step(f"Then: expected_log = {row['log?']}"):
        if row["log?"] == "—":
            assert held is None
        else:
            run_id = row["task?"].removesuffix("-xrev").rsplit("-", 1)[1]
            size = len(started[0].brief.encode("utf-8"))
            parts = {
                "G": f"→ {row['stack']} {run_id} cell {row['cell']} (role retro — the gateway serves the model) — brief {size} bytes\n",
                "R": REFUSAL,
                "O": output,
            }
            assert held == "".join(parts[p] for p in row["log?"].split(", "))
            assert said.out.startswith(held)
    with allure.step(f"Then: expected_exit = {row['exit?']}"):
        assert rc == int(row["exit?"])
    with allure.step(f"Then: expected_says = {row['says?']}"):
        words = ("cell self-check: ", "CELL FAILED: ", "CELL REFUSED: ")
        last_out = (said.out.splitlines() or [""])[-1]
        last_err = (said.err.splitlines() or [""])[-1]
        says, _, named_inputs = row["says?"].partition(", ")
        if says == "—":
            assert not [ln for ln in (said.out + said.err).splitlines() if ln.startswith(words)]
        elif says.startswith("cell self-check: "):
            what = "a report (23207 bytes)" if says.endswith("…") else says.split("… ", 1)[1]
            assert last_out == f"cell self-check: {row['cell']} produced {what}"
        else:
            assert last_err.startswith(says.removesuffix("…"))
            if code not in ("—", "0"):
                assert re.search(rf"\b{code}\b", last_err)
        if named_inputs:
            assert named_inputs == "the inputs named"
            bundle = (tmp_path / "bundle.json").read_text()
            size = len(brief_of_the_bundle(bundle).encode("utf-8"))
            for part in ("r18", f"brief {size} bytes", "the bundle", "--deep-dive-k", "the harness excerpts", "the reviewed report"):
                assert part in last_err
    if row["evidence"] == "r18, 97 972 bytes":
        assert len(started[0].ride.encode("utf-8")) == 131068
    if row["evidence"] == "r18, 97 973 bytes":
        assert "is 131072 bytes" in last_err


@pytest.mark.parametrize("row", USAGE, ids=[r["id"] for r in USAGE])
def test_a_usage_error(row, tmp_path, capsys, monkeypatch):
    thread(row)
    monkeypatch.chdir(tmp_path)  # no file `b` or `r` exists here
    checkout = Checkout(tmp_path)
    log = tmp_path / "ride.log"
    log.write_text("earlier\n")

    with allure.step("When: the command runs"):
        rc = checkout.run(shlex.split(row["arguments"].replace("<log>", shlex.quote(str(log)))))
        said = capsys.readouterr()
        allure.attach(f"exit {rc}\n{said.err}", "exit code and stderr")

    with allure.step(f"Then: expected_exit = {row['exit?']}"):
        assert rc == int(row["exit?"])
    with allure.step(f"Then: expected_says = {row['says?']}"):
        assert said.err.splitlines()[-1].startswith(row["says?"].removesuffix("…"))
    with allure.step(f"Then: expected_log = {row['log?']}"):
        assert row["log?"] == "as it was"
        assert log.read_text() == "earlier\n" and checkout.starts() == []
