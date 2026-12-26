# The PRIVATE part of this root's input: the repo names (and descriptions) that are not published in
# this public repo. They live in the private Forgejo repo `teststuff/homelab-private`, file
# `forgejo/repos.yaml` (its README has the schema). scripts/forgejo-tf.sh fetches the file from that
# repo's default branch on every run — or copies FORGEJO_PRIVATE_REPOS_FILE, a local path, to plan
# an edit before it is pushed — into .private/repos.yaml (gitignored, removed when the run ends).
#
# FAILS LOUDLY, never an empty list: no file → file() errors; a missing key → the attribute access
# below errors; an empty Forgejo-only list → the precondition on forgejo_organization.mirror
# (orgs.tf) fails the plan. An empty list would otherwise read as "destroy everything".
locals {
  private = yamldecode(file("${path.module}/.private/repos.yaml"))

  # Forgejo-only repos: "<owner>/<repo>" => { description, default_branch, adopt? } (repos.tf)
  private_forgejo_repos = local.private.forgejo_repos
  # GitHub org repos that tofu/github does not declare (mirror-targets.tf)
  github_undeclared_repos = tolist(local.private.github_undeclared_repos)
  # Copies whose GitHub repo is gone: kept in teststuffstash-mirror, archived (mirror-targets.tf)
  retired_mirror_copies = tolist(local.private.retired_mirror_copies)
  # Default-branch repairs for copies whose name is not public (mirror-targets.tf)
  private_mirror_default_branch = tomap(local.private.mirror_default_branch)
  # Scoped jails: <scope> => { "<owner>/<repo>" => "read"|"write" } (jails.tf)
  private_jail_access = { for scope, repos in local.private.jail_access : scope => tomap(repos) }
  # Service bots: <login> => { "<owner>/<repo>" => "read"|"write" } (jails.tf)
  private_bot_access = { for login, repos in local.private.bot_access : login => tomap(repos) }
}
