"""RETRO-HARVEST-RUN (specs/harvest.md) — no world. One case per row of the page's two tables: the cells are read from the page,
the command's `main` runs against a real `git` report repo, and what the run left is read from the bare `origin`."""

import json
import re

import allure
import pytest
from conftest import SPECS, rule
from harvest_run_world import MERGED_AT, REPORT_TEXT, Repo, World, dead_log, git, isolate_git, pull, reporting_log, values
from switch_support import rows
from test_harvest_belt import WARNING
from test_harvest_name import thread
from test_harvest_pr import LEGS, RULING

pytestmark = rule("RETRO-HARVEST-RUN")

PAGE = SPECS / "harvest.md"
RUNS = rows("What does a run leave behind?", PAGE)
SERIES = rows("Where does a series file?", PAGE)
SCHEMA = json.loads((SPECS / "harvest.schema.json").read_text(encoding="utf-8"))["$defs"]

REPO_NAME = "teststuffstash/homelab"
DIR = "docs/agents/retros"
BRANCH = "retro/2026-12-21-platform-r17"
PREFIX = "2026-12-21-platform-r17-"
MODEL_A, MODEL_B = "claude/opus", "opencode-go/kimi-k3.1-pro"
PUSH_BASE = "http://prometheus-pushgateway.monitoring.svc.cluster.local:9091/metrics/job/platform-retro"
LOGS = {
    "both": (reporting_log("claude", MODEL_A), reporting_log("goose", MODEL_B)),
    "B dead": (reporting_log("claude", MODEL_A), dead_log("goose", MODEL_B)),
    "none": (dead_log("claude", MODEL_A), dead_log("goose", MODEL_B)),
}


@pytest.fixture(autouse=True)
def _own_git(monkeypatch):
    isolate_git(monkeypatch)


def url(number: int, repo: str = REPO_NAME) -> str:
    return f"https://github.com/{repo}/pull/{number}"


def status(cell: str) -> int | None:
    return None if cell in ("no answer", "—") else int(cell)


def command(tmp, checkout, *, prepared_at, run_id, log_a, log_b, stack="platform", extra=()):
    for name, text in (("log-a", log_a), ("log-b", log_b), ("bundle.json", json.dumps({"prepared_at": prepared_at, "run_id": run_id}))):
        (tmp / name).write_text(text)
    return [
        "--stack", stack, "--harness-a", "claude", "--bundle", str(tmp / "bundle.json"), "--log-a", str(tmp / "log-a"),
        "--log-b", str(tmp / "log-b"), "--checkout", str(checkout), *extra,
    ]


def lay_out(tmp, cell: str) -> tuple[Repo, str | None]:
    """The report repo of an `origin` cell, and the commit a `branch?` cell names beside `M`."""
    files = {}
    if cell == "M with both reports":
        files = {f"{DIR}/{PREFIX}{slug}.md": REPORT_TEXT for slug in ("opus", "kimi-k3.1-pro")}
    elif cell == "M with an older opus report":
        files = {f"{DIR}/{PREFIX}opus.md": "earlier\n"}
    repo = Repo(tmp, files=files)
    other = None
    if cell == "M, PR 7":
        other = repo.pull_head(7, {f"{DIR}/{PREFIX}kimi-k3.1-pro.md": "earlier\n"})
    elif cell == "M, branch taken":
        other = repo.orphan_branch(BRANCH)
    else:
        assert cell in ("M", "M with both reports", "M with an older opus report"), cell
    return repo, other


def github(cell: str) -> dict:
    if cell in ("none", "—"):
        return {}
    if cell == "no answer":
        return {"open_prs": None}
    kind, number = cell.split()
    if kind == "open":
        return {"open_prs": [pull(REPO_NAME, int(number))]}
    assert kind in ("merged", "closed"), cell
    return {"closed_prs": [pull(REPO_NAME, int(number), MERGED_AT if kind == "merged" else None)]}


