"""GW-SESSIONS-ADMIT — POST /sessions: may this unit run now, and on which cell (specs/endpoints/sessions.md
§Admission → GW-SESSIONS-ADMIT). The tables there — the policy walk, the explicit overrides, the
harness that follows the cell and the preferred end of the list (world policy-codex), what is an HTTP error, counting — are this
module's parametrize lists: header == argnames, description == id (tests/_rows.py)."""

from __future__ import annotations

import dataclasses
import logging
import re

import pytest

from ._codex_world import fresh_report
from ._rows import DASH, POLICY, body_of, enter_world, expect, inputs
from .conftest import (
    ISLAND,
    arrange_derivation,
    attach_json,
    check,
    err,
    given,
    open_session,
    quiet,
    rule,
    then,
    when,
)
from .test_sessions_capacity import _rate

pytestmark = rule("GW-SESSIONS-ADMIT")

TASK = "homelab-2588-r1"
SUB_REF = "platform-agents/claude-session"
ALL_RESOLVE = "all resolve"
MISS = "anthropic_ref definitive miss"
TRANSIENT = "anthropic_ref transient fault"
# how a rail is filled: an explicit (role, harness) pair the rail serves
FILL = {
    "anthropic": {"role": "reviewer", "harness": "claude"},
    "opencode": {"role": "worker", "harness": "opencode"},
    "openrouter": {"role": "worker", "harness": "goose"},
    "codex": {"role": "prober", "harness": "codex"},
}
DEFAULT_RAILS = ("anthropic", "opencode", "openrouter")
CODEX_RAILS = ("anthropic", "opencode", "codex")


async def fill_rails(gw, active: str, rails: tuple[str, ...]) -> None:
    """Given: `active` = the active sessions per rail (`anthropic/opencode/openrouter` → `0/3/0`),
    opened quietly — one summary attachment instead of n exchanges."""
    counts = {r: int(n) for r, n in zip(rails, active.split("/"), strict=True)}
    filled = {r: n for r, n in counts.items() if n}
    with given(f"active = {active}: " + (", ".join(f"rail {r} holds {n} active sessions" for r, n in filled.items())
                                         or "no rail holds a session")):
        with quiet():
            for r, n in filled.items():
                for i in range(n):
                    await open_session(gw, task=f"fill-{r}-{i}", rail=r, **FILL[r])
        if filled:
            attach_json("filled rails", filled)


async def set_credential(app, secrets, credential: str) -> None:
    """Given: `credential` = the stack's refs as the Secret source answers them."""
    with given(f"credential = {credential}"):
        if credential == MISS:
            secrets.secrets.pop(SUB_REF)
            app.state.resolver.forget()
        elif credential == TRANSIENT:
            secrets.transient.add(SUB_REF)
            app.state.resolver.forget()


def shape(doc: dict) -> None:
    """Then: the answer's keys are exactly the decision's."""
    if doc.get("decision") == "defer":
        with then("a defer carries exactly decision, reason, retry_after_s ≥ 1",
                  keys={"expected": ["decision", "reason", "retry_after_s"], "actual": sorted(doc)}):
            assert set(doc) == {"decision", "reason", "retry_after_s"} and doc["retry_after_s"] >= 1, doc
    else:
        want = ["context_tokens", "decision", "env", "harness", "model", "rail", "rail_choice", "session"]
        with then("a dispatch carries exactly decision, session, rail, harness, model, env, context_tokens, rail_choice",
                  keys={"expected": want, "actual": sorted(doc)}):
            assert set(doc) == set(want), doc


async def _active(gw, rail: str) -> int:
    with quiet():
        text = (await gw.get("/metrics")).text
    return int(re.search(rf'^gateway_sessions_active\{{rail="{rail}"\}} (\d+)$', text, re.M).group(1))


# -- the policy walk -------------------------------------------------------------------------------
WALK = [
    pytest.param("policy-default", "platform", "worker", "0/0/0", ALL_RESOLVE, "dispatch", "opencode", "opencode-go/deepseek-v4.1-flash", DASH,
                 id="a worker takes the first rail in its list"),
    pytest.param("policy-default", "platform", "worker", "0/3/0", ALL_RESOLVE, "dispatch", "openrouter", "deepseek/deepseek-v4-flash", DASH,
                 id="the first rail is full, the second is taken"),
    pytest.param("policy-default", "platform", "worker", "0/3/20", ALL_RESOLVE, "defer", DASH, DASH, "rail-capacity",
                 id="every allowed rail is full"),
    pytest.param("policy-default", "platform", "reviewer", "0/0/0", ALL_RESOLVE, "dispatch", "anthropic", "claude/sonnet", DASH,
                 id="a reviewer rides the subscription first"),
    pytest.param("policy-default", "platform", "reviewer", "5/0/0", ALL_RESOLVE, "dispatch", "opencode", "opencode-go/claude-haiku-5-5", DASH,
                 id="the subscription is full, the reviewer takes Go"),
    pytest.param("policy-default", "platform", "reviewer", "0/0/0", MISS, "dispatch", "opencode", "opencode-go/claude-haiku-5-5", DASH,
                 id="the stack's anthropic ref does not resolve, the walk continues ⚖"),
    pytest.param("policy-default", "platform", "prober", "0/0/0", MISS, "defer", DASH, DASH, "credential-unresolved",
                 id="the only allowed rail's credential does not resolve"),
    pytest.param("policy-default", "nope", "worker", "0/0/0", ALL_RESOLVE, "defer", DASH, DASH, "stack-unknown",
                 id="an unknown stack"),
]


@pytest.mark.parametrize(("world", "stack", "role", "active", "credential", "expected_decision", "expected_rail", "expected_model", "expected_reason"), WALK)
async def test_the_policy_walk(gw, app, secrets, world, stack, role, active, credential,
                               expected_decision, expected_rail, expected_model, expected_reason):
    enter_world(world)
    inputs(stack=stack, role=role, active=active, credential=credential)
    await fill_rails(gw, active, DEFAULT_RAILS)
    await set_credential(app, secrets, credential)
    body = {"stack": stack, "role": role, "task": TASK}
    with when(f"POST /sessions {body}"):
        r = await gw.post("/sessions", json=body)
    assert r.status_code == 200, r.text
    doc = r.json()
    expect(doc, decision=expected_decision, rail=expected_rail, model=expected_model, reason=expected_reason)
    shape(doc)


# -- explicit tier, harness and rail ----------------------------------------------------------------
OVERRIDES = [
    pytest.param("policy-default", "worker", "heavy", POLICY, POLICY, "dispatch", "opencode", "opencode-go/claude-haiku-5-5", DASH,
                 id="an explicit tier picks the model inside the rail"),
    pytest.param("policy-default", "worker", POLICY, "goose", POLICY, "dispatch", "opencode", "opencode-go/deepseek-v4.1-flash", DASH,
                 id="an explicit harness narrows the walk to its dialect"),
    pytest.param("policy-default", "worker", "light", "claude", POLICY, "dispatch", "openrouter", "deepseek/deepseek-v4-flash", DASH,
                 id="an explicit harness passes the rail whose cells all speak another dialect"),
    pytest.param("policy-default", "prober", POLICY, "opencode", POLICY, "defer", DASH, DASH, "role-rail-denied",
                 id="a harness that cannot speak the role's only rail ⚖"),
    pytest.param("policy-default", "worker", POLICY, "claude", "anthropic", "defer", DASH, DASH, "role-rail-denied",
                 id="an explicit rail the role is not allowed"),
    pytest.param("policy-default", "worker", POLICY, "claude", "codex", "defer", DASH, DASH, "role-rail-denied",
                 id="an explicit rail the policy does not declare ⚖"),
    pytest.param("policy-default", "worker", POLICY, POLICY, "openrouter", "dispatch", "openrouter", "deepseek/deepseek-v4-flash", DASH,
                 id="an explicit rail the role is allowed is taken even when later in the list ⚖"),
]


@pytest.mark.parametrize(("world", "role", "tier", "harness", "rail", "expected_decision", "expected_rail", "expected_model", "expected_reason"), OVERRIDES)
async def test_explicit_tier_harness_and_rail(gw, world, role, tier, harness, rail,
                                              expected_decision, expected_rail, expected_model, expected_reason):
    enter_world(world)
    inputs(role=role, tier=tier, harness=harness, rail=rail)
    body = {"stack": "platform", "task": TASK, **body_of(role=role, tier=tier, harness=harness, rail=rail)}
    with when(f"POST /sessions {body}"):
        r = await gw.post("/sessions", json=body)
    assert r.status_code == 200, r.text
    doc = r.json()
    expect(doc, decision=expected_decision, rail=expected_rail, model=expected_model, reason=expected_reason)
    shape(doc)


