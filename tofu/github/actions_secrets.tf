# Org-level GitHub Actions secrets — the ONLY workflow-visible secrets the platform needs. Managed here
# so "how is the org configured" stays answered by this root (like the rulesets/repos/labels), and drift
# is detected. See docs/agents/merge-path.md + docs/github-setup.md §4.
#
# RETIRED 2026-08-26 (ADR-111 cutover, homelab#745): the MERGE_GH_APP_ID / MERGE_GH_APP_PRIVATE_KEY org
# secrets are gone — the hosted update-pr-branch reusable + its per-repo callers are deleted, and the
# in-cluster updater (agents/coordinator/update-pr-argo.yaml) gets the homelab-merge App key via
# Infisical→ESO (agents/coordinator/updater-git.yaml), never through the CI plane. Removing the org
# secrets closes the CI-plane exposure the dedicated App was created to contain. The App itself LIVES ON
# as the updater's identity; its key's durable source stays Infisical (MERGE_GH_APP_PRIVATE_KEY).
# The next host-side `devbox run github-tofu apply` destroys the two org secrets.

# RETIRED 2026-12 (master-only key scope): the DEPLOY_APP_* and RENOVATE_APP_* org secrets are gone —
# the homelab-deploy and homelab-renovate key pairs live only in the per-repo master-only `release`
# environments at the bottom of this file. The next `devbox run github-tofu apply` destroys the org
# secrets and their repository lists.

# homelab-reviewer App creds → the reviewer-approves-Renovate reflex (each repo's
# renovate-approve.yaml) posts an approving review on Bot-authored automerge PRs, satisfying
# required-approval so auto-merge completes. Scoped to `local.reviewer_repos` below — NOT to
# sleep-tracking only, as this comment claimed until 2026-08-07.
resource "github_actions_organization_secret" "reviewer_app_id" {
  count       = var.reviewer_app_id != "" ? 1 : 0
  secret_name = "REVIEWER_APP_ID"
  visibility  = "selected"
  value       = var.reviewer_app_id
}

resource "github_actions_organization_secret" "reviewer_app_private_key" {
  count       = var.reviewer_app_private_key != "" ? 1 : 0
  secret_name = "REVIEWER_APP_PRIVATE_KEY"
  visibility  = "selected"
  value       = var.reviewer_app_private_key
}

# The renovate-approve reflex runs on every repo that requires an approving review (require_approval=true
# in var.protected_repos) — the reviewer bot's approval is what lets a Bot-authored automerge PR complete
# there. sleep-iac/circles-iac opt out (require_approval=false, CI-only), so they're excluded.
#
# ⚠ THE INVARIANT: this list must equal { repos with require_approval = true }. A repo that flips to
# true without landing here demands an approving review while being denied the only identity that
# posts one — every mechanical PR then waits on a human forever, with a GREEN `approve` check,
# because the reflex skips gracefully on the missing secret rather than failing. That has now
# happened twice: oracle-fleet (2026-07-25 parity audit) and homelab (below).
locals {
  reviewer_repos = [
    github_repository.sleep_tracking.repo_id,
    github_repository.snore_recorder.repo_id,
    github_repository.oracle_fleet.repo_id, # require_approval=true — was missing (sleep/oracle parity audit 2026-07-25): renovate automerge PRs there couldn't get the reflex approval
    github_repository.openrouter_operator.repo_id,
    github_repository.agent_runtime.repo_id,
    github_repository.agent_coordinator.repo_id,
    # homelab — added 2026-08-07. It was excluded as "CI-only", which was TRUE until FU-068 flipped it
    # to require_approval = true + require_code_owner_review = true on 2026-08-04; the exclusion was
    # never revisited, so the premise outlived the fact. Symptom: the first-party deploy-pin lane
    # (ADR-084, `agents/images.env`) stalled on #104/#105/#109/#112 — one-line image bumps, `ci` green,
    # `approve` green, sitting BLOCKED on a human. The `approve` job's log is the only place it showed:
    # "REVIEWER_APP_ID not set … Skipping auto-approve; the dep PR just waits."
    # ⚠ Scoping the secret here does NOT widen what gets approved. The reflex still requires
    # user.type == 'Bot' AND labels automerge AND dependencies, so agent PRs (agent/* labels) are
    # untouched; and `require_code_owner_review` is unaffected — a bot approval never satisfies an
    # OWNED path, so only the CODEOWNERS carve-outs (images.env, the arc-runner and chart pins) can
    # actually merge on it. That is precisely the mechanical lane and nothing else.
    github_repository.homelab.repo_id,
    # circles — added 2026-10-16 (circles handoff 20261016-2130). require_approval defaults to true
    # there (only require_code_owner_review is set), so it was the third repo to break the
    # invariant; its renovate-approve.yaml (circles#95) skipped on the missing secret.
    github_repository.circles.repo_id,
  ]
}

