"""GW-GIT-BROKER — the git credential broker (specs/endpoints/git-broker.md): `python -m agent_gateway git-broker`.

World: git-broker (specs/worlds/git-broker.json, byte-identical twin tests/fixtures/git-broker.json) — what the kube API
answers the broker; declared once here, every row's `world` cell names it. The tables are the spec's, verbatim; each header
is the parameter list (`name?` ⇄ `expected_name`), each description the row id. The broker runs on its REAL kube clients
(`KubeTokenReviews`, `KubeSecretReader`) over `conftest.FakeKube`, so what a row observes is the HTTP the broker sent.
The last four cases (a process that starts bare, a gateway that serves neither route, the world's twin and its values) are
unlabelled chassis guards.
"""

from __future__ import annotations

import json
import logging
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from ._rows import enter_world, expect, inputs
from .conftest import GIT_BROKER_WORLD, quiet, rule, then, when, world

WORLD_DOC = Path(__file__).resolve().parents[1] / "specs" / "worlds" / "git-broker.json"
SERIES = re.compile(r'^git_broker_requests_total\{route="([a-z-]+)",outcome="([a-z-]+)"\} (\d+)$', re.M)
TRANSIENT = "503 unresolvable (transient), Retry-After 2"
HOMELAB = "homelab:agentstack-worker"
PLATFORM_LOOP = "platform-agents:agentstack-loop"


def _row(fn):
    """Label a case as a GW-GIT-BROKER row: it observes the broker's answer."""
    for mark in rule("GW-GIT-BROKER"):
        fn = mark(fn)
    return fn


def _presented(kube, caller: str) -> dict[str, str]:
    """The Authorization header a row's `caller` cell sends; a fault cell arms the fake API and sends a valid bearer."""
    if caller == "no bearer":
        return {}
    if caller == "unauthenticated":
        return {"authorization": "Bearer caller-bearer-not-in-the-world"}
    if caller == "the API does not answer":
        kube.review_fault = "refused"
        caller = HOMELAB
    elif caller == "the API answers 403":
        kube.review_fault = 403
        caller = HOMELAB
    return {"authorization": "Bearer " + kube.bearer_of(caller)}


def _answer(kube, r: httpx.Response) -> str:
    """The `answer?` cell's spelling: the status, then `«Secret»` for a served token, else the plain-text body (+ Retry-After)."""
    if not r.headers.get("content-type", "").startswith("text/plain"):
        return f"{r.status_code} [content-type {r.headers.get('content-type')}]"
    if r.status_code == 200:
        return f"200 «{kube.value_names().get(r.text, '?')}»"
    retry = f", Retry-After {r.headers['retry-after']}" if "retry-after" in r.headers else ""
    return f"{r.status_code} {r.text}{retry}"


def _reviews(kube) -> str:
    calls = kube.review_calls
    if not calls:
        return "none"
    if all(a == [] for a in calls):
        return "one, naming no audience" if len(calls) == 1 else f"{len(calls)}, naming no audience"
    return f"{len(calls)}, naming {calls}"


def _reads(kube) -> str:
    return ", ".join(kube.secret_reads) or "none"


def _alter(kube, secret: str) -> None:
    """The `secret` cell: what the fake API answers for the one Secret the call reads."""
    faults = {"404": 404, "403": 403, "503": 503, "401": 401, "connection refused": "refused"}
    if secret in faults:
        kube.secret_fault = faults[secret]
        return
    label = {"no agent-git-token label": "homelab.teststuff.net/agent-git-token", "no loop-git-token label": "homelab.teststuff.net/loop-git-token"}
    other = {"worker-ns circles": ("platform.teststuff.net/worker-ns", "circles"), "loop-ns circles-agents": ("platform.teststuff.net/loop-ns", "circles-agents")}

    def mutate(obj: dict, key: str) -> None:
        if secret in label:
            obj["metadata"]["labels"].pop(label[secret])
        elif secret in other:
            obj["metadata"]["labels"][other[secret][0]] = other[secret][1]
        elif secret == "no key token":
            obj["data"].pop(key)
        elif secret == "key token empty":
            obj["data"][key] = ""
        elif secret not in ("as the world holds it", "not read"):
            raise ValueError(f"no such secret cell {secret!r}")

    kube.mutate = mutate


async def _series(broker) -> dict[tuple[str, str], int]:
    with quiet():
        r = await broker.get("/metrics")
    return {(m[0], m[1]): int(m[2]) for m in SERIES.findall(r.text)}


