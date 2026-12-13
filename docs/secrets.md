# Secrets — how they're tiered, stored, and delivered

The decision is **ADR-062** (platform; supersedes the original SOPS plan in **ADR-061**). This is
the operational how-to. _(SOPS+age is **not used** anywhere — see "Why no SOPS" below.)_

> **One rule frames everything:** a secret lives at the lowest tier that can actually reach its
> consumer. The cluster can't decrypt the creds that *create* it, and an offline device can't be
> reached by an in-cluster operator — so there are three homes, not one.

## The three tiers

| Tier | What | Home | Reaches its consumer how |
|---|---|---|---|
| **0 — root / bootstrap** | creds that create the cluster or that the secret platform itself needs | **KeePass wallet** (out-of-repo) | a human / `tofu`, never the cluster |
| **1·2 — platform & app** | every in-cluster secret (DB creds, API keys, S3 keys, …) | **Infisical** (self-hosted) | **ESO** → a native `Secret` in the app's namespace |
| **(appliance)** | the offline `snore-recorder` device | **Infisical** (read once at provision) | written as plaintext `mode 600` files onto the device when you flash it |
| **(management box)** | the out-of-cluster R12 applier, ADR-129 | **KeePass wallet** (read once at provision — it must work with the cluster down) | `mgmt/scripts/mgmt-provision-secrets.sh`: `--extra-files` at install, `--push` to rotate; never the flake — [`management-box.md`](management-box.md) §Credentials |

**Tier 0 (KeePass).** `~/.claude/homelab-keepass/{homelab.kdbx,homelab.keyx}` — key-file-only so the
jail reads it unattended; copy both to a laptop to open in KeePassXC. Seed/refresh with
`bash scripts/keepass-init.sh`; load into a tofu session with `source scripts/keepass-env.sh` (exports
the `TF_VAR_*` the main root needs). Holds: Infisical encryption/auth keys + admin creds, the ArgoCD
git PAT, Postgres app passwords, the Grafana/HA creds — and, since 2026-07-12 (FU-001), **every
former `~/.claude/homelab-*` flat-file secret** (OPNsense/Proxmox/Matchbox/Cloudflare/Garage/
Forgejo/AWS/droplet/GitHub-App creds; multi-line key/cert material as entry *attachments*, e.g.
`keepassxc-cli attachment-export … matchbox-grpc client.key <out>` — note `--stdout` mangles binary
attachments like the `.p12`, export to a file). The wallet + Infisical are the **only stores**
(FU-001 complete 2026-07-13); the legacy flat files were parked in `~/.claude/.fu001-retired/` —
don't add new ones.
**This is the only ring you decrypt by hand.**

**Tier 1·2 (Infisical → ESO).** Infisical (`infisical.teststuff.net`, on CloudNativePG, ADR-046) is the
store; **External Secrets Operator** pulls from it via the `infisical` `ClusterSecretStore` and writes a
normal k8s `Secret`. ArgoCD only ever syncs the *`ExternalSecret`* manifest — values never touch git.