def body_parts(body: str, names: str, dead: str) -> None:
    """`body` is exactly the parts a cell names, in order."""
    note = f"⚠ **PARTIAL RUN — no report from: {dead}.**"
    texts = {"ruling": RULING, "legs": LEGS.replace("<stack>", "platform").replace("<report dir>", DIR), "warning": f"\n\n{WARNING}"}
    parts = names.split(" · ")
    if "note" in parts:
        start = body.index(f"\n\n{note}")
        end = body.find(f"\n\n{WARNING}")
        texts["note"] = body[start : None if end < 0 else end]
    assert body == "".join(texts[p] for p in parts)


@pytest.mark.parametrize("row", RUNS, ids=[r["id"] for r in RUNS])
def test_a_run_leaves(row, tmp_path, capsys):
    thread(row)
    repo, other = lay_out(tmp_path, row["origin"])
    before = repo.tip(BRANCH)
    checkout = repo.clone()
    world = World(
        **github(row["PRs"]), created=pull(REPO_NAME, 9),
        pushes=[status(row[c]) for c in ("answer 1", "answer 2") if row[c] != "—"],
        patch_status=status(row["amend"]), publish_exit=0 if row["publish exit"] == "—" else int(row["publish exit"]),
    )
    log_a, log_b = LOGS[row["legs"]]
    argv = command(tmp_path, checkout, prepared_at="2026-12-21T05:00:41Z", run_id="r17", log_a=log_a, log_b=log_b,
                   extra=("--harness-b", "goose"))
    with allure.step("When: the harvest runs"):
        rc = world.run(argv)
        said = capsys.readouterr()
        allure.attach(
            f"exit {rc}\n{said.out}{said.err}\nGET {world.gets}\nPOST {world.posts}\nPATCH {world.patches}\n"
            f"pushed {world.pushed}\nstarted {world.started}", "the run")
    tip = repo.tip(BRANCH)
    pushed_something = tip != before

    with allure.step(f"Then: expected_exit = {row['exit?']}"):
        assert rc == int(row["exit?"])
    with allure.step(f"Then: expected_reads = {row['reads?']}"):
        assert len(world.gets) == int(row["reads?"])
    with allure.step(f"Then: expected_branch = {row['branch?']}"):
        if row["branch?"] == "none":
            assert tip is None
        elif row["branch?"] == "as it was":
            assert tip == before == other
        else:
            parent = {"M + 1": repo.base_commit, "PR 7 + 1": other}[row["branch?"]]
            assert repo.parents(tip) == [parent]
    with allure.step(f"Then: expected_files = {row['files?']}"):
        files = [f.removeprefix(f"{DIR}/{PREFIX}").removesuffix(".md") for f in repo.files(tip) if f.startswith(DIR)] if pushed_something else []
        assert (", ".join(files) or "—") == row["files?"]
    with allure.step(f"Then: expected_opened = {row['opened?']}"):
        if row["opened?"] == "no":
            assert world.posts == []
        else:
            ((path, payload),) = world.posts
            assert (path, payload["head"], payload["base"]) == (f"/repos/{REPO_NAME}/pulls", BRANCH, "master")
            body_parts(payload["body"], row["opened?"], f"goose:{MODEL_B}")
    args = world.publish_args() if world.started else None
    with allure.step(f"Then: expected_publish_pr = {row['publish_pr?']}"):
        if row["publish_pr?"] == "not started":
            assert world.started == []
        else:
            assert values(args, "--pr") == [url(int(row["publish_pr?"].removeprefix("#")))]
    with allure.step(f"Then: expected_published = {row['published?']}"):
        names = [] if args is None else [v.split("=", 1)[0] for v in values(args, "--report")]
        assert (", ".join(n.removeprefix(PREFIX).removesuffix(".md") for n in names) or "—") == row["published?"]
    with allure.step(f"Then: expected_pushes = {row['pushes?']}"):
        assert [(m, u) for m, u, _b, _t in world.pushed] == [("POST", f"{PUSH_BASE}/series/platform")] * int(row["pushes?"])
    with allure.step(f"Then: expected_amended = {row['amended?']}"):
        taken = [p for p in world.patches if world.patch_status == 200]
        if row["amended?"] == "no":
            assert taken == []
        else:
            number, parts = row["amended?"].split(": ")
            ((path, payload),) = taken
            assert path == f"/repos/{REPO_NAME}/pulls/{number.removeprefix('#')}"
            body_parts(payload["body"], parts, f"goose:{MODEL_B}")
    with allure.step(f"Then: expected_says = {row['says?']}"):
        if row["says?"] == "HARVEST FAILED: …":
            assert said.err.splitlines()[-1].startswith("HARVEST FAILED: ")
        else:
            expected = re.sub(r"#(\d+)$", lambda m: url(int(m[1])), row["says?"])
            assert said.out.splitlines()[-1] == expected