# -- The review ------------------------------------------------------------------------------------------------------
REVIEW_ROWS = [
    pytest.param("git-broker", "GET /git-token?ns=homelab", "homelab:agentstack-worker", "one, naming no audience", "200 «agent-git-homelab»",
                 id="a pod's default token is reviewed for no audience of the gateway's"),
    pytest.param("git-broker", "GET /git-token", "homelab:agentstack-worker", "none", "403 forbidden",
                 id="a call that names no namespace is refused without a review"),
    pytest.param("git-broker", "GET /git-token?ns=homelab", "no bearer", "none", "403 forbidden",
                 id="a call with no bearer is refused without a review"),
    pytest.param("git-broker", "GET /git-token?ns=homelab", "unauthenticated", "one, naming no audience", "403 forbidden",
                 id="a bearer that does not authenticate is refused"),
    pytest.param("git-broker", "GET /git-token?ns=homelab", "the API does not answer", "one, naming no audience", TRANSIENT,
                 id="a review the API does not answer is a blip, not a refusal ⚖"),
    pytest.param("git-broker", "GET /git-token?ns=homelab", "the API answers 403", "one, naming no audience", TRANSIENT,
                 id="the API refusing the broker's review is a blip too ⚖"),
]


@pytest.mark.parametrize(("world", "call", "caller", "expected_reviews", "expected_answer"), REVIEW_ROWS)
@_row
async def test_the_review(world, call, caller, expected_reviews, expected_answer, kube, broker):
    enter_world(world)
    inputs(call=call, caller=caller)
    headers = _presented(kube, caller)
    with when(f"{call} as {caller}"):
        r = await broker.get(call.removeprefix("GET "), headers=headers)
    expect({"reviews": _reviews(kube), "answer": _answer(kube, r)}, reviews=expected_reviews, answer=expected_answer)


# -- Who is served ---------------------------------------------------------------------------------------------------
SERVED_ROWS = [
    pytest.param("git-broker", "GET /git-token?ns=homelab", "homelab:agentstack-worker", "200 «agent-git-homelab»", "agent-git-homelab",
                 id="a ride's worker gets its own repo's token"),
    pytest.param("git-broker", "GET /git-token?ns=homelab", "homelab:agentstack-loop", "200 «agent-git-homelab»", "agent-git-homelab",
                 id="another ServiceAccount of the same namespace is served too ⚖"),
    pytest.param("git-broker", "GET /git-token?ns=homelab", "circles:agentstack-worker", "403 forbidden", "none",
                 id="a worker of another namespace is refused"),
    pytest.param("git-broker", "GET /git-token?ns=home", "homelab:agentstack-worker", "403 forbidden", "none",
                 id="a namespace that is only the start of the caller's is refused"),
    pytest.param("git-broker", "GET /loop-git-token?ns=platform-agents&role=coordinator", "platform-agents:agentstack-loop", "200 «loop-git-platform»", "loop-git-platform",
                 id="a stack's loop gets its coordinator token"),
    pytest.param("git-broker", "GET /loop-git-token?ns=platform-agents", "platform-agents:agentstack-loop", "200 «loop-git-platform»", "loop-git-platform",
                 id="no role means coordinator"),
    pytest.param("git-broker", "GET /loop-git-token?ns=platform-agents&role=", "platform-agents:agentstack-loop", "200 «loop-git-platform»", "loop-git-platform",
                 id="an empty role means coordinator"),
    pytest.param("git-broker", "GET /loop-git-token?ns=platform-agents&role=reviewer", "platform-agents:agentstack-loop", "200 «loop-reviewer-git-platform»", "loop-reviewer-git-platform",
                 id="the reviewer role has its own token"),
    pytest.param("git-broker", "GET /loop-git-token?ns=platform-agents&role=intake", "platform-agents:agentstack-loop", "200 «loop-intake-git-platform»", "loop-intake-git-platform",
                 id="the intake role has its own token"),
    pytest.param("git-broker", "GET /loop-git-token?ns=platform-agents&role=reviewer", "platform-agents:agentstack-workbench-run", "403 forbidden", "none",
                 id="a loop home's other ServiceAccount never gets a loop token"),
    pytest.param("git-broker", "GET /loop-git-token?ns=platform-agents&role=coordinator", "circles-agents:agentstack-loop", "403 forbidden", "none",
                 id="another stack's loop is refused"),
    pytest.param("git-broker", "GET /loop-git-token?ns=platform-agents&role=admin", "platform-agents:agentstack-loop", "404 unresolvable", "none",
                 id="a role nobody defined has no token"),
    pytest.param("git-broker", "GET /loop-git-token?ns=homelab&role=coordinator", "homelab:agentstack-loop", "404 unresolvable", "none",
                 id="a namespace that is no loop home has no loop token"),
]