# -- the harness follows the cell (world policy-codex) ----------------------------------------------
CELL = [
    pytest.param("policy-codex", "reviewer", POLICY, POLICY, POLICY, "5/3/0", "dispatch", "codex", "codex", "codex/fixture-model", DASH,
                 id="without a harness the walk crosses the dialect boundary: the reviewer reaches codex ⚖"),
    pytest.param("policy-codex", "reviewer", POLICY, POLICY, POLICY, "5/0/0", "dispatch", "opencode", "claude", "opencode-go/claude-haiku-5-5", DASH,
                 id="a dual-dialect rail keeps the role's harness"),
    pytest.param("policy-codex", "reviewer", "standard", POLICY, POLICY, "5/0/0", "dispatch", "opencode", "opencode", "opencode-go/deepseek-v4.1-flash", DASH,
                 id="the Go cell's dialect is the model's: an openai cell rides the opencode harness"),
    pytest.param("policy-codex", "reviewer", "standard", "claude", POLICY, "5/0/0", "dispatch", "opencode", "claude", "opencode-go/claude-haiku-5-5", DASH,
                 id="an explicit harness on the Go rail skips the openai cells and takes the Claude model"),
    pytest.param("policy-codex", "worker", POLICY, POLICY, POLICY, "0/3/2", "dispatch", "anthropic", "claude", "claude/sonnet", DASH,
                 id="an opencode-harness worker reaching the anthropic rail rides claude ⚖"),
    pytest.param("policy-codex", "reviewer", POLICY, "claude", POLICY, "5/3/0", "defer", DASH, DASH, DASH, "rail-capacity",
                 id="an explicit harness still narrows the walk to its dialect"),
    pytest.param("policy-codex", "reviewer", POLICY, POLICY, "codex", "0/0/0", "dispatch", "codex", "codex", "codex/fixture-model", DASH,
                 id="an explicit rail without a harness takes the rail's harness ⚖"),
]


async def codex_ready(codex_app, clock) -> None:
    with given("codex headroom observed fresh: 20 % / 64 % (the rail's admission gate)"):
        codex_app.state.codex.headroom.observe(fresh_report(clock))


@pytest.mark.parametrize(("world", "role", "tier", "harness", "rail", "active",
                          "expected_decision", "expected_rail", "expected_harness", "expected_model", "expected_reason"), CELL)
async def test_the_harness_follows_the_cell(codex_app, codex_gw, clock, world, role, tier, harness, rail, active,
                                            expected_decision, expected_rail, expected_harness, expected_model, expected_reason):
    enter_world(world)
    inputs(role=role, tier=tier, harness=harness, rail=rail, active=active)
    await codex_ready(codex_app, clock)
    await fill_rails(codex_gw, active, CODEX_RAILS)
    body = {"stack": "platform", "task": TASK, **body_of(role=role, tier=tier, harness=harness, rail=rail)}
    with when(f"POST /sessions {body}"):
        r = await codex_gw.post("/sessions", json=body)
    assert r.status_code == 200, r.text
    expect(r.json(), decision=expected_decision, rail=expected_rail, harness=expected_harness, model=expected_model, reason=expected_reason)


ENV_FOLLOWS = [
    pytest.param("policy-codex", "worker", "0/3/2", "claude", "ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_MODEL",
                 id="the env is the picked harness's"),
]


@pytest.mark.parametrize(("world", "role", "active", "expected_harness", "expected_env_keys"), ENV_FOLLOWS)
async def test_the_env_follows_the_picked_harness(codex_app, codex_gw, clock, world, role, active, expected_harness, expected_env_keys):
    enter_world(world)
    inputs(role=role, active=active)
    await codex_ready(codex_app, clock)
    await fill_rails(codex_gw, active, CODEX_RAILS)
    body = {"stack": "platform", "task": TASK, "role": role}
    with when(f"POST /sessions {body} — no harness"):
        doc = await open_session(codex_gw, **body)
    expect({"harness": doc["harness"], "env_keys": ", ".join(doc["env"])}, harness=expected_harness, env_keys=expected_env_keys)


# -- the preferred end of the list (world policy-codex: anthropic heavy = [sonnet, opus, fable]) ------
REVIEW_TASK = "specs-review homelab#2700"
FABLE_STRUCK = "harness-gave-up on (anthropic, claude/fable)"
PREFER = [
    pytest.param("policy-codex", "reviewer", "heavy", POLICY, "0/0/0", DASH, "dispatch", "anthropic", "claude/sonnet",
                 id="no preference: the list is walked from its head"),
    pytest.param("policy-codex", "reviewer", "heavy", "cheapest", "0/0/0", DASH, "dispatch", "anthropic", "claude/sonnet",
                 id="cheapest is the default, spelled"),
    pytest.param("policy-codex", "reviewer", "heavy", "strongest", "0/0/0", DASH, "dispatch", "anthropic", "claude/fable",
                 id="strongest takes the last model of the rail's list ⚖"),
    pytest.param("policy-codex", "reviewer", "heavy", "strongest", "0/0/0", FABLE_STRUCK, "dispatch", "anthropic", "claude/opus",
                 id="the strongest is struck: the next-strongest is taken, not the cheapest ⚖"),
    pytest.param("policy-codex", "reviewer", "standard", "strongest", "5/0/0", DASH, "dispatch", "opencode", "opencode-go/claude-haiku-5-5",
                 id="the role's rail order stands: the next rail's list is walked from its end too ⚖"),
    pytest.param("policy-codex", "reviewer", "standard", "strongest", "0/0/0", DASH, "dispatch", "anthropic", "claude/sonnet",
                 id="a one-model list is the same from either end"),
]


@pytest.mark.parametrize(("world", "role", "tier", "prefer", "active", "strikes",
                          "expected_decision", "expected_rail", "expected_model"), PREFER)
async def test_the_preferred_end_of_the_list(codex_app, codex_gw, clock, world, role, tier, prefer, active, strikes,
                                             expected_decision, expected_rail, expected_model):
    enter_world(world)
    inputs(role=role, tier=tier, prefer=prefer, active=active, strikes=strikes)
    await codex_ready(codex_app, clock)
    await fill_rails(codex_gw, active, CODEX_RAILS)
    asked = {"stack": "platform", "task": REVIEW_TASK, **body_of(role=role, tier=tier, prefer=prefer)}
    with given(f"strikes = {strikes}"):
        if strikes == FABLE_STRUCK:  # the task's attempt 1, admitted with the same preference, ends harness-gave-up (cell scope)
            with quiet():
                first = await open_session(codex_gw, **asked)
                o = await codex_gw.post(f"/sessions/{first['session']['id']}/outcome", json={"class": "harness-gave-up"})
                await codex_gw.delete(f"/sessions/{first['session']['id']}")
            attach_json(f"arranged strike: harness-gave-up on ({first['rail']}, {first['model']})", o.json())
            assert (first["rail"], first["model"]) == ("anthropic", "claude/fable"), first
            assert o.json()["strike"] == {"class": "harness-gave-up", "scope": "cell"}, o.text
    body = {**asked, **({"attempt": 2} if strikes != DASH else {})}
    with when(f"POST /sessions {body}"):
        r = await codex_gw.post("/sessions", json=body)
    assert r.status_code == 200, r.text
    doc = r.json()
    expect(doc, decision=expected_decision, rail=expected_rail, model=expected_model)
    shape(doc)


# -- the strongest is the highest score (world policy-codex; the anthropic heavy derivation is arranged by the row) --
def _derivation(cell: str) -> list[tuple[str, float | None]]:
    """`claude/sonnet 59, claude/opus 65, claude/fable no score` → [(id, score | None)] in the derived list's order."""
    out: list[tuple[str, float | None]] = []
    for part in cell.split(", "):
        mid, _, score = part.rpartition(" ")
        if score == "score":  # "no score"
            mid = mid.removesuffix(" no")
            out.append((mid, None))
        else:
            out.append((mid, float(score)))
    return out


HIGHEST = [
    pytest.param("policy-codex", "reviewer", "heavy", "strongest", "claude/sonnet 59, claude/opus 65, claude/fable 62", "0/0/0", DASH,
                 "dispatch", "anthropic", "claude/opus", id="strongest takes the highest score, not the list's end ⚖"),
    pytest.param("policy-codex", "reviewer", "heavy", "strongest", "claude/haiku 40, claude/fable 62, claude/opus 65, claude/sonnet 59", "0/0/0",
                 "harness-gave-up on (anthropic, claude/opus)", "dispatch", "anthropic", "claude/fable",
                 id="the highest score struck: the next score down, not the list's head or its end ⚖"),
    pytest.param("policy-codex", "reviewer", "heavy", "cheapest", "claude/sonnet 59, claude/opus 65, claude/fable 62", "0/0/0", DASH,
                 "dispatch", "anthropic", "claude/sonnet", id="cheapest still takes the head"),
    pytest.param("policy-codex", "reviewer", "heavy", "strongest", "claude/sonnet 59, claude/opus 65, claude/fable 65", "0/0/0", DASH,
                 "dispatch", "anthropic", "claude/fable", id="equal scores keep the list's order from its end ⚖"),
    pytest.param("policy-codex", "reviewer", "heavy", "strongest", "claude/sonnet 59, claude/opus 65, claude/fable no score", "0/0/0", DASH,
                 "dispatch", "anthropic", "claude/opus", id="an id with no score is walked after every scored one ⚖"),
]


@pytest.mark.parametrize(("world", "role", "tier", "prefer", "derivation", "active", "strikes",
                          "expected_decision", "expected_rail", "expected_model"), HIGHEST)
async def test_the_strongest_is_the_highest_score(codex_app, codex_gw, clock, world, role, tier, prefer, derivation, active, strikes,
                                                  expected_decision, expected_rail, expected_model):
    enter_world(world)
    inputs(role=role, tier=tier, prefer=prefer, derivation=derivation, active=active, strikes=strikes)
    await codex_ready(codex_app, clock)
    await fill_rails(codex_gw, active, CODEX_RAILS)
    arrange_derivation("anthropic", tier, _derivation(derivation))
    asked = {"stack": "platform", "task": REVIEW_TASK, **body_of(role=role, tier=tier, prefer=prefer)}
    with given(f"strikes = {strikes}"):
        if strikes != DASH:  # attempt 1, admitted with the same preference, ends harness-gave-up (cell scope)
            with quiet():
                first = await open_session(codex_gw, **asked)
                o = await codex_gw.post(f"/sessions/{first['session']['id']}/outcome", json={"class": "harness-gave-up"})
                await codex_gw.delete(f"/sessions/{first['session']['id']}")
            attach_json(f"arranged strike: harness-gave-up on ({first['rail']}, {first['model']})", o.json())
            assert (first["rail"], first["model"]) == ("anthropic", "claude/opus"), first
    body = {**asked, **({"attempt": 2} if strikes != DASH else {})}
    with when(f"POST /sessions {body}"):
        r = await codex_gw.post("/sessions", json=body)
    assert r.status_code == 200, r.text
    doc = r.json()
    expect(doc, decision=expected_decision, rail=expected_rail, model=expected_model)
    shape(doc)


