variable "org" {
  description = "GitHub organization that owns the repos."
  type        = string
  default     = "teststuffstash"
}

variable "operator_login" {
  description = "GitHub login of the operator, a direct collaborator on every managed repo (collaborators.tf). Public: CODEOWNERS names it."
  type        = string
  default     = "RasmusSoot"
}

# Rollout. ⚠ "evaluate" (dry-run) AND its Insights are GitHub Enterprise-only — on Team the API accepts
# evaluate but the ruleset is inert and uninspectable (looks protected, isn't). On Team the only
# meaningful values are "active" and "disabled"; there is no observe-first mode. Default is "active":
# protection is this root's whole purpose, so a bare `apply` must KEEP it on — never silently disable
# it by omitting a flag. The admin bypass is verified live (a direct owner push shows "Bypassed rule
# violations"). For a deliberate rollback: `apply -var enforcement=disabled`.
variable "enforcement" {
  description = "Ruleset enforcement: active or disabled (evaluate is Enterprise-only — inert on Team)."
  type        = string
  default     = "active"
  validation {
    condition     = contains(["evaluate", "active", "disabled"], var.enforcement)
    error_message = "enforcement must be one of: evaluate, active, disabled (evaluate needs Enterprise)."
  }
}

# Per-repo required status checks. Key = repo, value = the PR-triggered check (job) names that must
# pass before merge. ⚠ Only list checks that actually run on `pull_request` — a required check that
# never reports leaves every PR un-mergeable. (e.g. sleep-tracking's build-image runs on push only,
# so it can't be required; its `ci` job does run on PRs.) Add repos here as they grow PR CI + the
# full-stack confidence gate.
variable "protected_repos" {
  description = "Map of repo => required PR status-check contexts (+ whether the repo also requires an approving review)."
  type = map(object({
    required_checks = list(string)
    # require_approval=false → the repo gets required-checks (ci) but NOT required-approval. Used by
    # sleep-iac: its PRs are mechanical deploy bumps (opened by the homelab-deploy App) that must gate
    # on CI, not a review. GitHub's App/Integration ruleset bypass does NOT waive the "required
    # approvals" rule on a merge (only OrganizationAdmin does), so a bypass can't make the App's merge
    # go through — dropping the requirement is the correct fix, and matches "gate the bump with CI".
    require_approval = optional(bool, true)
    # require_code_owner_review=true → PRs touching CODEOWNERS-matched paths additionally need a
    # review from a code OWNER. The reviewer bot's approval is NOT a code-owner review (the bot isn't
    # in CODEOWNERS), so such PRs block on the human — the intended spec gate. PRs touching NO owned
    # path are unaffected: bot approval + green CI still auto-merge. Only meaningful where
    # require_approval=true (the rule rides the required-approval ruleset's pull_request block).
    require_code_owner_review = optional(bool, false)
    # required_approvals — the approving-review COUNT on the master-targeted required-approval
    # ruleset (ADR-155). 1 = the code reviewer bot alone. 2 = a SECOND, DISTINCT identity must
    # also approve: homelab-specs-reviewer[bot] (docs/github-apps.yaml), the specs-and-evidence
    # gate over `**/specs/**` (docs/agents/specs-reviewer.md). GitHub counts approvals per
    # identity and a pull_request rule cannot be path-scoped (only require_code_owner_review
    # is), so the count is REPO-WIDE: on a PR touching no `**/specs/**` path the specs identity
    # approves mechanically (no LLM), so deploy pins / Renovate / bookkeeping still auto-merge
    # on two bot approvals. The goal/** twin carries the SAME count (ADR-155 amended 2026-11-01):
    # at 1 a specs-touching child merged into goal/** before its specs verdict landed, and the
    # assembly PR absorbed the whole specs gate as one oversized pack; the gate is a bot tick,
    # not the human read the 2026-08-06 split kept off the children.
    required_approvals = optional(number, 1)
    # restrict_workflow_pushes=true → a PUSH ruleset rejects any push touching
    # `.github/workflows/**` (iac-lane.md §L0b: the enforcement-grade native version of the
    # sentinel's path rule — the sleep-iac#28 self-merge hole). Applies to every branch and
    # every actor except the bypass list (OrgAdmin; Renovate, whose SHA-pinning PRs edit
    # workflows; homelab-merge, whose update-branch merge commits can carry master's workflow
    # edits onto a PR head). The worker App is deliberately NOT bypassed — that is the point.
    # ⚠ PRIVATE REPOS ONLY — GitHub rejects push rules on public repos outright ("Source
    # public repos cannot have push rules", 422 at the 2026-08-18 flip apply), so this flag
    # is a capability statement, not a policy choice: setting it on a public repo can never
    # apply. On public repos the fence is the required `iac-sentinel` check instead — workflow
    # edits only LAND via a PR (org ruleset), and the sentinel's path-rule reds any
    # worker-authored PR touching `.github/workflows/**`.
    restrict_workflow_pushes = optional(bool, false)
  }))
  default = {
    # rasmus-soot-cv is deliberately ABSENT: it is a push-only mirror (Forgejo deploy-key sync from
    # the private teststuff master; org PR-ruleset exclusion in org_ruleset.tf). Its render workflow
    # runs on push, so a required PR check would never report and would wedge any PR ever opened.
    # The four sentinel repos (SENTINEL_REPOS in scripts/iac-sentinel.sh) carry the required
    # `iac-sentinel` context — the IAC-G01 enforcement flip (2026-08-18, iac-lane.md §L0b). The
    # status is posted by the sentinel CronWorkflow (*/5) under the homelab-REVIEWER App, so a
    # PR waits ≤ one tick for it; probe failures post `error` (fail-closed) and heal next tick.
    circles-iac = { required_checks = ["ci", "iac-sentinel"], require_approval = false } # CI-gated deploy target (sleep-iac shape); public → no push ruleset possible
    # circles: codeowner gate ON (2026-08-06, the #29 goal lane) — /specs/ + /.agents/ on Rasmus
    # (CODEOWNERS at the repo root). Master-targeted only after the required-approval split, so
    # child PRs into goal/** stay bot-approved; the goal→master assembly PR (always touches
    # /specs/ via the provenance requirement) blocks on the human, who merges via OrgAdmin.
    # `system-test` (the kind+Playwright job) newly required 2026-12-29 (#4696): Renovate Playwright
    # bumps #130/#144/#153/#154 merged with it red and left master red. Cost and the safe-to-require
    # test (no `if:`, no `needs:`, triggers on master and `goal/**`) as in the oracle-fleet note below.
    circles = { required_checks = ["ci", "system-test"], require_code_owner_review = true }
    # homelab — the platform lane's gate (docs/agents/iac-lane.md §The platform lane).
    # FLIPPED 2026-08-04, once its three preconditions held: homelab joined the platform claim as a
    # context-only repo (so review-reflex.sh, which derives its scan set from the claims, finally
    # SEES its PRs and a bot approval exists at all); both merge-path callers are present
    # (renovate-approve added with the claim, update-pr-branch already there); and CODEOWNERS
    # encodes the path tiers. Flipping before that would have stalled every armed PR on an approval
    # nothing could give — an App/Integration bypass cannot waive required-approval, only an
    # OrganizationAdmin can (ADR-084).
    #
    # require_approval is repo-WIDE; only require_code_owner_review is path-scoped. So every PR now
    # needs SOME approving review (the reviewer bot's counts), and PRs touching an OWNED path
    # additionally need a human code owner. Deliberate consequences, both verified against the
    # actual automation before flipping:
    #   • argocd/components/agent-images/{images.env,kustomization.yaml} are UNOWNED (carved out of the
    #     /argocd/components/ owner) — the deploy-pin lane keeps auto-merging on the bot approval.
    #   • devbox-update touches devbox.lock/json — unowned, unaffected.
    #   • the arc-runner auto-bump commits argocd/platform/ + agents/coordinator/ — OWNED, so it now
    #     waits for a human. That is the intended reading of those tiers, not an accident.
    #   • Renovate's Actions SHA-pinning PRs touch .github/workflows/ — OWNED, likewise. Arguably
    #     the single change you most want eyes on (the Trivy-class mitigation, renovate.md).
    # required_approvals = 2 since ADR-155 (2026-10-16): homelab hosts the agent-gateway island
    # (gateway/specs/), the first repo whose spec rows are gated by the specs reviewer identity.
    # opnsense-test-vm (ADR-152 step 1, spike D8 "required once box-posted"): the management box's
    # router verdict (mgmt/scripts/mgmt-router-verdict.sh, docs/management-box.md §MB3 "The router
    # surface"). It NEVER skips: a head touching no router path gets success "n/a: no router path in
    # this head" (from the in-cluster iac-sentinel run since #2970 — the management-sentinel scope
    # split), a goal/** child the assembly pass, and a router-path head the test-VM run — so it is
    # safe to require on master and goal/** alike (a context that can skip deadlocks). The cost,
    # accepted: router-path PRs now wait ~15 min on test VM 9110, and a silent box holds router-path
    # PRs (MgmtRouterVerdictStale says so within 2 h). The operator's 2026-10-27 ruling on this list's
    # shape (one narrow exception; the next box surface = a generic context) is §MB3's.
    homelab = { required_checks = ["ci", "iac-sentinel", "management-sentinel", "opnsense-test-vm"], require_approval = true, require_code_owner_review = true, required_approvals = 2 } # management-sentinel = the box's plan-on-PR verdict (ADR-131), posted by the same sentinel App # public → no push ruleset possible (flag comment above)
    # The three below flipped require_code_owner_review=true 2026-08-11 (the reviewer-enable
    # retrace): with the platform stack's bot reviewer ON, require_approval alone lets a bot
    # approval auto-merge — the codeowner flag is what turns the bot review into input-only on
    # owned paths. agent-runtime's CODEOWNERS (its PR#37) had been DECORATIVE without this flag
    # — the 2026-08-08 "codeowner gate guards the governor paths" record was wrong at the
    # enforcement layer; this flip makes it true. openrouter-operator + agent-coordinator got
    # whole-repo CODEOWNERS the same day (their gate = human on everything, bot review as input;
    # relax per-path later via carve-outs, never by dropping the flag) — relaxed 2026-10-13 to the
    # governance core (ADR-154: .github/ minus workflows, .agents/, CODEOWNERS, scripts/ where the
    # checks live); the flag stays, it is what makes the owned paths a gate at all.
    agent-coordinator   = { required_checks = ["ci"], require_code_owner_review = true }
    agent-runtime       = { required_checks = ["ci"], require_code_owner_review = true }
    openrouter-operator = { required_checks = ["ci"], require_code_owner_review = true }
    # idp-iac: the oracle-iac shape (private → the push guard can exist). `iac-sentinel` reports only once
    # the repo is in SENTINEL_REPOS and the sentinel token's list; until then a PR there needs the owner.
    # idp-system: approval by the reviewer bot and by the specs reviewer.
    # `system-test` (the spec suite against tara-reference's chart in kind) is required since
    # 2026-12-29: its job runs on every PR into master and `goal/**` with no path filter, no `if:`
    # and no `needs:` (idp-system#53 gave it this name). Cost and safe-to-require test: the
    # oracle-fleet row's note.
    # No code-owner review on idp-system and tara-reference since 2026-12-29 (the operator: no value in a
    # CODEOWNERS file before production). Neither repo has a CODEOWNERS file now.
    idp-iac    = { required_checks = ["ci", "iac-sentinel"], require_approval = false, restrict_workflow_pushes = true }
    idp-system = { required_checks = ["ci", "system-test"], required_approvals = 2 } # the second = the specs reviewer (ADR-155)
    # tara-reference: `system-test` = TARA installed in kind and logged into with test cards (job id; no path filter, no `if:`;
    # renamed from `e2e` 2026-12-29, the glossary's term). Required because a red one did not stop #7 and #8 of
    # idp-system, and the login was broken on master for a day.
    tara-reference = { required_checks = ["ci", "system-test"] }
    # `system-test` (renamed from `e2e` 2026-12-29, the glossary's term) required since 2026-09-16
    # (oracle-fleet#369, open since 09-02 as agent/blocked because a ruleset write is outside worker
    # scope). A red kind run did NOT block merge before: only `ci` was required, and `ci` is the gate
    # job that runs local tests with no kind dependency — so #363's acceptance item "e2e failure
    # still blocks merge" was never actually true. The in-repo
    # alternative (an assert step in `ci` reading the kind job's conclusion for the same sha) was declined:
    # rulesets are already the one home for "what blocks merge", and a second copy in workflow code
    # is the drift bug that home exists to prevent.
    # ⚠ The cost, accepted knowingly: merge availability now depends on the single self-hosted
    # `[self-hosted, proxmox-vm]` runner (ci-runner-01, ADR-082). A dead system-test runner used to
    # cost nothing; it now blocks every oracle-fleet PR. And with strict_required_status_checks_policy
    # every master push re-runs system-test (30-min timeout, two slots) on every open PR before any can
    # merge. Safe to require because system-test carries NO `if:` and NO `needs:` and triggers on both
    # master and `goal/**` — a context that can skip is a required check that deadlocks.
    oracle-fleet   = { required_checks = ["ci", "system-test"], require_code_owner_review = true, required_approvals = 2 }   # specs/ = the specs reviewer's (ADR-155, 2026-10-26); CODEOWNERS keeps /docs/process/ + /.agents/ + /.claude/ on Rasmus
    oracle-iac     = { required_checks = ["ci", "iac-sentinel"], require_approval = false, restrict_workflow_pushes = true } # sleep-iac shape: CI + sentinel, no review; PRIVATE → the one repo the push guard can exist on
    sleep-iac      = { required_checks = ["ci", "iac-sentinel"], require_approval = false }                                  # public → no push ruleset possible
    sleep-tracking = { required_checks = ["ci", "system-test"] }                                                             # system-test = the kind+Playwright render gate (sleep goal #121); job name, not the workflow name "integration"
    snore-recorder = { required_checks = ["ci"] }                                                                            # PR `ci` check confirmed live 2026-07-24 (PR #8 era runs)
    # agent-runtime  = { required_checks = [...] }     # needs a pull_request-triggered check first
  }
}