**Appliance (offline device).** The bedside Pi (`snore-recorder`) syncs over flaky Wi-Fi and would
sit `NotReady` as a cluster node, so ESO can't serve it. Instead its secrets are **read from Infisical
once at provision time** and written as plaintext `mode 600` files on the SD card
(`/var/lib/snore-secrets/{s3.env,wifi.env}`, via the snore-recorder repo's `devbox run provision-secrets`).
Infisical stays the source of truth; the device just holds a local copy.

**Why no SOPS.** SOPS+age (the ADR-061 plan) was dropped. In-cluster, ArgoCD would need a decrypt
plugin and you lose rotation/audit (Infisical/ESO win). On the offline device, `sops-nix` gave **no real
at-rest protection** — the age private key has to live on the same card as the ciphertext, so a stolen
card yields both; it was pure ceremony for a single hand-provisioned box. Net: KeePass for Tier-0,
Infisical/ESO for the rest, plaintext-from-Infisical for the device.

## Bootstrap order (why it's `tofu`, not ArgoCD)

Anything the secret platform needs can't be delivered by the secret platform. So `tofu` seeds the
irreducible minimum and ArgoCD/Infisical take over:

```
KeePass ──tofu/argocd.tf──► ArgoCD + Infisical bootstrap secrets (encryption/auth keys, DB creds, git PAT)
   │                            └─ chart autoBootstrap → super admin (creds in KeePass), org "homelab"
   ▼                                   └─ emits an instance-admin TOKEN (in-cluster secret; DEAD since chart 1.12 — see below)
tofu/infisical/ (TF provider; per-run super-admin login, scripts/infisical-login.sh) ──► project "homelab" + "eso-reader" UA identity
   ▼                                                        └─ writes infisical-machine-identity → ESO
ESO ClusterSecretStore "infisical" = Ready ──► ExternalSecrets resolve for every app
```

## Day-2: add a secret an app can consume

1. **Put the value in Infisical** (homelab project, `prod` env, `/` path by default):
   ```sh
   devbox run infisical-secret MY_API_KEY=s3cr3t
   printf '%s' "$line" | devbox run infisical-secret CIRCLES_PAGE_HTPASSWD=-   # any value with `$`
   ```
   The script logs in per run as the super admin (wallet `infisical-admin-email`/`-password`) and
   reads every key back before exiting 0. A value containing `$` goes on **stdin** (`KEY=-`) or via
   `bash scripts/infisical-secret.sh KEY='…'`: the `devbox run` task layer re-evaluates its argv,
   so `$…` in a `devbox run infisical-secret KEY=…` argument is expanded before the script sees it.
   The bootstrap instance-admin token is not durable any more: Infisical ≥ chart 1.12 rejects
   exp-less tokens past 2026-05-04 + 90 d and caps every machine-identity token at 90 d
   (`MAX_MACHINE_IDENTITY_TOKEN_AGE`).
2. **Pull it into the app's namespace** with an `ExternalSecret` (copy
   `argocd/resources/extras/demo-externalsecret.yaml`):
   ```yaml
   apiVersion: external-secrets.io/v1
   kind: ExternalSecret
   metadata: { name: my-app, namespace: my-app }
   spec:
     secretStoreRef: { name: infisical, kind: ClusterSecretStore }
     target: { name: my-app }
     data:
       - secretKey: MY_API_KEY
         remoteRef: { key: MY_API_KEY }
   ```
   Commit it (ArgoCD applies it); ESO writes Secret `my-app/my-app`. Outside the platform
   namespaces the key must be on that namespace's allowlist ([§Boundaries](#boundaries)). The `secrets-demo/demo-ping`
   canary proves the whole chain is healthy.

## Useful commands

| Command | Does |
|---|---|
| `bash scripts/keepass-init.sh` | create/seed the Tier-0 wallet (idempotent) |
| `source scripts/keepass-env.sh` | export `TF_VAR_*` from the wallet for `tofu` |
| `devbox run infisical-secret K=V` | set a secret in the homelab project (`INFISICAL_ENV`/`INFISICAL_PATH` to override) |
| `devbox run infisical-harden` | re-assert signups off (idempotent) |
| `bash tofu/infisical/apply.sh apply` | reconcile the Infisical project + ESO identity |

## Minting doctrine — a token's scope is config, not a secret

The three tiers above govern where secret **values** live. Creation is governed separately, and
the rule is CONTEXT.md principle #1 applied to credentials: **a credential's *value* is data
(wallet/Infisical); its *existence and scope* are config, minted as code from a tofu root**
(`tofu/cloudflare-token/`, `tofu/github/`, …) so the credential inventory is recreatable and
`plan`-reviewable like everything else. Dashboards and web UIs are **read-only surfaces**
(ADR-001: "web UIs are for viewing") — an existing dashboard-born token is legacy to retire at
its next review (see the 2026-06 "Read all resources" token below), not a precedent.

