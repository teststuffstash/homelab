"""specs/access.md — one rule()-labelled case per proven row.

Every case reads the DECLARED records through `decl.py` (the rulesets, the workflow manifest, the
token's mint site, the App declaration, the gateway policy); none carries a copy of them. Each
expected value is derived in a comment from the page and the source it cites.
"""

from __future__ import annotations

import json

import allure
import pytest

import decl
from conftest import SPECS, rule

GOAL_REF = "refs/heads/goal/0-access-probe"  # any goal/<n>-<slug>: the page's create-ref row
MASTER_REF = "refs/heads/master"
WORLDS = SPECS / "worlds"


def _identity() -> decl.Identity:
    (secret,) = decl.token_secret_refs(decl.sitting_workflow())  # exactly one Secret, or unpack fails
    return decl.identity_of(secret)


def _has_rule(rs: decl.Ruleset, kind: str) -> list[decl.Block]:
    return [b for r in rs.block.children("rules") for b in r.children(kind)]


# ── INTAKE-ACCESS-IDENTITY ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("row", [pytest.param("sitting-runs-as-island-intake", marks=rule("INTAKE-ACCESS-IDENTITY"),
                                              id="sitting-runs-as-island-intake")])
def test_sitting_service_account(row: str) -> None:
    # islands/intake/README.md §Consumer contracts: the pods run "as ServiceAccount `island-intake`".
    allure.dynamic.title(row)
    wf = decl.sitting_workflow()
    assert wf["spec"]["workflowSpec"]["serviceAccountName"] == "island-intake"


@pytest.mark.parametrize("row", [pytest.param("token-is-homelab-intake", marks=rule("INTAKE-ACCESS-IDENTITY"),
                                              id="token-is-homelab-intake")])
def test_token_identity(row: str) -> None:
    # docs/github-apps.yaml `homelab-intake` purpose: "homelab-intake[bot] is the sitting". Every GH_TOKEN
    # of the workflow reads one Secret, and the chain Secret → ExternalSecret → GithubAccessToken →
    # appID lands on that App (mint site agents/coordinator/intake-git.yaml).
    allure.dynamic.title(row)
    refs = decl.token_secret_refs(decl.sitting_workflow())
    assert refs == {"intake-git"}, f"the sitting's GH_TOKEN reads {sorted(refs)}, not the intake App's Secret intake-git"
    ident = decl.identity_of("intake-git")
    allure.dynamic.parameter("generator", ident.generator)
    allure.dynamic.parameter("app", f"{ident.slug} ({ident.app_id})")
    assert ident.slug == "homelab-intake"


# ── INTAKE-ACCESS-GOAL-BRANCH ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("row", [pytest.param("create-goal-ref", marks=rule("INTAKE-ACCESS-GOAL-BRANCH"),
                                              id="create-goal-ref")])
def test_create_goal_ref(row: str) -> None:
    # The page: creating refs/heads/goal/<n>-<slug> at the default branch's head → created.
    # (1) A creation carries no check run, so a ruleset that covers the ref and enforces
    #     required_status_checks on creation refuses it for an identity off its bypass list
    #     (the 2026-11-22 world): every such ruleset must set do_not_enforce_on_create = true.
    # (2) Creating a ref is a contents write (POST /repos/{o}/{r}/git/refs) on the repo.
    allure.dynamic.title(row)
    covering = [rs for rs in decl.rulesets() if rs.target == "branch" and decl.covers(rs.include, GOAL_REF)]
    assert covering, "no ruleset covers goal/** — the page's premise moved"
    enforcing = [(rs, b) for rs in covering for b in _has_rule(rs, "required_status_checks")]
    assert enforcing, "no covering ruleset carries required_status_checks — the row's premise moved"
    for rs, b in enforcing:
        allure.dynamic.parameter(rs.name, b.attrs.get("do_not_enforce_on_create", "<unset>"))
        assert b.attrs.get("do_not_enforce_on_create") == "true", (
            f"{rs.resource} ({rs.name!r}) covers {GOAL_REF} and enforces its required checks on CREATE "
            "— a sitting's goal-branch cut is refused (HTTP 422)")
    ident = _identity()
    assert ident.level("contents") == decl.LEVELS["write"], ident.minted
    assert "homelab" in ident.repositories