# -- a role's score axis (world policy-codex; the anthropic heavy derivations of both axes are arranged by the row) --
def _derivations(cell: str) -> dict[str | None, list[tuple[str, float | None]]]:
    """`intelligence: a 59, b 65 · coding_agent: b 55, c 58 · no coding_agent list` → {axis | None (the block's): [(id, score)]}."""
    out: dict[str | None, list[tuple[str, float | None]]] = {}
    for part in cell.split(" · "):
        if part.startswith("no "):
            continue
        axis, _, ids = part.partition(": ")
        out[None if axis == "intelligence" else axis] = _derivation(ids)
    return out


AXIS_WALK = [
    pytest.param("policy-codex", "reviewer", DASH, "heavy", POLICY, "intelligence: claude/sonnet 59, claude/opus 65 · coding_agent: claude/opus 55, claude/fable 58",
                 "dispatch", "anthropic", "claude/sonnet", id="a role with no axis walks the block axis's list ⚖"),
    pytest.param("policy-codex", "reviewer", "coding_agent", "heavy", POLICY, "intelligence: claude/sonnet 59, claude/opus 65 · coding_agent: claude/opus 55, claude/fable 58",
                 "dispatch", "anthropic", "claude/opus", id="a role naming an axis walks that axis's list ⚖"),
    pytest.param("policy-codex", "reviewer", "coding_agent", "heavy", "strongest", "intelligence: claude/sonnet 59, claude/opus 65 · coding_agent: claude/opus 55, claude/fable 58",
                 "dispatch", "anthropic", "claude/fable", id="strongest orders by the role's axis ⚖"),
    pytest.param("policy-codex", "reviewer", DASH, "heavy", "strongest", "intelligence: claude/sonnet 59, claude/opus 65 · coding_agent: claude/opus 55, claude/fable 58",
                 "dispatch", "anthropic", "claude/opus", id="strongest with no axis orders by the block's ⚖"),
    pytest.param("policy-codex", "reviewer", "coding_agent", "heavy", POLICY, "intelligence: claude/sonnet 59, claude/opus 65 · no coding_agent list",
                 "dispatch", "anthropic", "claude/sonnet", id="the role's axis not derived yet: the block axis's list is walked ⚖"),
]


@pytest.mark.parametrize(("world", "role", "role_score", "tier", "prefer", "derivation", "expected_decision", "expected_rail", "expected_model"), AXIS_WALK)
async def test_a_roles_score_axis(codex_app, codex_gw, codex_policy, clock, world, role, role_score, tier, prefer, derivation,
                                  expected_decision, expected_rail, expected_model):
    import dataclasses

    enter_world(world)
    inputs(role=role, role_score=role_score, tier=tier, prefer=prefer, derivation=derivation)
    await codex_ready(codex_app, clock)
    await fill_rails(codex_gw, "0/0/0", CODEX_RAILS)
    if role_score != DASH:
        codex_policy.roles[role] = dataclasses.replace(codex_policy.roles[role], score=role_score)
    for axis, scored in _derivations(derivation).items():
        arrange_derivation("anthropic", tier, scored, axis)
    asked = {"stack": "platform", "task": REVIEW_TASK, **body_of(role=role, tier=tier, prefer=prefer)}
    with when(f"POST /sessions {asked}"):
        r = await codex_gw.post("/sessions", json=asked)
    assert r.status_code == 200, r.text
    doc = r.json()
    expect(doc, decision=expected_decision, rail=expected_rail, model=expected_model)
    shape(doc)


AXIS_LOAD = [
    pytest.param("policy-codex", "coding_agent", "loads; the loaded policy's roles.reviewer.score = coding_agent", id="a role's axis loads"),
    pytest.param("policy-codex", "vibes", "PolicyError, naming roles.reviewer.score", id="a role's axis that is not an axis refuses the load ⚖"),
]


@pytest.mark.parametrize(("world", "role_score", "expected_load"), AXIS_LOAD)
def test_a_roles_score_axis_load(world, role_score, expected_load):
    import json

    from agent_gateway.config import Policy, PolicyError

    from ._codex_world import CODEX_POLICY

    enter_world(world)
    inputs(role_score=role_score)
    doc = json.loads(CODEX_POLICY.read_text(encoding="utf-8"))
    doc["roles"]["reviewer"]["score"] = role_score
    with when(f"Policy.from_dict loads the world's policy with roles.reviewer.score = {role_score}"):
        try:
            actual = f"loads; the loaded policy's roles.reviewer.score = {Policy.from_dict(doc).roles['reviewer'].score}"
        except PolicyError as e:
            actual = "PolicyError, naming roles.reviewer.score" if "roles.reviewer.score" in str(e) else f"PolicyError: {e}"
    expect({"load": actual}, load=expected_load)


# -- a role's harnesses (world policy-codex; the row adds `roles.reviewer.harnesses` to its policy) ----
NO_VERDICT_STRUCK = "no-verdict on claude/haiku"
HARNESS_STRUCK = "harness-fault on harness claude"
ROLE_HARNESSES = [
    pytest.param("policy-codex", "reviewer", DASH, "standard", POLICY, POLICY, DASH, "5/0/0", "dispatch", "opencode", "opencode", "opencode-go/deepseek-v4.1-flash", DASH,
                 id="no list: the openai Go cell rides the opencode harness, as before"),
    pytest.param("policy-codex", "reviewer", "[claude, codex]", "standard", POLICY, POLICY, DASH, "5/0/0", "dispatch", "opencode", "claude", "opencode-go/claude-haiku-5-5", DASH,
                 id="the role's list skips a cell whose harness it does not hold and takes the list's next ⚖"),
    pytest.param("policy-codex", "reviewer", "[claude, goose]", "standard", POLICY, POLICY, DASH, "5/0/0", "dispatch", "opencode", "claude", "opencode-go/claude-haiku-5-5", DASH,
                 id="the list is read against the harness the walk names: goose in the list does not admit the openai cell ⚖"),
    pytest.param("policy-codex", "reviewer", "[claude, codex]", "light", POLICY, POLICY, DASH, "5/0/0", "dispatch", "codex", "codex", "codex/fixture-model", DASH,
                 id="a rail none of whose tier cells the list admits is passed over ⚖"),
    pytest.param("policy-codex", "reviewer", "[claude, codex]", POLICY, POLICY, POLICY, DASH, "5/3/0", "dispatch", "codex", "codex", "codex/fixture-model", DASH,
                 id="the list keeps the walk across the dialect boundary: the reviewer still reaches codex"),
    pytest.param("policy-codex", "reviewer", "[claude, codex]", "light", POLICY, POLICY, DASH, "5/0/2", "defer", DASH, DASH, DASH, "rail-capacity",
                 id="the other rails full: the walk defers on them and does not ride the passed-over rail"),
    pytest.param("policy-codex", "reviewer", "[claude, codex]", "light", POLICY, "opencode", DASH, "0/0/0", "defer", DASH, DASH, DASH, "role-rail-denied",
                 id="a passed-over rail is neither blocked nor exhausted: a walk the list leaves no cell is role-rail-denied ⚖"),
    pytest.param("policy-codex", "reviewer", "[claude, codex]", "standard", "opencode", POLICY, DASH, "5/0/0", "dispatch", "opencode", "opencode", "opencode-go/deepseek-v4.1-flash", DASH,
                 id="an explicit harness is taken as the body names it, outside the role's list ⚖"),
    pytest.param("policy-codex", "reviewer", "[claude, codex]", "light", POLICY, POLICY, "no-verdict on claude/haiku", "0/0/0", "dispatch", "codex", "codex", "codex/fixture-model", DASH,
                 id="the report's path: the subscription cell struck, the Go cell passed over by the list, codex taken"),
    pytest.param("policy-codex", "reviewer", "[claude, codex]", "standard", POLICY, POLICY, "harness-fault on harness claude", "0/0/0", "dispatch", "codex", "codex", "codex/fixture-model", DASH,
                 id="a harness strike on a harness of the list leaves the walk the list's other harness"),
    pytest.param("policy-codex", "reviewer", "[claude, codex]", "standard", POLICY, "opencode", "harness-fault on harness claude", "0/0/0", "defer", DASH, DASH, DASH, "cells-exhausted",
                 id="every cell the list admits is struck and a cell outside it is not: cells-exhausted, the cell outside is not offered ⚖"),
]


def _names(cell: str) -> list[str]:
    """A `role_harnesses` cell `[a, b]` → the list the policy holds."""
    return [n for n in cell.strip("[]").split(", ") if n]


@pytest.mark.parametrize(("world", "role", "role_harnesses", "tier", "harness", "rail", "strikes", "active",
                          "expected_decision", "expected_rail", "expected_harness", "expected_model", "expected_reason"), ROLE_HARNESSES)
