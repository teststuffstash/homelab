# Forgejo organizations. `teststuffstash-mirror` is CREATED and fully managed here, as the home of the
# GitHub mirror targets (mirror-targets.tf). The two live orgs that own Forgejo-only repos —
# `teststuff` and `idp` — are READ, not managed: svalabs/forgejo 1.7.0 does not implement import for
# forgejo_organization ("Resource Import Not Implemented", 2026-12-11), and creating them over the
# live ones is not an option. Their settings stay as live until the provider can adopt them; the
# data sources at least fail the plan if either org disappears.
# `sleep-lab` is deliberately NOT referenced: it holds only the two frozen pull-mirrors that the push
# targets replace — retired by hand once those sync (README.md).
# The provider has no delete protection for an org; the API refuses to delete an org that still owns
# repos, and every repo here archives on destroy.

data "forgejo_organization" "teststuff" {
  name = "teststuff"
}

data "forgejo_organization" "idp" {
  name = "idp"
}

# Renamed in place 2026-12-11 (was `teststuffstash`, operator ruling: the copies' org name must not
# be the GitHub org's) — POST /orgs/{org}/rename while the 20 targets were empty; Forgejo keeps a
# redirect from the old name.
moved {
  from = forgejo_organization.teststuffstash
  to   = forgejo_organization.mirror
}

resource "forgejo_organization" "mirror" {
  name                          = "teststuffstash-mirror"
  full_name                     = "teststuffstash (GitHub copies)"
  description                   = "Push-synced copies of the GitHub teststuffstash org — the GitHub-outage fallback. Written by the sync job only; never edit here."
  website                       = "https://github.com/teststuffstash"
  location                      = ""
  visibility                    = "private"
  repo_admin_change_team_access = false

  lifecycle {
    # The mirror-target list parses tofu/github/*.tf (mirror-targets.tf). If that file's block
    # shape ever changes so the regex misses a repo, fail the plan rather than silently dropping it.
    precondition {
      condition     = length(local.github_declared_repos) == local.github_repo_blocks
      error_message = "mirror-targets.tf parsed ${length(local.github_declared_repos)} repo names out of ${local.github_repo_blocks} github_repository blocks in tofu/github/*.tf — the block shape changed; fix the regex."
    }
    # The private list (private.tf) must never read as empty: that would plan every Forgejo-only
    # repo for removal.
    precondition {
      condition     = length(local.private_forgejo_repos) > 0
      error_message = "The private repo list (.private/repos.yaml, fetched from teststuff/homelab-private) has no forgejo_repos entries — refusing to plan against an empty list."
    }
    precondition {
      condition     = length(setintersection(local.retired_mirror_copies, concat(local.github_declared_repos, local.github_undeclared_repos))) == 0
      error_message = "A repo is listed both as a retired copy and as a live GitHub repo (retired_mirror_copies vs tofu/github or github_undeclared_repos)."
    }
  }
}