@pytest.mark.parametrize("row", [pytest.param("refused-2026-11-22", marks=rule("INTAKE-ACCESS-GOAL-BRANCH"),
                                              id="refused-2026-11-22")])
def test_recorded_refusal(row: str) -> None:
    # World create-ref-refused-2026-11-22 (specs/worlds/README.md): the sitting's own create-ref
    # call before the fix. Read strictly: every field present, nothing extra. Joined to the
    # rulesets: the refused ref is a goal/** ref a check-enforcing ruleset covers — the condition
    # create-goal-ref's first clause removes.
    allure.dynamic.title(row)
    world = json.loads((WORLDS / "create-ref-refused-2026-11-22.json").read_text(encoding="utf-8"))
    assert set(world) == {"provenance", "request", "response"}
    assert set(world["request"]) == {"method", "path", "fields"}
    assert set(world["request"]["fields"]) == {"ref", "sha"}
    assert set(world["response"]) == {"status", "body"}
    assert set(world["response"]["body"]) == {"message", "documentation_url", "status"}
    req, resp = world["request"], world["response"]
    allure.attach(json.dumps(world, indent=2), name="world", attachment_type=allure.attachment_type.JSON)
    assert req["method"] == "POST" and req["path"].endswith("/git/refs")
    assert resp["status"] == 422 and resp["body"]["status"] == "422"
    assert resp["body"]["message"] == "Reference update failed"
    ref = req["fields"]["ref"]
    assert any(decl.covers(rs.include, ref) and _has_rule(rs, "required_status_checks")
               for rs in decl.rulesets() if rs.target == "branch"), ref


@pytest.mark.parametrize("row", [pytest.param("accepted-after-the-fix", marks=rule("INTAKE-ACCESS-GOAL-BRANCH"),
                                              id="accepted-after-the-fix")])
def test_recorded_acceptance(row: str) -> None:
    # World create-ref-accepted-2026-11-22: the same call as the sitting's identity after the
    # apply. Read strictly. Joined to the rulesets: the created ref is a goal/** ref, and every
    # check-enforcing ruleset covering it exempts creation — the state create-goal-ref asserts.
    allure.dynamic.title(row)
    world = json.loads((WORLDS / "create-ref-accepted-2026-11-22.json").read_text(encoding="utf-8"))
    assert set(world) == {"provenance", "request", "response"}
    assert set(world["request"]) == {"method", "path", "fields"}
    assert set(world["request"]["fields"]) == {"ref", "sha"}
    assert set(world["response"]) == {"status", "headers", "body"}
    assert set(world["response"]["body"]) == {"ref", "node_id", "url", "object"}
    assert set(world["response"]["body"]["object"]) == {"sha", "type", "url"}
    req, resp = world["request"], world["response"]
    allure.attach(json.dumps(world, indent=2), name="world", attachment_type=allure.attachment_type.JSON)
    assert req["method"] == "POST" and req["path"].endswith("/git/refs")
    assert resp["status"] == 201
    assert resp["body"]["ref"] == req["fields"]["ref"]
    assert resp["body"]["object"]["sha"] == req["fields"]["sha"]
    assert resp["headers"]["x-github-request-id"]
    ref = req["fields"]["ref"]
    covering = [rs for rs in decl.rulesets()
                if rs.target == "branch" and decl.covers(rs.include, ref) and _has_rule(rs, "required_status_checks")]
    assert covering, ref


# ── INTAKE-ACCESS-ISSUES · -READ-PR · -CLONE ───────────────────────────────────────────────────


@pytest.mark.parametrize("row", [pytest.param("issue-acts", marks=rule("INTAKE-ACCESS-ISSUES"), id="issue-acts")])
def test_issue_acts(row: str) -> None:
    # Label, comment, close, file, edit a body, bind a sub-issue: all Issues API writes on the repo.
    allure.dynamic.title(row)
    ident = _identity()
    assert ident.level("issues") == decl.LEVELS["write"], ident.minted
    assert "homelab" in ident.repositories