async def test_a_roles_harnesses(codex_app, codex_gw, codex_policy, clock, world, role, role_harnesses, tier, harness, rail, strikes,
                                 active, expected_decision, expected_rail, expected_harness, expected_model, expected_reason):
    enter_world(world)
    inputs(role=role, role_harnesses=role_harnesses, tier=tier, harness=harness, rail=rail, strikes=strikes, active=active)
    if role_harnesses != DASH:
        codex_policy.roles[role] = dataclasses.replace(codex_policy.roles[role], harnesses=tuple(_names(role_harnesses)))
    await codex_ready(codex_app, clock)
    await fill_rails(codex_gw, active, CODEX_RAILS)
    asked = {"stack": "platform", "task": TASK, **body_of(role=role, tier=tier, harness=harness, rail=rail)}
    if strikes != DASH:  # the task's attempt 1, on the tier's anthropic cell under `claude`, reports the strike's class
        klass = {NO_VERDICT_STRUCK: "no-verdict", HARNESS_STRUCK: "harness-fault"}[strikes]
        with given(f"strikes = {strikes}"), quiet():
            first = await open_session(codex_gw, stack="platform", task=TASK, role=role, tier=tier, harness="claude", rail="anthropic")
            o = await codex_gw.post(f"/sessions/{first['session']['id']}/outcome", json={"class": klass})
            await codex_gw.delete(f"/sessions/{first['session']['id']}")
        attach_json(f"arranged strike: {klass} on ({first['rail']}, {first['model']})", o.json())
        assert first["model"] == {"light": "claude/haiku", "standard": "claude/sonnet"}[tier], first
        asked["attempt"] = 2
    with when(f"POST /sessions {asked}"):
        r = await codex_gw.post("/sessions", json=asked)
    assert r.status_code == 200, r.text
    expect(r.json(), decision=expected_decision, rail=expected_rail, harness=expected_harness, model=expected_model, reason=expected_reason)


SECOND = [
    pytest.param("policy-codex", "reviewer", "[claude, codex, opencode, goose]", "standard", POLICY, DASH, "5/0/0", "dispatch", "opencode", "opencode", "opencode-go/deepseek-v4.1-flash", DASH,
                 id="no strike: the openai cell rides opencode though the list holds goose ⚖"),
    pytest.param("policy-codex", "reviewer", "[claude, codex, opencode, goose]", "standard", POLICY, "opencode", "5/0/0", "dispatch", "opencode", "goose", "opencode-go/deepseek-v4.1-flash", DASH,
                 id="opencode struck: the same model rides goose ⚖"),
    pytest.param("policy-codex", "reviewer", "[claude, codex, opencode]", "standard", POLICY, "opencode", "5/0/0", "dispatch", "opencode", "claude", "opencode-go/claude-haiku-5-5", DASH,
                 id="goose not in the list: the struck openai cell is skipped and the list's next cell is taken"),
    pytest.param("policy-codex", "reviewer", "[claude, goose]", "light", POLICY, "opencode", "5/0/0", "dispatch", "opencode", "goose", "opencode-go/deepseek-v4.1-flash", DASH,
                 id="goose in a list without opencode takes the openai cell once opencode is struck ⚖"),
    pytest.param("policy-codex", "reviewer", "[claude, codex, opencode, goose]", "light", POLICY, "opencode, goose", "5/0/0", "dispatch", "codex", "codex", "codex/fixture-model", DASH,
                 id="both struck: the walk goes on to the next rail"),
    pytest.param("policy-codex", "reviewer", "[claude, codex, opencode, goose]", "light", "opencode", "opencode, goose", "0/0/0", "defer", DASH, DASH, DASH, "cells-exhausted",
                 id="both struck on the only rail walked: cells-exhausted"),
]


@pytest.mark.parametrize(("world", "role", "role_harnesses", "tier", "rail", "strikes", "active", "expected_decision",
                          "expected_rail", "expected_harness", "expected_model", "expected_reason"), SECOND)
async def test_goose_is_the_second_openai_harness(codex_app, codex_gw, codex_policy, clock, world, role, role_harnesses, tier, rail,
                                                  strikes, active, expected_decision, expected_rail, expected_harness, expected_model,
                                                  expected_reason):
    enter_world(world)
    inputs(role=role, role_harnesses=role_harnesses, tier=tier, rail=rail, strikes=strikes, active=active)
    codex_policy.roles[role] = dataclasses.replace(codex_policy.roles[role], harnesses=tuple(_names(role_harnesses)))
    await codex_ready(codex_app, clock)
    await fill_rails(codex_gw, active, CODEX_RAILS)
    asked = {"stack": "platform", "task": TASK, **body_of(role=role, tier=tier, rail=rail)}
    struck = [] if strikes == DASH else strikes.split(", ")
    for attempt, harness in enumerate(struck, 1):
        with given(f"attempt {attempt} on {harness} reports harness-fault"), quiet():
            first = await open_session(codex_gw, stack="platform", task=TASK, role=role, tier=tier, harness=harness,
                                       rail="opencode", attempt=attempt)
            o = await codex_gw.post(f"/sessions/{first['session']['id']}/outcome", json={"class": "harness-fault"})
            await codex_gw.delete(f"/sessions/{first['session']['id']}")
        attach_json(f"arranged strike on ({first['rail']}, {first['model']}, {harness})", o.json())
        assert o.status_code == 200 and first["harness"] == harness, (first, o.text)
    if struck:
        asked["attempt"] = len(struck) + 1
    with when(f"POST /sessions {asked}"):
        r = await codex_gw.post("/sessions", json=asked)
    assert r.status_code == 200, r.text
    expect(r.json(), decision=expected_decision, rail=expected_rail, harness=expected_harness, model=expected_model, reason=expected_reason)


ANSWERS = "answering"
PASSED_OVER = [
    pytest.param("policy-codex", "reviewer", "[claude, codex]", "light", POLICY, POLICY, "5/0/2", ANSWERS, "defer", "rail-capacity", 60,
                 "rail opencode needs opencode (role reviewer runs claude, codex)",
                 id="the role's list passes a rail over and the defer on the other rails names it ⚖"),
    pytest.param("policy-codex", "reviewer", DASH, "light", "codex", POLICY, "0/0/2", ANSWERS, "defer", "rail-capacity", 60,
                 "rail anthropic needs claude, rail opencode needs opencode (the body names codex)",
                 id="the body's harness passes rails over and the defer on the remaining rail names each ⚖"),
    pytest.param("policy-codex", "reviewer", "[claude, codex]", "light", POLICY, "opencode", "0/0/0", ANSWERS, "defer", "role-rail-denied", 60,
                 "rail opencode needs opencode (role reviewer runs claude, codex)",
                 id="the role's list leaves the walk no cell and the defer names the rail ⚖"),
    pytest.param("policy-codex", "prober", DASH, POLICY, "opencode", POLICY, "0/0/0", ANSWERS, "defer", "role-rail-denied", 60,
                 "rail anthropic needs claude, rail codex needs codex (the body names opencode)",
                 id="the body's harness leaves the walk no rail and the defer names the rail ⚖"),
    pytest.param("policy-codex", "reviewer", "[claude, codex]", "light", POLICY, POLICY, "0/0/0", "gone in the walk", "defer",
                 "store-unavailable", 60, "rail opencode needs opencode (role reviewer runs claude, codex)",
                 id="the store stops answering during the walk and the defer still names the rail ⚖"),
]


@pytest.mark.parametrize(("world", "role", "role_harnesses", "tier", "harness", "rail", "active", "walk_store",
                          "expected_decision", "expected_reason", "expected_retry_after_s", "expected_passed_over"), PASSED_OVER)
async def test_a_passed_over_rail_is_named(codex_app, codex_gw, codex_policy, clock, caplog, monkeypatch, world, role, role_harnesses, tier,
                                           harness, rail, active, walk_store, expected_decision, expected_reason, expected_retry_after_s,
                                           expected_passed_over):
    enter_world(world)
    inputs(role=role, role_harnesses=role_harnesses, tier=tier, harness=harness, rail=rail, active=active, walk_store=walk_store)
    if role_harnesses != DASH:
        codex_policy.roles[role] = dataclasses.replace(codex_policy.roles[role], harnesses=tuple(_names(role_harnesses)))
    await codex_ready(codex_app, clock)
    await fill_rails(codex_gw, active, CODEX_RAILS)
    asked = {"stack": "platform", "task": TASK, **body_of(role=role, tier=tier, harness=harness, rail=rail)}
    reads_after_loss = []
    if walk_store != ANSWERS:
        st = codex_app.state.sessions.store
        version = st.snapshot_version

        def read_after_loss(*args, **kwargs):
            reads_after_loss.append(args)
            return version(*args, **kwargs)

        def gone(*args, **kwargs):  # the walk's first store read finds the database gone
            monkeypatch.setattr(st, "snapshot_version", read_after_loss)
            raise st.unavailable[0]("the store is gone")

        monkeypatch.setattr(st, "active_duplicates", gone)
    caplog.set_level(logging.INFO)
    caplog.clear()
    with when(f"POST /sessions {asked}"):
        r = await codex_gw.post("/sessions", json=asked)
    assert r.status_code == 200, r.text
    lines = [m for rec in caplog.records if (m := rec.getMessage()).startswith("session: defer ")]
    attach_json("the defer log lines", lines)
    assert len(lines) == 1, lines
    assert not reads_after_loss, f"a snapshot was read after the store was lost: {reads_after_loss}"
    named = lines[0].partition("passed over for want of a harness: ")[2]
    expect({**r.json(), "passed_over": named}, decision=expected_decision, reason=expected_reason,
           retry_after_s=expected_retry_after_s, passed_over=expected_passed_over)


