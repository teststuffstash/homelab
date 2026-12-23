"""GW-MODEL-VERSION — a claude session is dispatched on the exact version the gateway scored, and
`GET /catalog/anthropic` shows it (specs/endpoints/catalog-anthropic.md).

World: policy-default · the benched set placed in the store as the openrouter leg keeps it (`benchmarks`, every row
`intelligence` 50 unless the cell says `no score`) and the manual file where a row names one. The tables are the
spec's, verbatim; the header is the parameter list, the description the test id.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_gateway.providers import SNAPSHOT_SOURCE

from ._rows import enter_world, expect, inputs
from .conftest import attach_json, bearer, given, open_session, quiet, rule, when

pytestmark = rule("GW-MODEL-VERSION")

HERE = Path(__file__).resolve().parent
SCHEMA = json.loads((HERE.parent / "specs" / "endpoints" / "catalog-anthropic.schema.json").read_text(encoding="utf-8"))
T0 = 1_800_000_000.0
MESSAGES = "/anthropic/v1/messages"
NO_SCORE = " (no score)"


def seed(store, app, tmp_path, benched: str, manual: str) -> None:
    """Place the `benched` and `manual` cells: the benched set in the store's openrouter snapshot, the manual rows in a file."""
    if benched != "none":
        rows = {}
        for cell in benched.split(", "):
            unscored = cell.endswith(NO_SCORE)
            rows[cell.removesuffix(NO_SCORE)] = {"intelligence": None if unscored else 50, "coding": None, "agentic": None,
                                                 "coding_agent": None, "coding_agent_name": None}
        store.snapshot_save(SNAPSHOT_SOURCE, T0, {"models": {}, "sources": {}, "benchmarks": rows})
    if manual != "none":
        doc = {"rows": [{"id": mid, "intelligence": 50, "coding": None, "agentic": None, "source_url": "https://bench.example/m",
                         "read_at": "2026-12-20", "note": "a hand-entered row"} for mid in manual.split(", ")]}
        path = tmp_path / "benchmarks-manual.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        app.state.tier_derivation.manual_path = str(path)


# -- Which version a family is dispatched as ------------------------------------------------------------
DISPATCH_ROWS = [
    pytest.param("anthropic/claude-sonnet-5.6, anthropic/claude-sonnet-5.5", "none", "claude/sonnet", "claude-sonnet-5-6",
                 id="the newest version is dispatched by its exact id ⚖"),
    pytest.param("anthropic/claude-sonnet-5.9, anthropic/claude-sonnet-5.10", "none", "claude/sonnet", "claude-sonnet-5-10",
                 id="versions are ordered by number, not as text"),
    pytest.param("anthropic/claude-sonnet-5.6, anthropic/claude-sonnet-6", "none", "claude/sonnet", "claude-sonnet-6",
                 id="a version of one number"),
    pytest.param("anthropic/claude-sonnet-5.5, anthropic/claude-sonnet-5.6 (no score)", "none", "claude/sonnet", "claude-sonnet-5-6",
                 id="a version without a score is still the newest ⚖"),
    pytest.param("anthropic/claude-sonnet-5.5", "anthropic/claude-sonnet-5.6", "claude/sonnet", "claude-sonnet-5-6",
                 id="a manual row's version counts ⚖"),
    pytest.param("anthropic/claude-opus-5.6", "none", "claude/sonnet", "sonnet", id="another family's versions name nothing here"),
    pytest.param("anthropic/claude-4.5-sonnet", "none", "claude/sonnet", "sonnet", id="an id with the version before the family is no version ⚖"),
    pytest.param("none", "none", "claude/sonnet", "sonnet", id="nothing benched: the bare family name, as before"),
]


@pytest.mark.parametrize(("benched", "manual", "expected_model", "expected_env_model"), DISPATCH_ROWS, ids=[p.id for p in DISPATCH_ROWS])
async def test_which_version_a_family_is_dispatched_as(gw, app, store, tmp_path, benched, manual, expected_model, expected_env_model):
    enter_world("policy-default")
    inputs(benched=benched, manual=manual)
    with given(f"benched = {benched}; manual = {manual}"):
        seed(store, app, tmp_path, benched, manual)
    with when("POST /sessions as a reviewer with harness claude"):
        doc = await open_session(gw, role="reviewer", harness="claude")
    attach_json("the dispatch answer's model and env", {"model": doc["model"], "env_model": doc["env"]["ANTHROPIC_MODEL"]})
    expect({"model": doc["model"], "env_model": doc["env"]["ANTHROPIC_MODEL"]}, model=expected_model, env_model=expected_env_model)


# -- The view ------------------------------------------------------------------------------------------
def _spell(view: dict) -> str:
    def fam(f):
        vs = ", ".join(f"{v['id']} = {v['aa_id']}" for v in f["versions"])
        return f"{f['policy_id']} → {f['dispatches']} [{vs}]"
    return ", ".join(fam(f) for f in view["families"])


def _shape(view: dict) -> str:
    out, fam, ver, nr = (SCHEMA["output"], SCHEMA["$defs"]["family_row"], SCHEMA["$defs"]["version_row"], SCHEMA["$defs"]["not_run_entry"])
    ok = (set(view) == set(out["required"]) and all(set(f) == set(fam["required"]) for f in view["families"])
          and all(set(v) == set(ver["required"]) for f in view["families"] for v in f["versions"])
          and all(set(n) == set(nr["required"]) for f in view["families"] for n in f["not_run"]))
    return "exactly the schema's required keys" if ok else f"MISMATCH {view}"