@pytest.mark.parametrize("row", [pytest.param("pr-and-checks-read", marks=rule("INTAKE-ACCESS-READ-PR"),
                                              id="pr-and-checks-read")])
def test_pr_reads(row: str) -> None:
    # A PR's body, reviews and comments (pull_requests); its check runs (checks) and commit statuses
    # (statuses); gh's statusCheckRollup fragment also reaches checkSuite.workflowRun (actions) —
    # agents/coordinator/git-token.yaml's own comment on the actions grant.
    allure.dynamic.title(row)
    ident = _identity()
    for perm in ("pull_requests", "checks", "statuses", "actions"):
        allure.dynamic.parameter(perm, ident.minted.get(perm, "<none>"))
        assert ident.level(perm) >= decl.LEVELS["read"], perm


@pytest.mark.parametrize("row", [pytest.param("clone-homelab", marks=rule("INTAKE-ACCESS-CLONE"), id="clone-homelab")])
def test_clone_homelab(row: str) -> None:
    allure.dynamic.title(row)
    ident = _identity()
    assert ident.level("contents") >= decl.LEVELS["read"]
    assert "homelab" in ident.repositories


def _source_identity() -> decl.Identity:
    (secret,) = decl.token_secret_refs(decl.sitting_workflow(), "INTAKE_READ_GH_TOKEN")
    return decl.identity_of(secret)


@pytest.mark.parametrize("row", [pytest.param("read-source-repo", marks=rule("INTAKE-ACCESS-CLONE"),
                                              id="read-source-repo")])
def test_read_source_repo(row: str) -> None:
    # A stack's read-only source repo (a deployment repo its facts file reads) is read with a second
    # token of the same App that can only read: its mint requests contents:read alone, and it names
    # no repo the sitting's main token names (an island repo, where the sitting writes).
    allure.dynamic.title(row)
    main, src = _identity(), _source_identity()
    allure.dynamic.parameter("generator", src.generator)
    allure.dynamic.parameter("repositories", ", ".join(src.repositories))
    assert src.app_id == main.app_id, (src.slug, main.slug)
    assert src.minted == {"contents": "read"}, src.minted
    assert src.repositories, "the source token names no repo"
    shared = sorted(set(src.repositories) & set(main.repositories))
    assert not shared, f"the source token shares {shared} with the sitting's main token"


# ── INTAKE-ACCESS-GATEWAY ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("row", [pytest.param("admit-coordinator-platform", marks=rule("INTAKE-ACCESS-GATEWAY"),
                                              id="admit-coordinator-platform")])
def test_gateway_caller(row: str) -> None:
    # islands/intake/README.md §Stack islands: every sitting "is admitted as the platform's
    # (`--stack platform`, role `coordinator`)", as the workflow's ServiceAccount.
    allure.dynamic.title(row)
    wf = decl.sitting_workflow()
    md = wf["metadata"]
    caller = f"system:serviceaccount:{md['namespace']}:{wf['spec']['workflowSpec']['serviceAccountName']}"
    entry = decl.gateway_callers().get(caller)
    assert entry is not None, f"{caller} is not a gateway caller"
    assert "coordinator" in entry["roles"] and "platform" in entry["stacks"], entry


# ── INTAKE-ACCESS-TRANSCRIPTS ──────────────────────────────────────────────────────────────────

TS_SECRET = "agent-transcripts-s3"
# row → (the pair's id env, its secret env, the Secret's id key, its secret key, the permission attribute, the grant cell)
_READER = ("AGENT_TS_READER_ID", "AGENT_TS_READER_SECRET", "reader_access_key_id", "reader_secret_access_key")
_WRITER = ("AGENT_TS_ACCESS_KEY_ID", "AGENT_TS_SECRET_ACCESS_KEY", "writer_access_key_id", "writer_secret_access_key")
_TRANSCRIPT_ROWS = [
    ("read-ride-record", _READER, "read", "true"),
    ("write-receipt", _WRITER, "write", "true"),
    ("writer-reads-nothing ⚖", _WRITER, "read", "false"),
    ("reader-writes-nothing ⚖", _READER, "write", "false"),
]