ROLE_HARNESSES_LOAD = [
    pytest.param("policy-codex", "[claude, codex]", "loads; the loaded policy's roles.reviewer.harnesses = [claude, codex]",
                 id="a role's list loads"),
    pytest.param("policy-codex", "[claude, cursor]", "PolicyError, naming roles.reviewer.harnesses",
                 id="a name that is no harness refuses the load ⚖"),
    pytest.param("policy-codex", "[]", "PolicyError, naming roles.reviewer.harnesses",
                 id="an empty list refuses the load ⚖"),
    pytest.param("policy-codex", "[codex]", "PolicyError, naming roles.reviewer.harnesses",
                 id="a list without the role's own harness refuses the load ⚖"),
    pytest.param("policy-codex", "argocd/resources/agent-gateway/policy.json", "loads; roles.reviewer.harnesses = [claude, codex, opencode, goose], roles.coordinator.harnesses = [claude, codex, opencode, goose], roles.responder.harnesses = [claude, codex, opencode, goose], roles.retro.harnesses = [claude, codex, opencode, goose], no other role holds a list",
                 id="the deployed policy: the reviewer, the coordinator, the responder and the retro run claude, codex, opencode and goose ⚖"),
]


@pytest.mark.parametrize(("world", "role_harnesses", "expected_load"), ROLE_HARNESSES_LOAD)
def test_a_roles_harnesses_load(world, role_harnesses, expected_load):
    import json

    from agent_gateway.config import Policy, PolicyError

    from ._codex_world import CODEX_POLICY

    enter_world(world)
    inputs(role_harnesses=role_harnesses)
    deployed = role_harnesses == DEPLOYED_POLICY_PATH
    path = ISLAND.parent / DEPLOYED_POLICY_PATH if deployed else CODEX_POLICY
    if deployed and not path.exists():
        pytest.skip("service-only checkout: the deployed policy is not here")
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not deployed:
        doc["roles"]["reviewer"]["harnesses"] = _names(role_harnesses)
    with when(f"Policy.from_dict loads the policy, role_harnesses = {role_harnesses}"):
        try:
            roles = Policy.from_dict(doc).roles
            held = {n: f"[{', '.join(r.harnesses)}]" for n, r in roles.items() if r.harnesses is not None}
            if not deployed:
                actual = f"loads; the loaded policy's roles.reviewer.harnesses = {held.get('reviewer')}"
            else:
                named = ("reviewer", "coordinator", "responder", "retro")
                others = sorted(set(held) - set(named))
                actual = ("loads; " + ", ".join(f"roles.{n}.harnesses = {held.get(n)}" for n in named) + ", "
                          + (f"also held by {others}" if others else "no other role holds a list"))
        except PolicyError as e:
            actual = "PolicyError, naming roles.reviewer.harnesses" if "roles.reviewer.harnesses" in str(e) else f"PolicyError: {e}"
    expect({"load": actual}, load=expected_load)


DEPLOYED_GO_ONLY = [
    pytest.param("policy-codex", "reviewer", "5/0/2", "dispatch", "opencode", "opencode",
                 id="with anthropic and codex full, the deployed reviewer is answered on the Go rail under opencode"),
    pytest.param("policy-codex", "coordinator", "5/0/2", "dispatch", "opencode", "opencode",
                 id="with anthropic and codex full, the deployed coordinator is answered on the Go rail under opencode"),
]


@pytest.mark.parametrize(("world", "role", "active", "expected_decision", "expected_rail", "expected_harness"), DEPLOYED_GO_ONLY)
async def test_the_deployed_roles_reach_the_go_rail(codex_app, codex_gw, codex_policy, clock, world, role, active,
                                                    expected_decision, expected_rail, expected_harness):
    import json

    from agent_gateway.config import Policy

    path = ISLAND.parent / DEPLOYED_POLICY_PATH
    if not path.exists():
        pytest.skip("service-only checkout: the deployed policy is not here")
    enter_world(world)
    inputs(role=role, active=active)
    with given(f"roles.{role} and rails.opencode.models of {DEPLOYED_POLICY_PATH}, over the world's policy"):
        deployed = Policy.from_dict(json.loads(path.read_text(encoding="utf-8")))
        codex_policy.roles[role] = deployed.roles[role]
        codex_policy.rails["opencode"] = dataclasses.replace(codex_policy.rails["opencode"], models=deployed.rails["opencode"].models)
        store = codex_app.state.sessions.store
        fetched_at, listing = store.snapshot_load("config")
        docs_at, docs = store.snapshot_load("docs")
        openai_row = listing["models"]["deepseek-v4.1-flash"]  # the world's openai-dialect Go row, under each deployed id
        for tier in deployed.rails["opencode"].models.values():
            for model in tier:
                wire = model.removeprefix("opencode-go/")
                listing["models"].setdefault(wire, openai_row)
                for plan in docs["plans"].values():
                    plan.setdefault(wire, plan["deepseek-v4.1-flash"])
        store.snapshot_save("config", fetched_at, listing)
        store.snapshot_save("docs", docs_at, docs)
    await codex_ready(codex_app, clock)
    await fill_rails(codex_gw, active, CODEX_RAILS)
    asked = {"stack": "platform", "task": TASK, "role": role}
    with when(f"POST /sessions {asked}"):
        r = await codex_gw.post("/sessions", json=asked)
    assert r.status_code == 200, r.text
    expect(r.json(), decision=expected_decision, rail=expected_rail, harness=expected_harness)


# `body` cell → the request: a well-formed body with the named keys set.
CANARY_CELL = {"model": "deepseek/deepseek-v4.1-flash", "provider": "deepinfra"}
PREFER_BODIES = {
    "worker, prefer: fastest": {"role": "worker", "prefer": "fastest"},
    "worker, prefer: 1": {"role": "worker", "prefer": 1},
    "prober, canary: {deepseek/deepseek-v4.1-flash, deepinfra}": {"role": "prober", "canary": CANARY_CELL},
    "prober, canary: {deepseek/deepseek-v4.1-flash, deepinfra}, prefer: strongest": {"role": "prober", "canary": CANARY_CELL, "prefer": "strongest"},
    "prober, canary: {deepseek/deepseek-v4.1-flash, deepinfra}, prefer: cheapest": {"role": "prober", "canary": CANARY_CELL, "prefer": "cheapest"},
}
PREFER_REFUSED = [
    pytest.param("policy-default", "worker, prefer: fastest", 400, "malformed-body", DASH,
                 id="a preference outside the enum"),
    pytest.param("policy-default", "worker, prefer: 1", 400, "malformed-body", DASH,
                 id="a preference that is not a string"),
    pytest.param("policy-default", "prober, canary: {deepseek/deepseek-v4.1-flash, deepinfra}", 200, DASH, "defer",
                 id="a canary without a preference is answered as a canary"),
    pytest.param("policy-default", "prober, canary: {deepseek/deepseek-v4.1-flash, deepinfra}, prefer: strongest", 400, "malformed-body", DASH,
                 id="a canary names its own cell: a preference with it is refused ⚖"),
    pytest.param("policy-default", "prober, canary: {deepseek/deepseek-v4.1-flash, deepinfra}, prefer: cheapest", 400, "malformed-body", DASH,
                 id="the default spelled on a canary is refused too ⚖"),
]


@pytest.mark.parametrize(("world", "body", "expected_status", "expected_code", "expected_decision"), PREFER_REFUSED)
async def test_a_preference_the_body_may_not_carry(gw, world, body, expected_status, expected_code, expected_decision):
    enter_world(world)
    inputs(body=body)
    req = {"stack": "platform", "task": TASK, **PREFER_BODIES[body]}
    with when(f"POST /sessions {req}"):
        r = await gw.post("/sessions", json=req)
    view = {"status": r.status_code, "code": err(r) if r.status_code >= 400 else None, "decision": r.json().get("decision")}
    expect(view, status=expected_status, code=expected_code, decision=expected_decision)


# -- what is an HTTP error, and what is not ---------------------------------------------------------
MALFORMED = [
    pytest.param("policy-default", "no task", 400, "malformed-body", id="a missing required field"),
    pytest.param("policy-default", "role: janitor", 400, "malformed-body", id="a role outside the enum"),
    pytest.param("policy-default", "tier: enormous", 400, "malformed-body", id="a tier outside the enum"),
    pytest.param("policy-default", "rail: zen", 400, "malformed-body", id="a rail outside the enum"),
    pytest.param("policy-default", "round: -1", 400, "malformed-body", id="a negative round"),
    pytest.param("policy-default", "not JSON", 400, "malformed-body", id="a body that is not JSON"),
]


@pytest.mark.parametrize(("world", "body", "expected_status", "expected_code"), MALFORMED)
async def test_a_malformed_body(gw, world, body, expected_status, expected_code):
    enter_world(world)
    inputs(body=body)
    if body == "not JSON":
        with when(f"POST /sessions body {body!r} (raw, content-type application/json)"):
            r = await gw.post("/sessions", content=b"not json", headers={"content-type": "application/json"})
    else:
        req = {"stack": "platform", "role": "worker", "task": TASK}
        if body == "no task":
            del req["task"]
        else:
            key, value = body.split(": ", 1)
            req[key] = int(value) if key == "round" else value
        with when(f"POST /sessions {req}"):
            r = await gw.post("/sessions", json=req)
    expect({"status": r.status_code, "code": err(r)}, status=expected_status, code=expected_code)