# The homelab-merge App id — still needed as the ruleset BYPASS ACTOR (repo_rulesets.tf ×3:
# required_checks, required_approval_goal, workflow_push_guard), which is why it survived the
# 2026-08-26 retirement of the MERGE_GH_APP_* org secrets (ADR-111 cutover, homelab#745 — the
# in-cluster updater sources the App KEY via Infisical→ESO; the private-key var is gone).
# The id is NOT sensitive, so it lives here as a default instead of a github-tf.sh injection —
# a bare `tofu apply` works without the cred dir.
# ADR-130: required status contexts are PINNED to the App that posts them — an unpinned context is
# satisfiable by any token with statuses:write. The sentinel's id here; Actions' fixed id inline.
variable "sentinel_gh_app_id" {
  description = "homelab-sentinel GitHub App id (posts the required iac-sentinel context; not sensitive)."
  type        = string
  default     = "4929271"
}

variable "merge_gh_app_id" {
  description = "homelab-merge GitHub App id (ruleset bypass actor; not sensitive)."
  type        = string
  default     = "4207260"
}

# The homelab-deploy App id — NOT sensitive (the key is). Published as the DEPLOY_APP_ID secret of each
# deploying repo's master-only `release` environment (actions_secrets.tf), read to mint a deploy-target token. Empty
# until the App is bootstrapped (scripts/github-deploy-app-bootstrap.sh) — while empty the secrets are
# skipped, so the github root applies cleanly before the App exists. Injected by scripts/github-tf.sh when
# the cred dir is present. (It no longer drives a ruleset bypass: sleep-iac has no required-approval — the
# deploy bump gates on CI, and an App's Integration bypass can't waive an approval on a merge anyway.)
variable "deploy_app_id" {
  description = "homelab-deploy GitHub App id (drives the DEPLOY_APP_ID Actions secret). Empty until bootstrapped; injected by scripts/github-tf.sh."
  type        = string
  default     = ""
}