@pytest.mark.parametrize(
    "row, pair, act, grant",
    [pytest.param(d, pair, act, grant, marks=rule("INTAKE-ACCESS-TRANSCRIPTS"), id=d)
     for d, pair, act, grant in _TRANSCRIPT_ROWS])
def test_transcripts(row: str, pair: tuple[str, str, str, str], act: str, grant: str) -> None:
    # The page: the act is signed with the row's key pair; both env entries name the one Secret
    # agent-transcripts-s3; exactly one Workspace writes it; each Secret key is the Workspace output of the
    # same name, resolving to one garage_key K (`K.id`, `K.secret_access_key`); the one
    # garage_bucket_permission naming K.id sits on the bucket whose global_alias is AGENT_TS_BUCKET, and its
    # `act` attribute equals the grant cell. The key's name is never spelled here (rotation suffix).
    allure.dynamic.title(row)
    id_env, secret_env, id_key, secret_key = pair
    wf = decl.sitting_workflow()
    assert decl.env_secret_refs(wf, id_env) == {(TS_SECRET, id_key)}
    assert decl.env_secret_refs(wf, secret_env) == {(TS_SECRET, secret_key)}
    workspaces = decl.workspaces_writing(TS_SECRET)
    assert len(workspaces) == 1, f"{len(workspaces)} Workspaces write {TS_SECRET}"
    _, module = workspaces[0]
    outputs = {b.labels[0]: b for b in module.blocks if b.kind == "output"}
    id_expr = outputs[id_key].attrs["value"]
    assert id_expr.endswith(".id"), id_expr
    key = id_expr[: -len(".id")]
    assert outputs[secret_key].attrs["value"] == f"{key}.secret_access_key"
    perms = [b for b in module.blocks if b.kind == "resource" and b.labels[0] == "garage_bucket_permission"
             and b.attrs.get("access_key_id") == f"{key}.id"]
    assert len(perms) == 1, f"{len(perms)} garage_bucket_permission name {key}.id"
    perm = perms[0]
    (alias,) = decl.env_values(wf, "AGENT_TS_BUCKET")
    bucket_id = perm.attrs["bucket_id"]
    assert bucket_id.endswith(".id"), bucket_id
    buckets = [b for b in module.blocks if b.kind == "resource" and b.labels[0] == "garage_bucket"
               and f"{b.labels[0]}.{b.labels[1]}.id" == bucket_id]
    assert len(buckets) == 1, bucket_id
    assert buckets[0].attrs["global_alias"] == f'"{alias}"'
    allure.dynamic.parameter("key", key)
    assert perm.attrs[act] == grant


# ── INTAKE-ACCESS-METRICS ──────────────────────────────────────────────────────────────────────

_METRICS_ROWS = [
    ("read-alerts ⚖", decl.live_read_alertmanager),
    ("read-gauges ⚖", decl.live_read_prometheus),
    ("read-experiment-metrics ⚖", lambda: _one(decl.env_values(decl.sitting_workflow(), "PROMETHEUS"))),
    ("push-sitting-gauges ⚖", lambda: _one(decl.env_values(decl.sitting_workflow(), "PUSHGATEWAY"))),
]


def _one(values: set[str]) -> str:
    (v,) = values
    return v


@pytest.mark.parametrize(
    "row, address",
    [pytest.param(d, a, marks=rule("INTAKE-ACCESS-METRICS"), id=d) for d, a in _METRICS_ROWS])