PAIR = [
    pytest.param("policy-default", "reviewer", "goose", "anthropic", 400, "harness-rail-mismatch", DASH, DASH,
                 id="an explicit harness and rail that cannot speak"),
    pytest.param("policy-default", "worker", "claude", "opencode", 400, "harness-rail-mismatch", DASH, DASH,
                 id="an explicit harness and rail no cell of which speaks it"),
    pytest.param("policy-default", "reviewer", "claude", "opencode", 200, DASH, "dispatch", DASH,
                 id="an explicit harness and rail that can speak"),
    pytest.param("policy-default", "worker", "codex", POLICY, 200, DASH, "defer", "role-rail-denied",
                 id="codex where no allowed rail serves responses"),
    pytest.param("policy-default", "worker", "codex", "openrouter", 400, "harness-rail-mismatch", DASH, DASH,
                 id="codex against a rail that does not serve responses"),
]


@pytest.mark.parametrize(("world", "role", "harness", "rail", "expected_status", "expected_code", "expected_decision", "expected_reason"), PAIR)
async def test_an_explicit_harness_and_rail_pair(gw, world, role, harness, rail, expected_status, expected_code, expected_decision, expected_reason):
    enter_world(world)
    inputs(role=role, harness=harness, rail=rail)
    body = {"stack": "platform", "task": TASK, **body_of(role=role, harness=harness, rail=rail)}
    with when(f"POST /sessions {body}"):
        r = await gw.post("/sessions", json=body)
    doc = r.json()
    view = {"status": r.status_code, "code": err(r) if r.status_code >= 400 else None,
            "decision": doc.get("decision"), "reason": doc.get("reason")}
    expect(view, status=expected_status, code=expected_code, decision=expected_decision, reason=expected_reason)


NOT_AN_ERROR = [
    pytest.param("policy-default", "worker", "0/3/20", ALL_RESOLVE, 200, DASH, "defer", DASH,
                 id="a well-formed request that must wait"),
    pytest.param("policy-default", "reviewer", "0/0/0", TRANSIENT, 503, "credential-transient", DASH, "20",
                 id="the kube API is away while resolving the credential"),
]


@pytest.mark.parametrize(("world", "role", "active", "credential", "expected_status", "expected_code", "expected_decision", "expected_retry_after_header"), NOT_AN_ERROR)
async def test_a_defer_is_200_a_transient_fault_is_503(gw, app, secrets, world, role, active, credential,
                                                       expected_status, expected_code, expected_decision, expected_retry_after_header):
    enter_world(world)
    inputs(role=role, active=active, credential=credential)
    await fill_rails(gw, active, DEFAULT_RAILS)
    await set_credential(app, secrets, credential)
    body = {"stack": "platform", "role": role, "task": TASK}
    with when(f"POST /sessions {body}"):
        r = await gw.post("/sessions", json=body)
    doc = r.json()
    view = {"status": r.status_code, "code": err(r) if r.status_code >= 400 else None,
            "decision": doc.get("decision"), "retry_after_header": r.headers.get("retry-after")}
    expect(view, status=expected_status, code=expected_code, decision=expected_decision, retry_after_header=expected_retry_after_header)


# -- counting ---------------------------------------------------------------------------------------
COUNTING = [
    pytest.param("policy-default", 0, "a worker dispatch", 1, id="a dispatch counts on its rail"),
    pytest.param("policy-default", 1, "DELETE", 0, id="a release frees the slot"),
    pytest.param("policy-default", 1, "expires_at passes", 0, id="an expiry frees the slot without a DELETE"),
    pytest.param("policy-default", 3, "a worker defer", 3, id="a defer counts nothing"),
]


@pytest.mark.parametrize(("world", "before", "action", "expected_gauge"), COUNTING)
async def test_counting(gw, policy, clock, world, before, action, expected_gauge):
    enter_world(world)
    inputs(before=before, action=action)
    docs = []
    with given(f"before = {before}: rail opencode holds {before} active sessions"):
        with quiet():
            for i in range(before):
                docs.append(await open_session(gw, task=f"before-{i}", rail="opencode"))
        check("gateway_sessions_active{rail=opencode} before", await _active(gw, "opencode"), before)
    with when(f"action = {action}"):
        if action == "a worker dispatch":
            await open_session(gw, task=TASK)
        elif action == "DELETE":
            await gw.delete(f"/sessions/{docs[0]['session']['id']}")
        elif action == "expires_at passes":
            clock.advance(policy.session_ttl_s + 1)
        elif action == "a worker defer":
            r = await gw.post("/sessions", json={"stack": "platform", "role": "worker", "task": TASK, "rail": "opencode"})
            assert r.json()["decision"] == "defer", r.text
    expect({"gauge": await _active(gw, "opencode")}, gauge=expected_gauge)


# ── Where a tier's list comes from (the derivation the walk reads) ───────────────────────────
HAIKU = "opencode-go/claude-haiku-5-5"
V41 = "deepseek/deepseek-v4.1-flash"


def derived_body(**rails: dict[str, list[str]]) -> dict:
    """A stored derivation body: {rail: {tier: [ids]}} → the tier-derivation snapshot's shape."""
    return {"stamps": {}, "manual": {"used": [], "retired": [], "refused": None},
            "rails": {r: {"tiers": {t: {"list": ids, "evidence": {}} for t, ids in tiers.items()}, "undecided": [], "unscored": []}
                      for r, tiers in rails.items()}}


FULL = {"light": [HAIKU], "standard": [HAIKU], "heavy": [HAIKU]}
DERIVED_ROWS = [
    pytest.param("policy-default", "O and R derived, O standard `opencode-go/claude-haiku-5-5`", "worker", "standard", "dispatch", "opencode", HAIKU, DASH, DASH,
                 id="the walk reads the derived list, not the policy's ⚖"),
    pytest.param("policy-default", "none", "worker", "standard", "defer", DASH, DASH, "tiers-underived", 60, id="no derivation anywhere: every session defers ⚖"),
    pytest.param("policy-default", "R derived, R standard `deepseek/deepseek-v4.1-flash`, none for O", "worker", "standard", "dispatch", "openrouter", V41, DASH, DASH,
                 id="a rail with no derivation is held, the next rail serves ⚖"),
    pytest.param("policy-default", "O derived, light undecided, its kept list `opencode-go/claude-haiku-5-5`", "worker", "light", "dispatch", "opencode", HAIKU, DASH, DASH,
                 id="an undecided tier walks its last derived list ⚖"),
    pytest.param("policy-default", "O derived with an empty heavy list, R derived, R heavy `deepseek/deepseek-v4.1-flash`", "worker", "heavy", "dispatch", "openrouter", V41, DASH, DASH,
                 id="a tier never derived on a derived rail is empty there ⚖"),
]
BODIES = {
    "O and R derived, O standard `opencode-go/claude-haiku-5-5`": {"opencode": FULL, "openrouter": {"standard": [V41], "light": [V41], "heavy": [V41]}},
    "none": {},
    "R derived, R standard `deepseek/deepseek-v4.1-flash`, none for O": {"openrouter": {"standard": [V41], "light": [V41], "heavy": [V41]}},
    "O derived, light undecided, its kept list `opencode-go/claude-haiku-5-5`": {"opencode": FULL},
    "O derived with an empty heavy list, R derived, R heavy `deepseek/deepseek-v4.1-flash`": {
        "opencode": {"light": [HAIKU], "standard": [HAIKU], "heavy": []}, "openrouter": {"standard": [V41], "light": [V41], "heavy": [V41]}},
}


@pytest.mark.real_walk
@pytest.mark.parametrize(("world", "derivation", "role", "tier", "expected_decision", "expected_rail", "expected_model", "expected_reason",
                          "expected_retry_after_s"), DERIVED_ROWS, ids=[p.id for p in DERIVED_ROWS])
async def test_where_a_tiers_list_comes_from(gw, app, world, derivation, role, tier, expected_decision, expected_rail, expected_model,
                                             expected_reason, expected_retry_after_s):
    enter_world(world)
    inputs(derivation=derivation, role=role, tier=tier)
    with given("the gateway's derivation holds: " + derivation):
        app.state.tier_derivation.body = derived_body(**BODIES[derivation])
        app.state.tier_derivation.derived_at = 1_800_000_000.0 if BODIES[derivation] else None
    with when(f"POST /sessions role={role} tier={tier}"):
        r = await gw.post("/sessions", json={"stack": "platform", "role": role, "task": TASK, "tier": tier})
    doc = r.json()
    attach_json("the answer", doc)
    expect(doc, decision=expected_decision, rail=expected_rail, model=expected_model, reason=expected_reason,
           retry_after_s=expected_retry_after_s)


RESTART_ROWS = [
    pytest.param("policy-default", "a derivation at T0 (opencode standard `opencode-go/claude-haiku-5-5`)", "worker", "standard", "dispatch", HAIKU, DASH, id="a restart on a file store dispatches from the stored derivation ⚖"),
    pytest.param("policy-default", "empty", "worker", "standard", "defer", DASH, "tiers-underived", id="a restart on an empty store defers until the first derivation ⚖"),
]


@pytest.mark.real_walk
@pytest.mark.parametrize(("world", "store_state", "role", "tier", "expected_decision", "expected_model", "expected_reason"), RESTART_ROWS, ids=[p.id for p in RESTART_ROWS])
async def test_a_restart_keeps_the_derivation(gw, app, settings, policy, secrets, reviews, pods, clock, mcp_transport,
                                              world, store_state, role, tier, expected_decision, expected_model, expected_reason):
    from agent_gateway.tierview import SOURCE

    from ._catalog_rows import SecondGateway

    enter_world(world)
    inputs(store_state=store_state, role=role, tier=tier)
    with given(f"store_state = {store_state}"):
        if store_state != "empty":
            app.state.store.snapshot_save(SOURCE, clock(), derived_body(opencode=FULL, openrouter={"standard": [V41]}))
    with when("a new gateway starts on the same store file, before any refresh"):
        second = SecondGateway(settings, policy, secrets, mcp_transport, reviews, pods, clock)
        r = await second.gw.post("/sessions", json={"stack": "platform", "role": role, "task": TASK, "tier": tier})
        await second.close()
    doc = r.json()
    attach_json("the answer", doc)
    expect(doc, decision=expected_decision, model=expected_model, reason=expected_reason)


