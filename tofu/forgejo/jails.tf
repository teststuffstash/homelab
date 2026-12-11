# Bot users for everything that is not the operator: one per SCOPED JAIL (`jail-<scope>`) and one
# per service that writes to Forgejo (`gitsyncmarks`, the bookmark extension). The boundary rule
# (docs/secrets.md §Forgejo access, ADR-174): a scoped jail's Forgejo credential reaches only its
# declared repos; only the mono jail holds the operator identity.
#
# WHICH bot reaches WHICH repo is private data: `jail_access` and `bot_access` in the private list
# (private.tf) — <scope or login> => { "<owner>/<repo>" => "read" | "write" }. This file holds the
# shape only.
#
# What a bot is: a restricted, non-admin user that may create no repo and no organization.
# Restricted = it sees only what it is a collaborator on. Two things a grant reaches beyond the
# repo's code, both stated in docs/secrets.md §Forgejo access: `write` can push a workflow, and a
# workflow reads the repo's Actions secrets; and a bot can FORK a repo it reads (the fork is its
# own) until the instance sets ALLOW_FORK_WITHOUT_MAXIMUM_LIMIT = false. Its only grants are the forgejo_collaborator rows
# below (the provider has no team↔repo resource, and half the repos are user-owned, where teams do
# not exist). `admin` is not a permission a row may carry.
#
# Tokens are NOT here (a value would sit in state):
#   - jail-<scope>: minted at jail launch by scripts/forgejo-jail-token.sh, revoked when the jail
#     exits — nothing is stored anywhere.
#   - gitsyncmarks: `devbox run forgejo-tofu rotate-gitsyncmarks-token` → the wallet.
# Passwords: random, held by nobody, only in this root's encrypted state (the users.tf pattern).
# Commits a bot pushes are unsigned (ADR-174).

locals {
  # login => { "<owner>/<repo>" => permission }
  bot_access = merge(
    { for scope, repos in local.private_jail_access : "jail-${scope}" => repos },
    local.private_bot_access,
  )

  # one row per (bot, repo)
  bot_grants = merge([
    for login, repos in local.bot_access : {
      for repo, permission in repos : "${login}:${repo}" => { login = login, repo = repo, permission = permission }
    }
  ]...)
}

resource "random_password" "bot" {
  for_each = local.bot_access

  length  = 40
  special = false
}

resource "forgejo_user" "bot" {
  for_each = local.bot_access
  provider = forgejo.admin

  login                     = each.key
  email                     = "${each.key}@noreply.forgejo.teststuff.net"
  full_name                 = startswith(each.key, "jail-") ? "Scoped jail: ${trimprefix(each.key, "jail-")}" : "Service bot: ${each.key}"
  description               = "Bot (tofu/forgejo jails.tf): reaches only the repos it is a collaborator on"
  password                  = random_password.bot[each.key].result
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

  lifecycle {
    # The names reach URLs, headers and shell in scripts/forgejo-jail-token.sh — and a login that
    # collides with a human or platform identity must never be created from the private list.
    precondition {
      condition     = can(regex("^[a-z0-9][a-z0-9-]{0,38}$", each.key)) && !contains(["rasmus", "forgejo-admin", "forgejo_admin", "github-mirror"], each.key)
      error_message = "Bot login ${each.key}: lowercase letters, digits and '-' only (max 39), and never an existing identity's name."
    }
    precondition {
      condition     = alltrue([for login in keys(local.private_bot_access) : !startswith(login, "jail-")])
      error_message = "bot_access must not define a login starting with 'jail-' — those come from jail_access only (a bot_access entry would silently replace the jail's grants)."
    }
    precondition {
      condition     = alltrue([for repo, permission in each.value : contains(["read", "write"], permission)])
      error_message = "Bot ${each.key}: a grant is 'read' or 'write' — never 'admin'."
    }
    precondition {
      condition     = alltrue([for repo, permission in each.value : contains(keys(local.forgejo_repos), repo)])
      error_message = "Bot ${each.key}: every repo it reaches must be an entry of forgejo_repos (a Forgejo-only repo this root declares) — never a mirror copy."
    }
    # The repo that holds this very map (and every private name) is never a bot's: write on it
    # would let a jail grant itself anything on the operator's next apply.
    precondition {
      condition     = alltrue([for repo, permission in each.value : !contains(keys(local.forgejo_repos_bootstrap), repo)])
      error_message = "Bot ${each.key}: no grant on ${join(", ", keys(local.forgejo_repos_bootstrap))} — the private list is the operator's only."
    }
  }
}

# The grant itself, written as the repo's owner (default provider). The repo id comes from the
# repo resource, so a grant on a repo this root does not declare fails the plan.
resource "forgejo_collaborator" "bot" {
  for_each = local.bot_grants

  repository_id = forgejo_repository.repo[each.value.repo].id
  user          = forgejo_user.bot[each.value.login].login
  permission    = each.value.permission
}
