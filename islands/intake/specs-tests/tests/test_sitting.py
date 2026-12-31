"""specs/sitting.md — one rule()-labelled case per row of INTAKE-SITTING-ADMIT; every case runs the launcher.

The launcher is `scripts/sitting.sh` as checked out, copied with only its absolute paths (/tmp/, /work/homelab,
/work/island-repo) pointed into the case's scratch directory. `curl`, `claude`, `agent-codex`, `gh`, `s5cmd`, `git`
and `kubectl` are recording stubs first on PATH, appending to one event log, so their order shows which harness
run belongs to which admission. `agent-codex` hands its text over as the real one does: a `codex exec --json`
`agent_message` event appended to the file `$RUN_LOG` names, nothing on stdout. The selection comes through the selector's file seams. Parameters are the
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
REQUEST_QC = ('{"stack":"platform","role":"coordinator","task":"<task>","round":0,"tier":"heavy",'
              '"prefer":"strongest","harness":"codex"}')
D1 = ('{"decision":"dispatch","session":{"id":"s-1","token":"gws_STUB","expires_at":"2027-01-01T09:00:00Z"},'
      '"rail":"anthropic","harness":"claude","model":"claude/gw-model","env":{"ANTHROPIC_BASE_URL":'
      '"http://gw.test/anthropic","ANTHROPIC_AUTH_TOKEN":"gws_STUB","ANTHROPIC_MODEL":"gw-model"},'
      '"context_tokens":200000}')
D2 = ('{"decision":"dispatch","session":{"id":"s-go","token":"gws_STUB","expires_at":"2027-01-01T09:00:00Z"},'
      '"rail":"opencode","harness":"claude","model":"opencode-go/claude-haiku-5-5","env":{"ANTHROPIC_BASE_URL":'
      '"http://gw.test/anthropic","ANTHROPIC_AUTH_TOKEN":"gws_STUB","ANTHROPIC_MODEL":"claude-haiku-5-5"},'
      '"context_tokens":200000}')
D3 = ('{"decision":"dispatch","session":{"id":"s-cx","token":"gws_STUB","expires_at":"2027-01-01T09:00:00Z"},'
      '"rail":"codex","harness":"codex","model":"codex/gw-codex-model","env":{"OPENAI_BASE_URL":'
      '"http://gw.test/openai/v1","OPENAI_API_KEY":"gws_STUB","CODEX_MODEL":"gw-codex-model"},'
      '"context_tokens":null}')
F1 = '{"decision":"defer","reason":"rail-window","retry_after_s":600}'
F2 = '{"decision":"defer","reason":"rail-capacity","retry_after_s":60}'
NO_ANSWER = ("000", "")  # `—`: curl is given no answer for this request

# `gateway answers` → (HTTP status, body)
ANSWERS = {"200, Answer D1": (200, D1), "200, Answer D2": (200, D2), "200, Answer D3": (200, D3),
           "200, Answer F1": (200, F1), "200, Answer F2": (200, F2),
           '503, the body `{"error":"down"}`': (503, '{"error":"down"}'), "—": None}
# `the author's harness` → (its output, exit status); None = neither is to be run
AUTHOR = {"exits 0, prints nothing": ("", 0), "exits 1, prints nothing": ("", 1), "—": None}

FIRST = "as the first row"
SECOND = "as the second row"
REQUEST_1 = "one `POST http://gw.test/sessions`, body Request Q with `<task>` = `intake-gateway-<day>`"
REQUEST_2 = ("two `POST http://gw.test/sessions`, both with `<task>` = `intake-gateway-<day>`: body Request Q, then "
             "body Request QC")
HARNESS_CLAUDE = ("`claude` run once: `--model gw-model`; `ANTHROPIC_BASE_URL=http://gw.test/anthropic` and "
                  "`ANTHROPIC_AUTH_TOKEN=gws_STUB` in its environment; `agent-codex` not run")
HARNESS_CODEX = ("`agent-codex` run once: `CODEX_MODEL=gw-codex-model` and "
                 "`OPENAI_BASE_URL=http://gw.test/openai/v1` in its environment; `claude` not run")
RAN_CLAUDE = {"model": "gw-model", "ANTHROPIC_BASE_URL": "http://gw.test/anthropic",
              "ANTHROPIC_AUTH_TOKEN": "gws_STUB"}
RAN_CODEX = {"CODEX_MODEL": "gw-codex-model", "OPENAI_BASE_URL": "http://gw.test/openai/v1"}
NONE_RUN = {"claude": [], "agent-codex": []}
RELEASE_1 = "`DELETE http://gw.test/sessions/s-1`"
RECEIPT_1 = "`rail` `gateway:anthropic`, `model` `gw-model`"

# `request?` → the request blocks, in order
REQUEST = {REQUEST_1: [REQUEST_Q], REQUEST_2: [REQUEST_Q, REQUEST_QC]}
HARNESS = {HARNESS_CLAUDE: {"claude": [RAN_CLAUDE], "agent-codex": []},
           HARNESS_CODEX: {"claude": [], "agent-codex": [RAN_CODEX]}, "none run": NONE_RUN}
RELEASE = {RELEASE_1: [f"{GW}/sessions/s-1"], "`DELETE http://gw.test/sessions/s-go`": [f"{GW}/sessions/s-go"],
           "`DELETE http://gw.test/sessions/s-cx`": [f"{GW}/sessions/s-cx"], "none": []}
RECEIPT = {RECEIPT_1: {"rail": "gateway:anthropic", "model": "gw-model"},
           "`rail` `gateway:codex`, `model` `gw-codex-model`": {"rail": "gateway:codex", "model": "gw-codex-model"},
           "none written": None}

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
    # a lens: its prompt, and the masked page in the directory it is started in, if one is there
    page = "masked/7.md"
    record(model=after("--model"), ANTHROPIC_BASE_URL=os.environ.get("ANTHROPIC_BASE_URL"),
           ANTHROPIC_AUTH_TOKEN=os.environ.get("ANTHROPIC_AUTH_TOKEN"), prompt=after("-p"),
           masked=open(page, encoding="utf-8").read() if os.path.exists(page) else None)
    out, rc = PLAN["claude"].get(str(nth), ["", 0])
    sys.stdout.write(out)
    sys.exit(rc)
elif NAME == "agent-codex":
    nth = sum(1 for e in events() if e.get("method") == "POST" and e.get("url", "").endswith("/sessions"))
    record(CODEX_MODEL=os.environ.get("CODEX_MODEL"), OPENAI_BASE_URL=os.environ.get("OPENAI_BASE_URL"))
    out, rc = PLAN["codex"].get(str(nth), ["", 0])
    with open(os.environ["RUN_LOG"], "a") as f:
        if out:
            f.write(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": out}}) + "\n")
    sys.exit(rc)
elif NAME == "gh":
    record(args=ARGS)
    if ARGS[:2] == ["issue", "view"] and ARGS[-1] in ("labels", "labels,comments"):
        print(json.dumps({"labels": [{"name": "agent-fix"}, {"name": "agent/queued"}], "comments": []}))
    elif ARGS[:2] == ["issue", "view"] and "title,body" in ARGS:  # the lens's case copy of the body
        print(PLAN.get("issue_body", ""))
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


def _sitting(scratch: Path, plan: dict, review: str | None = None, extra_env: dict[str, str] | None = None):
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
    for name in ("curl", "claude", "agent-codex", "gh", "s5cmd", "git", "kubectl"):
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
    env.update(extra_env or {})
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


def _runs(events: list[dict]) -> dict[str, list[dict]]:
    """What each harness stand-in saw, per run."""
    return {name: [{k: e[k] for k in seen} for e in events if e["program"] == name]
            for name, seen in (("claude", RAN_CLAUDE), ("agent-codex", RAN_CODEX))}


def _claim(name: str, got, want) -> None:
    with allure.step(f"Then: {name} = {want!r}"):
        assert got == want


AUTHOR_HEADER = ("description", "gateway_answers", "gateway_answers_the_second_ask", "the_authors_harness",
                 "expected_request", "expected_harness", "expected_release", "expected_stdout_line",
                 "expected_receipt", "expected_exit")


def _row(desc: str, *cells):
    return pytest.param(desc, *cells, marks=MARKS, id=desc.removesuffix(" ⚖"))


@pytest.mark.parametrize(AUTHOR_HEADER, [
    _row("admitted-on-anthropic", "200, Answer D1", "—", "exits 0, prints nothing", REQUEST_1, HARNESS_CLAUDE,
         RELEASE_1, "—", RECEIPT_1, "0"),
    _row("admitted-on-codex-at-a-limit ⚖", "200, Answer F1", "200, Answer D3", "exits 0, prints nothing", REQUEST_2,
         HARNESS_CODEX, "`DELETE http://gw.test/sessions/s-cx`",
         "`island-intake: the gateway deferred [rail-window] — asking for codex`",
         "`rail` `gateway:codex`, `model` `gw-codex-model`", "0"),
    _row("deferred-at-a-limit ⚖", "200, Answer F1", "200, Answer F2", "—", SECOND, "none run", "none",
         "`island-intake: the gateway deferred [rail-capacity] — exit 1, Argo retries with backoff`",
         "none written", "1"),
    _row("go-rail-released-unused ⚖", "200, Answer D2", "200, Answer F2", "—", SECOND, "none run",
         "`DELETE http://gw.test/sessions/s-go`",
         "`island-intake: the gateway answered on the Go rail (opencode opencode-go/claude-haiku-5-5) — "
         "released unused — asking for codex`", "none written", "1"),
    _row("gateway-answers-503 ⚖", '503, the body `{"error":"down"}`', "—", "—", FIRST, "none run", "none",
         '`island-intake: the gateway deferred [gateway-http 503: {"error":"down"}] — exit 1, '
         "Argo retries with backoff`", "none written", "1"),
    _row("author-fails-ruling-nothing ⚖", "200, Answer D1", "—", "exits 1, prints nothing", FIRST, FIRST, FIRST,
         "`island-intake: gateway — the author session failed and ruled nothing — exit 1, Argo retries`",
         FIRST, "1"),
])
def test_the_authors_admission(description, gateway_answers, gateway_answers_the_second_ask, the_authors_harness,
                               expected_request, expected_harness, expected_release, expected_stdout_line,
                               expected_receipt, expected_exit, tmp_path: Path) -> None:
    allure.dynamic.title(description)
    named = {FIRST: {"expected_request": REQUEST_1, "expected_harness": HARNESS_CLAUDE,
                     "expected_release": RELEASE_1, "expected_receipt": RECEIPT_1},
             SECOND: {"expected_request": REQUEST_2}}
    cell = {k: (named[v][k] if v in named else v) for k, v in
            (("expected_request", expected_request), ("expected_harness", expected_harness),
             ("expected_release", expected_release), ("expected_receipt", expected_receipt))}
    author = AUTHOR[the_authors_harness]
    with allure.step(f"Given: the gateway answers {gateway_answers}, the second ask {gateway_answers_the_second_ask}; "
                     f"the author's harness {the_authors_harness}"):
        answers = {str(n): ANSWERS[a] for n, a in ((1, gateway_answers), (2, gateway_answers_the_second_ask))
                   if ANSWERS[a]}
        # the harness the admitting answer names does what the cell says, on whichever request admits
        session = {str(n): list(author) for n in (1, 2)} if author else {}
        plan = {"answers": answers, "default_answer": NO_ANSWER, "claude": session, "codex": session}
    with allure.step("When: the launcher runs a sitting that offers one input"):
        r, events, receipt, days = _sitting(tmp_path, plan)

    posts = [events[i] for i in _posts(events)]
    with allure.step(f"Then: request? = {expected_request}"):
        assert [p["url"] for p in posts] == [POST_URL] * len(REQUEST[cell["expected_request"]])
        assert [p["body"] for p in posts] in [
            [b.replace("<task>", f"intake-gateway-{d}") for b in REQUEST[cell["expected_request"]]] for d in days]
    _claim("harness?", _runs(events), HARNESS[cell["expected_harness"]])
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

TASK_LENS = "`intake-gateway-<day>-lens-unit-0`, in one request"
TASK_REPAIR = "`intake-gateway-<day>-repair`, in two requests: body Request Q, then body Request QC"
# `task?` → (the task, the request blocks that carry it)
TASK = {TASK_LENS: ("intake-gateway-<day>-lens-unit-0", [REQUEST_Q]),
        TASK_REPAIR: ("intake-gateway-<day>-repair", [REQUEST_Q, REQUEST_QC])}
D3_AND_RUN = "200, Answer D3; the repair's `agent-codex` exits 0"

LENS_HEADER = ("description", "before_this_request", "gateway_answers_this_request",
               "gateway_answers_the_second_ask", "expected_task", "expected_harness_for_it", "expected_receipt",
               "expected_then")


@pytest.mark.parametrize(LENS_HEADER, [
    _row("lens-deferred-at-a-limit ⚖", BEFORE_LENS, "200, Answer F1", "—", TASK_LENS, "none run",
         '`review.lenses` is the one entry `{"lens": "unit", "unit": 0, "status": "deferred: the gateway deferred '
         '[rail-window]", "runs": 0, "rail": "", "model": ""}`',
         "the next request is the repair's first: body Request Q with `<task>` = `intake-gateway-<day>-repair`"),
    _row("repair-deferred-at-a-limit ⚖", BEFORE_REPAIR, "200, Answer F1", "200, Answer F2", TASK_REPAIR, "none run",
         '`review.repair` is `{"status": "deferred: the gateway deferred [rail-capacity]", "rail": "", "model": ""}`',
         "no later `POST` to `<gateway>/sessions`; exit 0"),
    _row("repair-admitted-on-codex ⚖", SECOND, "200, Answer F1", D3_AND_RUN, SECOND, HARNESS_CODEX,
         '`review.repair` is `{"status": "ran", "rail": "gateway:codex", "model": "gw-codex-model"}`',
         "`DELETE http://gw.test/sessions/s-cx`, and no later `POST` to `<gateway>/sessions`; exit 0"),
])
def test_a_lens_and_the_repairs_admission(description, before_this_request, gateway_answers_this_request,
                                          gateway_answers_the_second_ask, expected_task, expected_harness_for_it,
                                          expected_receipt, expected_then, tmp_path: Path) -> None:
    allure.dynamic.title(description)
    before = BEFORE_REPAIR if before_this_request == SECOND else before_this_request
    task_cell = TASK_REPAIR if expected_task == SECOND else expected_task
    second = "200, Answer D3" if gateway_answers_the_second_ask == D3_AND_RUN else gateway_answers_the_second_ask
    nth = BEFORE[before]
    with allure.step(f"Given: {before}; this request is answered {gateway_answers_this_request}, the second ask "
                     f"{gateway_answers_the_second_ask}"):
        answers = {str(nth + 1): ANSWERS[gateway_answers_this_request]}
        if ANSWERS[second]:
            answers[str(nth + 2)] = ANSWERS[second]
        plan = {"answers": answers, "default_answer": (200, D1), "claude": {"1": [RULED_AND_HELD, 0]},
                "codex": {str(nth + 2): ["", 0]}}
    with allure.step("When: the launcher runs a sitting with REVIEW=review-repair"):
        r, events, receipt, days = _sitting(tmp_path, plan, review="review-repair")

    at = _posts(events)
    bodies = [events[i]["body"] for i in at]
    tasks = [json.loads(b)["task"] for b in bodies]
    name, blocks = TASK[task_cell]
    mine = len(blocks)  # the requests of the row's session, from the nth on

    with allure.step(f"Then: task? = {task_cell}"):
        assert bodies[nth:nth + mine] in [
            [b.replace("<task>", name.replace("<day>", d)) for b in blocks] for d in days], bodies
        assert tasks.count(tasks[nth]) == mine, tasks
    end = at[nth + mine] if nth + mine < len(at) else len(events)
    _claim("harness for it?", _runs(events[at[nth]:end]), HARNESS[expected_harness_for_it])
    assert receipt is not None, r.stdout
    if description.startswith("lens-"):
        _claim("receipt? review.lenses", receipt["review"]["lenses"],
               [{"lens": "unit", "unit": 0, "status": "deferred: the gateway deferred [rail-window]", "runs": 0,
                 "rail": "", "model": ""}])
        with allure.step(f"Then: then? = {expected_then}"):
            assert bodies[nth + 1] in [REQUEST_Q.replace("<task>", f"intake-gateway-{d}-repair") for d in days]
        return
    want = ({"status": "ran", "rail": "gateway:codex", "model": "gw-codex-model"}
            if description.startswith("repair-admitted") else
            {"status": "deferred: the gateway deferred [rail-capacity]", "rail": "", "model": ""})
    _claim("receipt? review.repair", receipt["review"]["repair"], want)
    with allure.step(f"Then: then? = {expected_then}"):
        assert len(tasks) == nth + mine, tasks
        assert r.returncode == 0, r.stdout
        if description.startswith("repair-admitted"):
            assert f"{GW}/sessions/s-cx" in [e["url"] for e in events[at[-1]:] if e.get("method") == "DELETE"]
