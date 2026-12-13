# The push identity of the GitHub → Forgejo copy job (argocd/resources/github-mirror/,
# docs/runbook.md §GitHub → Forgejo mirror): a restricted, non-admin bot user whose ONE membership is
# a write team over org teststuffstash-mirror, code unit only, no repo creation. Its token is NOT here —
# `devbox run forgejo-tofu rotate-mirror-token` mints it (scope write:repository) straight into
# Infisical GITHUB_MIRROR_FORGEJO_TOKEN, so the value never enters tofu state.
#
# The user resource needs an instance admin (the `forgejo.admin` alias, providers.tf). The provider
# requires a password: a random one nobody holds, kept only in this root's ENCRYPTED state (the bot
# authenticates by token; the password is never read). Rotating it = `-replace` the random_password.

resource "random_password" "github_mirror" {
  length  = 40
  special = false
}

resource "forgejo_user" "github_mirror" {
  provider = forgejo.admin

  login                     = "github-mirror"
  email                     = "github-mirror@noreply.forgejo.teststuff.net"
  full_name                 = "GitHub → Forgejo copy job"
  description               = "Bot: pushes github.com/teststuffstash into org teststuffstash-mirror (argocd/resources/github-mirror/)"
  password                  = random_password.github_mirror.result
  must_change_password      = false
  send_notify               = false
  admin                     = false
  restricted                = true
  active                    = true
  prohibit_login            = false # token auth counts as a login; prohibiting it disables the token
  visibility                = "private"
  allow_create_organization = false
  allow_git_hook            = false
  allow_import_local        = false
  max_repo_creation         = 0
  deactivate_on_destroy     = true # a destroy deactivates the bot instead of deleting it
}

# Re-adopted after the org rename (2026-12-11): the provider stores the org NAME on a team and calls
# a change of it a replacement, so the team was dropped from state and imported under the new name —
# same team id, membership untouched (forgejo_team_member has no import).
import {
  to = forgejo_team.github_mirror
  id = "teststuffstash-mirror/github-mirror"
}

resource "forgejo_team" "github_mirror" {
  organization              = forgejo_organization.mirror.name
  name                      = "github-mirror"
  description               = "The copy job's push access: write on code, every repo, nothing else"
  permission                = "write"
  includes_all_repositories = true
  can_create_org_repo       = false
  units_map                 = { "repo.code" = "write" }
}

resource "forgejo_team_member" "github_mirror" {
  team_id = forgejo_team.github_mirror.id
  user    = forgejo_user.github_mirror.login
}
