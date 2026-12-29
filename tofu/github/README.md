# tofu/github — branch protection as code (GitHub rulesets)

Separate OpenTofu root (own encrypted remote state in Garage — `backend.tf`, `docs/tofu-state.md`) that manages **branch protection**
for the org via **rulesets** — the "suspenders" of the agent platform: agents can push an `agent/…`
branch and open a PR, but **cannot reach a default branch** (homelab ADR-079/081, `docs/agents/`).

Two layers (per the chosen design):
- **Org structural** (`org_ruleset.tf`, `github_organization_ruleset`, all repos): require a PR, block
  force-push + default-branch deletion. **Org admins bypass** (you keep direct-to-master IaC); the
  **agents App is not in the bypass list**, so its `contents:write` still can't reach master.
- **Per-repo required checks** (`repo_rulesets.tf`, `github_repository_ruleset`): each agent-target
  repo requires its PR-triggered CI checks (+ up-to-date branch) before merge. **Org admins bypass
  here too** (same `OrganizationAdmin` actor as the org ruleset) — without it a required check, which
  only reports on a PR, blocks even the owner's direct-to-master since a bare push has no check run.
  The agents App is still not a bypass actor, so its PRs must go green.

Plus, the repos themselves are managed here (fully, not click-ops):
- **Repos** (`repos.tf`, `github_repository`, adopted via `import` blocks): every writable setting is
  declared — visibility, merge methods, and the auto-merge + auto-delete-branch that complete the flow.
