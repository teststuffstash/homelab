# The repos that live ONLY on Forgejo — the git-held list of them. Every one is private with Actions
# on (Tier-B CI, docs/ci.md); per-repo values were captured from the live API on 2026-12-11, and the
# shared settings below are the Forgejo defaults every one of them carries. A repo whose `adopt` is
# true already existed and is ADOPTED by the import block below; a new repo is a new map entry with
# adopt = false (or omitted) and is created on the next apply.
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
  forgejo_repos = {
    "rasmus/bookmarks"         = { description = "GitSyncMarks", default_branch = "main", adopt = true }
    "rasmus/bookmarks-pages"   = { description = "Extracted markdown of the pages the bookmarks repo points at — written by the bookmarks repo push workflow", default_branch = "main", adopt = true }
    "rasmus/car-fleet"         = { description = "", default_branch = "master", adopt = true }
    "rasmus/games"             = { description = "Browser games — spec-kit + playtest harness; served at games.homelab.teststuff.net", default_branch = "main", adopt = true }
    "rasmus/kindergarten"      = { description = "", default_branch = "main", adopt = true }
    "rasmus/life"              = { description = "", default_branch = "master", adopt = true }
    "rasmus/presentations"     = { description = "", default_branch = "main", adopt = true }
    "rasmus/school"            = { description = "", default_branch = "main", adopt = true }
    "teststuff/hardware"       = { description = "Fleet hardware: inventory, market watch, purchases, plans — the supply side of the homelab requirement registers.", default_branch = "main", adopt = true }
    "teststuff/teststuff"      = { description = "TESTSTUFF OÜ (reg. 17393222)", default_branch = "main", adopt = true }
    "idp/idp-bootstrap"        = { description = "IdP planning repo (launching pad): architecture, topology, spec drafts", default_branch = "master", adopt = true }
    "teststuff/teststuff-site" = { description = "TESTSTUFF OÜ consulting site — built and rolled by its Forgejo CI (argocd/resources/teststuff-site/)", default_branch = "main" }
  }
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
