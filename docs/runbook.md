# Runbook — operating the homelab

Day-to-day operational recipes and the hard-won gotchas behind them. Companion to
`ARCHITECTURE.md` (shape) and `ROADMAP.md` (what/when). Provisioning a new node has its own doc:
`docs/provisioning.md`.

## Tooling / devbox

All CLI tools come from `devbox.json` (Nix, shared host `/nix`) — nothing is on the bare `$PATH`.

```bash
devbox run mgmt-tf -- plan                   # the main root plans ON the management box (gotcha below)
devbox run -- tofu -chdir=tofu/provisioning plan   # other roots: always -chdir=<root>
devbox run -- kubectl --kubeconfig tofu/kubeconfig get pods -A
devbox run -- talosctl --talosconfig tofu/talosconfig -n <ip> <cmd>
devbox run nodes        # kubectl get nodes -o wide
devbox run k9s          # cluster TUI
```

Gotchas:
- `nix` needs `export NIX_CONFIG="experimental-features = nix-command flakes"`.
- **`devbox run` writes chatter to STDOUT — never `$(devbox run -- …)` a VALUE without filtering.**
  Use `devbox run -q -- <cmd> | tail -1`, or the plugin/info lines land inside the value. This is
  not hypothetical: on 2026-08-05 a python-plugin line ended up welded into a minted kube token
  (`Directoryexistsbutisnotavalid…eyJhbGciOi…`), and the resulting kubeconfig answered a bare 401,
  which reads exactly like an expired token. Fixed at both ends —
  `tools/stack-jail.sh` filters + shape-gates the JWT, and the python plugin is gone (below).
- **No python venv.** python rides a nixpkgs flake ref (`#python315`, the gateway/islands shape,
  homelab#2610), which devbox's python plugin does not attach to, so `devbox run` creates no venv
  and sets no `VENV_DIR`. (Under the old `python3@latest` pin the plugin auto-created one; it had to
  live under `$HOME/.cache` because `/workspace` is the host's `~/Projects` and a shared venv's
  absolute `bin/python` symlink flipped between the two sides on every run.)
- `devbox run` runs scripts under **dash** and from the **repo root** regardless of `cwd` →
  use `tofu -chdir=...` / absolute paths, and avoid `bash -c '<multiline>'` (mangles newlines).
  Don't put `source <(... completion)` in `init_hook` — it parse-errors under dash and breaks
  every `devbox run`.
- **The main root runs on the management box since 2026-09-13** (state + creds moved there,
  ADR-129/-131): `devbox run mgmt-tf -- plan` (ssh, committed ref — `MGMT_REF=origin/<branch>`) prints a
  **plan id**, and `devbox run mgmt-tf -- apply <plan-id>` executes that saved plan — an apply with
  flags is refused (FU-248); a plan that changes a `helm_release` (Cilium, Longhorn, ArgoCD) is applied
  through `devbox run helm-evidence -- run <plan-id> --label <slug>` instead: it declares its own
  maintenance window (refusing while any other is live), records the releases before, during and after,
  and closes the window only on a clean check (report-only; evidence in `~/.claude/helm-evidence/`);
  **before a Longhorn chart bump, take the restore point first: `devbox run pg-backup-now`** (every CNPG
  cluster, ADR-147) — Longhorn refuses downgrades, so a bad upgrade is rolled back by restoring;
  `tf-plan`/`tf-apply` refuse and say so. A PR the sentinel's stage 1 REFUSES (provider/backend/CLI
  surface) gets its required verdict from `devbox run mgmt-human-plan -- <pr>` after you read the
  diff; a full (unscoped) plan of master, applied by its id, un-wedges the apply loop — only an
  unscoped plan taken from `origin/master` stamps the baseline. **Every state write is snapshotted**
  on the box and pulled into the wallet cache after an apply; `devbox run mgmt-state-pull` at session
  wind-down catches the rest ([`tofu-state.md`](tofu-state.md) §Snapshots — restore recipe there). [`management-box.md`](management-box.md) §MB3.
- Tofu's OTHER roots still take secret vars locally — **don't pass them by hand, use the wrappers**:
  `devbox run tf-plan` / `devbox run tf-apply` sourced them via `scripts/tf.sh` (→ `keepass-env.sh`
  reads the KeePass wallet; the GitHub-App key resolves from the cred dir). These work **in the jail
  (`~/.claude`) or on the host (`~/Projects/.claude-data`)** — same dual-path trick as `garage-s3`.
  `proxmox_api_token` + non-secret IDs stay in `tofu/terraform.tfvars`. `devbox run tf-validate`
  needs no secrets. To seed/refresh the wallet (incl. the Forgejo runner token): `devbox run keepass-init`.

## Secrets (out of repo)

The **KeePass wallet** (`~/.claude/homelab-keepass/`, key-file-only) holds ALL Tier-0 values —
OPNsense/Proxmox/Cloudflare/Garage/HA/AWS/droplet/GitHub-App creds (docs/secrets.md).
String secrets: `source scripts/keepass-env.sh` (tofu vars + `CLOUDFLARE_API_TOKEN`/`ACME_CF_TOKEN`).
File-shaped ones (SSH keys, matchbox certs, App PEMs, the `.p12`, esphome `secrets.yaml`):
`bash scripts/wallet-files.sh` regenerates any missing `~/.claude/<dir>/` cache file from the wallet
(tf.sh/github-tf.sh call it automatically). Tofu state/`*.tfvars`/`kubeconfig`/`talosconfig` are gitignored.

### Rotate the OpenCode Go API key