# ── A restart with no derivation refreshes at once ────────────────────────────────────────────
FIRST_ROWS = [
    pytest.param("policy-default", "a young snapshot, no derivation", "0", id="a restart with no derivation and a young OpenRouter snapshot refreshes at once ⚖"),
    pytest.param("policy-default", "a young snapshot, a derivation", "more than 0 and at most 21600 (`refresh_s`)",
                 id="a restart with a derivation and a young OpenRouter snapshot waits out the interval"),
]


@pytest.mark.real_walk
@pytest.mark.parametrize(("world", "store_state", "expected_openrouter_delay_s"), FIRST_ROWS, ids=[p.id for p in FIRST_ROWS])
async def test_a_restart_without_a_derivation_refreshes_at_once(gw, app, settings, policy, secrets, reviews, pods, clock, mcp_transport,
                                                                world, store_state, expected_openrouter_delay_s):
    from agent_gateway.tierview import SOURCE

    from ._catalog_rows import SecondGateway

    enter_world(world)
    inputs(store_state=store_state)
    with given(f"store_state = {store_state}"):
        app.state.store.snapshot_save("openrouter-endpoints", clock(), {"models": {}, "sources": {}})
        app.state.store._db.execute("DELETE FROM catalog_snapshots WHERE source = ?", (SOURCE,))
        if "a derivation" in store_state and "no derivation" not in store_state:
            app.state.store.snapshot_save(SOURCE, clock(), derived_body(opencode=FULL))
    with when("a new gateway starts on the same store file"):
        second = SecondGateway(settings, policy, secrets, mcp_transport, reviews, pods, clock)
        got_or = second.or_delay
        await second.close()
    refresh_s = app.state.orcatalog.refresh_s
    if expected_openrouter_delay_s == "0":
        holds, bound = got_or == 0, "= 0"
    else:
        holds, bound = 0 < got_or <= refresh_s, f"> 0 and <= {refresh_s:g}"
    claim = f"expected openrouter_delay_s = {expected_openrouter_delay_s}"
    with then(claim, expected_openrouter_delay_s={"expected": bound, "actual": got_or, "refresh_s": refresh_s}):
        assert holds, f"openrouter_delay_s: got {got_or!r} s, bound {bound}"


# ── A failed boot refresh still derives, and retries soon ─────────────────────────────────────
BOOT_FAIL_ROWS = [
    pytest.param("policy-default", "no derivation; an OpenRouter snapshot with benched rows", "fetch-failed", "exists", "21600",
                 id="a failed boot refresh derives from the stored snapshot, then waits the interval ⚖"),
    pytest.param("policy-default", "no derivation; an OpenRouter snapshot with no benched rows", "fetch-failed", "none", "60",
                 id="a failed boot refresh that cannot derive retries on the short wait ⚖"),
]


@pytest.mark.real_walk
@pytest.mark.parametrize(("world", "store_state", "boot_refresh", "expected_derivation", "expected_next_sleep_s"), BOOT_FAIL_ROWS,
                         ids=[p.id for p in BOOT_FAIL_ROWS])
async def test_a_failed_boot_refresh_still_derives(app, monkeypatch, world, store_state, boot_refresh, expected_derivation,
                                                   expected_next_sleep_s):
    from agent_gateway import orcatalog as orc
    from agent_gateway.providers import SNAPSHOT_SOURCE

    enter_world(world)
    inputs(store_state=store_state)
    cat = app.state.orcatalog
    td = app.state.tier_derivation
    sleeps: list[float] = []

    async def failed_refresh() -> str:
        return boot_refresh

    class Stop(Exception):
        pass

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)
        raise Stop

    with given(f"store_state = {store_state}; the boot refresh returns {boot_refresh}"):
        hook, cat.on_refresh = cat.on_refresh, None
        with quiet():  # one good refresh stores the OpenRouter snapshot (benched rows and all); no derivation runs
            assert await cat.refresh() == "ok"
        cat.on_refresh = hook
        stored = app.state.store.snapshot_load(SNAPSHOT_SOURCE)
        if "no benched rows" in store_state:
            app.state.store.snapshot_save(SNAPSHOT_SOURCE, stored[0], {**stored[1], "benchmarks": {}})
        td.derived_at, td.body = None, {}
        attach_json("the stored OpenRouter snapshot", {"benched rows": len(app.state.store.snapshot_load(SNAPSHOT_SOURCE)[1].get("benchmarks") or {})})
        monkeypatch.setattr(cat, "refresh", failed_refresh)
        monkeypatch.setattr(cat, "startup_delay", lambda now: 0.0)
        monkeypatch.setattr(orc.asyncio, "sleep", fake_sleep)
        assert cat.refresh_s > 60
    with when("the catalog loop runs its first iteration"):
        with pytest.raises(Stop):
            await cat.run()
    expect({"derivation": "exists" if td.derived_at is not None else "none", "next_sleep_s": str(int(sleeps[0]))},
           derivation=expected_derivation, next_sleep_s=expected_next_sleep_s)


# ── The policy without the priced rails' lists ───────────────────────────────────────────────
LOAD_ROWS = [
    pytest.param("policy-default", "ok", id="a policy with the lists loads; they order nothing"),
    pytest.param("policy-default without `rails.opencode.models` and `rails.openrouter.models`", "ok",
                 id="a policy without `rails.opencode.models` and `rails.openrouter.models` loads ⚖"),
    pytest.param("policy-default without `rails.anthropic.models`", "refused, naming rails.anthropic.models",
                 id="a policy without `rails.anthropic.models` is refused ⚖"),
]


@pytest.mark.parametrize(("policy", "expected_load"), LOAD_ROWS, ids=[p.id for p in LOAD_ROWS])
def test_the_policy_without_the_priced_lists(policy, expected_load):
    import json

    from agent_gateway.config import Policy, PolicyError

    from .conftest import POLICY_FIXTURE

    enter_world("policy-default")
    inputs(policy=policy)
    doc = json.loads(POLICY_FIXTURE.read_text(encoding="utf-8"))
    if "opencode.models" in policy:
        for rail in ("opencode", "openrouter"):
            doc["rails"][rail].pop("models")
    elif "anthropic.models" in policy:
        doc["rails"]["anthropic"].pop("models")
    with when(f"Policy.from_dict loads {policy}"):
        try:
            Policy.from_dict(doc)
            actual = "ok"
        except PolicyError as e:
            actual = "refused, naming rails.anthropic.models" if "rails.anthropic.models" in str(e) else f"refused: {e}"
    expect({"load": actual}, load=expected_load)


# ── A caller's stopgap first model (world policy-codex, plus the block the row adds) ─────────────────────────────
STOP_SPECS = "system:serviceaccount:agent-coordinator:agent-coordinator"  # the fixture world's specs reviewer
STOP_LOOP = "system:serviceaccount:platform-agents:agentstack-loop"  # the fixture world's platform loop
STOP_UNLISTED = "system:serviceaccount:platform-agents:default"  # a ServiceAccount the policy does not list
STOP_CALLERS = {  # the `presented` cell → (the identity, its fixture token)
    "the specs reviewer": (STOP_SPECS, "fake-caller-token-specs-reviewer"),
    "the platform loop": (STOP_LOOP, "fake-caller-token-platform-loop"),
}
STOP_BLOCKS = {  # the `stopgap` cell → the block the row adds to the world's policy
    "none": None,
    "the specs reviewer → claude/fable": {STOP_SPECS: "claude/fable"},
    "the specs reviewer → claude/haiku": {STOP_SPECS: "claude/haiku"},
}
DERIVED = "claude/sonnet 59, claude/opus 65, claude/fable 62"
FABLE_ONLY_STRUCK = "harness-gave-up on (anthropic, claude/fable)"
SCOPE_CLAIM = re.compile(r"claude/fable: claims (\w) at ([\d.]+)(, at_limit)?")