Hand-creation is a **closed two-item list**, and nothing else:

1. **The Tier-0 mint-root itself** — the credential that mints credentials (the Cloudflare
   admin token — [`cloudflare.md`](cloudflare.md) §Token matrix — and the KeePass wallet). The root of a trust chain is manual by construction;
   its creation/renewal steps are recorded here and in the mint root's README.
2. **Third-party consoles** we don't operate (registrar NS/DS at zone.ee, …) — principle 1(a)
   governs systems *we* run; where git can't reach, the click is recorded as a numbered manual
   step in the owning doc so recovery (principle 1(b)) survives it.

Scope shape follows the framing rule at the top: **one consumer, one token, at its consumer's
tier** — an in-cluster poller gets its own tiny Infisical-delivered token, never a broad
jail/wallet credential, even when one token *could* technically serve both.

## Forgejo access

Forgejo (`forgejo.teststuff.net`) is a system we run, so §Minting doctrine applies in full: no
credential on it is made in its web UI.

**The boundary rule (ADR-174): a scoped jail's Forgejo credential reaches only its declared repos;
only the mono jail holds the operator identity.** It is the Forgejo twin of the GitHub rule that no
jail credential reaches beyond the `teststuffstash` org.

| Identity | Who uses it | Reach | Credential, and where it comes from |
|---|---|---|---|
| `rasmus` (the operator) | the operator, the mono jail, scripts run in the mono jail | everything the operator owns | SSH + GPG keys: declared in `tofu/forgejo/keys.tf`, private halves in the wallet (`forgejo-keys`). API: a token per script run, minted from the wallet's `forgejo-rasmus-password` |
| `jail-<scope>` | one scoped jail (a stack jail or a scoped seat) | the repos its `jail_access` entry lists, read or write; it can create nothing | a token minted by the jail's launcher at launch and revoked at exit — stored nowhere |
| `gitsyncmarks` | the bookmark browser extension | the bookmarks repo | a token in the wallet (`forgejo-gitsyncmarks-token`), by `devbox run forgejo-tofu rotate-gitsyncmarks-token` |
| `github-mirror` | the GitHub copy job | org `teststuffstash-mirror` | a token in Infisical, by `devbox run forgejo-tofu rotate-mirror-token` |
| `forgejo_admin` (chart admin) | `scripts/forgejo-tf.sh` and `scripts/forgejo-jail-token.sh` only | the instance | password in the k8s Secret `forgejo/forgejo-admin-creds`; a token per run |

**What "its declared repos" includes.** A bot with `write` can push a workflow file, and a
workflow run reads that repo's Actions secrets and runs on the Forgejo runner. So a scoped jail's
reach is its repos *and what their CI holds* — on the site repos, the registry push credential
in `REGISTRY_PUSH_TOKEN` and the repo's `ROLLOUT_TOKEN`. That is narrower than what the same
sessions held as mono jails (the wallet), and wider than the repo alone. The registry half closes
per repo: the registry has one scoped push user per site and stack, which can write only under
`/v2/<its name>/` (the users and their files:
[`htpasswd-externalsecret.yaml`](../argocd/resources/registry/htpasswd-externalsecret.yaml); the
rule and its test: [`registry.yaml`](../argocd/resources/registry/registry.yaml)). A site repo's
secret holds that repo's own user: its `publish.sh` logs in as the user its token belongs to,
and its row in [`github-secrets-sync.sh`](../scripts/github-secrets-sync.sh) copies
`registry/registry-push-token-<repo>`. The registry-wide `releaser` stays with the platform image
builds, and with oracle-fleet until its copies move (Tracked by: FU-330). A bot cannot fork a
repo it reads: the instance sets `ALLOW_FORK_WITHOUT_MAXIMUM_LIMIT = false`
([`argocd/platform/forgejo.yaml`](../argocd/platform/forgejo.yaml)), so a fork counts against the
bot's repo limit of zero. The proof is a jail token's `POST /repos/<repo>/forks` answering 409, "reached maximum limit of repositories" (seen 2026-12-12). The private list's own repo is never grantable (a precondition in `jails.tf`).

