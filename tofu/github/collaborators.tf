# The operator as a DIRECT collaborator on every repo this root manages (operator, 2026-12-25).
#
# Why, for someone who already owns the org: the agent loop hands a worker only comments whose
# `author_association` is OWNER, MEMBER or COLLABORATOR (agents/agent-session.sh `comment-trust`,
# TRUST_DEF in agents/coordinator-scan.sh). The operator's org membership is private, so a token that
# cannot see it reads their comments as CONTRIBUTOR and withholds them. A direct row is visible to it.
#
# github_repository_collaborator adds one row and leaves every other collaborator alone (the plural
# github_repository_collaborators is authoritative and would remove them).
#
# ⚠ The provider's read lists collaborators of EVERY affiliation, and an org owner is always in that
# list, as admin. So: any permission but "admin" would plan a replacement forever; a direct row removed
# by hand shows NO drift here; and an import "succeeds" on a repo that has no row, which then never gets
# one. Check with: gh api 'repos/<org>/<repo>/collaborators?affiliation=direct'
locals {
  # The managed repos, parsed out of this root's own files (the same parse as
  # tofu/forgejo/mirror-targets.tf), so a repo scaffolded by scripts/new-agent-repo.sh needs no second
  # edit. Not a list of github_repository references: those would pull every repo into a -target run.
  github_repo_tf     = join("\n", [for f in sort(fileset(path.module, "*.tf")) : file("${path.module}/${f}")])
  github_repo_blocks = length(regexall("(?m)^resource\\s+\"github_repository\"", local.github_repo_tf))
  managed_repos      = toset([for m in regexall("(?m)^resource\\s+\"github_repository\"\\s+\"[^\"]+\"\\s*\\{\\s*name\\s*=\\s*\"([^\"]+)\"", local.github_repo_tf) : m[0]])
}

# homelab has the row already (GitHub keeps a transferred repo's old owner as a collaborator). The only
# repo to import: see the warning above.
import {
  to = github_repository_collaborator.operator["homelab"]
  id = "homelab:${var.operator_login}"
}

resource "github_repository_collaborator" "operator" {
  for_each = local.managed_repos

  repository = each.key
  username   = var.operator_login
  permission = "admin" # what an org owner has anyway: this grants nothing new

  lifecycle {
    precondition {
      condition     = length(local.managed_repos) == local.github_repo_blocks
      error_message = "collaborators.tf parsed ${length(local.managed_repos)} repo names out of ${local.github_repo_blocks} github_repository blocks: the block shape changed, fix the regex (and its twin in tofu/forgejo/mirror-targets.tf)."
    }
  }
}