def check_schema(value: str, definition: dict) -> None:
    assert re.search(definition["pattern"], value), (definition["pattern"], value)


@pytest.mark.parametrize("row", SERIES, ids=[r["id"] for r in SERIES])
def test_a_series_files(row, tmp_path, capsys):
    thread(row)
    repo = Repo(tmp_path, base=row["base"])
    checkout = repo.clone()
    given = {"--series": row["series"], "--harness-b": row["harness B"], "--report-repo": row["report repo"], "--report-dir": row["report dir"]}
    extra = [a for option, cell in given.items() if cell != "—" for a in (option, "" if cell == "empty" else cell)]
    report_repo = REPO_NAME if row["report repo"] == "—" else row["report repo"]
    world = World(created=pull(report_repo, 9))
    argv = command(tmp_path, checkout, prepared_at=row["prepared_at"], run_id=row["run_id"], stack=row["stack"], extra=extra,
                   log_a=reporting_log("claude", MODEL_A), log_b=reporting_log("goose", MODEL_B))
    with allure.step("When: the harvest runs"):
        rc = world.run(argv)
        said = capsys.readouterr()
        allure.attach(f"exit {rc}\n{said.out}{said.err}\nGET {world.gets}\nPOST {world.posts}\nstarted {world.started}", "the run")
    assert rc == 0, said.err

    with allure.step(f"Then: expected_read_path = {row['read_path?']}"):
        assert [p for p, _q in world.gets] == [row["read_path?"]] * 2
    with allure.step(f"Then: expected_head = {row['head?']}"):
        assert [q["head"] for _p, q in world.gets] == [row["head?"]] * 2
        for (path, query), state in zip(world.gets, ("open", "closed"), strict=True):
            assert query == {"head": row["head?"], "state": state, "per_page": SCHEMA["pulls_read"]["properties"]["query"]["properties"]["per_page"]["const"]}
            check_schema(path, SCHEMA["pulls_read"]["properties"]["path"])
            check_schema(query["head"], SCHEMA["pulls_read"]["properties"]["query"]["properties"]["head"])
    tip = repo.tip(row["head?"].split(":", 1)[1])
    with allure.step(f"Then: expected_files = {row['files?']}"):
        files = [f for f in repo.files(tip) if f != "README.md"]
        assert ", ".join(files) == row["files?"]
        for f in files:
            check_schema(f, SCHEMA["report_path"])
    with allure.step("Then: the commit is a $defs.commit of harvest.schema.json"):
        commit = SCHEMA["commit"]["properties"]
        check_schema(git(repo.origin, "log", "-1", "--format=%s", tip), commit["message"])
        assert {git(repo.origin, "log", "-1", f"--format={f}", tip) for f in ("%an <%ae>", "%cn <%ce>")} == {commit["author"]["const"]}
    with allure.step(f"Then: expected_pr_base = {row['pr_base?']}"):
        assert [p["base"] for _path, p in world.posts] == [row["pr_base?"]]
    with allure.step(f"Then: expected_publish_args = {row['publish_args?']}"):
        expected = row["publish_args?"].replace("<bundle>", str(tmp_path / "bundle.json")).replace("<checkout>", str(checkout))
        assert " ".join(world.publish_args()) == expected
    with allure.step(f"Then: expected_push_url = {row['push_url?']}"):
        assert [u for _m, u, _b, _t in world.pushed] == [row["push_url?"].replace("…", PUSH_BASE)]