def test_metrics_egress(row: str, address) -> None:
    # The page: the address's namespace (2nd label of the host) is `monitoring`; one egress policy of the
    # workflow's namespace selects the pods (endpointSelector: workflows.argoproj.io/workflow Exists); an
    # `egress` entry of it has a toEndpoints entry that is exactly the namespace label and carries no
    # toPorts (toPorts is a key of the egress entry, beside toEndpoints).
    allure.dynamic.title(row)
    url = address()
    host = url.split("://", 1)[1].split("/", 1)[0].split(":", 1)[0]
    allure.dynamic.parameter("address", url)
    assert host.split(".")[1] == "monitoring"
    ns = decl.sitting_workflow()["metadata"]["namespace"]
    selector = {"matchExpressions": [{"key": "workflows.argoproj.io/workflow", "operator": "Exists"}]}
    policies = [p for p in decl.egress_policies()
                if p["metadata"]["namespace"] == ns and p["spec"].get("endpointSelector") == selector]
    assert len(policies) == 1, f"{len(policies)} egress policies select the workflow's pods in {ns}"
    entry = {"matchLabels": {"k8s:io.kubernetes.pod.namespace": "monitoring"}}
    assert any(entry in e.get("toEndpoints", []) and "toPorts" not in e for e in policies[0]["spec"]["egress"])


# ── INTAKE-ACCESS-DENIED ───────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("row", [pytest.param("on-no-bypass-list", marks=rule("INTAKE-ACCESS-DENIED"),
                                              id="on-no-bypass-list")])
def test_no_bypass(row: str) -> None:
    # No declared ruleset lists the sitting's App: every Integration actor resolves (literal or the
    # variable's default) to another id. OrganizationAdmin is a role an App token never holds.
    allure.dynamic.title(row)
    ident = _identity()
    for rs in decl.rulesets():
        for actor in rs.block.children("bypass_actors"):
            kind = actor.attrs["actor_type"].strip('"')
            value, how = decl.resolve_actor_id(actor.attrs["actor_id"])
            allure.dynamic.parameter(f"{rs.name}:{kind}:{value or '-'}", how)
            assert kind in ("OrganizationAdmin", "Integration"), f"{rs.name}: unknown actor type {kind}"
            if kind == "Integration":
                assert value != ident.app_id, f"{rs.name}: the sitting's App {ident.slug} bypasses ({how})"
                assert ident.slug not in how, f"{rs.name}: {how} names the sitting's App"


@pytest.mark.parametrize("row", [pytest.param("update-without-checks", marks=rule("INTAKE-ACCESS-DENIED"),
                                              id="update-without-checks")])
def test_updates_need_checks(row: str) -> None:
    # Updating master or a goal/** ref (a push, a merge) needs the required checks: a ruleset with
    # required_status_checks covers both refs, enforcement defaults to active, and (on-no-bypass-list)
    # the sitting is not waived. do_not_enforce_on_create exempts only the creation.
    allure.dynamic.title(row)
    enforcement, _ = decl.tf_variable_default("enforcement")
    assert enforcement == "active"
    for ref in (MASTER_REF, GOAL_REF):
        assert any(decl.covers(rs.include, ref) and _has_rule(rs, "required_status_checks")
                   for rs in decl.rulesets() if rs.target == "branch"), ref


@pytest.mark.parametrize("row", [pytest.param("merge-without-review", marks=rule("INTAKE-ACCESS-DENIED"),
                                              id="merge-without-review")])
def test_merges_need_review(row: str) -> None:
    # Changes to master and goal/** must come by pull request: a pull_request rule covers both refs.
    allure.dynamic.title(row)
    for ref in (MASTER_REF, GOAL_REF):
        assert any(decl.covers(rs.include, ref) and _has_rule(rs, "pull_request")
                   for rs in decl.rulesets() if rs.target == "branch"), ref


@pytest.mark.parametrize("row", [pytest.param("administer-repo", marks=rule("INTAKE-ACCESS-DENIED"),
                                              id="administer-repo")])
def test_no_administration(row: str) -> None:
    # Editing or deleting a ruleset (or a repo setting) needs `administration`; the token has none,
    # and the App declares it a decided non-grant (`absent:` — over-grant is drift too).
    allure.dynamic.title(row)
    ident = _identity()
    assert ident.level("administration") == 0, ident.minted
    assert "administration" in ident.absent, ident.absent