- **Security contact** (`security.tf`): the public `.github` repo carrying the org-default
  `SECURITY.md` (source: `files/SECURITY.md` — the disclosure policy's only home) + GitHub private
  vulnerability reporting on every public repo — done by `scripts/github-tf.sh` after each successful
  `apply` (an API PUT per repo: no provider resource, and the sentinel refuses provisioners).
- **Outsiders off** (`scripts/github-tf.sh`, same after-apply loop): every public repo lets only
  collaborators open issues and PRs (GitHub's `issueCreationPolicy` / `pullRequestCreationPolicy`,
  permanent repo settings), because that text reaches the agents and the
  [management box](../../docs/management-box.md). No provider attribute exists and REST has only the PR
  one, so the loop sets both through GraphQL `updateRepository` and checks the answer. Outsiders can
  still comment on existing issues and PRs; the agents' comment trust predicate covers that.
- **Operator as direct collaborator** (`collaborators.tf`): one additive `admin` row per managed repo.
  The operator's org membership is private, so a token that cannot see it reads their comments as
  CONTRIBUTOR and the agents' comment trust predicate withholds them; a direct row is meant to make them
  read as COLLABORATOR. New repos are covered by a parse of this root's files, with no second edit.
- **Deploy keys** (`deploy_keys.tf`): the rasmus-soot-cv write deploy key + its org PR-ruleset
  exclusion (#751; key material in the wallet, `homelab-cv-deploy/`).
- **Agent labels** — NOT here anymore: `labels.tf` was retired 2026-08-04 (FU-068); the whole
  taxonomy is claim-owned (AgentStack `labels:` → authoritative IssueLabels,
  `docs/agents/agentstack.md`).
- **App installation scope** — NOT manageable here. `github_app_installation_repositories` reads via
  `GET /user/installations/{id}/repositories`, a user-to-server endpoint that a **fine-grained PAT
  can't access (403)** — and this root is deliberately fine-grained-PAT-only. So which repos an App is
  installed on stays a browser step (the install repo picker). Tried 2026-07-01; removed.

## Plan requirement (GitHub Team)

⚠ **Rulesets on _private_ repos — and _org-level_ rulesets at all — require a paid plan.** On the
free plan an org ruleset `POST` returns `404` and a private-repo ruleset `POST` returns
`403 Upgrade to GitHub Pro or make this repository public`. `teststuffstash` is therefore on
**GitHub Team** (org owner: Settings → Billing → Upgrade). With Team this root applies unchanged;
nothing here needs editing for the plan.

## Run it (OUTSIDE the jail)

Rulesets need **Administration: write** at two levels: **Organization** (for the org ruleset) and
**Repository** (for the per-repo rulesets). The jail PAT deliberately lacks both.

**Use a fine-grained PAT, not `gh auth token`.** `gh auth token` only carries `read:org`, so the
org-ruleset endpoint returns `404` (GitHub hides unauthorized endpoints as 404, not 403). The obvious
fix — `gh auth refresh -s admin:org` — grants org-admin across **every** org you belong to (classic
scopes are global). A **fine-grained PAT is scoped to one resource owner**, so it can touch only this
org. Mint one (github.com → Settings → Developer settings → Fine-grained tokens) as a `teststuffstash`
owner:

- **Resource owner:** `teststuffstash`  ← the single-org scoping; the token can reach nothing else
- **Repository access:** All repositories (or just the agent-target repos)
- **Organization permissions → Administration: Read and write**  ← unblocks the org ruleset
- **Organization permissions → Secrets: Read and write**  ← for the org Actions secrets (actions_secrets.tf; none left — `REVIEWER_APP_*` retired 2026-12, ADR-170 phase 2, the `MERGE_GH_APP_*` pair 2026-08-26, ADR-111, the `DEPLOY_APP_*`/`RENOVATE_APP_*` pairs moved to `release` environments 2026-12; 403 on `/orgs/*/actions/secrets/public-key` without it)
- **Repository permissions → Administration: Read and write**  ← for the per-repo rulesets + `github_repository` (repos.tf)
- **Repository permissions → Environments: Read and write**  ← for the `release` environment secrets (actions_secrets.tf; creating the environment + its branch policy rides Administration)
- **Repository permissions → Actions: Read-only**  ← READING an environment and its branch policies (every plan's refresh) is listed under Actions, not Environments; public repos answer unauthenticated, so the gap shows only as a `403` on the PRIVATE repos' `environments/release` (2026-12-04)
- **Repository permissions → Contents: Read and write**  ← for `github_repository_file` (security.tf writes `.github/SECURITY.md`)
- **Repository permissions → Issues: Read and write**  ← historical grant for the retired labels.tf era; labels are claim-owned now (harmless to keep — labels live under Issues, not Administration)

If the org enforces PAT approval the token sits "pending"; approve it yourself as owner. Then:

```sh
devbox run github-tofu plan     # the wrapper (scripts/github-tf.sh) supplies the App vars + the KeePass admin token
devbox run github-tofu apply
```

Manual fallback (export the token yourself):

```sh
export GITHUB_TOKEN=github_pat_xxxxx            # the fine-grained token (NOT gh auth token)
TOFU_STATE_ROOT_DIR=$PWD/tofu/github . scripts/tofu-state-env.sh   # Garage backend creds (the wrapper does this)
devbox run -- tofu -chdir=tofu/github init
devbox run -- tofu -chdir=tofu/github plan      # review
devbox run -- tofu -chdir=tofu/github apply
```

## Safe rollout (important — no dry-run on Team)

⚠ **`evaluate` mode AND ruleset Insights are both GitHub Enterprise-only.** The API accepts
`enforcement="evaluate"` on Team, but the ruleset is then **inert and uninspectable** — it looks
protected and isn't. On Team the only meaningful values are **`active`** and **`disabled`**; there is
no dry-run to observe first.

**`enforcement` defaults to `active`** — protection is this root's whole purpose, so a bare `apply`
keeps it on; you never need a flag to stay protected, and you can't disable it by forgetting one.
`disabled` is a deliberate, explicit rollback. The admin bypass is already verified live (a direct
owner push returns `remote: Bypassed rule violations …` and succeeds), on both the org structural
ruleset and the per-repo required-checks ruleset.

```sh
# normal apply — stays active (no flag needed); the wrapper sources the Garage state env
devbox run github-tofu apply

# re-confirm YOUR bypass any time (non-destructive): rules applying to you on a default branch.
# Empty [] = you bypass (good). A pull_request rule object = you are blocked (bypass broken).
gh api repos/teststuffstash/agent-runtime/rules/branches/master

# deliberate rollback (turns protection OFF on every repo — explicit only):
devbox run github-tofu apply -var enforcement=disabled
```

The bypass is evaluated on the **pushing identity**, not the token's scopes: your pushes (PAT or local
git, both authored as the org owner) bypass; the **agents App** pushes as a Bot that is *not* in
`bypass_actors`, so its `contents:write` still can't reach a default branch. That asymmetry is the
whole point.

## Adding repos / checks

`var.protected_repos` maps repo → required PR check contexts. ⚠ Only list checks that actually run on
`pull_request` — a required check that never reports leaves every PR un-mergeable. (e.g.
sleep-tracking's `build-image` runs on push only; its `ci` job runs on PRs.) The full-stack
confidence gate becomes a required check here once that workflow exists.

State is encrypted remote state in Garage (`backend.tf`, `docs/tofu-state.md`); `.terraform.lock.hcl` is committed (pinned provider).