The bots and their grants are [`tofu/forgejo/jails.tf`](../tofu/forgejo/jails.tf) and `users.tf`;
which bot reaches which repo is private data in `teststuff/homelab-private`.

- **No stored API token for scripts.** A script that calls the Forgejo API mints a token for its
  own run and revokes it when the run ends:
  [`scripts/forgejo-run-token.sh`](../scripts/forgejo-run-token.sh), sourced by
  `scripts/forgejo-tf.sh` (the [`tofu/forgejo`](../tofu/forgejo/README.md) root) and by the
  `forgejo:` rows of `scripts/github-secrets-sync.sh`. Each run asks for exactly the scopes it
  needs. The two roots it mints from are the wallet's `forgejo-rasmus-password` (the owner
  identity) and the k8s Secret `forgejo/forgejo-admin-creds` (the chart admin, main root).
- **The operator identity's keys are declared.** User `rasmus`'s SSH key and GPG key are
  resources in [`tofu/forgejo/keys.tf`](../tofu/forgejo/keys.tf), public halves in git; the
  private halves are the wallet's `forgejo-keys` attachments (`scripts/wallet-files.sh` →
  `~/.claude/homelab-forgejo/`). Rotation is two applies, and the SSH key has two more consumers:
  [`tofu/forgejo/README.md`](../tofu/forgejo/README.md) §The operator's keys.
- **A scoped jail's token is minted at launch.** The host-side launcher calls
  [`scripts/forgejo-jail-token.sh`](../scripts/forgejo-jail-token.sh) `mint <scope>` (stdout: one
  line, `<token-id> <token>`) and `revoke <scope> <token-id>` when the jail exits. The token is the
  bot's (`write:repository read:user`), so it reaches the bot's repos and nothing else. Minting
  needs the chart admin's Secret, which the host and the mono jail can read and a stack jail's
  ServiceAccount cannot: a jail cannot mint for itself or for another scope. A jail that died
  without its launcher's trap leaves its token until it is 72 hours old; then the next mint for
  that scope, or the next `devbox run forgejo-tofu plan` (which sweeps every jail bot), revokes it.
- A run that is killed leaves its token behind. A later run of the same tool revokes it once it
  is older than that tool's sweep age (`FJ_SWEEP_AGE`: four hours for `forgejo-tofu`, one hour
  for the secrets sync) — a younger leftover may be a live run elsewhere and is left alone. The
  token name carries the tool's prefix and a UTC stamp.

## Boundaries

- **Repos are public** — never commit a value. Tofu state in `tofu/infisical/` holds the ESO client
  secret, so it lives on the encrypted Garage backend since 2026-08-04, never in git
  ([`tofu-state.md`](tofu-state.md)); the provider lock is committed.
- The Infisical→ESO path is **read-only** — by design (`eso-reader` has project `viewer`) **and** by
  capability (the ESO Infisical provider is read-only; `ClusterSecretStore` reports `ReadOnly`, so ESO
  `PushSecret` to Infisical does not work). Writes happen three ways: `devbox run infisical-secret` /
  the UI (ad-hoc, as admin), or a **Crossplane Workspace** publishing via the Infisical TF provider
  (the `crossplane-tf-writer` identity — how app-generated keys land in Infisical, ADR-076).
