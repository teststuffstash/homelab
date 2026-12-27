"""specs/sitting.md — one rule()-labelled case per row of INTAKE-SITTING-ADMIT; every case runs the launcher.

The launcher is `scripts/sitting.sh` as checked out, copied with only its absolute paths (/tmp/, /work/homelab,
/work/island-repo) pointed into the case's scratch directory. `curl`, `claude`, `gh`, `s5cmd`, `git` and
`kubectl` are recording stubs first on PATH, appending to one event log, so their order shows which `claude`
run belongs to which admission. The selection comes through the selector's file seams. Parameters are the
table cells verbatim; the decode tables below are literals read off the page.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import allure
import pytest

import decl
from conftest import rule

MARKS = rule("INTAKE-SITTING-ADMIT")
GW = "http://gw.test"
POST_URL = f"{GW}/sessions"
ISSUE = "teststuffstash/homelab#7"

REQUEST_Q = ('{"stack":"platform","role":"coordinator","task":"<task>","round":0,"tier":"heavy",'
             '"prefer":"strongest","harness":"claude"}')
D1 = ('{"decision":"dispatch","session":{"id":"s-1","token":"gws_STUB","expires_at":"2027-01-01T09:00:00Z"},'
      '"rail":"anthropic","harness":"claude","model":"claude/gw-model","env":{"ANTHROPIC_BASE_URL":'
      '"http://gw.test/anthropic","ANTHROPIC_AUTH_TOKEN":"gws_STUB","ANTHROPIC_MODEL":"gw-model"},'
      '"context_tokens":200000}')
D2 = ('{"decision":"dispatch","session":{"id":"s-go","token":"gws_STUB","expires_at":"2027-01-01T09:00:00Z"},'
      '"rail":"opencode","harness":"claude","model":"opencode-go/claude-haiku-5-5","env":{"ANTHROPIC_BASE_URL":'
      '"http://gw.test/anthropic","ANTHROPIC_AUTH_TOKEN":"gws_STUB","ANTHROPIC_MODEL":"claude-haiku-5-5"},'
      '"context_tokens":200000}')
F1 = '{"decision":"defer","reason":"rail-window","retry_after_s":600}'

# `gateway answers` → (HTTP status, body)
ANSWERS = {"200, Answer D1": (200, D1), "200, Answer D2": (200, D2), "200, Answer F1": (200, F1),
           '503, the body `{"error":"down"}`': (503, '{"error":"down"}')}
# `the author's claude` → (stdout, exit status); None = it is not to be run
AUTHOR = {"exits 0, prints nothing": ("", 0), "exits 1, prints nothing": ("", 1), "—": None}

FIRST = "as the first row"
REQUEST_1 = "one `POST http://gw.test/sessions`, body Request Q with `<task>` = `intake-gateway-<day>`"
CLAUDE_1 = ("run once: `--model gw-model`; `ANTHROPIC_BASE_URL=http://gw.test/anthropic` and "
            "`ANTHROPIC_AUTH_TOKEN=gws_STUB` in its environment")
RAN_ONCE = [{"model": "gw-model", "ANTHROPIC_BASE_URL": "http://gw.test/anthropic", "ANTHROPIC_AUTH_TOKEN": "gws_STUB"}]
RELEASE_1 = "`DELETE http://gw.test/sessions/s-1`"
RECEIPT_1 = "`rail` `gateway:anthropic`, `model` `gw-model`"

CLAUDE = {CLAUDE_1: RAN_ONCE, "not run": []}
RELEASE = {RELEASE_1: [f"{GW}/sessions/s-1"], "`DELETE http://gw.test/sessions/s-go`": [f"{GW}/sessions/s-go"],
           "none": []}
RECEIPT = {RECEIPT_1: {"rail": "gateway:anthropic", "model": "gw-model"}, "none written": None}

STUB = r'''#!@PYTHON@ -I
import json, os, sys

SCRATCH = "@SCRATCH@"  # baked in: a lens runs under `env -i`
NAME = os.path.basename(sys.argv[0])
ARGS = sys.argv[1:]
PLAN = json.load(open(SCRATCH + "/plan.json"))


def events():
    try:
        return [json.loads(line) for line in open(SCRATCH + "/events.jsonl")]
    except FileNotFoundError:
        return []


def record(**event):
    with open(SCRATCH + "/events.jsonl", "a") as f:
        f.write(json.dumps({"program": NAME, **event}) + "\n")


def after(flag):
    return ARGS[ARGS.index(flag) + 1] if flag in ARGS else None


if NAME == "curl":
    method, url = after("-X"), next((a for a in ARGS if a.startswith("http://")), None)
    record(method=method, url=url, body=after("-d"))
    if method == "POST" and url.endswith("/sessions"):
        nth = sum(1 for e in events() if e.get("method") == "POST" and e.get("url") == url)
        status, body = PLAN["answers"].get(str(nth), PLAN["default_answer"])
        open(after("-o"), "w").write(body)
        sys.stdout.write(str(status))
elif NAME == "claude":
    # the session this run belongs to = the number of admissions asked for so far
    nth = sum(1 for e in events() if e.get("method") == "POST" and e.get("url", "").endswith("/sessions"))
    record(model=after("--model"), ANTHROPIC_BASE_URL=os.environ.get("ANTHROPIC_BASE_URL"),
           ANTHROPIC_AUTH_TOKEN=os.environ.get("ANTHROPIC_AUTH_TOKEN"))
    out, rc = PLAN["claude"].get(str(nth), ["", 0])
    sys.stdout.write(out)
    sys.exit(rc)
elif NAME == "gh":
    record(args=ARGS)
    if ARGS[:2] == ["issue", "view"] and ARGS[-1] in ("labels", "labels,comments"):
        print(json.dumps({"labels": [{"name": "agent-fix"}, {"name": "agent/queued"}], "comments": []}))
elif NAME == "kubectl":
    record(args=ARGS)
    sys.exit(1)
else:  # git (the clone: it holds every commit asked for), s5cmd
    record(args=ARGS)
'''


def _tree(root: Path) -> None:
    """What the launcher reads from its clone."""
    ignore = shutil.ignore_patterns("__pycache__", "specs", "specs-tests", "tests")
    shutil.copytree(decl.REPO / "islands" / "intake", root / "islands" / "intake", ignore=ignore)
    (root / "agents").mkdir()
    for f in (decl.REPO / "agents").iterdir():
        if f.is_file():
            shutil.copy(f, root / "agents" / f.name)
    shutil.copytree(decl.REPO / "docs" / "intake", root / "docs" / "intake")
    rules = Path("argocd") / "resources" / "agent-gateway" / "prometheusrule.yaml"  # the island's alerts
    (root / rules).parent.mkdir(parents=True)
    shutil.copy(decl.REPO / rules, root / rules)
    (root / "gateway" / "specs").mkdir(parents=True)
    (root / "gateway" / "specs" / "README.md").write_text("# specs\n", encoding="utf-8")  # no gap row


def _sitting(scratch: Path, plan: dict, review: str | None = None):
    """Arrange a scratch sitting that offers one input, run it, return what was observed."""
    work = scratch / "work" / "homelab"
    _tree(work)
    for d in ("tmp", "bin", "home", "ts/homelab"):  # ts/: no earlier receipt
        (scratch / d).mkdir(parents=True)
    text = (decl.REPO / "islands" / "intake" / "scripts" / "sitting.sh").read_text(encoding="utf-8")
    # /tmp/ first: the scratch directory itself may sit under /tmp
    for old, new in (("/tmp/", f"{scratch}/tmp/"), ("/work/homelab", str(work)),
                     ("/work/island-repo", str(scratch / "work" / "island-repo"))):
        text = text.replace(old, new)
    (scratch / "sitting.sh").write_text(text, encoding="utf-8")
    stub = STUB.replace("@PYTHON@", sys.executable).replace("@SCRATCH@", str(scratch))
    for name in ("curl", "claude", "gh", "s5cmd", "git", "kubectl"):
        (scratch / "bin" / name).write_text(stub, encoding="utf-8")
        (scratch / "bin" / name).chmod(0o755)
    (scratch / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    issue = {"number": 7, "title": "gateway: one unruled input", "body": "free text", "labels": [],
             "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z",
             "author": {"login": "someone", "is_bot": False}, "comments": []}
    (scratch / "issues.json").write_text(json.dumps([issue]), encoding="utf-8")
    (scratch / "empty.json").write_text("[]", encoding="utf-8")
    (scratch / "refs.json").write_text("{}", encoding="utf-8")
    (scratch / "caller-token").write_text("stub-caller-token", encoding="utf-8")
    # built from nothing: no credential of the pod running the tests reaches the launcher
    env = {"PATH": f"{scratch / 'bin'}{os.pathsep}{os.environ['PATH']}", "HOME": str(scratch / "home"),
           "ISLAND": "gateway", "MODE": "apply", "AGENT_GATEWAY_URL": GW,
           "AGENT_GATEWAY_CALLER_TOKEN_FILE": str(scratch / "caller-token"),
           "INTAKE_ISSUES_JSON": str(scratch / "issues.json"), "INTAKE_PRS_JSON": str(scratch / "empty.json"),
           "INTAKE_REFS_JSON": str(scratch / "refs.json"), "INTAKE_TS_DIR": str(scratch / "ts"),
           "INTAKE_WAIT_MAX": "0", "AGENT_TS_BUCKET": "stub", "AGENT_TS_ENDPOINT": "http://s3.invalid",
           "AGENT_TS_ACCESS_KEY_ID": "stub", "AGENT_TS_SECRET_ACCESS_KEY": "stub"}
    if review:
        env["REVIEW"] = review
    days = {datetime.now(UTC).strftime("%Y-%m-%d")}
    r = subprocess.run(["bash", str(scratch / "sitting.sh")], cwd=scratch, env=env, capture_output=True,
                       text=True, check=False, timeout=300)
    days.add(datetime.now(UTC).strftime("%Y-%m-%d"))  # a run across midnight
    log = (scratch / "events.jsonl")
    events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    path = scratch / "tmp" / "receipt.json"
    receipt = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    for name, body in (("stdout", r.stdout), ("stderr", r.stderr), ("events", json.dumps(events, indent=1))):
        allure.attach(body, name=f"{name} of the sitting", attachment_type=allure.attachment_type.TEXT)
    return r, events, receipt, days


def _posts(events: list[dict]) -> list[int]:
    """The positions of the admission requests in the event log."""
    return [i for i, e in enumerate(events) if e.get("method") == "POST" and e["url"].endswith("/sessions")]


def _claude_for(events: list[dict], nth: int) -> list[dict]:
    """The `claude` runs between the nth admission request (from 0) and the next one."""
    at = _posts(events)
    end = at[nth + 1] if nth + 1 < len(at) else len(events)
    return [e for e in events[at[nth]:end] if e["program"] == "claude"]


def _claim(name: str, got, want) -> None:
    with allure.step(f"Then: {name} = {want!r}"):
        assert got == want


AUTHOR_HEADER = ("description", "gateway_answers", "the_authors_claude", "expected_request", "expected_claude",
                 "expected_release", "expected_stdout_line", "expected_receipt", "expected_exit")


def _row(desc: str, *cells):
    return pytest.param(desc, *cells, marks=MARKS, id=desc.removesuffix(" ⚖"))


@pytest.mark.parametrize(AUTHOR_HEADER, [
    _row("admitted-on-anthropic", "200, Answer D1", "exits 0, prints nothing", REQUEST_1, CLAUDE_1, RELEASE_1,
         "—", RECEIPT_1, "0"),
    _row("deferred-at-a-limit ⚖", "200, Answer F1", "—", FIRST, "not run", "none",
         "`island-intake: the gateway deferred [rail-window] — exit 1, Argo retries with backoff`",
         "none written", "1"),
    _row("go-rail-released-unused ⚖", "200, Answer D2", "—", FIRST, "not run",
         "`DELETE http://gw.test/sessions/s-go`",
         "`island-intake: the gateway answered on the Go rail (opencode opencode-go/claude-haiku-5-5) — "
         "released unused — exit 1, Argo retries with backoff`", "none written", "1"),
    _row("gateway-answers-503", '503, the body `{"error":"down"}`', "—", FIRST, "not run", "none",
         '`island-intake: the gateway deferred [gateway-http 503: {"error":"down"}] — exit 1, '
         "Argo retries with backoff`", "none written", "1"),
    _row("author-fails-ruling-nothing ⚖", "200, Answer D1", "exits 1, prints nothing", FIRST, FIRST, FIRST,
         "`island-intake: gateway — the author session failed and ruled nothing — exit 1, Argo retries`",
         FIRST, "1"),
])
def test_the_authors_admission(description, gateway_answers, the_authors_claude, expected_request, expected_claude,
                               expected_release, expected_stdout_line, expected_receipt, expected_exit,
                               tmp_path: Path) -> None:
    allure.dynamic.title(description)
    first = {"expected_request": REQUEST_1, "expected_claude": CLAUDE_1, "expected_release": RELEASE_1,
             "expected_receipt": RECEIPT_1}
    cell = {k: (first[k] if v == FIRST else v) for k, v in
            (("expected_request", expected_request), ("expected_claude", expected_claude),
             ("expected_release", expected_release), ("expected_receipt", expected_receipt))}
    assert cell["expected_request"] == REQUEST_1
    author = AUTHOR[the_authors_claude]
    with allure.step(f"Given: the gateway answers {gateway_answers}; the author's claude {the_authors_claude}"):
        plan = {"answers": {}, "default_answer": ANSWERS[gateway_answers],
                "claude": {"1": list(author)} if author else {}}
    with allure.step("When: the launcher runs a sitting that offers one input"):
        r, events, receipt, days = _sitting(tmp_path, plan)

    posts = [events[i] for i in _posts(events)]
    with allure.step(f"Then: request? = {expected_request}"):
        assert [p["url"] for p in posts] == [POST_URL]
        assert posts[0]["body"] in {REQUEST_Q.replace("<task>", f"intake-gateway-{d}") for d in days}
    ran = [{k: e[k] for k in RAN_ONCE[0]} for e in events if e["program"] == "claude"]
    _claim("claude?", ran, CLAUDE[cell["expected_claude"]])
    _claim("release?", [e["url"] for e in events if e.get("method") == "DELETE"], RELEASE[cell["expected_release"]])
    if expected_stdout_line != "—":
        line = expected_stdout_line.strip("`")
        with allure.step(f"Then: stdout line? = {line}"):
            assert line in r.stdout.splitlines(), r.stdout
    written = None if receipt is None else {"rail": receipt["rail"], "model": receipt["model"]}
    _claim("receipt?", written, RECEIPT[cell["expected_receipt"]])
    _claim("exit?", r.returncode, int(expected_exit))


# what the author prints where it "ruled its one input `queue`, held one issue for labels and named it in one
# `unit:` line"
RULED_AND_HELD = (f"INTAKE-RULED: {ISSUE} queue -\n"
                  f"INTAKE-HOLD: {ISSUE} add=agent-fix,agent/queued\n"
                  f"unit: {ISSUE} base=0123456789abcdef\n")

BEFORE_LENS = ("the author, admitted on Answer D1, ruled its one input `queue`, held one issue for labels and named "
               "it in one `unit:` line whose base commit the clone holds, and in no `rows:` line")
BEFORE_REPAIR = ("as the first row, and the unit lens's request was answered 200, Answer D1, and its `claude` "
                 "exited 0")
# `before this request` → the number of admission requests before the row's own
BEFORE = {BEFORE_LENS: 1, BEFORE_REPAIR: 2}

LENS_HEADER = ("description", "before_this_request", "gateway_answers_this_request", "expected_task",
               "expected_claude_for_it", "expected_receipt", "expected_then")


@pytest.mark.parametrize(LENS_HEADER, [
    _row("lens-deferred-at-a-limit ⚖", BEFORE_LENS, "200, Answer F1", "`intake-gateway-<day>-lens-unit-0`", "not run",
         '`review.lenses` is the one entry `{"lens": "unit", "unit": 0, "status": "deferred: the gateway deferred '
         '[rail-window]", "runs": 0, "rail": "", "model": ""}`',
         "the next request is the repair's, `<task>` = `intake-gateway-<day>-repair`"),
    _row("repair-deferred-at-a-limit ⚖", BEFORE_REPAIR, "200, Answer F1", "`intake-gateway-<day>-repair`", "not run",
         '`review.repair` is `{"status": "deferred: the gateway deferred [rail-window]", "rail": "", "model": ""}`',
         "no later `POST` to `<gateway>/sessions`; exit 0"),
])
def test_a_lens_and_the_repairs_admission(description, before_this_request, gateway_answers_this_request,
                                          expected_task, expected_claude_for_it, expected_receipt, expected_then,
                                          tmp_path: Path) -> None:
    allure.dynamic.title(description)
    nth = BEFORE[before_this_request]
    with allure.step(f"Given: {before_this_request}; this request is answered {gateway_answers_this_request}"):
        plan = {"answers": {str(nth + 1): ANSWERS[gateway_answers_this_request]}, "default_answer": (200, D1),
                "claude": {"1": [RULED_AND_HELD, 0]}}
    with allure.step("When: the launcher runs a sitting with REVIEW=review-repair"):
        r, events, receipt, days = _sitting(tmp_path, plan, review="review-repair")

    bodies = [events[i]["body"] for i in _posts(events)]
    tasks = [json.loads(b)["task"] for b in bodies]

    def task(cell: str) -> set[str]:
        return {cell.strip("`").replace("<day>", d) for d in days}

    with allure.step(f"Then: task? = {expected_task}"):
        assert tasks[nth] in task(expected_task), tasks
    with allure.step("Then: every request's body is Request Q, only `<task>` differing"):
        assert bodies == [REQUEST_Q.replace("<task>", t) for t in tasks]
    _claim("claude for it?", _claude_for(events, nth), {"not run": []}[expected_claude_for_it])
    assert receipt is not None, r.stdout
    if description.startswith("lens-"):
        _claim("receipt? review.lenses", receipt["review"]["lenses"],
               [{"lens": "unit", "unit": 0, "status": "deferred: the gateway deferred [rail-window]", "runs": 0,
                 "rail": "", "model": ""}])
        with allure.step(f"Then: then? = {expected_then}"):
            assert tasks[nth + 1] in task("intake-gateway-<day>-repair"), tasks
    else:
        _claim("receipt? review.repair", receipt["review"]["repair"],
               {"status": "deferred: the gateway deferred [rail-window]", "rail": "", "model": ""})
        with allure.step(f"Then: then? = {expected_then}"):
            assert len(tasks) == nth + 1, tasks
            assert r.returncode == 0, r.stdout
