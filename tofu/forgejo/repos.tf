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
}

import {
  for_each = { for k, r in local.forgejo_repos : k => r if try(r.adopt, false) }
  to       = forgejo_repository.repo[each.key]
  id       = each.key
}

resource "forgejo_repository" "repo" {
  for_each = local.forgejo_repos

  # owner via the org data sources where one exists, so a vanished org fails the plan by name.
  owner          = lookup({ teststuff = data.forgejo_organization.teststuff.name, idp = data.forgejo_organization.idp.name }, split("/", each.key)[0], split("/", each.key)[0])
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