@pytest.fixture
async def stopgap_world(settings, secrets, store, codex_transport, clock, codex_store, exchange, reviews):
    """`await stopgap_world(block)` → (app, client): the `policy-codex` world with the row's `stopgap_first_model` block, the
    fixture callers' tokens reviewable."""
    import dataclasses
    import json
    from contextlib import AsyncExitStack

    import httpx

    from agent_gateway.app import create_app
    from agent_gateway.codex import CodexBackend
    from agent_gateway.config import Policy
    from agent_gateway.pull import Review

    from ._codex_world import CODEX_BASE, CODEX_POLICY
    from .conftest import ObservedAsyncClient

    stack = AsyncExitStack()

    async def build(block):
        doc = json.loads(CODEX_POLICY.read_text(encoding="utf-8"))
        if block is not None:
            doc["stopgap_first_model"] = block
        for ident, token in STOP_CALLERS.values():
            reviews.tokens[token] = Review(True, ident, ("agent-gateway",), {})
        client = httpx.AsyncClient(transport=codex_transport)
        s = dataclasses.replace(settings, upstreams={**settings.upstreams, "codex": CODEX_BASE})
        app = create_app(s, policy=Policy.from_dict(doc), source=secrets, store=store, client=client, clock=clock,
                         reviewer=reviews, codex_backend=CodexBackend(codex_store, exchange))
        stack.push_async_callback(client.aclose)
        gw = await stack.enter_async_context(ObservedAsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw"))
        return app, gw

    yield build
    await stack.aclose()


STOPGAP = [
    pytest.param("policy-codex", "the specs reviewer", "reviewer", "heavy", "strongest", "the specs reviewer → claude/fable", DERIVED,
                 "0/0/0", DASH, DASH, "dispatch", "anthropic", "claude/fable",
                 id="the caller's stopgap model is walked first, over the highest score ⚖"),
    pytest.param("policy-codex", "the specs reviewer", "reviewer", "heavy", "strongest", "none", DERIVED,
                 "0/0/0", DASH, DASH, "dispatch", "anthropic", "claude/opus",
                 id="no block: the highest score, as before"),
    pytest.param("policy-codex", "the specs reviewer", "worker", "heavy", "strongest", "the specs reviewer → claude/fable", DERIVED,
                 "0/3/2", DASH, DASH, "dispatch", "anthropic", "claude/fable",
                 id="the block's caller gets the stopgap model in any role it asks as ⚖"),
    pytest.param("policy-codex", "the platform loop", "worker", "heavy", "strongest", "the specs reviewer → claude/fable", DERIVED,
                 "0/3/2", DASH, DASH, "dispatch", "anthropic", "claude/opus",
                 id="another caller asking as the same role is not moved ⚖"),
    pytest.param("policy-codex", "the specs reviewer", "reviewer", "heavy", "strongest", "the specs reviewer → claude/fable", DERIVED,
                 "0/0/0", FABLE_ONLY_STRUCK, DASH, "dispatch", "anthropic", "claude/opus",
                 id="the stopgap model struck: the next in the preference's order ⚖"),
    pytest.param("policy-codex · upstream-ok-usage", "the specs reviewer", "reviewer", "heavy", "strongest",
                 "the specs reviewer → claude/fable", DERIVED, "0/0/0", DASH, "claude/fable: claims a at 0.50, at_limit",
                 "dispatch", "anthropic", "claude/opus",
                 id="the stopgap model held by its usage scope: the next in the preference's order ⚖"),
    pytest.param("policy-codex", "the specs reviewer", "reviewer", "heavy", "strongest", "the specs reviewer → claude/fable", DERIVED,
                 "5/0/0", DASH, DASH, "dispatch", "opencode", "opencode-go/claude-haiku-5-5",
                 id="the stopgap's rail is full: the role's next rail, as before"),
    pytest.param("policy-codex", "the specs reviewer", "reviewer", "heavy", "strongest", "the specs reviewer → claude/haiku", DERIVED,
                 "0/0/0", DASH, DASH, "dispatch", "anthropic", "claude/opus",
                 id="a stopgap model the tier's list does not hold is not added ⚖"),
    pytest.param("policy-codex", "the specs reviewer", "reviewer", "heavy", "cheapest", "the specs reviewer → claude/fable", DERIVED,
                 "0/0/0", DASH, DASH, "dispatch", "anthropic", "claude/fable",
                 id="the stopgap leads under cheapest too ⚖"),
    pytest.param("policy-codex", "the specs reviewer", "reviewer", "heavy", "cheapest", "the specs reviewer → claude/fable", DERIVED,
                 "0/0/0", FABLE_ONLY_STRUCK, DASH, "dispatch", "anthropic", "claude/sonnet",
                 id="the stopgap struck under cheapest: the list's head"),
]


@pytest.mark.parametrize(("world", "presented", "role", "tier", "prefer", "stopgap", "derivation", "active", "strikes", "arrange",
                          "expected_decision", "expected_rail", "expected_model"), STOPGAP)
async def test_a_callers_stopgap_first_model(stopgap_world, upstreams, clock, world, presented, role, tier, prefer, stopgap, derivation,
                                             active, strikes, arrange, expected_decision, expected_rail, expected_model):
    import json

    enter_world(world)
    inputs(presented=presented, role=role, tier=tier, prefer=prefer, stopgap=stopgap, derivation=derivation, active=active,
           strikes=strikes, arrange=arrange)
    app, gw = await stopgap_world(STOP_BLOCKS[stopgap])
    await codex_ready(app, clock)
    await fill_rails(gw, active, CODEX_RAILS)
    arrange_derivation("anthropic", tier, _derivation(derivation))
    auth = {"authorization": f"Bearer {STOP_CALLERS[presented][1]}"}
    asked = {"stack": "platform", "task": REVIEW_TASK, **body_of(role=role, tier=tier, prefer=prefer)}

    async def first_admission() -> dict:
        with quiet():
            r = await gw.post("/sessions", json=asked, headers=auth)
        assert r.status_code == 200 and r.json()["decision"] == "dispatch", r.text
        return r.json()

    with given(f"strikes = {strikes}, arrange = {arrange}"):
        if strikes != DASH:  # attempt 1, admitted the same way as the row, ends harness-gave-up (cell scope)
            first = await first_admission()
            with quiet():
                o = await gw.post(f"/sessions/{first['session']['id']}/outcome", json={"class": "harness-gave-up"}, headers=auth)
                await gw.delete(f"/sessions/{first['session']['id']}", headers=auth)
            attach_json(f"arranged strike: harness-gave-up on ({first['rail']}, {first['model']})", o.json())
            assert (first["rail"], first["model"]) == ("anthropic", "claude/fable"), first
        if arrange != DASH:
            scope, util, at_limit = SCOPE_CLAIM.fullmatch(arrange).groups()
            first = await first_admission()
            assert (first["rail"], first["model"]) == ("anthropic", "claude/fable"), first
            header = json.dumps({"claimed": {"utilization": float(util), "resets_at": clock.t + 3600, "at_limit": bool(at_limit),
                                             "usage_scope": scope}})
            up = upstreams["anthropic"]
            up.scopes_header, up.rate_headers = header, _rate(0.10, 0.10, clock.t + 3600, clock.t + 3 * 86400)
            with quiet():
                r = await gw.post("/anthropic/v1/messages", headers={"authorization": f"Bearer {first['session']['token']}"},
                                  json={"max_tokens": 8, "messages": [{"role": "user", "content": "hi"}]})
                await gw.delete(f"/sessions/{first['session']['id']}", headers=auth)
            up.scopes_header, up.rate_headers = None, None
            attach_json("arranged ride: claude/fable answered with the usage-scopes header", {"header": header, "status": r.status_code})
            assert r.status_code == 200, r.text
    body = {**asked, **({"attempt": 2} if strikes != DASH else {})}
    with when(f"POST /sessions {body} as {presented}"):
        r = await gw.post("/sessions", json=body, headers=auth)
    assert r.status_code == 200, r.text
    doc = r.json()
    expect(doc, decision=expected_decision, rail=expected_rail, model=expected_model)
    shape(doc)


DEPLOYED_POLICY_PATH = "argocd/resources/agent-gateway/policy.json"
STOP_INTAKE = "system:serviceaccount:agent-coordinator:island-intake"
STOPGAP_LOAD = [
    pytest.param("policy-codex", "an unlisted ServiceAccount → claude/fable", "PolicyError, naming stopgap_first_model",
                 id="a block keyed by a caller the policy does not list refuses the load ⚖"),
    pytest.param("policy-codex", "the specs reviewer → claude/nope", "PolicyError, naming stopgap_first_model",
                 id="a block naming a model no rail's list names refuses the load ⚖"),
    pytest.param("policy-codex", "the specs reviewer → claude/fable + _comment", "loads; stopgap_first_model = the specs reviewer → claude/fable",
                 id="a comment key in the block is no caller ⚖"),
    pytest.param("policy-codex", DEPLOYED_POLICY_PATH,
                 "loads; stopgap_first_model = system:serviceaccount:agent-coordinator:island-intake → claude/fable, "
                 "system:serviceaccount:agent-coordinator:specs-review → claude/opus",
                 id="the deployed policy maps the island intake sitting to Fable and the specs-review tick to Opus ⚖"),
]


@pytest.mark.parametrize(("world", "policy", "expected_load"), STOPGAP_LOAD)
def test_the_stopgap_block_load(world, policy, expected_load):
    import json

    from agent_gateway.config import Policy, PolicyError

    from ._codex_world import CODEX_POLICY

    enter_world(world)
    inputs(policy=policy)
    if policy == DEPLOYED_POLICY_PATH:
        from pathlib import Path

        with when(f"Policy.from_dict({policy}) — the DEPLOYED policy, not the world's"):
            loaded = Policy.from_dict(json.loads((Path(__file__).resolve().parents[2] / policy).read_text(encoding="utf-8")))
        got = loaded.stopgap_first_model
        actual = "loads; stopgap_first_model = " + ", ".join(f"{k} → {v}" for k, v in got.items()) if got else "loads: no block"
        expect({"load": actual}, load=expected_load)
        return
    names = {"an unlisted ServiceAccount": STOP_UNLISTED, "the specs reviewer": STOP_SPECS}
    who, _, rest = policy.partition(" → ")
    model, _, comment = rest.partition(" + ")
    block = {names[who]: model, **({"_comment": "a stopgap"} if comment else {})}
    doc = json.loads(CODEX_POLICY.read_text(encoding="utf-8"))
    doc["stopgap_first_model"] = block
    with when(f"Policy.from_dict loads the world's policy with stopgap_first_model = {block}"):
        try:
            loaded = Policy.from_dict(doc)
            actual = "loads; stopgap_first_model = the specs reviewer → " + loaded.stopgap_first_model[STOP_SPECS] \
                if loaded.stopgap_first_model == {STOP_SPECS: model} else f"loads: {loaded.stopgap_first_model}"
        except PolicyError as e:
            actual = "PolicyError, naming stopgap_first_model" if "stopgap_first_model" in str(e) else f"PolicyError: {e}"
    expect({"load": actual}, load=expected_load)