# The homelab-deploy App private key. SENSITIVE — injected by scripts/github-tf.sh from the cred dir
# (durable copy: Infisical DEPLOY_GH_APP_PRIVATE_KEY). Published as the DEPLOY_APP_PRIVATE_KEY secret
# of the master-only `release` environments (actions_secrets.tf) — it grants contents+PR write on the deploy targets. Empty until bootstrapped.
variable "deploy_app_private_key" {
  description = "homelab-deploy GitHub App PEM private key. Set via TF_VAR_deploy_app_private_key (scripts/github-tf.sh)."
  type        = string
  sensitive   = true
  default     = ""
}

# homelab-renovate App (FU-014) — the identity the self-hosted Renovate runner (homelab
# .github/workflows/renovate.yaml) runs as. id → RENOVATE_APP_ID secret, key → RENOVATE_APP_PRIVATE_KEY,
# both secrets of homelab's master-only `release` environment (actions_secrets.tf). Empty until bootstrapped
# (scripts/github-renovate-app-bootstrap.sh); injected by scripts/github-tf.sh from the cred dir.
variable "renovate_app_id" {
  description = "homelab-renovate GitHub App id (drives RENOVATE_APP_ID). Empty until bootstrapped."
  type        = string
  default     = ""
}

variable "renovate_app_private_key" {
  description = "homelab-renovate GitHub App PEM private key (durable copy: Infisical RENOVATE_GH_APP_PRIVATE_KEY)."
  type        = string
  sensitive   = true
  default     = ""
}