- Rotation: re-run the relevant `tofu`/`infisical-secret`; ESO re-syncs consumers on its refresh.
- **Which namespace may read what (ADR-168).** A stack holds `admin` in its own namespaces, so it can
  write ExternalSecrets there, and an ExternalSecret may name any ClusterSecretStore. Two admission
  policies in [`eso-guard.yaml`](../argocd/resources/extras/eso-guard.yaml) bound that:
  `eso-infisical-guard` gives every namespace outside the platform list a per-namespace key allowlist
  for the `infisical` store (no `dataFrom`, no PushSecret to a ClusterSecretStore), and
  `eso-clusterstore-scoped` makes every other ClusterSecretStore list its namespaces in
  `spec.conditions` (exempt: `agent-transcripts`, one shared write-only key). **A stack that needs a
  new Infisical key** = add the key to its namespace's `perNamespace` entry in the same PR as the
  ExternalSecret; without it the apiserver refuses the ExternalSecret and ArgoCD reports the sync
  error. **A new platform namespace** that reads arbitrary keys joins `platform`. Decision table:
  `bash scripts/eso-guard-test.sh`.

## Credential expiry is telemetry, not documentation (design direction 2026-08-08, FU-156)

A tracker line saying "renew token X before December" is the wrong system — it relies on a human
reading it in time, and the operator mints everything with ≤1-year TTLs on purpose, so the
inventory of fuses only grows. The certificate half of this problem is ALREADY solved here the
right way (blackbox `probe_ssl_earliest_cert_expiry` — nobody documents cert expiry dates), and
credentials get the same shape:

- **One gauge**: `credential_expiry_timestamp_seconds{provider, credential}` + one alert rule
  (warning at <30d, escalating <7d), **labeled `triage: none`** — the responder can do NOTHING
  about admin credentials (the remedy is host-side by construction: admin wallet, a host-only
  apply — or the dashboard for the Tier-0 mint-root alone, §Minting doctrine), and the
  condition is deterministic, so an LLM triage session would be
  pure waste. The alert routes to the HUMAN surface (Home Assistant) with its annotation
  naming the renewal runbook (which mint root + the re-store checklist) — the
  `GithubVendorOutage` precedent: machine-unactionable, human-informational. No
  per-credential tracker lines, ever.
- **Live-polled where the provider allows**: Cloudflare `GET /user/tokens` lists every token with
  `expires_on` — needs a tiny `User: API Tokens: Read`-scoped token (user-scoped, so it is NOT
  covered by `homelab-observability-read`; mint it beside it). GitHub fine-grained PATs are
  listable org-side for org-granted ones.
- **Declared where not**: file-shaped credentials (client `.p12`s, App private keys with known
  rotation policy) get their expiry read from the artifact itself (`openssl`) or from the mint
  code (tofu `expires_on`) — rendered into the exporter's config, never hand-copied. Classic
  PATs are declared too: the ghcr-mirror pull PAT (FU-196, `scripts/ghcr-mirror-pat-bootstrap.sh`
  — classic because ghcr ignores fine-grained PATs) stores its mint-page date as
  `GHCR_MIRROR_PULL_EXPIRY` beside the token, ready for this belt.
- **Renewal ≠ rotation bookkeeping**: the alert names the credential; the runbook is the minting
  root's own apply (`devbox run cloudflare-token-tofu apply`, `github-tofu`, …) + the printed
  re-store checklist. Retirement counts as resolution — a superseded credential (e.g. the broad
  2026-06 "Read all resources" token once `homelab-observability-read` exists) is DELETED at its
  review, not renewed on autopilot.

**Where the gauge lives:** the Cloudflare live-poll leg is `cloudflare-credential-expiry-probe` beside the
Cloudflare exporter ([`argocd/resources/cloudflare-exporter/`](../argocd/resources/cloudflare-exporter/),
rules = its `prometheusrule.yaml` group `credential-expiry`); the declared-expiry half (p12s, PATs) is
not built yet (FU-156).

Token inventory + expiries: [`cloudflare.md`](cloudflare.md) §Token matrix — the ONE table (a
dated copy lived here and had already drifted from it; collapsed 2026-08-11). The one fact that
is THIS doc's: the mint credential itself ("Create Additional Tokens"; its date is on the expiry gauge like every other token) renews
manually in the admin wallet — root of trust.