@pytest.mark.parametrize(("world", "call", "caller", "expected_answer", "expected_secret_read"), SERVED_ROWS)
@_row
async def test_who_is_served(world, call, caller, expected_answer, expected_secret_read, kube, broker):
    enter_world(world)
    inputs(call=call, caller=caller)
    headers = _presented(kube, caller)
    with when(f"{call} as {caller}"):
        r = await broker.get(call.removeprefix("GET "), headers=headers)
    expect({"answer": _answer(kube, r), "secret_read": _reads(kube)}, answer=expected_answer, secret_read=expected_secret_read)


# -- What the Secret says --------------------------------------------------------------------------------------------
GIT = "GET /git-token?ns=homelab"
LOOP = "GET /loop-git-token?ns=platform-agents"
SECRET_ROWS = [
    pytest.param("git-broker", GIT, "as the world holds it", "200 «agent-git-homelab»", id="a Secret labelled for the namespace is served"),
    pytest.param("git-broker", GIT, "404", "404 unresolvable", id="a Secret that does not exist is a verdict"),
    pytest.param("git-broker", GIT, "403", "404 unresolvable", id="a Secret the broker may not read is a verdict"),
    pytest.param("git-broker", GIT, "no agent-git-token label", "404 unresolvable", id="a Secret without the worker label is not a git token"),
    pytest.param("git-broker", GIT, "worker-ns circles", "404 unresolvable", id="a Secret labelled for another namespace is not served"),
    pytest.param("git-broker", GIT, "no key token", "404 unresolvable", id="a Secret without its key has nothing to serve"),
    pytest.param("git-broker", GIT, "key token empty", "404 unresolvable", id="a Secret whose key is empty has nothing to serve"),
    pytest.param("git-broker", LOOP, "no loop-git-token label", "404 unresolvable", id="a loop Secret without the loop label is not served"),
    pytest.param("git-broker", LOOP, "loop-ns circles-agents", "404 unresolvable", id="a loop Secret labelled for another loop home is not served"),
    pytest.param("git-broker", GIT, "503", TRANSIENT, id="an API server error is a blip"),
    pytest.param("git-broker", GIT, "401", TRANSIENT, id="the API refusing the broker's own identity is a blip"),
    pytest.param("git-broker", LOOP, "connection refused", TRANSIENT, id="an API that cannot be reached is a blip"),
]


@pytest.mark.parametrize(("world", "call", "secret", "expected_answer"), SECRET_ROWS)
@_row
async def test_what_the_secret_says(world, call, secret, expected_answer, kube, broker):
    enter_world(world)
    inputs(call=call, secret=secret)
    caller = HOMELAB if call.startswith("GET /git-token") else PLATFORM_LOOP
    _alter(kube, secret)
    headers = _presented(kube, caller)
    with when(f"{call} as {caller}, the Secret: {secret}"):
        r = await broker.get(call.removeprefix("GET "), headers=headers)
    expect({"answer": _answer(kube, r)}, answer=expected_answer)


# -- The cache -------------------------------------------------------------------------------------------------------
CACHE_ROWS = [
    pytest.param("git-broker", "fetch, +59 s, fetch", "200, 200", 1, id="a token is kept for a minute"),
    pytest.param("git-broker", "fetch, +61 s, fetch", "200, 200", 2, id="a token older than a minute is read again"),
    pytest.param("git-broker", "missing: fetch, restored, +4 s, fetch", "404, 404", 1, id="a missing Secret is remembered briefly"),
    pytest.param("git-broker", "failing: fetch, restored, +4 s, fetch", "503, 503", 1, id="a blip stays a blip while it is remembered"),
    pytest.param("git-broker", "missing: fetch, restored, +6 s, fetch", "404, 200", 2, id="a missing Secret is looked for again after five seconds"),
    pytest.param("git-broker", "failing: fetch, restored, +6 s, fetch", "503, 200", 2, id="a remembered blip ends after five seconds"),
    pytest.param("git-broker", "fetch, +1 s, fetch as circles", "200, 403", 1, id="a kept token is not served to a stranger"),
]