VIEW_ROWS = [
    pytest.param("anthropic/claude-sonnet-5.5, anthropic/claude-sonnet-5.6, anthropic/claude-opus-5.5", "none", 200,
                 "claude/haiku → haiku [], claude/opus → claude-opus-5-5 [claude-opus-5-5 = anthropic/claude-opus-5.5], "
                 "claude/sonnet → claude-sonnet-5-6 [claude-sonnet-5-6 = anthropic/claude-sonnet-5.6, claude-sonnet-5-5 = anthropic/claude-sonnet-5.5]",
                 id="each family shows its versions and the one it is dispatched as"),
    pytest.param("anthropic/claude-sonnet-5.5", "anthropic/claude-sonnet-5.6", 200,
                 "claude/haiku → haiku [], claude/opus → opus [], "
                 "claude/sonnet → claude-sonnet-5-6 [claude-sonnet-5-6 = anthropic/claude-sonnet-5.6, claude-sonnet-5-5 = anthropic/claude-sonnet-5.5]",
                 id="a manual row's version is on the view too"),
    pytest.param("anthropic/claude-fable-5.2, anthropic/claude-sonnet-5.6", "none", 200,
                 "claude/haiku → haiku [], claude/opus → opus [], claude/sonnet → claude-sonnet-5-6 [claude-sonnet-5-6 = anthropic/claude-sonnet-5.6]",
                 id="a family no list names is not shown ⚖"),
    pytest.param("none", "none", 200, "claude/haiku → haiku [], claude/opus → opus [], claude/sonnet → sonnet []",
                 id="nothing benched is an answer, not an error"),
]


@pytest.mark.parametrize(("benched", "manual", "expected_status", "expected_families"), VIEW_ROWS, ids=[p.id for p in VIEW_ROWS])
async def test_the_view(gw, app, store, tmp_path, benched, manual, expected_status, expected_families):
    enter_world("policy-default")
    inputs(benched=benched, manual=manual)
    with given(f"benched = {benched}; manual = {manual}"):
        seed(store, app, tmp_path, benched, manual)
    with when("GET /catalog/anthropic, no credential"):
        r = await gw.get("/catalog/anthropic")
    doc = r.json()
    attach_json("the view", doc)
    expect({"status": r.status_code, "families": _spell(doc)}, status=expected_status, families=expected_families)
    expect({"shape": _shape(doc)}, shape="exactly the schema's required keys")
    assert "authorization" not in {k.lower() for k in r.headers}, "the view returns no credential"


# -- Who did not run the dispatched version ------------------------------------------------------------
BENCHED = "anthropic/claude-sonnet-5.5, anthropic/claude-sonnet-5.6, anthropic/claude-haiku-5.5"
RUN_ROWS = [
    pytest.param("claude-sonnet-5-6", "none", id="a session that ran the dispatched version is not listed"),
    pytest.param("claude-sonnet-5-5", "null · reviewer · claude-sonnet-5-5", id="a session that ran another version is listed with its role ⚖"),
    pytest.param("claude-sonnet-5-6-20261201", "none", id="a dated spelling is the same version"),
    pytest.param("claude-sonnet-5-6, claude-sonnet-5-5", "none", id="a sub-agent's other version later is its own choice ⚖"),
    pytest.param("claude-haiku-5-5, sonnet, claude-sonnet-5-5", "null · reviewer · claude-sonnet-5-5",
                 id="a side call or a bare alias first is passed over"),
    pytest.param("claude-sonnet-5-5; then a second session: claude-sonnet-5-6", "none", id="the next session that runs it clears the entry"),
    pytest.param("prober: claude-haiku-4-5", "none", id="a side-call family is not judged ⚖"),
]


async def _run(gw, role: str, models: list[str]) -> None:
    doc = await open_session(gw, role=role, harness="claude")
    for m in models:
        r = await gw.post(MESSAGES, json={"model": m, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 8}, headers=bearer(doc))
        assert r.status_code == 200, r.text


@pytest.mark.parametrize(("sessions", "expected_not_run"), RUN_ROWS, ids=[p.id for p in RUN_ROWS])
async def test_who_did_not_run_the_dispatched_version(gw, app, store, clock, tmp_path, sessions, expected_not_run):
    enter_world("policy-default")
    inputs(sessions=sessions)
    with given(f"benched = {BENCHED}; the world observes and no token is presented"):
        seed(store, app, tmp_path, BENCHED, "none")
    with when(f"the sessions ride: {sessions}"):
        role = "prober" if sessions.startswith("prober: ") else "reviewer"
        with quiet():  # the rides' own requests are not the row's evidence: the view below is
            for one in sessions.removeprefix("prober: ").split("; then a second session: "):  # each is one session's requests
                await _run(gw, role, one.split(", "))
                clock.advance(1)  # sessions are ordered by their admission time
    r = await gw.get("/catalog/anthropic")
    doc = r.json()
    attach_json("the view", doc)
    entries = [f"{'null' if n['caller'] is None else n['caller']} · {n['role']} · {n['id']}" for f in doc["families"] for n in f["not_run"]]
    expect({"not_run": ", ".join(entries) or "none"}, not_run=expected_not_run)