@pytest.mark.parametrize("row", [pytest.param("write-source-repo", marks=rule("INTAKE-ACCESS-DENIED"),
                                              id="write-source-repo")])
def test_no_write_on_source_repo(row: str) -> None:
    # No token the sitting holds writes to a source repo: the source token's every grant is a read,
    # and the main token (contents/issues write) does not name the repo.
    allure.dynamic.title(row)
    main, src = _identity(), _source_identity()
    for repo in src.repositories:
        assert all(decl.LEVELS[v] < decl.LEVELS["write"] for v in src.minted.values()), src.minted
        assert repo not in main.repositories, repo


@pytest.mark.parametrize("row", [pytest.param("push-workflow-file", marks=rule("INTAKE-ACCESS-DENIED"),
                                              id="push-workflow-file")])
def test_no_workflows(row: str) -> None:
    # A push that adds or changes .github/workflows/** needs `workflows: write`; none, decided absent.
    allure.dynamic.title(row)
    ident = _identity()
    assert ident.level("workflows") == 0, ident.minted
    assert "workflows" in ident.absent, ident.absent


@pytest.mark.parametrize("row", [pytest.param("review-or-merge-pr", marks=rule("INTAKE-ACCESS-DENIED"),
                                              id="review-or-merge-pr")])
def test_no_pr_write(row: str) -> None:
    # Reviewing, merging, editing or commenting on a pull request through the Pulls API needs
    # `pull_requests: write`; the token reads only.
    allure.dynamic.title(row)
    ident = _identity()
    assert ident.level("pull_requests") == decl.LEVELS["read"], ident.minted


@pytest.mark.parametrize("row", [pytest.param("rerun-a-workflow", marks=rule("INTAKE-ACCESS-DENIED"),
                                              id="rerun-a-workflow")])
def test_no_actions_write(row: str) -> None:
    # Re-running or cancelling a workflow run needs `actions: write`; the token reads only.
    allure.dynamic.title(row)
    ident = _identity()
    assert ident.level("actions") == decl.LEVELS["read"], ident.minted


# ── INTAKE-ACCESS-OWN-APP ──────────────────────────────────────────────────────────────────────

# The least set the page's positive rows need, act by act (specs/access.md INTAKE-ACCESS-OWN-APP):
# contents write — create-goal-ref; issues write — issue-acts; pull_requests, checks, statuses, actions
# read — pr-and-checks-read; metadata read — every App.
NEEDS = {"metadata": "read", "contents": "write", "issues": "write",
         "pull_requests": "read", "checks": "read", "statuses": "read", "actions": "read"}


@pytest.mark.parametrize("row", [pytest.param("used-by-nothing-else", marks=rule("INTAKE-ACCESS-OWN-APP"),
                                              id="used-by-nothing-else")])
def test_own_app(row: str) -> None:
    # The App mints at two sites only — the sitting's token and its read-only source token — and each
    # site's Secret is read by the sitting's workflow alone.
    allure.dynamic.title(row)
    main, src = _identity(), _source_identity()
    sites = decl.mint_sites_of(main.app_id)
    allure.dynamic.parameter("mint sites", ", ".join(sites))
    assert sites == ["agents/coordinator/intake-git.yaml", "agents/coordinator/intake-read-git.yaml"], sites
    for ident in (main, src):
        consumers = decl.secret_consumers(ident.secret)
        allure.dynamic.parameter(f"{ident.secret} consumers", ", ".join(consumers))
        assert consumers == ["agents/coordinator/island-intake-argo.yaml"], (ident.secret, consumers)


@pytest.mark.parametrize("row", [pytest.param("least-set", marks=rule("INTAKE-ACCESS-OWN-APP"), id="least-set")])
def test_least_set(row: str) -> None:
    # Declared == needed: a grant no row needs fails, and so does a need the App lacks. The mint
    # requests the same set (metadata is implicit in every token).
    allure.dynamic.title(row)
    ident = _identity()
    assert ident.declared == NEEDS, ident.declared
    assert {k: v for k, v in NEEDS.items() if k != "metadata"} == ident.minted, ident.minted
