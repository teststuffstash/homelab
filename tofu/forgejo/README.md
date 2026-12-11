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
the credential. The credential is the owner identity `rasmus`, but not the wallet's
`forgejo-api-token`: that token has no organization scope. Each run mints a token scoped to
`write:organization write:repository read:user` under basic auth from the wallet's
`forgejo-rasmus-password`, and revokes it on exit; a killed run's leftover `forgejo-tf-*` token is
swept by the next run. One writer at a time (`use_lockfile = false`, the Garage locking ruling).

A second identity serves only the `forgejo.admin` provider alias (`users.tf` — creating a user
needs an instance admin, and `rasmus` is not one): the chart admin `forgejo_admin`, whose password
the script reads from the k8s Secret `forgejo/forgejo-admin-creds` (the main root's
`random_password`, `tofu/forgejo.tf`) with the jail kubeconfig. Same per-run token pattern, scopes
`write:admin read:user`. It reaches tofu as the **ephemeral** variable `forgejo_admin_token`, so it
is in neither a saved plan nor the state.

## What it manages

| File | What | How it got here |
|---|---|---|
| `repos.tf` | the repos that live **only on Forgejo** (`rasmus/*`, `teststuff/*`, `idp/idp-bootstrap`) — one map entry each | eleven ADOPTED by `import` blocks on 2026-12-11 (zero changes); `teststuff/teststuff-site` created here |
| `mirror-targets.tf` | org `teststuffstash-mirror`'s 20 EMPTY repos, one per GitHub `teststuffstash` repo, same names | created here; the push sync job (`argocd/resources/github-mirror/`) writes GitHub content into them |
| `users.tf` | the copy job's push identity: restricted non-admin user `github-mirror`, team `github-mirror` in `teststuffstash-mirror` (write, all repos, unit `repo.code` only, no repo creation) with that user its only member | created 2026-12-11 |
| `orgs.tf` | org `teststuffstash-mirror` (created 2026-12-11 as `teststuffstash`, renamed in place the same day; managed); `teststuff` and `idp` READ as data sources | the provider (svalabs/forgejo 1.7.0) cannot import an organization, so the two live orgs stay as they are |

**Add a Forgejo-only repo:** a new entry in `local.forgejo_repos` (no `adopt`), plan, apply. It is
created EMPTY (`auto_init = false`) and ready for a push.

**The mirror-target list derives from git.** Every `github_repository` that `tofu/github` declares
(its `repos.tf`, plus `.github` in `security.tf`) is parsed out of that root's `*.tf`, so a repo
scaffolded by `scripts/new-agent-repo.sh` gets its Forgejo target on the next `forgejo-tofu apply`
with no extra edit. A precondition fails the plan if the parse ever finds fewer names than blocks.
The org repos that `tofu/github` does not declare (`claude-jail`, `idp-login`, `xrdsst` and the
three archived ones) are listed in `mirror-targets.tf`. A repo created on GitHub outside
`tofu/github` gets a line there.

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

## Safety

- `forgejo_repository.repo` carries `prevent_destroy`: dropping an entry fails the plan. Retire a
  repo with `devbox run forgejo-tofu state rm 'forgejo_repository.repo["<owner>/<repo>"]'` in the
  same change that drops its entry, then archive or delete it on Forgejo by hand.
- Every repo CREATED here has `archive_on_destroy = true` (a destroy archives). The eleven adopted
  repos still hold the import value `false`: flipping it changes only tofu state, but it plans as an
  in-place update of each live repo, which the adoption apply was not cleared to carry.
  `prevent_destroy` covers them meanwhile.
- Mirror targets have `archive_on_destroy = true` and no `prevent_destroy`: a repo leaving GitHub
  archives its copy instead of blocking every plan.

## Not managed here

- **Actions secrets.** Values would sit in state. Copies of cluster-minted credentials are rows in
  [`scripts/github-secrets-sync.sh`](../../scripts/github-secrets-sync.sh) (`forgejo:<owner>/<repo>`,
  `devbox run github-secrets-sync -- --forge forgejo`); a ServiceAccount `ROLLOUT_TOKEN` is minted by
  hand as its rollout manifest says (e.g. `argocd/resources/teststuff-site/teststuff-site-rollout.yaml`).
- **The two broken `sleep-lab/{sleep-tracking,snore-recorder}` pull-mirrors** (frozen since 2026-07).
  Not imported, not deleted: they are retired by hand, together with the `sleep-lab` org, once
  `teststuffstash-mirror/sleep-tracking` and `teststuffstash-mirror/snore-recorder` receive their first sync.
- Org settings of `teststuff` and `idp` (no provider import; see above), users, teams, SSH keys.