@pytest.mark.parametrize(("world", "sequence", "expected_answers", "expected_kube_reads"), CACHE_ROWS)
@_row
async def test_the_cache(world, sequence, expected_answers, expected_kube_reads, kube, broker, clock):
    enter_world(world)
    inputs(sequence=sequence)
    steps = [s.strip() for s in sequence.split(",")]
    if ": " in steps[0]:
        mode, steps[0] = steps[0].split(": ", 1)
        kube.secret_fault = {"missing": 404, "failing": 503}[mode]
    statuses: list[int] = []
    with when(f"the calls of {sequence!r}, all GET /git-token?ns=homelab"):
        for step in steps:
            if step == "restored":
                kube.secret_fault = None
            elif step.startswith("+"):
                clock.advance(float(step.removeprefix("+").removesuffix(" s")))
            else:
                caller = "circles:agentstack-worker" if step == "fetch as circles" else HOMELAB
                statuses.append((await broker.get("/git-token?ns=homelab", headers=_presented(kube, caller))).status_code)
    expect({"answers": ", ".join(map(str, statuses)), "kube_reads": len(kube.secret_reads)},
           answers=expected_answers, kube_reads=expected_kube_reads)


# -- What is logged and counted --------------------------------------------------------------------------------------
LOG_ROWS = [
    pytest.param("git-broker", "GET /git-token?ns=homelab", "homelab:agentstack-worker", "as the world holds it",
                 "GET /git-token ns=homelab → 200 served (agent-git-homelab) by system:serviceaccount:homelab:agentstack-worker", "git-token/served",
                 id="a served fetch names the Secret and who asked ⚖"),
    pytest.param("git-broker", "GET /git-token?ns=homelab", "circles:agentstack-worker", "not read",
                 "GET /git-token ns=homelab → 403 refused by system:serviceaccount:circles:agentstack-worker", "git-token/refused",
                 id="a refused fetch names who asked ⚖"),
    pytest.param("git-broker", "GET /git-token?ns=homelab", "no bearer", "not read",
                 "GET /git-token ns=homelab → 403 refused by nobody", "git-token/refused",
                 id="a refused fetch with no bearer says so"),
    pytest.param("git-broker", "GET /git-token", "homelab:agentstack-worker", "not read",
                 "GET /git-token ns=none → 403 refused by nobody", "git-token/refused",
                 id="a call with no namespace is logged as such"),
    pytest.param("git-broker", "GET /git-token?ns=homelab", "homelab:agentstack-worker", "403",
                 "GET /git-token ns=homelab → 404 absent (agent-git-homelab: kube API 403)", "git-token/absent",
                 id="an absent token says what the API answered"),
    pytest.param("git-broker", "GET /loop-git-token?ns=platform-agents", "platform-agents:agentstack-loop", "503",
                 "GET /loop-git-token ns=platform-agents role=coordinator → 503 transient (loop-git-platform: kube API 503)", "loop-git-token/transient",
                 id="a loop fetch names its role"),
    pytest.param("git-broker", "GET /git-token?ns=homelab", "the API does not answer", "not read",
                 "GET /git-token ns=homelab → 503 review-transient", "git-token/review-transient",
                 id="a review the API does not answer is counted apart"),
    pytest.param("git-broker", "GET /git-token?ns=a%0Ab", "homelab:agentstack-worker", "not read",
                 "GET /git-token ns=invalid → 403 refused by system:serviceaccount:homelab:agentstack-worker", "git-token/refused",
                 id="a namespace that is no DNS label is never logged as sent ⚖"),
    pytest.param("git-broker", "GET /loop-git-token?ns=platform-agents&role=a%0Ab", "platform-agents:agentstack-loop", "not read",
                 "GET /loop-git-token ns=platform-agents role=unknown → 404 absent (no such loop token)", "loop-git-token/absent",
                 id="a role nobody defined is never logged as sent ⚖"),
]