resource "github_actions_organization_secret_repositories" "reviewer_app_id" {
  count                   = var.reviewer_app_id != "" ? 1 : 0
  secret_name             = github_actions_organization_secret.reviewer_app_id[0].secret_name
  selected_repository_ids = local.reviewer_repos
}

resource "github_actions_organization_secret_repositories" "reviewer_app_private_key" {
  count                   = var.reviewer_app_private_key != "" ? 1 : 0
  secret_name             = github_actions_organization_secret.reviewer_app_private_key[0].secret_name
  selected_repository_ids = local.reviewer_repos
}

# ── Master-only release environment (2026-12-04) ──────────────────────────────────────────────────
# The homelab-renovate and homelab-deploy App keys are trust anchors of the merge path (homelab#4102
# approves their bump PRs by author), so they must be readable only by jobs that run on the default
# branch: each consuming repo gets a `release` environment whose deployment-branch policy admits
# `master` alone, and the key pair lives there as ENVIRONMENT secrets. Consuming jobs declare
# `environment: release`. Custom branch policy, not `protected_branches`: these repos are protected by
# rulesets, and an environment's `protected_branches` mode counts classic branch protection only.
# `can_admins_bypass = false` — no actor's role widens the branch policy — on PUBLIC repos. On a private
# repo GitHub keeps it `true` whatever is sent (read back 2026-12-04 on sleep-tracking, oracle-fleet,
# snore-recorder), so it is declared as GitHub holds it there; the master policy still binds every
# non-admin actor (the agent Apps), and admins are the operator.

locals {
  release_environment = "release"

  # repo name → the App whose key pair its release jobs read. Every repo here has default branch
  # `master` (the policy below names it literally).
  release_repos = merge(
    var.renovate_app_id != "" && nonsensitive(var.renovate_app_private_key != "") ? {
      (github_repository.homelab.name) = "renovate" # renovate, devbox-update, *-image, version-sets-dispatch
    } : {},
    # Both values gate, as on the org secrets (an emptiness test reveals nothing about the key).
    var.deploy_app_id != "" && nonsensitive(var.deploy_app_private_key != "") ? {
      (github_repository.sleep_tracking.name)      = "deploy" # deploy.yaml → sleep-iac bump PR
      (github_repository.openrouter_operator.name) = "deploy" # deploy.yaml → homelab chart pin
      (github_repository.agent_runtime.name)       = "deploy" # build-image.yaml deploy-pin → homelab images.env
      (github_repository.agent_coordinator.name)   = "deploy" # build-image.yaml deploy-pin → homelab images.env
      (github_repository.oracle_fleet.name)        = "deploy" # release-corpus.yaml → oracle-iac corpus pin
      (github_repository.snore_recorder.name)      = "deploy" # build-image.yaml → sleep-iac image pin
      (github_repository.circles.name)             = "deploy" # deploy.yaml + specs-pr-site.yaml → circles-iac
    } : {},
  )

  # Secret NAMES only — keys of the for_each below must not derive from the sensitive values.
  release_secret_names = {
    renovate = ["RENOVATE_APP_ID", "RENOVATE_APP_PRIVATE_KEY"]
    deploy   = ["DEPLOY_APP_ID", "DEPLOY_APP_PRIVATE_KEY"]
  }
  release_secrets = merge([
    for repo, app in local.release_repos : {
      for name in local.release_secret_names[app] : "${repo}/${name}" => { repo = repo, name = name }
    }
  ]...)
  # Only public repos honour can_admins_bypass = false (see the header).
  release_repo_private = {
    for r in [github_repository.homelab, github_repository.sleep_tracking, github_repository.openrouter_operator,
      github_repository.agent_runtime, github_repository.agent_coordinator, github_repository.oracle_fleet,
    github_repository.snore_recorder, github_repository.circles] : r.name => r.visibility == "private"
  }
  release_secret_values = {
    RENOVATE_APP_ID          = var.renovate_app_id
    RENOVATE_APP_PRIVATE_KEY = var.renovate_app_private_key
    DEPLOY_APP_ID            = var.deploy_app_id
    DEPLOY_APP_PRIVATE_KEY   = var.deploy_app_private_key
  }
}

resource "github_repository_environment" "release" {
  for_each = local.release_repos

  repository        = each.key
  environment       = local.release_environment
  can_admins_bypass = local.release_repo_private[each.key]

  deployment_branch_policy {
    protected_branches     = false
    custom_branch_policies = true
  }
}

resource "github_repository_environment_deployment_policy" "release_master" {
  for_each = github_repository_environment.release

  repository     = each.value.repository
  environment    = each.value.environment
  branch_pattern = "master"
}

resource "github_actions_environment_secret" "release" {
  for_each = local.release_secrets

  repository  = each.value.repo
  environment = github_repository_environment.release[each.value.repo].environment
  secret_name = each.value.name
  value       = local.release_secret_values[each.value.name]
}