Fired by **`GoRailCredentialRejected`** (`argocd/resources/agent-gateway/prometheusrule.yaml`): the
Go rail answers 401/403 to the gateway's key with no 2xx. The pods of `agent-gateway`, the one consumer of Secret
`agent-egress/opencode-go-key`, read it as an env var at start.
First seen 2026-10-17 (`401 api_key_expired`). **Confirm before rotating** (step 0): 401 = the key the
Secret holds is rejected → rotate; 200 = the key works and the pods are not sending it → check the
ExternalSecret sync and the pod env instead. Minting is the **third-party console** class
([docs/secrets.md §Minting doctrine](secrets.md#minting-doctrine--a-tokens-scope-is-config-not-a-secret)).

```bash
K="devbox run -- kubectl --kubeconfig tofu/kubeconfig -n agent-egress"
W="keepassxc-cli show -q --no-password -k $HOME/.claude/homelab-keepass/homelab.keyx $HOME/.claude/homelab-keepass/homelab.kdbx"
# 0. confirm: probe the key the Secret holds (the models list authenticates a bearer when one is sent)
curl -s -o /dev/null -w '%{http_code}\n' https://opencode.ai/zen/go/v1/models \
  -H "Authorization: Bearer $($K get secret opencode-go-key -o jsonpath='{.data.api-key}' | base64 -d)"
# 1. operator: mint a new key in the OpenCode console, write it to the wallet entry opencode-go-api-key
#    (Password field). Probe it BEFORE storing it anywhere: 200 = good, 401 = a bad key (checked
#    2026-10-17 — the models list authenticates a bearer when one is sent):
curl -s -o /dev/null -w '%{http_code}\n' https://opencode.ai/zen/go/v1/models \
  -H "Authorization: Bearer $($W opencode-go-api-key -a Password)"
# 2. wallet → Infisical (value on stdin: `$` survives, the script reads it back — its header)
$W opencode-go-api-key -a Password | devbox run infisical-secret OPENCODE_GO_API_KEY=-
# 3. Infisical → the k8s Secret now, not at the 1h refresh
$K annotate externalsecret opencode-go-key force-sync=$(date +%s) --overwrite
$K get externalsecret opencode-go-key   # SecretSynced / Ready=True
# 4. the gateway reads the key at start
$K rollout restart deploy/agent-gateway
$K rollout status deploy/agent-gateway
```

Done when the alert resolves: it clears on the first 2xx window on the rail after the burst (a
fresh pod's very first 2xx is not yet an `increase()`, so expect one request of lag). If the rail
is quiet, check by hand: `gateway_requests_total{rail="opencode",status="200"}` rises on the next
Go session.

### Enrol the gateway's own Codex login (the codex seed — FU-270 leg E)

The codex rail (`gateway/`, [the spike §Lighting the rail](spikes/codex-subscription-rail.md#lighting-the-rail--2026-10-19-fu-270))
runs on the operator's ChatGPT subscription through a login that belongs to the **gateway alone**:
Infisical key `CODEX_SEED_RECORD` → ESO → Secret `agent-egress/codex-seed` (key `record`,
`argocd/resources/agent-gateway/codex-seed.yaml`) → the gateway imports it **once per content
hash** into `GATEWAY_DB` (Postgres, `agent-gateway-pg`) and owns every rotation from then on. Infisical holds
the **seed only** — no write-back; a changed seed (a fresh login) **is** the lost-rotation recovery
operation (`credential-recovery-required` clears on it). The record is exactly the four
`Credential` fields of `gateway/src/agent_gateway/oauth.py`: `access_token`, `refresh_token`,
`account_id`, `expires_at` (the access JWT's `exp`); `id_token`/`last_refresh` are dropped.
`scripts/codex-seed-bootstrap.sh` (`devbox run codex-seed`) is the recipe; the browser consent
inside it is the **third-party console** class ([docs/secrets.md §Minting doctrine](secrets.md#minting-doctrine--a-tokens-scope-is-config-not-a-secret)).

Two rules the script enforces, and why:

- **Never the homelab-codex jail's `auth.json`.** Native refresh rotates the refresh token with
  reuse detection, so two refreshers on one token set revoke each other. The login happens in a
  throwaway `CODEX_HOME` that is shredded before the script exits; the record file (0600) is
  shredded after the cluster readback matches.
- **Verify before and after storing.** Before: the fresh access token is probed once against the
  account usage endpoint (`GET …/backend-api/wham/usage`, the pinned client's path — a 401 aborts;
  the payload's field/type structure is printed, no values: it is the first live observation the
  spike's `GW-CODEX-HEADROOM` row lacks, so record the status + shape there). After: the k8s
  Secret is read back and hash-compared to the local record — the `$`-expansion corruption class
  of `scripts/infisical-secret.sh` cannot pass silently (the record is refused outright if a token
  contains `$`).

```bash
# in the mono jail (needs tofu/kubeconfig; the codex CLI resolves from CODEX_BIN, PATH, or the nix store)
devbox run codex-seed                 # = login + store
#   login : codex login --device-auth in a throwaway home → open the printed URL in YOUR browser,
#           enter the code → record written to ~/.cache/codex-seed/record.json → usage probe
#   store : → Infisical CODEX_SEED_RECORD → force-sync ExternalSecret agent-egress/codex-seed →
#           readback hash check → local record shredded
devbox run codex-seed verify          # later: the Secret's structure (names, expiry, lengths — never a value)
```

Nothing to restart: the gateway imports the seed on the codex rail's first use, and the codex rail
is in the deployed policy since 2026-10-22 (FU-270). **Unverified, watch for it:** whether a second device login on the same account
invalidates the first (the jail's). If the homelab-codex jail asks to log in again in the days
after the mint, that settles it — record the observation in the spike either way.

Rotation / recovery = re-run `devbox run codex-seed`: a fresh login gives a new hash, the
gateway replaces its record (and any `refreshing` marker) at the next use. The seeded access
token expiring is expected and harmless after import (`verify` says so); the seed is only re-read
on a hash change.

## OPNsense as code

OPNsense (router @ `.1` — the CARP pair's VIP since 2026-10-09, nodes on 26.7.x) is managed with the `oxlorg.opnsense` Ansible collection.
Layout is **thin playbooks → roles**, with config values in `ansible/group_vars/` (see
`ansible/readme.md`): `opnsense-bgp.yml` (FRR/BGP ↔ Cilium), `opnsense-acme.yml` (Let's Encrypt,
**DNS-01 via Cloudflare** — `ACME_CF_TOKEN`, since `teststuff.net` moved off Route53),
`opnsense-haproxy.yml` (HTTPS reverse proxy), `opnsense-unbound.yml` (static DNS overrides),
plus LAN DHCP, which is no play: converge it per node, §LAN DHCP / DNS. **Run the plays with the wrapper** (handles the httpx
interpreter + creds + `ANSIBLE_CONFIG`):

```bash
bash scripts/opnsense-playbook.sh ansible/opnsense-haproxy.yml          # or any opnsense-*.yml
bash scripts/opnsense-playbook.sh ansible/opnsense-unbound.yml -e ...    # extra args pass through
```

Why the wrapper exists (the non-obvious bits):
- **It runs as the `automation` API user, never root** (FU-013, 2026-10-26): wallet
  `opnsense-automation-api-{key,secret}`, privileges = `opnsense_api_users` in
  `ansible/group_vars/opnsense.yml`, so every revision a play writes is attributed and the click
  detector below stays quiet for it. A **403** = a privilege that list lacks: add it there, rehearse
  on the test VM (the harness runs as the VM's own `automation`), then re-run
  `scripts/opnsense-api-users.sh` in a window. Root's pair (`OPN_AS_ROOT=1`) is accepted for
  `opnsense-users.yml` only — the user mint. Installing a plugin is root's too: the plays assert
  their plugins (the bootstrap's `PLUGINS` builds them in).
- `oxlorg.opnsense` needs **`httpx[http2]`** (since 26.7), provided by the pinned nix flake `ansible/controller-env/`.
- **`devbox run` strips `ANSIBLE_PYTHON_INTERPRETER`**, and that env var is ignored for the implicit
  localhost anyway → the interpreter must be passed as **`-e ansible_python_interpreter=...`**.
- The collection isn't preinstalled in a fresh jail (`ansible-galaxy collection install -r
  ansible/collections/requirements.yml`).
- Collection pin must track os-frr / OPNsense version (`oxlorg.opnsense==26.7.11` since 2027-01, for
  OPNsense 26.7 with os-frr 2.x; not backward-compatible with a 26.1 router; `ansible/collections/requirements.yml`). ⚠ **26.x flipped the collection's global `reload` module-argument default
  `true` → `false`**: a reload-capable module call without `reload: true` writes *saved* config
  only — it still reports `changed` while the running service never learns the change. Every
  reload-capable call site in `ansible/roles/opnsense-*/` sets it explicitly via a role-scoped
  block-level `module_defaults`; keep new tasks inside that block.

Settings with **no API at all** (legacy pages — a GUI click by necessity, recorded here so nobody
hunts for a playbook; each one names the code it affects):
- **Interfaces → Settings → *Turn off IPv6*** (`system.ipv6allow`): OPNsense derives Unbound's
  `do-ip6` from it (`unbound.inc`). **Ticked 2026-09-16** (FU-215): the WAN has no IPv6, so
  `do-ip6: yes` made every github resolution burn its send budget on unreachable v6 authoritatives
  (`SERVFAIL … exceeded the maximum number of sends`). Leave it ticked until the WAN has v6.

API/module gotchas:
- The generic **`raw`** module is the escape hatch for plugins with no/incompatible module (HAProxy
  backend/frontend/server). **Mutating `raw` commands need `action: post`** — they default to `get`
  and silently no-op (`{"result":"failed"}`).
- `unbound_host`'s API write alone **does not apply** — Unbound keeps serving the old answer until
  you POST `/unbound/service/reconfigure`. Both paths are covered: the module call carries
  `reload: true` (26.x requires it explicitly) and the `opnsense-unbound` role's handler
  reconfigures after the `raw` settings/DNSBL writes. Match on
  `[hostname, domain, record_type]` (exclude `value`) to update-in-place on a repoint.
- Verify a DNS record bypassing the jail's stale Docker/host cache: `devbox run -- dig +short
  <name> @192.168.2.1` (jail `getent` caches the pre-change answer).
- ACME: os-acme-client doesn't persist the cert `description`, so the module can't adopt
  GUI-created certs → playbooks are create-if-absent guarded on name.
- ⚠️ Never iterate destructive firmware endpoints (`/firmware/reboot`, `/poweroff`) with a real
  body to "discover" them — they execute.

### Validate a router-config PR on the OPNsense test VM (FU-297)

`--check` proves plumbing, not apply. A PR that touches `ansible/opnsense-*`, its roles or the
`oxlorg.opnsense` pin is applied for real to the throwaway OPNsense VM on nx-02
([FU-297](follow-ups.md)) — never the router: its own inventory (`ansible/test-vm/`), its own
wallet creds, a guard play before every play. The VM itself — `opnsense-test`, vmid `9110`, WAN
`192.168.2.67`, snapshot `baseline` — and how it is built: [`opnsense-test-vm.md`](opnsense-test-vm.md).

```bash
export OPN_TEST_HOST=192.168.2.67 OPN_TEST_VMID=9110         # the VM's identity is an explicit input
bash scripts/opnsense-test-vm.sh --pr 2033 --steps prep      # no VM: guard + syntax-check, both refs
bash scripts/opnsense-test-vm.sh --pr 2033 --post            # full run; report as a PR comment
```

The five steps (rollback → base converges → head on top → a mutation reaches the RUNNING
daemons, with a BASE-roles negative control → fresh converge + idempotent rerun), the isolation
overrides and what the run does NOT prove (ACME issuance, real backends, BGP sessions) are in
the header of `scripts/opnsense-test-vm.sh`; the report lists them again per run. **Identity:**
right after each rollback the harness runs the users play (as the VM's root) and every other play
and `opnsense/*.py` as the VM's own `automation` user with the ref's `opnsense_api_users` — prod's
shape (FU-013), so a play that needs a privilege the list lacks fails here with a 403, not on prod
(`OPN_TEST_AS=root` is the old shape; the `--router` rehearsal uses it). `--status`
also sets an `opnsense-test-vm` commit status on the validated head sha — it needs a token with
*Commit statuses: write*; the jail PAT gets 403 (probed 2026-09-29). **Since 2026-10-26 the
management box posts that status on every PR head itself** (`mgmt-router-verdict`,
[`management-box.md`](management-box.md) §MB3 "The router surface") — a seat run is a rehearsal or a
second opinion; while the box runs one, `systemctl is-active mgmt-router-verdict` on the box says so
(two rollbacks of 9110 at once break both runs).

The same harness also drives the weekly **rebuild drill** — a second VM built from nothing,
converged with all router code and scored against prod, never `9110`:
[`opnsense-test-vm.md`](opnsense-test-vm.md) §The rebuild drill.

### Expose an in-cluster service over HTTPS (`<name>.teststuff.net`)

1. Edit `group_vars/opnsense.yml`: add the hostname to **`acme_cert_specs`** (`restart_action: "reload
   haproxy"`) and a **`haproxy_proxied_services`** entry `{ name, cert_domain, vip, backend_ip,
   backend_port }`. Each frontend needs its **own IP-alias VIP from `192.168.3.0/24`**
   (`docs/ip-plan.md`, ADR-088 — never inside the `.2.x` host range; convention: last octet mirrors
   the backend's `40.x` octet). The haproxy role auto-creates the Unbound override (`name → vip`)
   and rebinds the frontend if a vip changes (stale alias/override cleanup is via API — see the
   `group_vars/opnsense.yml` header). ⚠ **A VIP-alias reconfigure flushes the FRR kernel routes**
   (all `40.x` black-holes while BGP still shows Established): recover with a real FRR cycle —
   `api/quagga/service/stop` + `start` (the `restart` endpoint is a no-op) — then confirm
   `40.x` rows in `api/diagnostics/interface/get_routes`. Full story: `group_vars/opnsense.yml`.
   (The haproxy role's `interface_vip` call applies each VIP with `reload: true`, so this
   reconfigure still fires — under 26.x's flipped default the VIP would be saved-but-unapplied
   and the frontend two sections below would bind to an address that does not exist.)
2. Run **in this order**:
   - `bash scripts/opnsense-playbook.sh ansible/opnsense-acme.yml` — creates the cert spec **and now
     signs + polls it to `statusCode == 200`** before returning (FU-078, resolved 2026-07-15: the role
     signs any spec'd cert that isn't issued yet and waits ~30–60s for DNS-01). No manual sign step.
     _Fallback if a cert is somehow stuck unsigned:_ `POST /api/acmeclient/certificates/sign/<uuid>`
     (uuid from `certificates/search`), poll `statusCode == 200`, or *ACME → Certificates → (sign)*.
   - `bash scripts/opnsense-playbook.sh ansible/opnsense-haproxy.yml` — server/backend/frontend + VIP.
3. If the backend app emits absolute URLs, point its base URL at the https name (e.g. Forgejo
   `gitea.config.server.ROOT_URL = https://<name>.teststuff.net/` in `tofu/forgejo.tf`).
4. Verify: `devbox run -- dig +short <name>.teststuff.net @192.168.2.1` → the VIP; `curl -sI
   https://<name>.teststuff.net` → 200; `echo | openssl s_client -connect <name>.teststuff.net:443
   -servername <name>.teststuff.net | openssl x509 -noout -subject` → CN matches (not `opnsense...`).

⚠️ **If you ran haproxy *before* the cert was signed**, the frontend was created with an empty cert
(`certRefId` was blank) and serves the default `opnsense.teststuff.net` cert → TLS CN mismatch (`curl`
exit 60 / HTTP 000). The haproxy role is **create-if-absent**, so a plain re-run won't re-link it —
**delete the `<name>-frontend`** (`POST /api/haproxy/settings/delFrontend/<uuid>`) and re-run
`opnsense-haproxy.yml` so it recreates the frontend with the now-issued `certRefId`. (Done for
`forgejo.teststuff.net` → VIP `.9` → `192.168.40.15:3000`, 2026-06-11.)

### Delegate a stack subdomain (`*.<stack>.teststuff.net`, opt-in — ADR-092)

Give a stack self-service over its own hostnames: homelab wires the wildcard ONCE, then the stack
adds names as HTTPRoutes in its `-iac` repo with **no homelab change**. Prereq (once, platform):
Gateway API CRDs + `gatewayAPI.enabled` in Cilium + the `cilium` GatewayClass (see the ADR-092
rollout below). Per stack:

1. **homelab** — `group_vars/opnsense.yml`: add a wildcard cert to `acme_cert_specs`
   (`{ name: <stack>-wildcard, alt_names: ["*.<stack>.teststuff.net"], restart_action: "reload
   haproxy" }`) and a `stack_gateways` entry (`{ name, cert_domain: <stack>-wildcard,
   wildcard_domain: <stack>.teststuff.net, vip: 3.x, backend_ip: 40.x, backend_port: 80 }`) — pick a
   free `3.x ↔ 40.x` pair. Run `opnsense-acme.yml` then `opnsense-haproxy.yml` (same VIP-flush caveat
   as above). The role now also writes the **wildcard** Unbound override `*.<stack> → vip`.
2. **stack `-iac` repo** — a `Gateway` (`gatewayClassName: cilium`, `spec.addresses` = the `40.x` VIP,
   `spec.infrastructure.labels.bgp: advertise`, an HTTP `:80` listener `hostname: "*.<stack>.teststuff.net"`)
   + one `HTTPRoute` per hostname. Cross-namespace backends need a platform-owned `ReferenceGrant` in
   the target ns. Reference: `argocd/platform/gateway*.yaml`, oracle-iac `oracle-fleet/infra/gateway.yaml`.
3. Verify: `dig +short anything.<stack>.teststuff.net @192.168.2.1` → the VIP (wildcard resolves);
   `kubectl get gateway,httproute -n <stack-ns>` → Programmed/Accepted; `curl https://<svc>.<stack>.teststuff.net`.

### Retire a per-name HTTPS entry

Removing a `haproxy_proxied_services`/`acme_cert_specs` entry does **not** delete the live objects
(the role is create-if-absent). API-delete the orphans: the `<name>-frontend`
(`POST /api/haproxy/settings/delFrontend/<uuid>`), `<name>-backend` (`delBackend`), `<name>-srv`
(`delServer`), the IP-alias VIP (`interfaces/vip_settings/delItem/<uuid>` — ⚠ triggers the FRR flush,
cycle FRR after), the Unbound host override (`unbound/settings/delHostOverride/<uuid>` + reconfigure),
and the ACME cert (`acmeclient/certificates/removeCertificate/<uuid>`). Then reconfigure haproxy.
(Used at the oracle-specs → specs.oracle cutover, 2026-07-15 — ⚠ the OLD name/VIP
(`oracle-specs.teststuff.net` / 3.20) is deliberately KEPT LIVE until the oracle stack migrates
it — `ansible/group_vars/opnsense.yml` says so, and both names serve 200 as of 2026-08-11.)

### OPNsense config backup + click detector (FU-013)

The router's only off-box `config.xml` copy. A daily read-only CronJob downloads the running config
with the `backup-puller` API user, age-encrypts it and keeps 90 days (never fewer than 30 objects) in
the private Garage bucket `opnsense-config-backup`; the same run flags config revisions made by
anyone but `automation`, `backup-puller` or the ACME renewal script. Mechanism, retention and the
reasons: [`backup.py`](../argocd/resources/opnsense-config-backup/backup.py) and
[`cronjob.yaml`](../argocd/resources/opnsense-config-backup/cronjob.yaml); alerts
`OpnsenseConfigBackupStale`, `OpnsenseConfigUnattributedRevision`, `OpnsenseConfigBackupSuspended`.
The API users and their privileges: `opnsense_api_users` in `ansible/group_vars/opnsense.yml`.

**Create the users / mint their keys** (a router write — maintenance window). Keys land in the
wallet (`opnsense-<user>-api-{key,secret}`) and, for the puller, Infisical:

```bash
bash scripts/opnsense-api-users.sh --check --diff   # GETs only: what would change
bash scripts/opnsense-api-users.sh                  # users + one key each (idempotent)
K="devbox run -- kubectl --kubeconfig tofu/kubeconfig -n opnsense-config-backup"
$K annotate externalsecret opnsense-backup-puller force-sync=$(date +%s) --overwrite
```

**One user = one key pair on every router node.** The CARP nodes share no config, and each node's
`add_api_key` would generate its own secret — so the play mints a missing key ONCE (on the first node
in inventory order), installs that same stored line on the other node (`auth/user/set`, the user
model's `apikeys` setter), and proves the minted secret authenticates on both. It refuses before any
write when the nodes hold different keys, one node holds two, or a node's key is not the wallet's
(`--check` prints the per-node plan: `opnsense-pve: … firmware install (from opnsense-nx02)`).
Mechanism + tests: [`opn_user_keys.py`](../ansible/roles/opnsense-users/filter_plugins/opn_user_keys.py)
(`devbox run opnsense-users-self-test`). **Rotate** a key by deleting it on EVERY node
(`GET auth/user/search_api_key` → `POST auth/user/del_api_key/<id>`), then re-run.

The mint is itself a root-key write, so the next backup run reports it as `OpnsenseConfigUnattributedRevision` (`user "…" created`, `add_api_key`, a privilege change). Every playbook and API script runs as `automation` since 2026-10-26, so they no longer do — a root revision outside a users run is a click (or a firmware/plugin act: those are root by design).
To take a backup now instead of at 04:23 UTC:
`$K create job --from=cronjob/opnsense-config-backup manual-run && $K logs -f job/manual-run`.

**Restore (DR).** Fetch the newest object with the workspace's own key (the router may be the thing
that is down, so no VIP: port-forward Garage through the API server), decrypt with the wallet
identity, and load it:

```bash
K="devbox run -- kubectl --kubeconfig tofu/kubeconfig"
$K -n garage port-forward svc/garage 3900:3900 &
export AWS_ACCESS_KEY_ID=$($K -n opnsense-config-backup get secret opnsense-config-backup-s3 -o jsonpath='{.data.access_key_id}' | base64 -d)
export AWS_SECRET_ACCESS_KEY=$($K -n opnsense-config-backup get secret opnsense-config-backup-s3 -o jsonpath='{.data.secret_access_key}' | base64 -d)
S3="devbox run -- aws --region garage --endpoint-url http://127.0.0.1:3900 s3"
$S3 ls s3://opnsense-config-backup/opnsense-fw/ | tail -3            # names carry the run date
$S3 cp s3://opnsense-config-backup/opnsense-fw/<object>.xml.age /tmp/
keepassxc-cli show -q --no-password -k ~/.claude/homelab-keepass/homelab.keyx -a Password \
  ~/.claude/homelab-keepass/homelab.kdbx opnsense-config-backup-age-identity > /tmp/id.txt
devbox run -- age -d -i /tmp/id.txt -o /tmp/config.xml /tmp/<object>.xml.age; shred -u /tmp/id.txt
```

A running box takes it as `/conf/config.xml` (`scp` it in, then reboot). A fresh install takes it
at first boot through OPNsense's own importer from a CD/USB carrying `/conf/config.xml` — the
mechanism the test VM is built with ([`opnsense-test-vm.md`](opnsense-test-vm.md) §Why this
bootstrap mechanism). `/tmp/config.xml` holds every router secret in clear: shred it afterwards.

### LAN DHCP / DNS

LAN DHCP is **Kea** on both router nodes, hot-standby (ADR-145). The box converges a merged
reservation change itself; by hand it is `bash scripts/opnsense-router-node.sh converge <node>` for EACH node, which runs every router play
there, so in a maintenance window. ⚠ Never run `opnsense/kea-dhcp.py` bare: its defaults
(`OPN_HOST` = `.1`, `OPN_KEA_HA` unset) turn HA off on the live MASTER. The range, options and static reservations (metal nodes included) are still edited in
`opnsense/dnsmasq-dhcp.py`, which it reads. Unbound serves `:53`.
PXE is NOT served here — it's a separate dnsmasq proxy-DHCP on the Matchbox LXC (see provisioning).

## Storage (Longhorn)

`tofu/longhorn.tf` — Helm 1.13.0 (`var.longhorn_version`), `longhorn` is the **default StorageClass** (replica=2, zone
soft-anti-affinity). All stateful services use Longhorn PVCs (not node-pinned). ⚠ **Since
2026-09-12 the `std` tier has exactly TWO schedulable nodes** (m70s + hp-01; wk-02 left the tier
for good on 2026-09-14 and thinkcentre left cluster duty), so every r=2 std volume must hold
one copy on each — soft anti-affinity means a capacity squeeze surfaces as SILENT co-location,
not a Pending volume. Ride scratch (`longhorn-scratch`, replica=1, throwaway) lands on disks tagged `scratch` — nx-01's Intel 7600p and
wk-metal-01's MX500 ([`storage-ledger.md`](storage-ledger.md), the 2026-12-25 amendment); tags are set by
`scripts/longhorn-tag-disks.sh`,
the mounts come from that node's `longhorn_disks` in `machines/machines.yaml` (`tofu/metal.tf`
only consumes it).

- ⚠️ **Never `talosctl upgrade` a Proxmox *nocloud* VM without its exact Image Factory nocloud
  installer** — a generic installer loses the cloud-init static IP/hostname and it rejoins as a
  DHCP/default-name ghost. `scripts/node-maintenance.sh upgrade` reads the platform, schematic and
  version from tofu and refuses an implicit extension change; control planes use
  `devbox run cp-upgrade -- <node>`. See `docs/provisioning.md` for the complete recipe.
- Longhorn disk mounts must be **under `/var/lib/longhorn`** — longhorn-manager only host-mounts
  that path. A disk with a pre-existing filesystem wedges Talos boot → `talosctl wipe disk` first.
- Stuck `instance-manager`/`longhorn-manager` after node churn → `kubectl delete` the pod (the
  DaemonSet recreates it).
- **WoL recovery** (tested on hp-01): `talosctl shutdown` → S5, then a magic packet from a host on
  the same L2 segment (the jail is NAT'd and can't — but Proxmox/OPNsense/another metal node can).
  Set BIOS boot order disk-first or wake→Ready takes ~5 min of PXE timeouts. **Recipe** — send from
  Proxmox over SSH (works from the jail; verified 2026-06-19):
  ```bash
  ssh -i ~/.claude/homelab-pve-ssh/id_ed25519 -o IdentitiesOnly=yes root@192.168.2.3 \
    'python3 -c "import socket; m=bytes.fromhex(\"b4b52fdf01bc\"); p=b\"\xff\"*6+m*16; \
     s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.setsockopt(1,6,1); \
     s.sendto(p,(\"255.255.255.255\",9))"'
  ```
  Physical NIC MACs (from `opnsense/dnsmasq-dhcp.py` reservations): hp-01 `b4:b5:2f:df:01:bc`,
  wk-metal-01 `50:7b:9d:01:b3:54`, wk-metal-02 `68:f7:28:80:84:09`, cp-03 `84:2a:fd:3a:e4:a6` (⚠ WoL untested),
  m70s `e0:be:03:3d:8a:d1` (⚠ WoL **untested** on this box; its BIOS is PXE-first, so a wake that
  does reach it netboots — which is the console-free reinstall path, not a fault).
  (NB: a plain `talosctl reboot` keeps the node powered → it returns on its own; WoL is only for an
  S5/powered-off node.)

### Reading a fleet disk's identity and health (SMART, link, wear)

Talos gives no shell, so a disk question on a cluster node is answered by an **ephemeral privileged
pod pinned to that node**. This is the probe that identified wk-metal-04's SA400 and its degraded
SATA link (`docs/storage-ledger.md` §2026-09-05) and read the M70s's OEM NVMe at onboarding — it
was re-improvised both times before being written down here (FU-222).

```bash
SP=<your scratchpad>
cat > $SP/diskprobe.yaml <<'EOF'
apiVersion: v1
kind: Pod
metadata: { name: diskprobe, namespace: kata-spike }
spec:
  nodeName: <NODE>                 # pins the probe; without it you read some other box
  restartPolicy: Never
  hostPID: true
  tolerations: [{ operator: Exists }]     # so it lands on tainted/ephemeral nodes too
  containers:
    - name: probe
      image: alpine:3.20
      command: ["sh","-c","apk add --no-cache nvme-cli smartmontools >/dev/null 2>&1;
        nvme smart-log /dev/nvme0n1 | grep -iE 'critical_warning|percentage_used|available_spare|power_on_hours|power_cycles|unsafe_shutdowns|media_errors|^temperature';
        nvme id-ctrl /dev/nvme0n1 -H | grep -iE '^fr |^mn |^sn |oacs';
        cat /sys/class/nvme/nvme0/device/current_link_speed /sys/class/nvme/nvme0/device/current_link_width;
        smartctl -a /dev/sda | grep -iE 'Device Model|Percentage Used|Power_On_Hours|CRC_Error|SATA Version|Wear'"]
      securityContext: { privileged: true }
      volumeMounts: [{ name: dev, mountPath: /dev }, { name: sys, mountPath: /sys }]
  volumes:
    - name: dev
      hostPath: { path: /dev, type: Directory }
    - name: sys
      hostPath: { path: /sys, type: Directory }
EOF
devbox run -- kubectl --kubeconfig tofu/kubeconfig apply -f $SP/diskprobe.yaml
devbox run -- kubectl --kubeconfig tofu/kubeconfig -n kata-spike wait --for=condition=Ready pod/diskprobe --timeout=120s
devbox run -- kubectl --kubeconfig tofu/kubeconfig -n kata-spike logs diskprobe      # apk install takes ~20s; re-read if short
devbox run -- kubectl --kubeconfig tofu/kubeconfig -n kata-spike delete pod diskprobe
```

Which fields actually decide something:

- **`percentage_used`** (NVMe) / **`Percentage Used Endurance Indicator`** (SATA) — the standardized
  wear figure, and the one to trust. ⚠ Kingston SA400's vendor attribute 231 `SSD_Life_Left` reads
  a *different* number for the same drive (6 vs 5 %); prefer the standardized field.
- **`current_link_speed` / `current_link_width`** (NVMe) or `SATA Version ... current:` — a drive
  negotiating below its rating is the wk-metal-04 signature. Pair with the SATA
  `UDMA_CRC_Error_Count`: a climbing CRC counter means the **cable**, not the drive.
- **`oacs` bit 0 "Security Send and Receive Supported"** says the drive *has* TCG/Opal, not that it
  is locked — an Opal-locked drive does not present a usable namespace at all.
- **`unsafe_shutdowns` vs `power_cycles`** — context for an ex-office pull, not a fault on its own.

`nodeName` + `tolerations: Exists` are the two lines people drop; without them the pod schedules
somewhere else or refuses to land on the tainted node you wanted to read.

**Most of this is now standing, not on demand (FU-284).** `smartctl_exporter` runs as a DaemonSet on
every node and a textfile collector on both hypervisors, so wear, defect growth, CRC errors and
SATA link speed are in Prometheus and alerted on — reach for the pod above when you need a field the
exporter does not carry (Opal/PSID state, `nvme id-ctrl` `hmpre`, a full attribute dump), or when
reading a drive that is not yet in a node. Wear has two belts: `DiskWearHigh` (≥80 % used) and
`DiskWearRateHigh` (the 7 d slope reaches 80 % within 60 days — a write-volume question; the hypervisors'
textfile collector exports bytes written for NVMe only, SATA having no standard counter; to find the
writer on pve/nx-02, use `node_disk_written_bytes_total` / per-VM Proxmox disk-write metrics).

#### After fitting an NVMe on a PCIe adapter: check the negotiated WIDTH

The one disk property no exporter here carries. `smartctl_device_interface_speed` is SATA-only, and
an M.2 adapter card that is wired x1 looks perfectly healthy in every other reading — it just runs
at a quarter or a sixteenth of the speed. Both NX boxes ran that way unnoticed until 2026-09-23.
It is a fit-time property, so check it **in the window that fitted the card**, never later:

```bash
# Talos node — no shell needed, sysfs is enough
devbox run -- talosctl --talosconfig tofu/talosconfig -n <ip> read /sys/class/block/nvme0n1/device/address
devbox run -- talosctl --talosconfig tofu/talosconfig -n <ip> read /sys/bus/pci/devices/<bdf>/current_link_width
devbox run -- talosctl --talosconfig tofu/talosconfig -n <ip> read /sys/bus/pci/devices/<bdf>/max_link_width
# Debian/Proxmox host
lspci -vv -s <bdf> | grep -E 'LnkCap|LnkSta'
```

`current_link_width` below `max_link_width` means the **card or the slot**, not the drive. Read the
slot's own width too (`max_link_width` on the parent bridge): an x4 card in an x16 slot reporting
x1 is a card to replace; an x4 card in an x1 slot is the slot. The board's own view —
`dmidecode -t 9` on Debian, or SMBIOS type 9 read off `/sys/firmware/dmi/tables/DMI` on Talos —
says which physical slots exist and which are `In Use`, and it has already contradicted two
hand-written inventory rows.

### Single worker maintenance window (cordon → drain → shutdown → wake)

⚠ **Removing a Longhorn DISK (not just downing the node) co-locates replicas — Tracked by: FU-285.**
Pulling a drive that holds replicas makes Longhorn rebuild them onto whatever node is left, and with
`replica-disk-soft-anti-affinity: true` it will happily put BOTH copies of a volume on one disk (the
same-NODE half is `replica-soft-anti-affinity`; both `true` live, per-StorageClass overridable —
Longhorn v1.12.0 `filterDisksWithMatchingReplicas`, read 2026-10-03). Raising
`replica-replenishment-wait-interval` does NOT stop this (measured 2026-09-23). Check replica
placement per volume after any disk pull, and expect to rebalance by hand on refit.

For one WORKER at a time (metal or VM) — a SATA cable, a RAM swap, a BIOS change — the
deterministic path is **`devbox run node-maintenance {preflight|down|up} <node>`**
(`scripts/node-maintenance.sh`; first run: wk-metal-04, 2026-09-06). `preflight` is read-only and
computes "safe to pull the plug": node Ready + Talos API reachable; **no degraded attached Longhorn
volume anywhere**; every ATTACHED volume with a replica on the node has a running sibling
elsewhere (FAIL — the drain would block on it); a DETACHED volume whose last replica is stopped on
the node is a WARN — its data is offline for the window and returns with the disk, and the drain
is allowed because the cluster runs `node-drain-policy=allow-if-replica-is-stopped`
(`tofu/longhorn.tf`, 2026-09-09: the default `block-if-contains-last-replica` blocked thinkcentre's
window on two detached replica-1 transcripts volumes — replica-1 classes are by design);
an ATTACHED last replica and any ride / Argo Workflow / coordinator pod are the **settle** class:
**`settle`** cordons the node, waits for transient consumers to finish (bare pods, Jobs,
Workflows, anything in an agent namespace; ≤ `SETTLE_TIMEOUT` 3600 s) and MOVES a last replica a
long-lived pod holds (StatefulSet/Deployment: `numberOfReplicas`+1 → rebuild elsewhere → delete
the local replica → restore the count; `DRY=1` reports instead of acting). `down` runs it before
the drain, so a drain is never left to block on Longhorn's PDB (operator direction 2026-09-09);
no volume attached on the node; then the workload read — StatefulSet pods, Argo/agent ride pods
and single-replica Deployments are WARNs (`FORCE=1` accepts them). `upgrade` needs no `FORCE`: it drains BEFORE the install
(each workload's PDB + controller decides when it leaves — CNPG switches its primary over), so the
WARNs are informational there, and the fleet floors are never forceable. `down` runs preflight, cordons,
drains (DaemonSets ignored), confirms Longhorn's node view, then `talosctl shutdown` and waits for
NotReady. `up` sends WoL from pve for a metal node (MAC from `opnsense/dnsmasq-dhcp.py`), waits
Ready, uncordons, then waits until the Longhorn node is Schedulable and every attached volume is
healthy again. Replicas on the node go degraded for the window; Longhorn starts rebuilding them
elsewhere after `replica-replenishment-wait-interval` (600 s) — a longer window just means a
re-sync when the node returns. **Control planes take the same verbs** (`down`/`up`/`upgrade <cp>`):
the script hands them to `scripts/controlplane-upgrade.sh <cp> <verb>`, which adds the CP gates —
three Ready CPs, odd healthy etcd, another API endpoint, clean Cilium, an etcd snapshot, and on
`down` an etcd leadership forfeit when the target leads — then re-enters the shared verb; `up`
ends with the etcd-membership and Cilium post-checks (the one sanctioned ds/cilium roll). The
Talos API VIP moves on the graceful shutdown by itself (a few seconds of API blip).

**The window also declares itself to the alert path, in two halves that cover different label
shapes** (FU-230; `SILENCE=0` opts out of both). `settle`/`down` open Alertmanager silences keyed on
`node`, `instance`, the node's pod names and — on a zone node — the Garage health set, and `up`
TAILS them 20 min past Ready (plus a fresh silence over the node's current pod names — a reinstall
mints new ones), because what the window caused fires up to its `for:` after the node is back
(FU-230, 2026-10-09). They cannot reach the rollout class at all: `KubeDaemonSetRolloutStuck` and
kin carry neither `node` nor `instance`, and the pod that goes Pending is minted AFTER the silence.
So the same acts also open a **declared window** ([`agents/seat-window.sh`](../agents/seat-window.sh)
→ a ConfigMap the responder reads, [glossary](glossary.md)) naming those alert NAMES: a named
`now` alert gets a ~10-min grace for a **window claim** before the responder triages it with the
window in its brief ([roles.md §responder](agents/roles.md)). Declare one by hand for work this
script does not drive (a cable): `bash agents/seat-window.sh open --reason "…" --alerts A,B --hours 3`,
then `close --node <n>` (or `--id`); `claim`/`renew` as in the
[maintenance-window skill](../.claude/skills/maintenance-window/SKILL.md); `list` shows what is live
and what is in its tail.

Two lessons from the first run:

- **WoL does not survive an AC cut.** The NIC is armed by the previous boot and only on standby
  power — a box that was unplugged for the work needs the button once. `up` says so after 120 s
  without a ping and keeps waiting.
- **Replaced replicas leave orphans on the returning disk.** During a window longer than
  `replica-replenishment-wait-interval` Longhorn rebuilds the node's replicas elsewhere and the
  old directories come back as `orphans.longhorn.io` — still counting as used space. wk-metal-04's
  141G stale Garage copy pushed the disk under the 25 % minimum-free rule and blocked the Garage
  volume's own rebuild onto it ("insufficient storage") until the orphans were deleted.
  `orphan-resource-auto-deletion=replica-data` (tofu/longhorn.tf) now removes them after 300 s;
  `up` lists whatever is left and `DELETE_ORPHANS=1` removes them once every volume is healthy.

### Retire a node from cluster duty (decommission)

The reverse of the onboarding list (`.claude/skills/onboard-metal-node`) — the same "nothing
fails when you skip it" property applies, so it is a checklist. First run: `thinkcentre`,
2026-09-12 (it left to be the R12 management-box pilot). Order matters where noted.

1. **Storage out first.** Evict the node's Longhorn replicas and let them rebuild elsewhere —
   ⚠ check the TARGET capacity before starting, because `replica-soft-anti-affinity=true` means
   a tier without room silently CO-LOCATES both copies of a volume instead of refusing:
   ```bash
   K="devbox run -- kubectl --kubeconfig tofu/kubeconfig"
   $K -n longhorn-system patch nodes.longhorn.io <node> --type=merge \
     -p '{"spec":{"allowScheduling":false,"evictionRequested":true}}'
   # watch to zero (thinkcentre: 16 replicas, 3 min 19 s), degraded must stay 0
   $K -n longhorn-system get replicas.longhorn.io -o json | jq '[.items[]|select(.spec.nodeID=="<node>")]|length'
   ```
   Then the co-location check — **no volume may have two running replicas on one node**:
   ```bash
   $K -n longhorn-system get replicas.longhorn.io -o json | jq -r \
     '[.items[]|select(.status.currentState=="running")]|group_by(.spec.volumeName)[]
      |{v:.[0].spec.volumeName,n:[.[].spec.nodeID]}|select((.n|unique|length)!=(.n|length))|.v'
   ```
2. **De-declare it in the inventory, and apply BEFORE the node object is gone.** In
   `machines/machines.yaml` remove the Talos flags (`talos_metal_node`, `install_disk`,
   `longhorn_disks`, `pin_hostname`, `zone`) — keep the entry itself if the box still exists; it
   is the machine inventory, not a cluster list — then `devbox run -- python3 machines/generate.py`
   and drop the node from `local.longhorn_zones` (`tofu/longhorn.tf`) if it was a storage node.
   `devbox run mgmt-tf -- plan` must show exactly the node's own destroys (its
   `talos_machine_configuration_apply` + `kubernetes_labels`); the label destroy PATCHes the live
   node, so run it while the node object still exists.
   ⚠ **Read the plan for OTHER nodes' updates**: a parked, already-applied declaration PR makes a
   plan want to push a stale config to a different box (2026-09-12: master's hp-01 config predated
   PR#1606 and an apply would have dropped the 7600p mount that had just taken evicted replicas).
   Merge that PR and rebase first.
3. **Drain + shut down with the alert window declared:**
   `FORCE=1 devbox run node-maintenance down <node>` (§Single worker maintenance window — it
   silences the node's alerts, so the retirement does not cost the responder lane a session).
4. `kubectl delete node <node>` — the `nodes.longhorn.io` CR is auto-GC'd with it (verify).
5. **BGP neighbour out.** Drop the IP from `bgp_node_ips` in `ansible/group_vars/opnsense.yml`,
   then DELETE the live object — the role is create-if-absent, so re-running the playbook reports
   `changed=0` and leaves the neighbour configured (same class as §Retire a per-name HTTPS entry).
   A one-shot play with `oxlorg.opnsense.frr_bgp_neighbor: {peer_ip: <ip>, match_fields: ['ip'],
   state: absent}`, then verify against the router:
   `curl -sk -u "$K:$S" https://192.168.2.1/api/quagga/bgp/get | jq '.bgp.neighbors.neighbor'`
   → one entry per remaining node, nothing else. A neighbour with no cilium-agent behind it sits
   `active`/`connect` forever, which looks exactly like the onboarding miss the list prevents.
6. **The DHCP reservation and the smart plug STAY** if the box stays on the LAN (`opnsense/`,
   `homeassistant/`) — the machine still needs an address and a power path. Remove the MAC from
   §WoL recovery above (that list is for cluster recovery) and never re-add a Matchbox group for
   it (`tofu/provisioning/flags.local.tf`, the gitignored flag file) unless you intend a reinstall.
7. **The doc rows the onboarding list names**, in reverse: `docs/provisioning.md`,
   `tofu/README.md`, `docs/network-physical.md`, `docs/storage-ledger.md` (tier tables + a ledger
   row for the eviction), `SERVICES.md` (if a tier or service changed), `ROADMAP.md`. The
   power/benchmark rows STAY — the box still draws watts.

### Re-imaging a node (change install extensions)

Metal nodes and nocloud VMs upgrade in place when passed their exact declared installer. Use
`scripts/node-maintenance.sh upgrade <node>`; it handles the control-plane endpoint, drain and
reboot, and verifies both version and schematic after rejoin. A schematic change is refused unless
`ALLOW_SCHEMATIC_CHANGE=1` explicitly makes the operation a re-image. The current metal schematic
is `image.tf` `talos_image_factory_schematic.metal` (iscsi-tools + util-linux-tools, no
qemu-guest-agent — the latter hung the boot on bare metal).

### Recreating a Talos VM (a tofu replace) — `-exclude`-shaped, never `-target`

Rare since nocloud VMs upgrade in place (§Re-imaging above, ADR-014 as amended). When a VM must be
recreated (a pending `proxmox_virtual_environment_vm` replace — a new seed `file_id`, a disk
change), do it one VM at a time, and **apply exactly the plan you read**: `mgmt-tf apply` takes a
plan id only (#1827), so the scope rides inside the plan.

**A worker VM goes through the verb** (attended, since 2026-12-09; its status is in
[`management-box.md` §The capability ledger](management-box.md#the-capability-ledger--what-the-box-has-been-tested-doing-on-its-own-fu-097)):

```bash
# 1. plan it (either shape below), READ it, keep the id
devbox run mgmt-tf -- plan '-replace=proxmox_virtual_environment_vm.node["wk-02"]' \
                           '-replace=talos_machine_configuration_apply.node["wk-02"]'
# 2. every refusal check, nothing touched
DRY=1 devbox run node-maintenance -- recreate wk-02 <plan-id>
# 3. the run: window → down → apply → config → up → verify → close
devbox run node-maintenance -- recreate wk-02 <plan-id>
# 4. afterwards: `No changes`, or only in-place no_reboot config updates; its apply restamps the box
devbox run mgmt-tf -- plan
```

The plan shapes it accepts, what it refuses, its exit codes and env are in the verb's own comment
([`scripts/node-maintenance.sh`](../scripts/node-maintenance.sh) §recreate). Two shapes: **`-replace`
on the VM and on its config apply** when nothing else is pending in the root (an nx-02 VM's address
is `.nx02_node["<vm>"]`), or the **`-exclude` shape of step 2 below** when the VM's replace is
already pending beside other changes — then also exclude the VM's own
`talos_machine_configuration_apply`, and the verb finishes the fresh VM out of maintenance mode
itself. A control plane is refused: its recreate is an etcd membership change and has no verb. A
run that stops after acting leaves its window open and prints the hand step that is left;
`node-maintenance -- recreate-config <vm>` is step 5 below as code.

**By hand** — what the verb does, and the fallback when it stops:

1. **Read placement first** — Longhorn replicas and CNPG instances on the VM (the
   `node-maintenance.sh preflight <vm>` output), and the hypervisor's thin pool
   (`pve_lvm_thin_pool_data_percent`, §Reclaiming thin-pool space below). Open a window
   (`/maintenance-window`) and drain it (`node-maintenance.sh down <vm>` for a worker).
2. **Plan with `-exclude` on everything else that has a pending change:** every OTHER VM instance
   with a pending replace, `talos_machine_configuration_apply.metal`, and
   `kubernetes_node_taint.ephemeral`:
   `devbox run mgmt-tf -- plan -exclude='proxmox_virtual_environment_vm.node["wk-01"]' … -exclude=talos_machine_configuration_apply.metal -exclude=kubernetes_node_taint.ephemeral`.
   The plan must replace ONLY that VM and its dependants; anything else is an abort.
3. **Never `-target` a config apply while any VM has a pending replace.** `-target` pulls
   dependencies at RESOURCE granularity: `talos_machine_configuration_apply.node` depends on the
   whole `proxmox_virtual_environment_vm.node`, so every pending VM replace comes along (three
   workers were replaced that way on 2026-09-16). `-target` and `-exclude` cannot be combined, and a
   `-replace` beside `-exclude` is ignored silently.
4. `MGMT_YES=1 devbox run mgmt-tf -- apply <plan-id>`.
5. **If the fresh VM sits in maintenance mode** (the config apply did not land): finish it outside
   the tofu graph — `devbox run node-maintenance -- recreate-config <vm>`, or by hand: render its
   config on the box —
   `echo 'nonsensitive(data.talos_machine_configuration.node["<vm>"].machine_configuration)' | devbox run mgmt-tf -- console > <scratch>/<vm>.yaml`
   (0600; strip the console's `<<EOT`/`EOT` lines; never print it: it carries the cluster's keys) — then
   `talosctl apply-config --insecure -n <ip> -e <ip> -f <scratch>/<vm>.yaml`, then shred the file.
6. `node-maintenance.sh up <vm>`, then a full `mgmt-tf -- plan`: `No changes`, or only in-place
   `no_reboot` config updates (the box loop applies those). Close the window.

Incident: [`2026-09-16-targeted-apply-replaced-three-vms.md`](incidents/2026-09-16-targeted-apply-replaced-three-vms.md) (FU-248).

### Class-6 bump: Cilium — attended, evidence-bracketed (FU-319)

**This recipe is for a Cilium MINOR or MAJOR** (and for a values change of the release). A **patch**
upgrade is the box's own (operator 2026-12-27): its `apply_helm` row admits `X.Y.Z → X.Y.Z'` only and
runs the bracket of [`management-box.md`](management-box.md) §The Cilium row — while that row is
`mode: shadow` the box only reads a merged patch and refuses it, and a patch is run through steps 1–5
here like any other. A minor or major the box refuses (`helm-bump`), whatever the row's mode, so
the seat runs it with the operator present (first run: 1.19.10, 2026-10-31 — clean: 28 pods, 0 restarts,
BGP 20/20 within 2 min). Read the target minor's [upgrade notes](https://docs.cilium.io/en/v1.20/operations/upgrade/)
first; the PR carries every set member they require (1.20: Gateway API CRDs ≥ v1.6.1 —
`argocd/platform/gateway-api-crds.yaml` header) and a `helm template` diff of `cilium-config` rendered with
the live values (`helm get values cilium -n kube-system`) for both versions — a schema error or an
unexplained key is a STOP before the window.

1. **Pre-flight, cluster at rest:** `devbox run maint cilium-check` exit 0; `cilium-dbg status --brief`
   in an agent; `cilium-dbg bgp peers` on every agent — the established count is the baseline (every
   peering node × both router nodes; CPs do not peer, [`bgp.md`](bgp.md)); no `CiliumBGP*` alert;
   Longhorn volumes healthy, Garage 3/3. Upstream tests up- and downgrades only from the old minor's
   NEWEST patch — behind it, step there first through the same path (a pushed branch planned with
   `MGMT_REF=origin/<branch>`); that patch is also the rollback target.
2. **Upstream preflight** inside `devbox run maint -- open --reason "cilium <new> preflight"`:
   `helm template cilium/cilium --version <new> -n kube-system --set preflight.enabled=true --set agent=false --set operator.enabled=false --set k8sServiceHost=localhost --set k8sServicePort=7445 > pf.yaml`,
   `kubectl create -f pf.yaml`; the `cilium-pre-flight-check` DaemonSet READY = the cilium pod count and
   its Deployment 1/1 (else read `cnp-validator`); `kubectl delete -f pf.yaml`; `check`; `close`.
   Watch: `maint -- watch --id <id>` as a line-streaming Monitor ([GAPS](../.claude/skills/GAPS.md) maintenance-window-G8).
3. **Arm** the bump PR — for a MINOR this step is the operator's own act on a `major` PR with the
   migration-lens read in its body ([`dependency-upgrades.md`](dependency-upgrades.md) row 6's merge gate):
   a hand merge fails `require_code_owner_review` (the reviewer takes ARMED PRs only,
   [`merge-path.md`](agents/merge-path.md) §Chosen design), and unarmed, strict checks on a moving master
   force an `update-branch` + re-check loop and a sentinel `+0 ~1 -0` re-read per head. Safe: the merge is not
   the deploy edge (the box refuses a minor or major — `helm-bump`; the sentinel's comment on the PR says
   "the box will NOT apply it after merge") — unlike the Kubernetes bump, whose merge IS in the box's allowlist (its window
   opens WITHOUT `--admit-apply` first). Set members Synced/Healthy (`argocd app get gateway-api-crds`) first.
4. **Plan + apply:** `devbox run mgmt-tf -- plan` must show exactly one change — `helm_release.cilium`
   updated in place, version old → new (read it: `mgmt-tf -- show -json /var/lib/mgmt/plan/<id>.bin`,
   values in clear — jq, never paste) — then `devbox run helm-evidence -- run <plan-id> --label cilium-<new>`
   (its own declared window; refuses beside another; the plan from `origin/master` stamps the box). Its
   health compare exits 2 on ANY new alert, other stacks' too, so the window usually stays open: classify
   each (Cilium-family = STOP; foreign = note, hand to the responder), then `maint -- close --force --id <id>`.
   The record's Garage copy needs `HELM_EVIDENCE_S3_KEY_ID`/`_SECRET` (wallet `helm-evidence-key-id`/`-secret`),
   absent in the jail: `scripts/helm-release-evidence.sh upload <dir>` at wind-down.
5. **Watch the roll** (DaemonSet, `maxUnavailable: 2`): `kubectl -n kube-system rollout status ds/cilium`,
   operator + hubble-relay Ready, BGP back to baseline, an LB VIP answering (follow the 302 to `/login`:
   `curl -skL -o /dev/null -w '%{http_code}' https://grafana.teststuff.net` → 200), `cilium-check` 0, verdict clean.
   **STOP** (window stays open, operator decides): an agent not Ready 10 min after its turn; BGP below
   baseline after the roll; `cilium-check` exit 2 after one `rollout restart ds/cilium` (FU-258's
   recovery) or exit 3; the verdict bad; a Gateway listener not `Programmed`.
6. **Rollback** = `git revert` the bump commit's version line only (GitOps set members newer than
   the old minor needs may stay — 1.6.x CRDs serve every version 1.19 reads), then steps 4–5 again.
   Upstream supports rollback between consecutive minors (the guide's §Downgrading: `helm rollback` /
   `rollout undo`); a 1.20-only feature already in use makes it a STOP, not a revert.
7. **Regenerate the vendored Cilium CRD schemas** after a MINOR bump — `manifest-lint` validates against
   them offline ([`scripts/schemas/README.md`](../scripts/schemas/README.md) §Re-generation trigger).
8. **Soak — 24 h before the next class-6 step:** `cilium-check` clean at +1 h and +24 h, BGP at baseline, no
   `Cilium*` alert.

### Class-6 bump: Kubernetes — `talosctl upgrade-k8s` inside a window that holds the box (FU-319)

**The merge is the deploy edge — never arm this PR outside a window.** `kubernetes_version`
(`tofu/variables.tf`) renders into every node's machine config (`tofu/talos.tf`, `tofu/metal.tf`):
the apiserver, controller-manager and scheduler images on the three control planes, the kubelet
image on all 14 nodes (kube-proxy is disabled). A bump is one in-place `no_reboot`
`talos_machine_configuration_apply` per node, all inside the box's allowlist with the control-plane
toggle on ([`management-box.md`](management-box.md) §Talos config applies). Merged with no window
open, the box applies them in ONE parallel apply: every apiserver restarts together (an API outage,
and FU-258's trigger on every node at once) and kubelets can land before their apiserver, which the
[skew policy](https://kubernetes.io/releases/version-skew-policy/) forbids. So the PR stays a DRAFT,
and the roll is Talos's own [`talosctl upgrade-k8s`](https://docs.siderolabs.com/kubernetes-guides/advanced-guides/upgrading-kubernetes)
(control planes one at a time, then each kubelet, then the bootstrap manifests; resumable), run
inside a window opened WITHOUT `--admit-apply`, which holds the apply loop (management-box.md
§Declared windows hold the apply loop). When the window closes the box applies the merged config
as a content no-op. `mgmt-reconcile` has no part (it rolls Talos install versions). Run history:
the [capability ledger](management-box.md#the-capability-ledger--what-the-box-has-been-tested-doing-on-its-own-fu-097), row "Kubernetes version".

**A patch and a minor run the same steps.** A minor adds three things, the first two from the
merge gate of [`dependency-upgrades.md`](dependency-upgrades.md) row 6: it is a `major` PR — a
migration-lens read ([`agents/lenses/migration.md`](../agents/lenses/migration.md)) in the body, merged by the
operator; the recreate-from-git drill (step 1 — recorded for minors only, so a patch skips it); and
it has no rollback (step 7). Prove the recipe on the running minor's newest patch before a minor.
The bump PR moves `kubernetes_version` and everything rendered from it: re-run
`devbox run -- python3 machines/generate.py` and `devbox run dependency-coverage -- --offline`.

0. **Pre-flight, cluster at rest** — all read-only, results into the PR body:
   - `devbox run -- talosctl -n <cp-ip> upgrade-k8s --to <v> --dry-run` exits 0. It checks every
     node's Talos against the target (the [support matrix](https://docs.siderolabs.com/talos/v1.14/getting-started/support-matrix)
     as code) and, for a minor, removed component flags and API versions. READ its manifest phase:
     every run re-applies Talos's bootstrap manifests, so it can roll CoreDNS and prune objects
     (2026-12-27: CoreDNS 1.14.2 → 1.14.7; the leftover `kube-proxy` ServiceAccount and
     ClusterRoleBinding pruned).
   - The deprecated-API read on EACH control plane — the counter is per apiserver:
     `devbox run -- kubectl --kubeconfig tofu/kubeconfig --server https://<cp-ip>:6443 get --raw /metrics > <scratch>/<cp>.txt`, then grep
     `apiserver_requested_deprecated_apis` in the file (a failed read is not an empty answer). No
     series may carry a `removed_release` at or below the target.
   - A minor: the running Cilium minor's e2e list covers the target
     ([compatibility](https://docs.cilium.io/en/stable/network/kubernetes/compatibility/)), or the PR
     states that the operator's merge accepts the untested pair.
   - `devbox run maint cilium-check` exit 0; a full `devbox run mgmt-tf -- plan` of master reads
     `No changes`; the pushed branch's plan (`MGMT_REF=origin/<branch> devbox run mgmt-tf -- plan`)
     is exactly one in-place config apply per node and nothing else.
1. **Minor only — the recreate-from-git drill on `wk-03`** (the removable CI tier: no Longhorn, no
   kata), BEFORE the bump window: the verb opens its own window and refuses beside another, and
   once the bump is merged every other node's pending config apply is a change outside its scope.
   Shape A of [§Recreating a Talos VM](#recreating-a-talos-vm-a-tofu-replace---exclude-shaped-never--target)
   from master: plan with `-replace` on `proxmox_virtual_environment_vm.node["wk-03"]` and on
   `talos_machine_configuration_apply.node["wk-03"]` (never `-target`), read it, then
   `DRY=1 devbox run node-maintenance -- recreate wk-03 <plan-id>` and the same without `DRY=1`.
   PASS = exit 0 with its window closed: the fresh VM took its config from tofu, is Ready with its
   label and taint, and an ARC job ran there. A stop that needs `recreate-config` or any hand step
   = drill FAIL: record it, finish the node by hand, and the minor waits for the operator's word.
   The verb's own tail is unproven live (the ledger row "Talos worker VM recreate"), so this run is
   also its first proof. Afterwards a full `mgmt-tf -- plan` reads `No changes` again.
2. **Open the window:** `devbox run maint -- open --reason "kubernetes <v>"` — no `--admit-apply` —
   with `maint -- watch --id <id>` in the background. The window is a 30-minute lease that the
   watch renews every tick (`check` and `maint -- renew --id <id>` renew it too); a lapsed lease
   is no longer a live window, so the box's next tick applies master to every node — mid-roll,
   that is the split-state hazard of step 7. The guard: keep the watch alive for the whole run and
   read `until` in `devbox run maint -- list` before any pause; if the session must stop,
   `--hours <n>` on `open` sets a fixed floor under the lease (a renewal never shortens it). A
   lapsed window cannot be renewed — open a new one at once, again without `--admit-apply`.
   Then the etcd snapshot — disaster recovery only (step 7):
   `mkdir -p -m 700 ~/.claude/etcd-snapshots`, then
   `devbox run -- talosctl -n <cp-ip> etcd snapshot ~/.claude/etcd-snapshots/etcd-pre-<v>.db`, and
   check the file is not empty — a directory that outlives the session, never a scratch directory
   or a checkout (the file holds every cluster Secret); shred it when the soak closes.
3. **Merge, inside the window only.** Mark the PR ready and arm it (a hand merge fails the
   code-owner rule, and the reviewer takes armed PRs only — §Class-6 bump: Cilium step 3); for a
   minor this step is the operator's own act, not the seat's. Arming is not
   merging: if the review or CI stalls, or the run is given up before the merge, FIRST
   `gh pr merge <n> --disable-auto` and `gh pr ready <n> --undo`, and only then close the window —
   an armed PR left behind merges later with no window open. After the merge the box's next tick
   must DEFER: `mgmt_apply_deferred_window` = 1, or the `DEFERRED` line in
   `journalctl -u mgmt-apply` on the box. No deferral = STOP before step 4.
4. **Control planes:** `devbox run -- talosctl -n <cp-ip> upgrade-k8s --to <v> --upgrade-kubelet=false --with-docs=false --with-examples=false`
   (the last two keep the node config as tofu renders it). It restarts each apiserver in turn —
   then `devbox run maint cilium-check` (exit 2 → one `rollout restart ds/cilium`, FU-258) and
   `devbox run maint -- check`.
5. **Kubelets:** the same command without `--upgrade-kubelet=false` (the control-plane components
   read as done and are skipped). Then every node reports `<v>` in
   `devbox run -- kubectl --kubeconfig tofu/kubeconfig get nodes`, `cilium-check` 0, `maint -- check` clean.
6. **Close — only when every node runs the version master declares.** Closing releases the box,
   which applies master's version to all nodes in one parallel apply; that is a no-op only if
   they already run it. Three reads, all three required:
   - kubelets: `devbox run -- kubectl --kubeconfig tofu/kubeconfig get nodes` — the VERSION column
     of all 14 nodes is the declared version;
   - control-plane components:
     `devbox run -- kubectl --kubeconfig tofu/kubeconfig -n kube-system get pods -l tier=control-plane -o custom-columns=POD:.metadata.name,IMAGE:.spec.containers[0].image`
     — nine pods (apiserver, controller-manager, scheduler × three), every image tag the declared version;
   - a full `devbox run mgmt-tf -- plan` of master: after a completed roll, exactly the in-place
     config applies of step 0 and nothing else; after a move back (step 7), `No changes`. The
     plan cannot show that an apply is a no-op (`machine_configuration_input` is sensitive) — the
     two reads above are that proof.

   Then `devbox run maint -- close`; the box applies the config as no-ops, and its post-check
   must read clean. `kubectl` follows on its own: the weekly `devbox-update` stamp rebinds
   `version-sets/devbox.lock` to the new fleet minor, and `VersionSetKubectlSkew` tolerates one
   minor either way until then ([`dependency-upgrades.md`](dependency-upgrades.md) §Version SETS).
7. **STOP** (operator decides): `upgrade-k8s` fails again after one resume (the same command — it
   continues where it stopped); `cilium-check` exit 2 after one roll, or exit 3; a node NotReady
   for 10 min; any `maint -- check` regression; CoreDNS not back to its replica count.
   **A STOP leaves a split state, and the window is the only thing holding the box.** Master
   declares one version, some nodes run another; a window that closes or lapses there lets the
   box apply master's version to every node at once. With the bump on master that is the parallel
   apiserver restart of the intro; with the revert on master and any node already rolled it is a
   downgrade of that node — for a minor, a control-plane downgrade. So the window is never
   closed and never left to lapse until step 6's three reads pass. Merging the revert does not
   make it safe to close; only the nodes matching master does. Two exits:
   - **A patch — forward or back.** Forward: fix the cause, finish steps 4–5, close by step 6.
     Back: FIRST move every rolled node back, steps 4–5 with `--to <old>` (`upgrade-k8s` accepts
     a move back inside one minor — dry-run 2026-12-27; never done live), THEN merge the revert
     of the bump commit, then step 6's reads against `<old>`, then close.
   - **A minor — forward only.** A rolled control plane has no way back: a control-plane minor does
     not downgrade (only inside a
     [KEP-4330](https://github.com/kubernetes/enhancements/tree/master/keps/sig-architecture/4330-compatibility-versions)
     emulated-version two-step, which `upgrade-k8s` is not). The window stays open, renewed, for
     as long as the forward fix takes, and the revert is never merged while any control plane
     runs the new minor. If the STOP came before step 4 touched a node, the revert may be merged
     and the window closed by step 6's reads against `<old>`. The step-2 snapshot is disaster
     recovery for a lost etcd (Talos's
     [etcd recovery](https://docs.siderolabs.com/talos/v1.14/build-and-extend-talos/cluster-operations-and-maintenance/disaster-recovery),
     never run on this cluster), not a way back to the old minor: it does not change a component image.
8. **Soak — 24 h before the next class-6 step:** `cilium-check` clean at +1 h and +24 h,
   `MgmtNode*Drift` quiet, no new alert.

### Replacing a ci-runner VM — drained, one at a time

A replace is now always **deliberate**. Since FU-306 (2026-10-14) an edit to
`tofu/templates/ci-runner-cloud-init.yaml.tftpl` re-renders the snippet and replaces **no** VM —
both VMs ignore `initialization[0].user_data_file_id` (`tofu/ci-runner.tf`) — so the new snippet
lands at the next recreate (the box's own since 2026-11-14, below) and a hand replace must be planned
with `-replace`. The box refuses a replace to a human apply. By hand, do one VM per plan, through `scripts/runner-maintenance.sh`
([`management-box.md`](management-box.md) §Non-Talos VMs: the runner verb):

1. Plan the one VM with `-replace` — for ci-runner-02:
   `devbox run mgmt-tf -- plan -replace='proxmox_virtual_environment_vm.ci_runner_02[0]'`
   (for ci-runner-01, `…vm.ci_runner[0]`). Read it: exactly **one**
   `proxmox_virtual_environment_vm` change — that VM's replace — plus the re-rendered snippet
   file(s) and whatever residue master already carries. ⚠ Never put `-replace` beside `-exclude`:
   this repo measured that pair as silently ignored (§Recreating a Talos VM above, incident
   [`2026-09-16-targeted-apply-replaced-three-vms.md`](incidents/2026-09-16-targeted-apply-replaced-three-vms.md)).
2. `devbox run runner-maint -- run <plan-id> ci-runner-02`. It refuses unless the plan's only VM
   change is that VM's replace. It opens its own window, drains both slots (waits for the
   running jobs, ≤ `DRAIN_TIMEOUT` 60 min), applies, waits for `verify` (both slots online with
   their labels and the exporter `up`, ≤ `VERIFY_TIMEOUT` 30 min), and closes the window on a clean
   compare. A failure leaves the window open. Evidence lands in `~/.claude/runner-maintenance/`.
   It silences the VM's alerts and the job-wide `TargetDown` for the run. A failed run leaves them
   in place; `runner-maint -- silence-close <vm>` expires them once you have finished by hand.
3. The other VM the same way, then a full `mgmt-tf -- plan` of master applied by its id, which
   stamps the apply loop's baseline (a scoped apply does not).

The box runs steps 1–3 itself, one VM per tick, while `apply_vm_recreate.main`
is `on` (since 2026-11-14 — the capability ledger row) ([`management-box.md`](management-box.md) §Non-Talos VMs: the
runner verb). It scopes with `-target` so the other VM's snippet stays pending; the unscoped
`-replace` plan above re-creates both snippets, so after it the box no longer sees the other VM's
pending seed — finish both by hand.

By hand: `runner-maint -- drain|undrain|verify|silence-close <vm>`. Exits: 0 ok, 1 failed after acting,
2 refused with nothing touched, 3 refused before a window.

### Reclaiming thin-pool space from a Talos VM
Deleting data inside a Talos VM does **not** return blocks to the hypervisor's LVM thin pool.
Nothing in the guest issues TRIM, so the pool only ever grows — wk-02's guest held 118G while its
thin volume was 96.95% allocated, and pve's pool reached **99.14%** (at 100% every VM on that pool
goes read-only together).

**Which box and which pool — read this off the alert, do not assume.** There are two hypervisors,
each with its own pool, and a trim on one returns nothing to the other. Every `PveThinPool*` alert
carries `host` / `vg` / `lv`; the pairs today are:

| `host` | ssh | VG / pool LV | Talos VMs on it |
|---|---|---|---|
| `pve` | `192.168.2.3` | `pve` / `data` (Proxmox storage `local-lvm`) | cp-01, wk-01, wk-02, wk-03 (+ ci-runner-01, not a k8s node) |
| `nx-02` | `192.168.2.59` | `nvme-thin` / `data` (Proxmox storage `nvme-thin`) | cp-02, wk-04 (+ ci-runner-02, not a k8s node) |
| `nx-02` | `192.168.2.59` | `pve` / `data` (Proxmox storage `local-lvm`, 300 G, mirrored) | no Talos VM — only CT 220, the backup Garage, whose 400 G disk is larger than the pool. The VM recipe below does not apply: free space inside Garage (expire backups), [the boot mirror](#nx-02s-boot-mirror-lvm-raid1) |

Below, `<host>`, `<vg>` and `<vmid>` are that row's values; the worked numbers are pve's.

Two prerequisites, then the trim:

1. **`discard=on` on the disk** (`ssd=1` too, it makes the guest advertise TRIM support). Set by
   tofu on every VM (`proxmox.tf` / `nx02.tf`), so this is a check, not a step — but it is a
   PENDING change when newly set: it needs a VM stop/start, not just a config write. `qm reboot`
   applies it.
   ```
   qm set <vmid> --scsi0 <storage>:vm-<vmid>-disk-0,...,discard=on,ssd=1   # e.g. 8112 / local-lvm
   qm pending <vmid> | grep scsi0     # cur == new once applied
   ```
2. **Run `fstrim` from a privileged pod on the node.** This is the part that surprises:

   **This is automated since 2026-08-25** — `argocd/resources/node-fstrim/` runs exactly this,
   twice daily on every pool VM (both hypervisors), with a reactive guard every 15 min above 79 %,
   and alerts if it stops (`NodeFstrimStale`). Reach for the manual form below only for a one-off
   on a node the CronJob does not cover (ci-runner-01) or when you need the reclaim NOW.

   ```
   kubectl run <node>-fstrim -n kata-spike --image=alpine:3.20 --restart=Never \
     --overrides='{"spec":{"nodeName":"<node>","tolerations":[{"operator":"Exists"}],
       "containers":[{"name":"fstrim","image":"alpine:3.20","command":["fstrim","-v","/hostvar"],
       "securityContext":{"privileged":true},
       "volumeMounts":[{"name":"hostvar","mountPath":"/hostvar"}]}],
       "volumes":[{"name":"hostvar","hostPath":{"path":"/var","type":"Directory"}}]}}'
   ```
   Use a namespace with `pod-security.kubernetes.io/enforce: privileged` (`kata-spike`,
   `longhorn-system`, `monitoring`). Verify on the node's OWN hypervisor:
   `ssh root@<host-ip> lvs -o vg_name,lv_name,data_percent`.

⚠ **Two approaches that look right and do NOT work** (both tried 2026-08-07, keep them dead):
- **`qm guest cmd <vmid> fstrim`** returns `{"paths": []}` and trims nothing. Talos' qemu-guest-agent
  does not enumerate the guest's filesystems — `qm agent <vmid> get-fsinfo` returns `[]`.
- **Mounting the guest partition on the hypervisor** (`losetup -P` + `mount /dev/loopNp5`) fails:
  `XFS: Superblock has unknown incompatible features (0xc0)` — Talos formats EPHEMERAL with XFS
  feature bits newer than the Proxmox kernel can mount. It refuses safely, but note the trap: if
  the mount fails and you run `fstrim` against the intended mountpoint anyway, you silently trim
  the **hypervisor's own root** instead. Check `mount` succeeded before trimming.

There is no `talosctl fstrim`, and Talos' `VolumeConfig` for EPHEMERAL exposes no `discard` mount
option, so this pod is the mechanism. Applies to every VM in the table above.

## CloudNativePG (Postgres)

CNPG `Cluster`s (`infisical-pg`, `forgejo-pg`, `grafana-pg`, `agent-gateway-pg`, and the stack-owned
`oracle-pg` in `oracle-fleet`) run with `enablePodMonitor` + the `cnpg`
PrometheusRule group and Grafana dashboard (`tofu/dashboards/cnpg.json`) — added after forgejo-pg-2
sat as a broken replica for 2.5 days unnoticed (2026-06).

- **Broken-replica recovery** (crash-loop on `pg_rewind: could not find common ancestor of the
  source and target cluster's timelines` after a failover, readiness 500): no data loss if the
  primary is intact — delete the replica's PVC **and** pod so CNPG re-clones it via `pg_basebackup`:
  `kubectl -n <ns> delete pvc <cluster>-N; kubectl -n <ns> delete pod <cluster>-N` (it returns as
  the next instance number, e.g. `-2` → `-3`). If a replica re-diverges, suspect the node it landed on.

## Proxmox host maintenance window (updates + reboot)

The hypervisors (pve and nx-02 — the ansible `pve` group) are deliberately the hand-managed boxes
(boot-from-git covers everything above them); their routine package maintenance is code anyway: `devbox run -- ansible-playbook
ansible/pve-upgrade.yml` (ANSIBLE_CONFIG=ansible/ansible.cfg; SSH key is jail-local). The play
snapshots `/etc/pve` to `~/.claude/homelab-pve-backup/`, runs an IN-MAJOR `apt dist-upgrade`
(8→9-style major jumps are a separate, sources-edit event), and reports REBOOT-PENDING — it
never reboots. The host's thin pool is metered the same way — `devbox run -- ansible-playbook
ansible/pve-node-exporter.yml` puts node_exporter + a textfile timer on both hypervisors (FU-093; alerts
`PveThinPool*`/`PveVmIoError` in `argocd/resources/pve-metrics/`; re-run after a reinstall).
**A VM that reboots itself with nothing in the ring buffer** (wk-03, five times in a week —
homelab#882, `NodeRebootingRepeatedly`) gets a **serial console**: `serial = true` on the node in
`tofu/variables.tf` (→ `serial_device {}` in `proxmox.tf`; Talos already boots with
`console=ttyS0`), applied at a FULL stop/start of the VM — a guest reboot keeps the qemu
process, so pending hardware never lands that way; use `scripts/node-maintenance.sh down <node>`
→ `devbox run mgmt-tf -- plan` then `apply <plan-id>` (the provider starts the stopped VM) → `up <node>`. The host
side is `devbox run -- ansible-playbook ansible/pve-serial-log.yml` (vmid list in
`ansible/group_vars/pve.yml`): a `qemu-serial-log@<vmid>` socat unit on pve appends the console
to `/var/log/qemu-serial/<vmid>.log` (logrotate weekly ×8) — the kernel's last words on a panic
are there, read them with `ssh root@192.168.2.3 tail -n 200 /var/log/qemu-serial/8113.log`. The
chardev takes one client, so `qm terminal <vmid>` needs the logger stopped first.
When a pool VM goes NotReady with its Talos API "no route to host", read the hypervisor FIRST:
`qm status <vmid> --verbose | grep qmpstatus` (`io-error` = paused on a failed write) and
`lvs -o lv_name,data_percent pve`. The reboot is a window (first run: 2026-08-18, ~15 min total outage):

**Watching the HOST boot (nx-02, the BMC boxes):** `devbox run bmc -- nx-02 sol activate` — ipmitool
runs on the management box, the only host on the BMCs' segment ([`management-box.md`](management-box.md)
§MB4 item 7); leave with `~~.`. The BMC password has NO wallet entry yet — it is still the factory
default (pass `IPMI_PASSWORD=…`), rotate + store as `nx-02-bmc-password` under FU-288. It shows POST and BIOS setup — and, since 2026-09-27, the GRUB menu and
the kernel console too (`ansible/pve-serial-console.yml`: `console=ttyS1,115200n8` + GRUB on the
serial unit, per-host via `host_vars/`). Boot-device class for one boot: `chassis bootdev bios|pxe|disk`;
ranking two disks is BIOS setup (`Hard Disk Drive BBS Priorities`), driven over SOL with the
`bios2.py` recipe in the private hardware register (`hardware/docs/nx-6035-g5.md`). pve (the X99
desktop) has no BMC — its console is the monitor.

**The recipe is the verb** — [`scripts/host-maintenance.sh`](../scripts/host-maintenance.sh)
(`devbox run host-maint -- preflight|down|up <nx-02|pve>`; `DRY=1 … down` prints the ordered plan;
attended, [management-box.md](management-box.md) §"Hypervisor: the host verb"). It composes the
per-class verbs; the steps below are what it does, for reading — not for typing.

1. **Pre-flight** (`preflight`, read-only): every guest classified, node-maintenance's preflight
   per Talos guest, the CP's etcd/cilium gates, no Longhorn backup InProgress (nx-02 holds the
   backup target), and — if this host's router node holds `.1` — the partner's `check` green.
2. **Guests down in order, API stays up.** One CP per hypervisor (ADR-133), so quorum rides on the
   other two: runners drained (`runner-maint drain`) + stopped → test VMs → workers
   (`node-maintenance down`) → the CP (`node-maintenance down` → `controlplane-upgrade.sh down`) →
   the LXC(s). After a worker goes down, each next Talos leg first waits (≤`LONGHORN_TIMEOUT`, 1800 s)
   for 0 degraded attached Longhorn volumes — the worker's replicas degrade, node-maintenance's
   preflight refuses any degraded volume, and Longhorn rebuilds on its own (600 s replenishment wait).
3. **The router node LAST**: if it is the CARP MASTER, `router-node.sh carp-maintenance <node>
   enter` first (the partner must read `.1=MASTER` before the VM stops — it may be your own network
   path), then `qm shutdown`; then `poweroff` (or `--reboot`). `up` runs `check` + `leave` after.
4. Every guest but the test VMs carries `onboot=1` and the X99 powers on after AC restore — on
   boot everything self-starts and the cluster reforms with no hands (verified: 10/10 Ready,
   ~10 min plug-out to all-Ready). `up` waits for that (nx-02: BMC power-on from the wallet entry
   `nx-02-bmc-password` once it exists), then runs each verb's `up`/`undrain`/`check`+`leave`.
5. **Post:** `devbox run nodes` all Ready · Longhorn degraded count returns to 0 (replica
   re-sync is normal for ~minutes) · new kernel active (`uname -r`).

⚠ **A host whose root went read-only defeats the verb**: `qm shutdown` writes a task log under
`/var/log/pve/tasks` first and fails, so `down` stops at its first guest. The hand path used on
2026-11-21 (QMP `system_powerdown` per VM, the per-class verbs, `carp-maintenance enter`, sysrq reboot)
is in [`incidents/2026-11-20-nx-02-boot-disk.md`](incidents/2026-11-20-nx-02-boot-disk.md) §Recovery.

### nx-02's boot mirror (LVM raid1)

nx-02's boot SSD left the bus three times (2026-11-20, 12-23, 12-28;
[the incident](incidents/2026-11-20-nx-02-boot-disk.md)). Each time root went read-only and the host
needed hands and a reboot of everything on it. Since 2026-12-28 `pve/root` (96 G) and `pve/swap`
(8 G) are LVM `raid1` across both SATA drives, so one drive may leave and the host keeps writing.

**State (hand-built on the host; nothing in tofu or ansible declares it).**
- Legs: the 960 G SA400 (`…50026B73833874D0`) and a 480 G SA400 (`…50026B77822F08DD`), partitioned
  alike (BIOS-boot, ESP, LVM). GRUB (legacy BIOS) is on both, and `grub-pc/install_devices` names
  both by id (it named the long-gone WD spinner until then).
- The initramfs carries `dm-raid` + `raid1`; `activation_mode` is `degraded` (the LVM default).
- `local-lvm` (`pve/data`, the backup Garage CT 220) is mirrored too since 2026-12-29: a 300 G thin
  pool whose data and metadata sub-volumes are raid1 on both drives. CT 220's disk is declared 400 G
  on that 300 G pool (7 G used); the pool's fill is the number to watch, not the filesystem's.

**Proven 2026-12-29, each drive pulled while running:** the 480 G (07:43:48Z) and the 960 G
(10:31:32Z, with the backup pool on the mirror). Root stayed writable on one leg (`md/raid1 …
Operation continuing on 1 devices`), CT 220 kept writing and every VM stayed up. **Unproven
(attended):** a boot with one drive absent. Both drives are one model: a chassis cause takes both
legs at once.

**A pulled drive that comes back** gets a new letter and LVM shows `refresh needed`. Run the
refresh TWICE per volume (the first pass only re-points the legs; the second revives them from the
write-intent bitmap, a catch-up of seconds):

    lvchange --refresh pve/root && lvchange --refresh pve/root
    lvchange --refresh pve/swap && lvchange --refresh pve/swap
    lvchange --refresh pve/data && lvchange --refresh pve/data     # the pool: its hidden sub-volumes refuse the verb
    dmsetup status pve-root pve-swap pve-data_tdata pve-data_tmeta # each `AA … idle`

**TRIM and write speed (measured 2026-12-28/29, direct I/O).** The kernel has no discard for
either drive (`lsblk -D` 0 B, `provisioning_mode` `full`): both report `Data Set Management TRIM
supported` but neither lists "deterministic read zeros after TRIM", and they sit behind the SAS3008
(IT firmware 16.00.10.00). The weekly `fstrim.timer` runs and trims 0 B.

- Raw ATA TRIM does get through the controller: `hdparm --trim-sector-ranges` on the 960 G turned a
  written marker into zeros and took 480 G of ranges in about a second. On the 480 G the same
  command reported success and the sectors still read their old data (not settled which it was).
  It takes raw sector numbers and nothing checks them: only ever on a scratch LV made over
  unallocated extents, with the address proven first by reading a written marker back at the
  computed LBA (partition start + `pe_start` + first extent × extent size).
- The sustained write floor is the drive model's own, not a trim problem. The 960 G wrote 9 GiB at
  ~400 MB/s and then ~39 MB/s; after trimming 480 G of its free space, 12 GiB at ~400 MB/s and then
  the same ~39 MB/s. The 300 G pool sync onto it ran ~170 MB/s for the first half, ~32 MB/s after.
- The 480 G arrived used and wrote 49 MB/s from the first gigabyte. An ATA secure erase out of the
  mirror (below) brought the burst back (480 MB/s over 4 GiB) and its 104 G sync took 14 min against
  63 min; what it sustains past the burst is not measured.

      hdparm --user-master u --security-set-pass erase /dev/disk/by-id/<drive>
      hdparm --user-master u --security-erase erase /dev/disk/by-id/<drive>   # 5 min 16 s on the 480 G

- The drive write cache is not a factor: both drives attach with it OFF (`sd … Write cache:
  disabled`, logged at hot-plug before the host sets anything; drive or controller, not determined)
  and the erased 480 G wrote 480 MB/s with it off, 482 MB/s with it on.

Every mirrored write waits for both legs, so anything that writes more than ~10 GiB in one go to
root or the backup pool runs at ~35–40 MB/s.

**Read the mirror.**

    lvs -a -o lv_name,segtype,sync_percent,lv_health_status,devices pve

`lv_health_status` empty = whole; `partial` = a leg is gone; `refresh needed` = a leg came back.

**Replace a leg** (the new drive is `/dev/sdN`; check its serial first, never trust the letter):

    sgdisk -a 1 -n1:34:2047 -t1:EF02 /dev/sdN
    sgdisk -n2:2048:2099199 -t2:EF00 -n3:2099200:0 -t3:8E00 /dev/sdN
    blockdev --rereadpt /dev/sdN && udevadm settle
    dd if=/dev/disk/by-id/<other drive>-part2 of=/dev/sdN2 bs=1M conv=fsync   # the ESP
    pvcreate /dev/sdN3 && udevadm settle && vgextend pve /dev/sdN3
    # all FOUR mirrored volumes; the pool's two are named by sub-volume (`--repair pve/data` is the
    # thin-metadata repair, a different operation). Leg gone: --repair; leg present: --replace <old PV>
    for lv in root swap data_tdata data_tmeta; do lvconvert -y --repair pve/$lv; done
    vgreduce --removemissing pve     # refuses while any volume still has a leg on the missing PV
    grub-install --target=i386-pc /dev/disk/by-id/<new drive>
    # then name both drives in grub-pc/install_devices (debconf-set-selections)

No reboot and no pulled drive until `sync_percent` reads 100 on all four (`lvs -a`). A `vgextend`
straight after `pvcreate` can fail with `No device found`; settle udev and run it again. The new
drive's LVM partition needs ~406 G (root 96, swap 8, pool 300 + 1). `--repair` on the two pool
sub-volumes has not been run on this host; `-m1` on them has (the pool move below).
The pool's spare metadata volume (`lvol0_pmspare`, `lvs -a`) is not mirrored and sits on the 960 G:
if that is the drive leaving, the loops do not move it (the `pvs` must-read-0 check below shows it;
`pvmove -n lvol0_pmspare <its PV> <the other PV>` before an erase — not run on this host).

**The same drive back after an erase** (done 2026-12-29 for root and swap, before the pool was
mirrored; a reinserted drive gets a new letter). Every volume runs on one leg in between.

    P=/dev/disk/by-id/<the drive>-part3
    for lv in root swap data_tdata data_tmeta; do lvconvert -y -m0 pve/$lv $P; done
    pvs -o pv_name,pv_pe_alloc_count $P      # must read 0: nothing left on it
    vgreduce pve $P && pvremove -y $P
    ls /sys/block/<sdN>/sdN3/holders/        # empty, then the erase (the hdparm pair above)
    # partition, ESP, pvcreate, vgextend and GRUB as in "Replace a leg", then:
    for lv in root swap data_tdata data_tmeta; do lvconvert -y --type raid1 -m1 pve/$lv $P; done

**How the backup target moved onto the mirror** (2026-12-29, CT 220 down 08:22:58Z → 08:35Z; the
recipe for rebuilding a pool smaller; the old pool stays until the copy compares identical; storage id unchanged so tofu's
`backup_garage` container sees no diff):

    pct shutdown 220
    lvrename pve vm-220-disk-0 vm-220-disk-0-old && lvrename pve data data_old
    lvcreate -y --type thin-pool -L 300G --poolmetadatasize 1G -c 512k -Zy -n data pve <480 G part3>
    lvcreate -y -V 400G -T pve/data -n vm-220-disk-0
    lvchange -ay -K pve/vm-220-disk-0-old pve/vm-220-disk-0
    dd if=/dev/pve/vm-220-disk-0-old of=/dev/pve/vm-220-disk-0 bs=4M conv=sparse,fsync   # 4 min 34 s
    cmp /dev/pve/vm-220-disk-0-old /dev/pve/vm-220-disk-0 && e2fsck -fn /dev/pve/vm-220-disk-0
    lvchange -an pve/vm-220-disk-0-old && pct start 220    # then /health, Longhorn's target, CNPG archiving
    lvremove -y pve/vm-220-disk-0-old pve/data_old
    # ⚠ from here until both syncs below end, the pool is ONE copy, on the 480 G drive alone (87 min)
    lvconvert -y --type raid1 -m1 pve/data_tmeta <960 G part3>
    lvconvert -y --type raid1 -m1 pve/data_tdata <960 G part3>

The 300 G sync onto the 960 G took 87 min (the write floor above). `TargetDown` (`garage-backup`)
and `EndpointProbeFailing` (`blackbox-longhorn-backup-target`) fire while CT 220 is down; every
Cluster's `ContinuousArchiving` stayed `True` across the 12 minutes.

## Power-loss / ghost-node recovery

Historically, after a **simultaneous cold power-cycle** (whole lab loses power), metal Talos nodes
could rejoin under generated `talos-xxx` hostnames — they DHCP-discover before the router's DHCP
is back up, so Talos can't get its reserved hostname and makes one up. **Metal hostnames are now
pinned** via an install-time `HostnameConfig` patch (the node's `pin_hostname` field in
`machines/machines.yaml`, default on; `tofu/metal.tf` only consumes it), so this shouldn't recur.
If a ghost still appears (e.g. a node was reinstalled without the patch): symptoms are `kubectl get
nodes` showing `talos-xxx` ghosts next to (or instead of) the real metal names, and volumes failing
to attach (Multi-Attach / "driver.longhorn.io not found"). Recover with reboots:

1. **Reboot each ghosted metal node** to reclaim its reserved hostname (DHCP is healthy now):
   `devbox run -- talosctl --talosconfig tofu/talosconfig -n <ip> reboot`. Do storage nodes
   (hp-01/m70s) **one at a time** (talosctl reboot blocks until healthy). The node returns
   as its real name; the `talos-xxx` object goes NotReady.
2. **If a Longhorn volume is wedged:** force-delete the stuck `discover-proc-kubelet-cmdline` pod
   (`kubectl -n longhorn-system delete pod discover-proc-kubelet-cmdline --force --grace-period=0`)
   to unblock the CSI driver; force-delete any workload pods stranded on ghost nodes to clear a
   Multi-Attach (`kubectl -n <ns> delete pod <p> --force --grace-period=0`), then delete+recreate
   the live workload pod so the RWO volume attaches.
3. **Delete the stale ghost k8s nodes:** `kubectl delete node talos-aaa talos-bbb ...` (only once
   the real names are back Ready).
4. **Clean stale Longhorn node CRs** (deletion is refused while schedulable): `kubectl -n
   longhorn-system patch nodes.longhorn.io <ghost> --type=merge -p
   '{"spec":{"allowScheduling":false,"evictionRequested":true}}'` — Longhorn then auto-GCs them.
5. **Verify:** `devbox run nodes` (real names only, Ready), all Longhorn volumes `attached`+`healthy`.

(VMs are unaffected — they get their identity from nocloud, not DHCP timing.)

### Loki crash-looping after a hard node power-off (tsdb-index WAL corruption)

Symptom: `loki-0` in CrashLoopBackOff, last log line `error running loki … corruption in segment
/loki/tsdb-index/wal/<period>/<n>/<seg> … unexpected checksum` — the index head WAL took a hard
stop mid-write (2026-09-09: hp-01's plug cycle; Loki was down 11.5 h before anyone read the
alert). The PVC is RWO on Longhorn, so a helper pod **pinned to the same node** can mount it
alongside the crashing pod; scaling the StatefulSet is not needed (and ArgoCD selfHeal would undo it):

```bash
K="devbox run -- kubectl --kubeconfig tofu/kubeconfig"
NODE=$($K -n loki get pod loki-0 -o jsonpath='{.spec.nodeName}')
# helper: busybox, nodeName=$NODE, runAsUser/fsGroup 10001, PVC data-loki-0 at /loki, sleep 600
$K -n loki exec loki-wal-fix -- sh -c 'mkdir -p /loki/wal-corrupt-$(date +%F) && mv /loki/tsdb-index/wal/<period>/<n> /loki/wal-corrupt-$(date +%F)/'
$K -n loki delete pod loki-wal-fix loki-0     # loki-0 restarts clean; Ready in ~1 min
```

What is lost: the unflushed chunks the ingester held (they died with the pod) and the index
entries in that segment — for the outage window, every tenant. Nothing else needs repair.
Multiple corrupt segments: the next restart names the next one; repeat.

## Home Assistant

Deployed in-cluster (`tofu/homeassistant.tf`), VIP `192.168.40.10:8123`, HTTPS at
`homeassistant.teststuff.net` via OPNsense HAProxy. Config kept in `homeassistant/ha-config/`,
applied imperatively (`kubectl cp` + restart). Token in the wallet (`ha-access-token` — a long-lived
token; `ha-prometheus-token` is the separate tofu-side one).

- HAProxy frontend must have **HTTP/2 disabled** or the HA WebSocket fails to upgrade.
- Integrations are scriptable via the config-flow REST API. **The Tuya CLOUD integration is not**
  — it needs the user's Smart Life/Tuya QR login in the UI (and a full delete+re-add when its
  session dies; a config-entry *reload* republishes cached values ONCE and looks like a fix).
  **`tuya_local` IS scriptable** and is the power source since 2026-08-07 (FU-038, archived):
  `bash scripts/ha-tuya-local.sh` installs the pinned custom component onto the /config PV and
  restarts HA; `bash scripts/ha-tuya-local-devices.sh` then creates one config entry per device
  from the wallet material (`tuya-local`/devices.json), idempotently. Both re-runnable.
- Token: `ha-access-token` in the wallet is a **long-lived access token** (~10y, no refresh dance —
  use it directly as `Authorization: Bearer`). The old `refresh_token` OAuth flow was retired
  (FU-003: the refresh token had died with `invalid_grant`).
- Regenerate it via the **websocket API** (REST can't mint one). Auth the websocket with any still-valid
  token (e.g. `ha-prometheus-token`) — no password/MFA — then send
  `{"type":"auth/long_lived_access_token","client_name":"…","lifespan":3650}`; the `result` is the
  new token. If every token is dead, auth the websocket by logging in with `ha-owner-password`
  instead. Full websocket handshake requires HTTP/2 **disabled** on the HAProxy frontend (above).

## UniFi

Controller runs in-cluster (`tofu/unifi.tf`): linuxserver
unifi-network-application + Mongo 7.0 on Longhorn, VIP `192.168.40.12`. Image pinned by digest
(UniFi Network 10.3.58). APs + the USW-Lite switch adopt via the inform host
`ubiquiti.teststuff.net` (Unbound override → .40.12); reboot a device to force re-inform. **Do NOT
switch to UniFi OS Server** — it needs privileged/systemd-PID1 and won't run on Talos. The Inform
Host setting is under *Device Updates and Settings* in the new UI.

## ESPHome / Droplet

The Droplet plant-waterer (ESP32 @ .245, ESPHome native API on 6053). Config
`esphome/config/office-plants-irrigation.yaml`; flash with `devbox run flash-irrigation` (a pip-venv shim — nix
esphome's PlatformIO can't run under the jail's seccomp). Service docs: `docs/office-plants/`.
Flash secrets (wifi/OTA/api key) = `esphome/config/secrets.yaml`, regenerated from the wallet by `scripts/wallet-files.sh`.

## Cloudflare (live)

Home Assistant is reachable from anywhere at **`https://ha.teststuff.net`** via a Cloudflare Tunnel
gated by **client-certificate mTLS** (WAF-enforced). Since 2026-10-26 the tunnel, the connector
(Deployment `pr-home-assistant-ha-cloudflared`, ns `home-assistant`), the CNAME and the mTLS rule are
the **PublicRoute claim** `home-assistant/ha` (`argocd/resources/ha-publicroute/`) — ArgoCD +
Crossplane reconcile it, so a merged cloudflared pin deploys itself (one replica at a time, gated on
"connected"). `tofu/cloudflare/` keeps the credential half (client cert + the zone's mTLS hostname
association), `wg`/`*.local` and the minutark bootstrap — **no pin**; `tofu/cloudflare-token/` mints
the scoped tokens. Design + the full decision/gotcha record: `docs/cloudflare.md` §Remote access.

- **Claim health:** `kubectl get publicroute -n home-assistant ha` + the Workspace
  `pr-home-assistant-ha` (`Synced`/`Ready`); a stuck Workspace's error is a gzip+base64 blob in its
  condition message (`… | base64 -d | gunzip`).
- **Apply (tofu/cloudflare — the credential half; nothing to do after a cloudflared bump):**
  `source scripts/keepass-env.sh   # exports CLOUDFLARE_API_TOKEN (wallet: cloudflare-write-key)`, then
  `TOFU_STATE_ROOT_DIR=$PWD/tofu/cloudflare . scripts/tofu-state-env.sh` and
  `devbox run -- tofu -chdir=tofu/cloudflare plan/apply`. The scoped write token is minted once by
  `tofu/cloudflare-token/` with an admin token, **outside the jail**.
- **Phone cert:** `bash scripts/make-client-p12.sh` → `~/.claude/cloudflare/ha-client.p12` (pinned
  openssl, explicit algorithms; the cert/key come from the `hashicorp/tls` provider + Cloudflare's
  managed CA). Install on the device; the HA app's **External URL** must be `https://ha.teststuff.net`
  (Internal stays `homeassistant.teststuff.net` for the fast LAN HAProxy path).
- **Gotchas (full list in `docs/cloudflare.md`):** the tunnel origin needs a **trailing-dot FQDN**
  (else the pod search-domain + the `*.local.teststuff.net` wildcard makes cloudflared dial
  `127.0.0.1` → 502); HA needs `http.use_x_forwarded_for` + `trusted_proxies` (pod CIDR) or it 400s.
- The Cloudflare **Docs MCP** is wired into this project (`claude mcp list`) — use it to ground
  Cloudflare work in current docs rather than stale model knowledge (provider v5 renamed resources).

## WireGuard VPN (full-LAN remote access)

Road-warrior WireGuard on OPNsense (ADR-090): laptop/phone dial `wg.teststuff.net:51820/udp` and
get the whole home network — LAN, HAProxy VIPs (`3.0/24`), BGP service VIPs (`32.0/19`) — with
Unbound DNS, so `*.teststuff.net` resolves like at home. Tunnel subnet `192.168.64.0/24`
(router `.1`, peers `.10+`). Split tunnel: only `192.168.0.0/16` rides the VPN.

- **Apply / change:** values in `ansible/group_vars/opnsense.yml` (`wireguard_*`), then
  `bash scripts/opnsense-playbook.sh ansible/opnsense-wireguard.yml`. Idempotent; re-linking the
  instance's peer list on drift is handled (same trap-class as the HAProxy frontend rebind).
- **Add a peer:** `bash scripts/wireguard-client.sh <name>` (generates a privkey into the KeePass
  wallet as `wireguard-<name>-privkey`, prints the pubkey) → add `{name, tunnel_ip, pubkey}` to
  `wireguard_peers` → run the playbook → re-run the script to render
  `~/.claude/homelab-wireguard/<name>.conf` (`--qr` renders a terminal QR for the phone app).
  Peer privkeys live ONLY in wallet + device; the server's privkey never leaves the router.
- **Verify without a client:** `scripts/wireguard-handshake-probe.py <host> 51820 <peer-privkey>
  <server-pubkey>` performs a real Noise handshake (needs a venv with `cryptography` — jail
  pip-venv pattern). `HANDSHAKE_OK` proves port + keys + peer registration end-to-end.
- **Endpoint freshness:** `wg.teststuff.net` is a DNS-only record in `tofu/cloudflare/dns.tf`;
  tofu owns its existence but ignores its content — **ddclient on OPNsense keeps it on the dynamic
  Telia WAN IP** (`ansible/opnsense-ddclient.yml`; native backend, `checkip` off the WAN interface,
  credential = the ACME zone-DNS token; plugin API namespace is `dyndns`, not `ddclient`).
  ddclient only writes when the WAN IP differs from its cached `current_ip` — to force/E2E-test a
  write: clear `current_ip` (`accounts/setItem`) then `dyndns/service/reconfigure` and watch the
  record via the Cloudflare API.

## Argo lock plane

`ArgoLockPlaneWedged` (`argocd/resources/argo-workflows-alerts/prometheusrule.yaml`) = the
`subscription-capacity/claude` semaphore has waiters for 30m while slots are free and no rail is
latched. Read the holders and waiters (the alert's STEP 1), then the controller log for
`isn't at the front`: a queue head that also waits on a mutex is a head-of-line block (fix the
template's lock order, delete the head to drain now); a Running holder with a dead pod is a wedged
holder (delete it); a lock count above the real holders is corrupt sync state (restart the
workflow-controller). Never restart while `gateway_subscription_utilization{rail="anthropic"}` is at
its 0.99 threshold. History and the three shapes: `docs/incidents/2026-08-31-argo-semaphore-leak.md`.

## Meta-session watch scripts (jail tooling)

The seven `agents/meta-*.sh` scripts are **jail meta-session machinery, not agent-platform
mechanism** — they run as Monitor probes inside the operator's meta-coordination sessions
(operator ruling 2026-08-10: the pointer lives in [`agents/roles.md`](agents/roles.md)
§meta-coordinator, the documentation lives here). When and how to arm them is
[`agents/meta-state.md`](agents/meta-state.md) §Re-arm (transient, per-session); this table is
the durable what-each-is:

| script | what it watches | cadence/shape |
|---|---|---|
| `meta-events.sh` | the FU-166(b) consolidated 120s edge-detected loop — needs-meta absorbed as a `--once` source, goal-thread User comments, aggregated alerts, doorbell famine, SEATPR terminals | persistent Monitor, **REQUIRED each meta session** (meta-state §Re-arm) |
| `meta-needs-attention.sh` | unreviewed platform PRs, `agent/blocked`, unlabeled>24h, stack codeowner parks | legacy standalone — absorbed as a meta-events source; do NOT double-arm beside it |
| `meta-throughput.sh` | queue-vs-movement per stack (a THROUGHPUT-STALL line is an incident, not calm) | run FIRST on every heartbeat sweep |
| `meta-alert-crosscheck.sh` | firing Alertmanager alerts vs the board (what fired that no session owns) | each heartbeat sweep, after throughput |
| `meta-watch-loop.sh` | per-stack loop events (ride opens, verdicts, merges) | OPTIONAL rollout-time tool (~10 routine events per real signal) |
| `meta-handoff-watch.sh` | the cross-jail handoff inbox | NOT standing — rollout days / active stack jails only |
| `meta-ride-edge-probe.sh` | doorbell/edge latency on a live ride (work-vs-wait ledger evidence) | ad-hoc, during goal-lane observation |

Probe hygiene rules (script files, dry-run under the real interpreter, PROBE-FAIL over silent
empty, kill leftovers by process before re-arming) stay in `meta-state.md` §Re-arm — they are
per-session practice, re-read at bootstrap.

## GitHub → Forgejo mirror

Insurance against losing the GitHub account: every 6 h (`17 */6 * * *` UTC) a CronJob copies every
repo of the GitHub org `teststuffstash` — branches, tags and the wiki — into the same-named PRIVATE
repo of the Forgejo org `teststuffstash-mirror` at `https://forgejo.teststuff.net`. Force, never prune: a
ref deleted on GitHub stays on Forgejo. Forgejo stays a copy, never a read path (FU-007's ruling).
Mechanism and reasons: [`mirror.sh`](../argocd/resources/github-mirror/mirror.sh) and
[`cronjob.yaml`](../argocd/resources/github-mirror/cronjob.yaml); alerts in
[`prometheusrule.yaml`](../argocd/resources/github-mirror/prometheusrule.yaml):
`GithubMirrorCredentialMissing`, `GithubMirrorRunFailing`, `GithubMirrorNotRun`,
`GithubMirrorRepoStale`, `GithubMirrorRepoWithoutForgejoTarget`,
`GithubMirrorDefaultBranchMismatch`.

**The job never creates or deletes a Forgejo repo.** [`tofu/forgejo/`](../tofu/forgejo/README.md)
owns the repo list (ADR-173: one empty private repo per GitHub repo, Actions and wiki off; the list is
every `github_repository` in `tofu/github` plus `github_undeclared_repos` in the private list,
[`tofu/forgejo/README.md`](../tofu/forgejo/README.md) §The private list). A
new GitHub repo shows up as `GithubMirrorRepoWithoutForgejoTarget` until it is in that list and
`devbox run forgejo-tofu` has applied it; a Forgejo repo
whose GitHub repo is gone is left alone (`github_mirror_target_without_source`, no alert — keeping
that copy is the point); listing it under `retired_mirror_copies` in the private list archives it.

**Default branch of a copy.** Forgejo makes the first branch pushed into an empty repo its default
branch, so the job pushes GitHub's default branch alone into an EMPTY target and everything else
after it (both checked on forgejo-lts 15.0.12 with throwaway repos, 2026-12-11: default branch
first → that branch; every branch in one push → the first by name). The job never changes the
setting of a target that holds content — the bot has write, not admin: a copy whose default branch
differs from GitHub's (GitHub's changed later, or the copy was filled before this rule) is a
`DRIFT:` log line, `github_mirror_repo_default_branch_mismatch{repo,github_default,forgejo_default} 1`
and `GithubMirrorDefaultBranchMismatch`. The repair is code: an entry in `mirror_default_branch` in
[`mirror-targets.tf`](../tofu/forgejo/mirror-targets.tf), then plan + apply (`homelab = "master"`
is the first one). Repos without an entry are not managed there, so a plan stays empty after a sync.
Check one: `git ls-remote --symref https://forgejo.teststuff.net/teststuffstash-mirror/<repo>.git HEAD`.

**Credentials** (both Secrets in ns `github-mirror`, mounted as files, optional — a missing one
makes the run push `github_mirror_credential_present{credential=…} 0` and exit 1):

| Secret | Key | Source |
|---|---|---|
| `github-mirror-git` | `GH_TOKEN` | ESO `GithubAccessToken` generator: the `homelab-mirror` App ([`github-apps.yaml`](github-apps.yaml); contents+metadata read, installed on all repos), key in Infisical `MIRROR_GH_APP_PRIVATE_KEY` |
| `github-mirror-forgejo` | `token` | Infisical `GITHUB_MIRROR_FORGEJO_TOKEN`: a `write:repository` token of the Forgejo bot user `github-mirror` — minted by `devbox run forgejo-tofu rotate-mirror-token`, see below |

**The Forgejo credential** (built 2026-12-11; [`tofu/forgejo/`](../tofu/forgejo/README.md) `users.tf`,
the minting doctrine's "scope is config"): a non-admin, `restricted` user `github-mirror`; a team
`github-mirror` in org `teststuffstash-mirror` with permission `write`, *all repositories*, unit `repo.code`
only (+ `repo.wiki` once wikis are copied), no repo creation, that user its only member. Its token
(scope `write:repository`) is NOT in tofu state:

```bash
devbox run forgejo-tofu rotate-mirror-token   # mint → list 200 / create 403 → Infisical → ESO resync → revoke older
```

Re-run = rotate. The script force-syncs the ExternalSecret and revokes an older token only once the
cluster Secret carries the new one (it keeps whichever token the cluster still holds). Such a token pushes and lists the
org's repos (`/repos/search`; `/orgs/{org}/repos` would need `read:organization`) and gets 403 on
repo create, delete and settings (probed against forgejo-lts 15.0.12, 2026-12-11).

**Activate the App** (two browser clicks GitHub reserves, the third-party-console class of
[`secrets.md`](secrets.md) §Minting doctrine — everything else is the script):

```bash
scripts/github-app-bootstrap.sh homelab-mirror manifest   # writes /tmp/gh-homelab-mirror-manifest.html
scripts/github-app-bootstrap.sh homelab-mirror catch      # in another shell, then click Create in that page
# click Install → "All repositories" (the link catch prints)
scripts/github-app-bootstrap.sh homelab-mirror secrets    # key → Infisical MIRROR_GH_APP_PRIVATE_KEY
scripts/github-app-bootstrap.sh homelab-mirror register   # ids → github-apps.yaml + un-parks github-mirror-git.yaml
# PR the diff; after ArgoCD/ESO sync:
scripts/github-app-bootstrap.sh homelab-mirror verify
```

**First run** without waiting for the schedule, and reading one:

```bash
K="devbox run -- kubectl --kubeconfig tofu/kubeconfig -n github-mirror"
$K create job --from=cronjob/github-mirror first-run && $K logs -f job/first-run
```

One line per repo (`ok <repo> (+wiki)` / `FAIL <repo>: fetch|push|wiki …`), `DRIFT:` per GitHub
repo without a target and per copy with another default branch, and a summary. The per-repo state (first seen, last success) is
`/cache/state.tsv` on the `github-mirror-cache` PVC; losing the PVC costs one full re-fetch.

**Wikis — not copied today.** The targets have the wiki unit off (`has_wiki = false` in
`mirror-targets.tf`), so a GitHub wiki is skipped and reported as
`github_mirror_repo_wiki_skipped{repo} 1` (no alert; the code sync is unaffected). No org repo had a
GitHub wiki on 2026-12-11. Turning a target's wiki on in `tofu/forgejo/` enables the copy path:
Forgejo 15 serves `<repo>.wiki.git` only after the wiki has a page (an HTTP push to a
never-initialized wiki fails), so the job creates one placeholder page through the API (the one API
write it makes) and force-pushes the GitHub wiki over it, onto GitHub's branch (`master`) and the
Forgejo repo's wiki branch — verified against forgejo-lts 15.0.12.

**Using the copy** (GitHub gone): `git clone https://forgejo.teststuff.net/teststuffstash-mirror/<repo>.git`
with a Forgejo account that can read the org; repoint `origin`.

**Not copied — residuals, out of scope:** issues, PRs and their review threads (PR refs too: Forgejo
refuses `refs/pull/*`, "deny updating a hidden ref"), releases and their assets, ghcr images, LFS
objects (LFS is off on this Forgejo; pointer files are copied), personal-account repos, and an
off-site copy (Forgejo's `/data` is on Longhorn with the daily Longhorn backup — same building).
A force-push that REWRITES a GitHub branch is copied as a rewrite (only deletion is withheld).

## Registry cache

Pull-through mirrors for docker.io, ghcr.io, and mcr.microsoft.com (namespace `registry-cache`).
Each mirror is a distribution/registry v3 proxy Deployment (`mirror-docker-io`, `mirror-ghcr`,
`mirror-mcr`) with a Longhorn PVC and a LoadBalancer Service (BGP VIPs: .20, .21, .31).

### Mirror returning 5xx / corrupt blob

**Symptom:** `RegistryMirrorProbeFailing` alert fires (blackbox probe against `/v2/` returns 5xx
or timeout). Or: consumers see `unexpected commit digest` / `short read: expected N bytes but got
0` for a layer that exists upstream — the mirror has a committed blob that is corrupt on disk
(homelab#1282).

**Remedy — bounce the mirror Deployment:**

```bash
kubectl -n registry-cache rollout restart deploy/mirror-<name>
```

The restart re-runs the `store-maintenance.yaml` initContainer garbage-collect, which clears
corrupt committed blobs. This is the only reliable remedy for a poisoned blob on a proxied repo.

**What does NOT work:**

- `DELETE /v2/<name>/blobs/<digest>` returns **405 Method Not Allowed** on proxied repos despite
  `REGISTRY_STORAGE_DELETE_ENABLED=true` — the registry API does not support blob deletion for
  pull-through cache repos. Do not attempt this path.
- The weekly `gc-mirrors` CronJob (Sunday 04:00 UTC) also clears corrupt state, but waiting for
  it is not an incident response.

### Cold blob abandoned

**Symptom:** `RegistryMirrorColdBlobAbandoned` fires, or a consumer's pull fails with
`httpReadSeeker: failed open … blobs/sha256:… net/http: timeout awaiting response headers`. A
consumer gave up on a blob the mirror was still fetching from upstream (docker waits 30 s for
headers, and the mirror sends nothing until it has the whole blob).

**Is the blob stored?** From registry 3.1.5 the download outlives the client that started it, so a
client that left does not mean the layer is missing. It is cut only at
`REGISTRY_PROXY_CACHEWRITETIMEOUT` (15m on each mirror). (On 3.1.4 and earlier the fill ended with
the client's request — 2026-10-19→24 the mcr mirror sat wedged on one playwright layer for days,
homelab#1985 S9 sweep.) Read `err.detail` on the registry's error line; `vars.digest` names the blob:

```bash
# Loki, X-Scope-OrgID: registry-cache
#   {namespace="registry-cache", container="registry"} |= "response completed with error"
#     context canceled           → a client left; the fill goes on, the layer may be stored by now
#     context deadline exceeded  → the limit cut the fill; NOT stored
curl -s -o /dev/null -w '%{http_code} %{time_total}\n' http://<mirror VIP>/v2/<repo>/blobs/<digest>  # 200 at once = stored
```

(This `curl` starts a fill if the blob is missing.) Mechanism + evidence: the alert's comment block
in `argocd/resources/registry-cache/prometheusrule.yaml`.

**Every pull-through mirror heals this itself** (mcr since homelab#1985's fix, ghcr + docker-io
since FU-316): its `blob-warmer` sidecar
(`argocd/resources/registry-cache/blob-warmer.yaml`) fetches every not-stored blob of an image
manifest cached in the last 72h, one at a time — check its `warmed`/`FAILED` lines in Loki
(`{namespace="registry-cache", container="blob-warmer"}`). It logs nothing for a blob already
stored when it scans. If the warmer keeps failing:

**Remedy — fetch it once with no client timeout** (a bounce does NOT help: it cuts running fills):

```bash
bash scripts/warm-registry-mirror.sh <repo>:<tag> http://<mirror VIP>      # the whole image
curl -fsS -o /dev/null http://<mirror VIP>/v2/<repo>/blobs/<digest>        # or one blob
curl -s -o /dev/null -w '%{time_total}\n' http://<mirror VIP>/v2/<repo>/blobs/<digest>  # ≈0.0x s = cached
```

**If the layer cannot be fetched within 15 minutes** (`context deadline exceeded` again and again):
raise `REGISTRY_PROXY_CACHEWRITETIMEOUT` on that mirror's `registry` container
(`argocd/resources/registry-cache/mirror-<name>.yaml`). Fetching it by hand through the mirror meets
the same limit. The warmer's `READ_TIMEOUT` on that mirror has to stay longer than the raised limit
(set it as an `env` entry on that mirror's `blob-warmer` container; the script's default is 1200 s),
or a fill that finishes inside the limit is logged as `FAILED`.

### Full disk / PVC sizing

**Symptom:** `RegistryMirrorCacheAlmostFull` alert fires (PVC >85% full). A full disk does NOT
crash the mirror — it silently TRUNCATES in-flight blob writes, and consumers see layer digest
mismatches + 500s.

**Remedy:** Check what is consuming space — legitimate blobs (capacity/TTL decision) vs `_uploads`
debris (should self-reap within ~1h via uploadpurging). If the working set has grown, increase
the PVC size in the mirror's `PersistentVolumeClaim` manifest (longhorn-bulk storage class).

### Weekly GC not running

**Symptom:** `RegistryGCMirrorsStale` or `RegistryGCMirrorsSuspended` alert fires.

**Remedy:** Check the CronJob exists and is not suspended:
```bash
kubectl -n registry-cache get cronjob gc-mirrors
kubectl -n registry-cache get jobs -l cronjob=gc-mirrors
```
If RBAC or scheduling broke, the pods will show Backoff or RBAC errors in events.

### Meta-session probe & triage discipline (durable)

Evicted from `meta-state.md` §Durable warnings 2026-08-23 (S4 #765 — non-transient content was
squatting in the transient file). Each rule was paid for at least once; dates and the full
incident detail are TICK-LOG's.

- **Absence is the easiest thing to fake.** When a probe returns empty/absent and that absence
  would change a conclusion, re-query the WHOLE object before believing it: `-o json` and read
  the structure — never `jsonpath` for a field whose path you are inferring, never `| head` a
  listing you are about to call complete. An empty result is a claim about your query, not
  about the world (three self-inflicted instances in one night, 2026-08-08: a `head -5` hiding
  a credential file; `spec.fixer` read at the wrong nesting; a native sidecar invisible to
  `.spec.containers`).
- **A firing-set transition is an event, not a measurement** — re-read the metric before
  claiming a condition ended. And **a deploy can silence an alert for its whole `for:`
  window**: restarting the emitting pod ends the old per-pod series and the `for:` timer
  restarts from zero (SubscriptionWeeklyPoolLow sat at 0.92 while "cleared", 2026-08-07).
  **The restart-gap test** (homelab#288/#332; this is its one home, the rule files point here): for a
  single-replica emitter and a `for:` window, ask *does the condition outlive the roll?* A persisted or
  externally true condition: bridge the hole with `max by (<a label that does not churn>)` **and**
  `max_over_time(…[10m])`. An in-memory one: do not bridge, the reset is correct. Changing the expr of a
  firing alert resolves and restarts it once: read the firing set before the merge (homelab#355).
- **`severity: info` alerts are SILENTLY SUPPRESSED in this cluster** — kube-prometheus-stack's
  stock `InfoInhibitor` inhibit rule holds them `suppressed` in Alertmanager; they dispatch to
  nothing (not the responder, not the Home Assistant webhook). Use `warning`. Tell:
  `curl -s 'http://192.168.40.14:9093/api/v2/alerts?inhibited=true'` — Prometheus saying
  `firing` is NOT evidence anyone was told. Mechanized: `prometheus-rules-lint` reds on unacknowledged `severity: info` (homelab#769).
- **A steady-state COUNTER cannot separate "at capacity" from "cannot work"** (`running: 4,
  pending: 0` reads identically either way). Capacity claims need a THROUGHPUT signal: a
  saturated pool has jobs RUNNING, a broken one has workers WAITING. (Also in the responder
  prompt since `ecb74bb`.)
- **A green surface is not a green outcome.** A workflow "failure" that already shipped its
  artifact; a ride pod `Succeeded` with its harness dead and nothing committed. The status
  field often answers a different question than the one asked — for a ride the durable signal
  is the `AGENT_STRIKE:` comment on the issue (ride pods are GC'd in minutes, so a log probe's
  silence proves nothing).
- **Check the bypass ACTORS before calling anything a human gate.** A `required-approval`
  ruleset whose only bypass is `OrganizationAdmin: always` is NOT a human gate — the jail
  credentials ARE that admin (`gh pr merge --admin`). Applies to every platform-lane repo where
  `reviewer.enabled=false` means no bot will ever approve. ⚠ Do NOT "fix" that by flipping
  `reviewer.enabled=true` on the `platform` claim — it would also point the bot at homelab and
  agent-coordinator, both tier-3.
- **"Written is not applied" — the tell is always the CALLER, not the config.** A router class
  only the worker launcher calls, a required check no workflow triggers on, a label description
  that never reached GitHub. A deadline is what turns a plausible reading into a checked one.
- **A reviewer that verifies code against ONE spec page is not verifying it against the
  CONTRACT** — two agents reasoned correctly inside one page and reached a remedy a sibling
  page forbids (circles#32, ruled 2026-08-06).
- **An operator-lane PR has NO machine owner** — `changes-requested`/`merge-conflict` units are
  `WORKER_AUTHOR`-scoped by design. The covering surfaces are `devbox run board` (review queue
  + codeowner parks) and `meta-needs-attention.sh` clause 4; a stalled human PR is found by a
  board sweep, never by the loop.

## Registry (first-party, push-mode) — prune + garbage-collect

The `registry.teststuff.net` registry (ns `registry`, ADR-121) is `registry:3` on a **filesystem
volume** since FU-280's rollout (2026-09-24): Deployment `registry-fs`, claim `registry-data`
(150Gi `longhorn-bulk`), behind the unchanged `registry` LB Service
(`argocd/resources/registry/registry-fs.yaml`). The S3 Deployment that was the rollback was removed
2026-10-14 (FU-280) together with its Garage bucket, so there is **no backend to roll back to**.
Retention ownership is the ADR-085 split: the stack's IaC decides the keep-set (oracle-iac#664:
the pinned digest + the newest date tag + the previous pin) and untags/deletes what it no longer
wants with its push credential (`DELETE /v2/<repo>/manifests/<digest>`). homelab runs the
collector, the `registry-garbage-collect` CronJob (**daily 03:00 UTC**, 30 min after the stack's
02:30Z untag; it defers while anything under the tree was written in the last 30 min, see
`registry-gc-cronjob.yaml`). The recipe below is the ad-hoc path between runs.

**Symptom of a full volume:** `RegistryVolumeAlmostFull` (<15% free). At 100% the pusher sees a
**500** on a blob PATCH/PUT, and the failed upload's bytes stay in `_uploads/` until
`UPLOADPURGING` (age 1h) drops them.

**Recipe:**

```bash
K="devbox run -- kubectl --kubeconfig tofu/kubeconfig"
# 0. before: what the volume holds
$K -n registry exec deploy/registry-fs -c registry -- df -h /var/lib/registry
# 1. dry run — lists the manifests/blobs it would remove; --delete-untagged removes manifests
#    no tag points at (a re-pointed tag leaves its old manifest behind exactly like this)
$K -n registry exec deploy/registry-fs -c registry -- \
  registry garbage-collect --dry-run --delete-untagged /etc/distribution/config.yml
# 2. read it: every "marking manifest" line must be a digest a tag still serves
#    (HEAD /v2/<repo>/manifests/<tag> → Docker-Content-Digest); every "eligible" one must not be.
# 3. for real — same command without --dry-run, in a window with no push in flight
#    (nothing under /var/lib/registry/docker/registry/v2 modified in the last 30 min).
# 4. verify: served tags still HEAD 200 with the same digest, the served layer HEAD 200 with its
#    full content-length, the deleted digest 404, and `df` dropped.
```

⚠ `--delete-untagged` is correct HERE and wrong on the pull-through mirrors — a mirror caches
digest-pinned pulls as untagged manifests, and that flag deletes exactly the images the pinning
convention produces (homelab#116; the mirrors' `store-maintenance.yaml` runs GC without it).

The S3-era notes (the quota's 2× commit peak, the refused-commit reclaim, the Garage size counter
drifting from the object listing, FU-279's uncollected multipart debris) are in git history; the
bucket itself was removed 2026-10-14.
