---
name: opnsense-as-code
description: >
  Apply an OPNsense configuration change as code (the router @ 192.168.2.1). Use whenever the
  user wants to modify OPNsense declaratively — add/repoint a DNS host override (Unbound), add an
  HTTPS reverse-proxy entry (HAProxy), issue/renew a Let's Encrypt cert (ACME), change FRR/BGP
  peering, or edit LAN DHCP. Triggers: "add a DNS record", "expose <service> over HTTPS",
  "point <name>.teststuff.net at ...", "issue a cert for ...", "change the firewall/router".
---

# OPNsense as code

> **Glance first**: [`../GAPS.md`](../GAPS.md) §opnsense-as-code — unpromoted sightings apply
> until closed (contract: [`../README.md`](../README.md)).

> ⚠ **A router change runs inside a [maintenance window](../maintenance-window/SKILL.md)** — the
> router carries the BGP peerings and every HAProxy VIP, so a mistake here reads cluster-wide.

OPNsense is managed with the `oxlorg.opnsense` Ansible collection, in a **roles layout**: edit the
**config value in `ansible/group_vars/opnsense.yml`** (the logic lives in `ansible/roles/opnsense-*`),
then apply the matching playbook with the wrapper. Never click-ops it.

## Pick the value to edit (in `ansible/group_vars/opnsense.yml`) + playbook to run

| Want to... | Edit (group_vars/opnsense.yml) | Run |
|---|---|---|
| Add/repoint a LAN DNS name | `unbound_hosts` | `ansible/opnsense-unbound.yml` |
| Expose an in-cluster service as `<name>.teststuff.net` (HTTPS) | `haproxy_proxied_services` — ⚠️ acme play only CREATES the cert spec; **SIGN it before the haproxy play** (`POST /api/acmeclient/certificates/sign/<uuid>`, poll `statusCode==200`) or the frontend binds an empty cert and serves the opnsense CN (recovery = delFrontend + re-run; full order: `docs/runbook.md` §Expose an in-cluster service over HTTPS — bit twice, forgejo 2026-06-11 + oracle-specs 2026-07-14) | `ansible/opnsense-haproxy.yml` |
| Issue/renew a cert | `acme_cert_specs` | `ansible/opnsense-acme.yml` |
| BGP/FRR peering with Cilium | `bgp_node_ips` / ASNs | `ansible/opnsense-bgp.yml` |
| WireGuard VPN (peers, tunnel) | `wireguard_*` vars | `ansible/opnsense-wireguard.yml` |
| Dynamic DNS | `ddclient_*` | `ansible/opnsense-ddclient.yml` |
| LAN DHCP (reservations, range) | — | edit `opnsense/dnsmasq-dhcp.py` (data only: Kea serves DHCP), then converge per [`runbook.md`](../../../docs/runbook.md) §LAN DHCP / DNS; never run either `*-dhcp.py` bare |

To change *behaviour* (not just values), edit the role's `roles/opnsense-<x>/tasks/main.yml`.

## Validate a router-role PR on the test VM BEFORE it merges

**Every PR touching `ansible/opnsense-*.yml`, `ansible/roles/opnsense-*` or the `oxlorg.opnsense`
pin runs `scripts/opnsense-test-vm.sh` against the throwaway OPNsense VM** — `--check` proves
plumbing, not apply. The VM's identity is an explicit input (no defaults — unset, the run dies on
`OPN_TEST_HOST`/`OPN_TEST_VMID`); the full flow and what it does NOT prove:
`docs/runbook.md` §Validate a router-config PR on the OPNsense test VM, the script's header.

```bash
export OPN_TEST_HOST=192.168.2.67 OPN_TEST_VMID=9110         # the VM's identity is an explicit input
bash scripts/opnsense-test-vm.sh --pr <n> --steps prep      # no VM: guard + syntax-check, both refs
bash scripts/opnsense-test-vm.sh --pr <n> --post            # steps 1–5; report as a PR comment
```

**The plays under test follow the PR.** Steps 2/3/5 run the floor (acme, bgp, unbound, haproxy)
plus every play the PR's touched paths map to (`roles/opnsense-<x>` → `opnsense-<x>.yml`; a
`group_vars` key → the plays that name it), and a touched play outside the floor adds step `all`
by default (#2930). Read the `plays under test … / touched …` header of the run: if the role you
changed is not in it, the green report proves nothing about your change — pass `--steps` yourself
(promoted 2026-10-26, GAPS opnsense-as-code-G1).

## Apply

```bash
bash scripts/opnsense-playbook.sh ansible/opnsense-<play>.yml         # + any extra ansible args
```

The wrapper sources creds from the KeePass wallet — the `automation` API user (`opnsense-automation-api-key`/`-secret`, FU-013; root's pair only for `opnsense-users.yml` via `scripts/opnsense-api-users.sh`, a 403 means a privilege missing from `opnsense_api_users`) — builds the `httpx`
interpreter from `ansible/controller-env`, installs the collection if missing, and passes the
interpreter as `-e` (required — `devbox run` strips the env var).

## Gotchas (also in docs/runbook.md)

- The generic `raw` module needs `action: post` for any mutation (defaults to `get` → silent no-op).
- `unbound_host` saves but does NOT apply — the `opnsense-unbound` role's reconfigure handler flushes Unbound.
  Match on `[hostname, domain, record_type]` (exclude `value`) so a repoint updates in place.
- Verify DNS bypassing the jail's stale cache: `devbox run -- dig +short <name> @192.168.2.1`.
- HAProxy frontends must have HTTP/2 disabled (WebSocket upgrade). Each needs its own LAN IP-alias
  VIP from `192.168.3.0/24` (ADR-088, `docs/ip-plan.md`) since OPNsense owns `.1:443`.
- Never iterate `/firmware/reboot` or `/poweroff` to probe endpoints — they execute.