@pytest.mark.parametrize(("world", "call", "caller", "secret", "expected_log_line_contains", "expected_counted"), LOG_ROWS)
@_row
async def test_what_is_logged_and_counted(world, call, caller, secret, expected_log_line_contains, expected_counted, kube, broker, caplog):
    enter_world(world)
    inputs(call=call, caller=caller, secret=secret)
    caplog.set_level(logging.INFO)
    _alter(kube, secret)
    headers = _presented(kube, caller)
    before = await _series(broker)
    with when(f"{call} as {caller}, the Secret: {secret}"):
        await broker.get(call.removeprefix("GET "), headers=headers)
    after = await _series(broker)
    moved = {f"{r}/{o}": after[(r, o)] - before[(r, o)] for (r, o) in after if after[(r, o)] != before[(r, o)]}
    counted = next(iter(moved)) if moved == {next(iter(moved), ""): 1} else f"moved {moved}"
    lines = [rec.getMessage() for rec in caplog.records if rec.name == "gateway.git_broker"]
    held = expected_log_line_contains if any(expected_log_line_contains in m for m in lines) else f"no line holds {expected_log_line_contains!r}: {lines}"
    expect({"log_line_contains": held, "counted": counted}, log_line_contains=expected_log_line_contains, counted=expected_counted)
    presented = headers.get("authorization", "").removeprefix("Bearer ")
    every = [rec.getMessage() for rec in caplog.records]
    leaked = [f for f in ("fake-", presented) if f and any(f in m for m in every)]
    with then("no line of the process holds `fake-` or the presented bearer", never_logged={"expected": [], "actual": leaked}):
        assert not leaked, f"logged: {leaked}"


# -- The probes and the first scrape ---------------------------------------------------------------------------------
PROBE_ROWS = [
    pytest.param("git-broker", "cannot be reached", "GET /healthz", '200 {"ok": true}', id="readiness does not wait for the kube API ⚖"),
    pytest.param("git-broker", "cannot be reached", "GET /livez", '200 {"ok": true}', id="liveness reads nothing"),
    pytest.param("git-broker", "cannot be reached", "GET /metrics", "200, the ten git_broker_requests_total series at 0",
                 id="every series is there before the first request"),
]


@pytest.mark.parametrize(("world", "kube_api", "call", "expected_answer"), PROBE_ROWS)
@_row
async def test_the_probes_and_the_first_scrape(world, kube_api, call, expected_answer, kube, broker):
    enter_world(world)
    inputs(kube_api=kube_api, call=call)
    kube.review_fault = kube.secret_fault = "refused"
    with when(f"{call}, the kube API cannot be reached"):
        r = await broker.get(call.removeprefix("GET "))
    if call.endswith("/metrics"):
        series = {(m[0], m[1]): int(m[2]) for m in SERIES.findall(r.text)}
        want = {(route, o) for route in ("git-token", "loop-git-token") for o in ("served", "refused", "absent", "transient", "review-transient")}
        ok = r.status_code == 200 and set(series) == want and len(SERIES.findall(r.text)) == 10 and not any(series.values())
        answer = "200, the ten git_broker_requests_total series at 0" if ok else f"{r.status_code}, {series}"
    else:
        answer = f"{r.status_code} {json.dumps(r.json())}"
    touched = kube.review_calls or kube.secret_reads
    expect({"answer": answer + (" (and it read the kube API)" if touched else "")}, answer=expected_answer)


# -- Chassis guards (unlabelled): the process, the gateway, the world ------------------------------------------------
def test_the_process_starts_bare():
    """Acceptance 3: `python -m agent_gateway git-broker` answers /healthz with no policy, no store and no LLM credential."""
    world()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {"PATH": os.environ.get("PATH", ""), "GATEWAY_PORT": str(port), "GATEWAY_POLICY": "/nonexistent/policy.json",
           "GATEWAY_DB": "/nonexistent/gateway.db", "GATEWAY_LOG_LEVEL": "WARNING"}
    proc = subprocess.Popen([sys.executable, "-m", "agent_gateway", "git-broker"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        answer = None
        for _ in range(150):
            try:
                answer = httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=2)
                break
            except httpx.HTTPError:
                assert proc.poll() is None, f"the process exited {proc.returncode}"
                time.sleep(0.1)
        assert answer is not None and answer.status_code == 200 and answer.json() == {"ok": True}
    finally:
        proc.terminate()
        proc.wait(timeout=20)


async def test_the_gateway_serves_neither_route(gw):
    """Acceptance 4: the gateway process serves neither git route."""
    world()
    for path in ("/git-token?ns=homelab", "/loop-git-token?ns=platform-agents"):
        assert (await gw.get(path, headers={"authorization": "Bearer x"})).status_code == 404, path


def test_the_world_and_its_twin():
    """The world file is byte-identical to its fixture twin, and no value in it is real: `fake-` + the Secret's name."""
    world()
    assert WORLD_DOC.read_bytes() == GIT_BROKER_WORLD.read_bytes()
    doc = json.loads(GIT_BROKER_WORLD.read_text(encoding="utf-8"))
    assert all(s["value"] == f"fake-{name}" for name, s in doc["secrets"].items())
