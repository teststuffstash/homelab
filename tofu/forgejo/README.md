# tofu/forgejo — Forgejo orgs and repos as code

Separate OpenTofu root (own encrypted remote state in Garage, `backend.tf`,
[`docs/tofu-state.md`](../../docs/tofu-state.md)) that holds **the list of repos on the homelab
Forgejo** (`https://forgejo.teststuff.net`, installed by the main root's `tofu/forgejo.tf`). The
GitHub twin is [`tofu/github/`](../github/README.md); the decision is ADR-173 in
[`docs/adr.md`](../../docs/adr.md).

## Run it — from the jail

```bash
devbox run forgejo-tofu plan             # read the WHOLE plan
devbox run forgejo-tofu apply            # or: plan -out=<file>, then apply <file>
```

`scripts/forgejo-tf.sh` does the rest: a currency guard (refuses while `origin/master` has commits
under `tofu/forgejo` or `tofu/github` that this checkout lacks), the Garage state env, and
the credential. The credential is the owner identity `rasmus`, with no stored API token: each run
mints a token scoped to `write:organization write:repository read:user` under basic auth from the
wallet's `forgejo-rasmus-password`, and revokes it on exit; a killed run's leftover `forgejo-tf-*`
token is revoked by a later run once it is four hours old — a younger one may be a live run and is
left alone (the shared library
[`scripts/forgejo-run-token.sh`](../../scripts/forgejo-run-token.sh),
[`docs/secrets.md`](../../docs/secrets.md) §Forgejo access). One writer at a time (`use_lockfile = false`, the Garage locking ruling).

A second identity serves only the `forgejo.admin` provider alias (`users.tf`, `repos.tf`'s
`user_repo`, and the SSH key in `keys.tf`, which the provider registers through the admin API — creating a user
needs an instance admin, and `rasmus` is not one): the chart admin `forgejo_admin`, whose password
the script reads from the k8s Secret `forgejo/forgejo-admin-creds` (the main root's
`random_password`, `tofu/forgejo.tf`) with the jail kubeconfig. Same per-run token pattern, scopes
`write:admin read:organization write:repository read:user`; the middle two are for `user_repo` (the
provider takes a 403 on `GET /orgs/<owner>` for an org, then reads and edits the repo). It reaches tofu as the **ephemeral** variable `forgejo_admin_token`, so it
is in neither a saved plan nor the state.

## What it manages

| File | What | How it got here |
|---|---|---|
| `repos.tf` | the repos that live **only on Forgejo** — one entry each in the private list (below); the one entry declared in the file is `teststuff/homelab-private`, the repo that holds that list | eleven ADOPTED by `import` blocks on 2026-12-11 (zero changes); the later ones created here |
| `mirror-targets.tf` | org `teststuffstash-mirror`'s copy targets, one per GitHub `teststuffstash` repo, same names, created EMPTY; plus the retired copies (GitHub repo gone), kept and archived | created here; the push sync job (`argocd/resources/github-mirror/`) writes GitHub content into them |
| `private.tf` | reads the private list `.private/repos.yaml` | fetched per run by `scripts/forgejo-tf.sh` |
| `users.tf` | the copy job's push identity: restricted non-admin user `github-mirror`, team `github-mirror` in `teststuffstash-mirror` (write, all repos, unit `repo.code` only, no repo creation) with that user its only member | created 2026-12-11 |
| `keys.tf` | the operator identity's public keys on user `rasmus`: SSH key `jail-rasmus` (git over SSH) and the GPG key commits to Forgejo remotes are signed with. Public halves in `keys/`; private halves are the wallet's `forgejo-keys` attachments | registered by hand in 2026-06 and 2026-10; the provider cannot import a key, so both were deleted and re-created here on 2026-12-11. Rotation: §The operator's keys |
| `jails.tf` | the bot users for everything that is not the operator: `jail-<scope>` per scoped jail and one per service (`gitsyncmarks`), each a restricted non-admin user that can create nothing, with a collaborator row (read or write, never admin) per repo it may reach. Which bot reaches which repo: `jail_access` and `bot_access` in the private list | created 2026-12-11 (ADR-174) |
| `orgs.tf` | org `teststuffstash-mirror` (created 2026-12-11 as `teststuffstash`, renamed in place the same day; managed); `teststuff` and `idp` READ as data sources | the provider (svalabs/forgejo 1.7.0) cannot import an organization, so the two live orgs stay as they are |

**The private list.** This repo is public, so the repo names that describe the household rather
than the platform are not in it: the Forgejo-only repos, the GitHub org repos `tofu/github` does
not declare, the retired copies, and default-branch repairs for any of those. They live in the
private Forgejo repo `teststuff/homelab-private`, file `forgejo/repos.yaml` (schema in that repo's
README; checkout `/workspace/homelab-private`). `scripts/forgejo-tf.sh` fetches the file from that
repo's default branch on every run with the owner run token and refuses to run tofu without it; an
empty or incomplete file fails the plan (`private.tf`, the preconditions in `orgs.tf`). To change
the list: edit it there, push, then `devbox run forgejo-tofu plan` and `apply` here. To read the
plan before pushing: `FORGEJO_PRIVATE_REPOS_FILE=/workspace/homelab-private/forgejo/repos.yaml
devbox run forgejo-tofu plan`.

`teststuff/homelab-private` holds private DATA that homelab code reads (later also, for example,
family devices' MAC addresses and guest-network data). Business documents and designs stay in
`teststuff/teststuff`; secrets stay in the wallet and Infisical ([`docs/secrets.md`](../../docs/secrets.md)).

**Add a Forgejo-only repo:** a new entry under `forgejo_repos` in the private list (no `adopt`),
push, plan, apply. It is created EMPTY (`auto_init = false`) and ready for a push. A new repo owned
by a user (not an org) is the `user_repo` block, created through the admin API: the provider takes
that path for every named user, the token's own included.

**The mirror-target list derives from git.** Every `github_repository` that `tofu/github` declares
(its `repos.tf`, plus `.github` in `security.tf`) is parsed out of that root's `*.tf`, so a repo
scaffolded by `scripts/new-agent-repo.sh` gets its Forgejo target on the next `forgejo-tofu apply`
with no extra edit. A precondition fails the plan if the parse ever finds fewer names than blocks.
The org repos that `tofu/github` does not declare are `github_undeclared_repos` in the private
list; a repo created on GitHub outside `tofu/github` gets a line there. A repo deleted from GitHub
moves to `retired_mirror_copies` in the same list: its copy stays, archived, and the sync job
reports it as a target without a GitHub repo (a log NOTE, no alert).

Mirror targets are private, Actions OFF (Forgejo Actions also reads `.github/workflows/`,
[`docs/ci.md`](../../docs/ci.md) Tier B), issues/PRs/wiki/packages off. They are plain repos, not
Forgejo pull-mirrors (ADR-173).

A copy's default branch is normally not set here: the sync job pushes GitHub's default branch first
into an empty target, and an unset `default_branch` is left alone by the provider (a plan after a
sync is empty). `mirror_default_branch` in `mirror-targets.tf` is the repair for a copy that
differs (alert `GithubMirrorDefaultBranchMismatch`,
[runbook](../../docs/runbook.md#github--forgejo-mirror)).

## The copy job's push token (not in tofu)

```bash
devbox run forgejo-tofu rotate-mirror-token   # mint → prove → Infisical → revoke the older ones
```

The `github-mirror` user's token (scope `write:repository` only) is minted by
`scripts/forgejo-tf.sh rotate-mirror-token`, not by a `forgejo_personal_access_token` resource, so
its value never sits in tofu state. The script mints it as the admin with `Sudo: github-mirror`,
checks that it lists the `teststuffstash-mirror` repos (200) and is refused a repo create (403), writes it to
Infisical `GITHUB_MIRROR_FORGEJO_TOKEN` (`scripts/infisical-secret.sh`, read back), forces a resync of
the ExternalSecret (`argocd/resources/github-mirror/externalsecret.yaml`, refresh 1 h) and waits up to
5 min until the Secret `github-mirror/github-mirror-forgejo` carries it, and only then revokes the
user's older `github-mirror-push-*` tokens — never the one the cluster still holds, so a CronJob run
during a rotation never meets a revoked token. Re-running it rotates the token. The user's password is a `random_password` nobody holds,
kept only in the encrypted state; the bot never uses it.

## The operator's keys

`keys.tf` declares them; every attribute forces replacement, and a replacement is destroy first,
create second. So **never rotate by editing a key file in place** — a failed create would leave
the account without the key. Rotate in two applies:

1. Add the new public file and a SECOND resource beside the old one (the SSH key with a new
   `title`), apply, and check `ssh -T git@forgejo.teststuff.net` with the new key. A run that
   creates or deletes the GPG key needs `FORGEJO_TF_WRITE_USER=1 devbox run forgejo-tofu apply`:
   the owner run token carries `read:user` otherwise.
2. Put the new private half into the wallet (`forgejo-keys`), run `scripts/wallet-files.sh`, then
   remove the old resource and file and apply again.

The same SSH key is used in two more places, which change in the same rotation: the management
box's operator login ([`docs/management-box.md`](../../docs/management-box.md),
`mgmt/nixos/hosts/mgmt/keys/operator.pub`) and the ci-runner VMs' authorized key
(`ci_runner_ssh_authorized_key` in `tofu/ci-runner.tf`).

**A key removed outside tofu** (deleted in the web UI) makes every plan of this root fail with
"Unable to read … not found": the provider does not drop a vanished key from state. Fix:
`devbox run forgejo-tofu state rm forgejo_ssh_key.rasmus` (or `forgejo_gpg_key.rasmus`), then plan
and apply — the key is created again.

**A checkout without `keys.tf` plans both keys as "to destroy"** (a branch cut before it, a
revert). Read the plan: a destroy of `forgejo_ssh_key` or `forgejo_gpg_key` is never a side effect
of another change.

## The bots' tokens (not in tofu)

No bot token is a tofu resource: a value would sit in state. The boundary rule and the table of
identities are in [`docs/secrets.md`](../../docs/secrets.md) §Forgejo access.

**A scoped jail** gets its token from its launcher, at launch — nothing is stored:

```bash
sh scripts/forgejo-jail-token.sh mint <scope> [--label <name>]   # stdout, one line: <token-id> <token>
sh scripts/forgejo-jail-token.sh revoke <scope> <token-id>       # when the jail exits
sh scripts/forgejo-jail-token.sh list <scope>                    # ids and names, never a value
sh scripts/forgejo-jail-token.sh sweep <scope> [--all]           # leftovers older than 72 h (--all: every one)
sh scripts/forgejo-jail-token.sh sweep-all                       # the aged sweep over every jail bot
```

Every `devbox run forgejo-tofu plan|apply` runs `sweep-all` first, so a token whose jail died
without its launcher's trap is revoked within 72 hours plus the time to the next run.

(`devbox run -q forgejo-jail-token -- …` where curl, jq or kubectl are not on the PATH.) The script
acts only for a user `jail-<scope>` that is restricted and not an admin, as the chart admin with
`Sudo:`; the token carries `write:repository read:user`. **Add a scoped jail:** an entry under
`jail_access` in the private list, push, `devbox run forgejo-tofu plan` and `apply` — then the
launcher can mint for it. Removing the entry deactivates the bot (`deactivate_on_destroy`) and drops
its grants; its tokens stop working with it. Stop the jail and `sweep <scope> --all` BEFORE removing
an entry (the script refuses an inactive bot), and expect re-adding the same scope to need the old
user reactivated or deleted by hand first — the create meets an existing login. An emptied
`jail_access` plans every jail bot for deactivation: read the plan.

**The bookmark extension** holds a token of the bot `gitsyncmarks`:

```bash
devbox run forgejo-tofu rotate-gitsyncmarks-token                  # mint → prove → wallet entry forgejo-gitsyncmarks-token
devbox run forgejo-tofu rotate-gitsyncmarks-token --revoke-older   # after the extension has the new one
```

The first form leaves the bot's older tokens valid, because the extension still holds one; paste
the wallet's value into the extension on every device, then run the second form.

`devbox run forgejo-tofu revoke-owner-token <name>` retires one named token of the owner identity —
for a hand-made token whose consumer has moved to a bot.

## Safety

- Both repo blocks carry `prevent_destroy`: dropping an entry fails the plan. A user-owned repo
  created here lives at `forgejo_repository.user_repo["<owner>/<repo>"]`, every other one at
  `forgejo_repository.repo["<owner>/<repo>"]`. Retire a repo with
  `devbox run forgejo-tofu state rm '<that address>'` in the same change that drops its entry, then
  archive or delete it on Forgejo by hand.
- Every repo CREATED here has `archive_on_destroy = true` (a destroy archives). The eleven adopted
  repos still hold the import value `false`: flipping it changes only tofu state, but it plans as an
  in-place update of each live repo, which the adoption apply was not cleared to carry.
  `prevent_destroy` covers them meanwhile.
- Mirror targets have `archive_on_destroy = true` and no `prevent_destroy`: a repo leaving GitHub
  archives its copy instead of blocking every plan.

## Not managed here

- **Actions secrets.** Their one home is a table of copies, not this root (provider 1.7.0 could keep
  a value out of state with its write-only `data_wo`, so state is no longer the reason). Copies of cluster-minted credentials are rows in
  [`scripts/github-secrets-sync.sh`](../../scripts/github-secrets-sync.sh) (`forgejo:<owner>/<repo>`,
  `devbox run github-secrets-sync -- --forge forgejo`); a ServiceAccount `ROLLOUT_TOKEN` is minted by
  hand as its rollout manifest says (e.g. `argocd/resources/teststuff-site/teststuff-site-rollout.yaml`).
- Org settings of `teststuff` and `idp` (no provider import; see above), and the account `rasmus`
  itself (its password is the wallet's `forgejo-rasmus-password`).
