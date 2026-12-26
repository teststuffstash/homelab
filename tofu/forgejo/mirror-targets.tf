# One EMPTY private repo per GitHub repo of the teststuffstash org, same repo name, in the Forgejo org
# `teststuffstash-mirror` — the targets a push-based sync job writes GitHub content into (ADR-173; the job lives in
# argocd/resources/github-mirror/). Plain repos, NOT Forgejo pull-mirrors: Forgejo 15 has no API to
# change a pull-mirror's stored source credential, so a native mirror of a private repo would carry
# an unrotatable token.
#
# THE LIST COMES FROM GIT, not a second hand-kept copy:
#   - every github_repository tofu/github declares (repos.tf, security.tf's `.github`) is parsed out
#     of that root's *.tf files (a repo scaffolded by scripts/new-agent-repo.sh lands here with no
#     extra step; the org resource's precondition fails the plan if the parse ever misses a block);
#   - plus the org repos tofu/github does NOT manage: a private list (private.tf). A repo created on
#     GitHub outside tofu/github gets its line there.
# Why not the github root's remote-state output: that root is applied only by the operator, out of
# the jail, so an output added there is absent from its state until their next apply — and it would
# cover only the 14 declared repos either way.
locals {
  github_repos_tf       = join("\n", [for f in sort(fileset("${path.module}/../github", "*.tf")) : file("${path.module}/../github/${f}")])
  github_repo_blocks    = length(regexall("(?m)^resource\\s+\"github_repository\"", local.github_repos_tf))
  github_declared_repos = [for m in regexall("(?m)^resource\\s+\"github_repository\"\\s+\"[^\"]+\"\\s*\\{\\s*name\\s*=\\s*\"([^\"]+)\"", local.github_repos_tf) : m[0]]

  # Two more lists come from the private file (private.tf):
  #   - github_undeclared_repos: org repos that exist on GitHub but are not declared in tofu/github;
  #   - retired_mirror_copies: copies whose GitHub repo is gone. They stay as archives — still a
  #     target here (so nothing is destroyed), marked archived, and no longer expected on GitHub.
  mirror_targets = toset(concat(local.github_declared_repos, local.github_undeclared_repos, local.retired_mirror_copies))

  # Default branch of a copy — normally NOT set here. The sync job gives a new (empty) target
  # GitHub's default branch by pushing that branch first, and the provider leaves an unset
  # default_branch alone (computed: a plan after any sync stays empty). An entry here is the REPAIR
  # for a copy whose default branch differs from GitHub's — the GithubMirrorDefaultBranchMismatch
  # alert names the repo and the branch; the sync job's bot has write, not admin, and never changes
  # the setting itself. The branch must already exist on the copy (it does once a sync ran).
  #   homelab: the first sync pushed every branch at once and Forgejo took the first one it saw,
  #   a stale agent/* branch (2026-12-11).
  # An entry for a repo whose name is not public goes into the private file instead.
  mirror_default_branch = merge(local.private_mirror_default_branch, {
    homelab = "master"
  })
}

resource "forgejo_repository" "mirror_target" {
  for_each = local.mirror_targets

  owner       = forgejo_organization.mirror.name
  name        = each.key
  description = "Push-synced copy of github.com/teststuffstash/${each.key} — do not edit here"
  website     = "https://github.com/teststuffstash/${each.key}"
  private     = true

  default_branch = lookup(local.mirror_default_branch, each.key, null)
  # A retired copy (its GitHub repo is gone) is kept as an archive: read-only on Forgejo.
  archived = contains(local.retired_mirror_copies, each.key)

  # Actions OFF: Forgejo Actions also reads .github/workflows/ (docs/ci.md, Tier B) — an enabled copy
  # would queue every GitHub workflow as a perpetually-waiting run. Everything but the code is off:
  # the copy is a read-only fallback, not a second place to work.
  has_actions       = false
  has_issues        = false
  has_wiki          = false
  has_pull_requests = false
  has_projects      = false
  has_releases      = false
  has_packages      = false

  # EMPTY: the provider defaults to auto_init = true (an initial commit), which the first sync push
  # would collide with.
  auto_init = false

  archive_on_destroy = true
}
