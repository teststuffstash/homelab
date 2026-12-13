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

# RETIRED 2026-12 (ADR-170 phase 2): the REVIEWER_APP_ID / REVIEWER_APP_PRIVATE_KEY org secrets are
# gone with the hosted renovate-approve reusable and its per-repo callers — the in-cluster automerge
# stamp (agents/automerge-stamp.sh) approves the automerge lane as homelab-reviewer with the key ESO
# delivers in ns agent-coordinator, never through the CI plane. The App lives on (the reviewer's
# identity). The next `devbox run github-tofu apply` destroys the org secrets and their repository lists.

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
      (github_repository.agent_runtime.name)       = "deploy" # build-image.yaml deploy-pin → homelab agent-images Component
      (github_repository.agent_coordinator.name)   = "deploy" # build-image.yaml deploy-pin → homelab agent-images Component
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
