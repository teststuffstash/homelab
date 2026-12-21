# The repos that live ONLY on Forgejo. Their list is PRIVATE data: it is read from
# `teststuff/homelab-private` (private.tf), one entry per repo — "<owner>/<repo>" => description,
# default_branch, and `adopt: true` for a repo that existed before this root and was ADOPTED by the
# import block below; a new repo is a new entry without `adopt` and is created on the next apply.
# The one entry declared HERE is the bootstrap: the private repo that holds the list (its name is
# fine to publish). Every repo is private with Actions on (Tier-B CI, docs/ci.md); the shared
# settings below are the Forgejo defaults every one of them carries.
#
# Delete protection, two layers:
#   - prevent_destroy on the whole block: removing an entry (or `tofu destroy`) FAILS the plan. To
#     retire a repo, drop its entry together with a `removed { lifecycle { destroy = false } }` block
#     (tofu forgets it, Forgejo keeps it), then archive/delete it on Forgejo deliberately.
#   - archive_on_destroy = true on repos CREATED here, so even a forced destroy archives. The adopted
#     repos keep the provider's import value (false) for now: the flag lives only in tofu state, but
#     flipping it plans as an in-place update of a live repo, which the adoption apply was not allowed
#     to carry. prevent_destroy covers them meanwhile.
locals {
  forgejo_repos_bootstrap = {
    "teststuff/homelab-private" = { description = "The private part of the homelab: data the public homelab repo's code reads but does not publish (read by tofu/forgejo)", default_branch = "main" }
  }
  forgejo_repos = merge(local.private_forgejo_repos, local.forgejo_repos_bootstrap)

  # The org owners, by data source so a vanished org fails the plan by name.
  forgejo_repo_orgs = { teststuff = data.forgejo_organization.teststuff.name, idp = data.forgejo_organization.idp.name }
  # A NEW repo owned by a user (not an org) goes to forgejo_repository.user_repo below: the provider
  # creates every named-user repo through the admin API (AdminCreateRepo, `write:admin`), even when
  # the user is the token's own, so the owner token cannot (2026-12-21). Adopted
  # user-owned repos stay in `repo`: they are never created, and editing needs only the owner.
  forgejo_user_repos_new = { for k, r in local.forgejo_repos : k => r if !try(r.adopt, false) && !contains(keys(local.forgejo_repo_orgs), split("/", k)[0]) }
  # Both blocks' repos by "<owner>/<repo>", for the grants (jails.tf) and the output.
  forgejo_repo_resources = merge(forgejo_repository.repo, forgejo_repository.user_repo)
}

import {
  for_each = { for k, r in local.forgejo_repos : k => r if try(r.adopt, false) }
  to       = forgejo_repository.repo[each.key]
  id       = each.key
}

resource "forgejo_repository" "repo" {
  for_each = { for k, r in local.forgejo_repos : k => r if !contains(keys(local.forgejo_user_repos_new), k) }

  owner          = lookup(local.forgejo_repo_orgs, split("/", each.key)[0], split("/", each.key)[0])
  name           = split("/", each.key)[1]
  description    = each.value.description
  website        = ""
  default_branch = each.value.default_branch
  private        = true
  archived       = false
  template       = false

  has_actions       = true
  has_issues        = true
  has_wiki          = true
  has_pull_requests = true
  has_projects      = true
  has_releases      = true
  has_packages      = true

  archive_on_destroy = try(each.value.adopt, false) ? null : true
  # The provider's default is auto_init = true (an initial README commit), and it forces
  # replacement — so: false for repos created here (they start EMPTY and receive a push), unset for
  # adopted ones (their imported value stands).
  auto_init = try(each.value.adopt, false) ? null : false

  lifecycle {
    prevent_destroy = true
  }
}

# New user-owned repos (see forgejo_user_repos_new above): the same settings as `repo`, written as
# the instance admin. All of them are created here, so archive_on_destroy and auto_init are fixed.
resource "forgejo_repository" "user_repo" {
  provider = forgejo.admin
  for_each = local.forgejo_user_repos_new

  owner          = split("/", each.key)[0]
  name           = split("/", each.key)[1]
  description    = each.value.description
  website        = ""
  default_branch = each.value.default_branch
  private        = true
  archived       = false
  template       = false

  has_actions       = true
  has_issues        = true
  has_wiki          = true
  has_pull_requests = true
  has_projects      = true
  has_releases      = true
  has_packages      = true

  archive_on_destroy = true
  auto_init          = false

  lifecycle {
    prevent_destroy = true
    # auto_init only matters at create and forces replacement. An import reads it as true (the
    # provider default), so a repo re-adopted after a failed apply would otherwise plan a destroy.
    ignore_changes = [auto_init]
  }
}
