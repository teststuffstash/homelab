# `ansible/` — OPNsense + Matchbox as code (roles layout)

Four control targets, each driven by **thin playbooks that call roles**:
- **`opnsense`** — the router, configured via its REST API *from the controller*
  (`connection: local`, the `oxlorg.opnsense` collection). Since window 1 (ADR-145) its hosts are the
  CARP pair's nodes, each at its own address (`router-nodes/inventory.yml`, loaded by `ansible.cfg`
  beside `inventory.yml`); `.1` is their CARP VIP — [`docs/router-move.md`](../docs/router-move.md) (B).
- **`matchbox`** — the PXE provisioning LXC @ `192.168.2.30`, configured over SSH.
- **`pve`** — the Proxmox hypervisors (pve, nx-02), over SSH: repos, upgrades, meters, serial capture, the router kill switch.
- **`garage_backup`** — the Longhorn backup-target Garage LXC @ `192.168.2.73` on nx-02, over SSH (FU-299).

There is no `site.yml`-style "apply everything" — each concern is its own playbook.

## Layout

```
ansible/
  ansible.cfg            # inventory + roles_path (paths relative to this dir)
  inventory.yml          # the matchbox + pve + garage_backup hosts (the router nodes: router-nodes/inventory.yml)
  group_vars/
    opnsense.yml         # CONFIG values: API conn, BGP/ACME/HAProxy/Unbound settings
    matchbox.yml         # CONFIG values: SSH conn, matchbox + Talos-asset settings
    pve.yml              # CONFIG values: the hypervisor plays
    garage_backup.yml    # CONFIG values: the backup-target Garage LXC
  host_vars/             # per-hypervisor overrides (pve-host.yml, nx-02-host.yml)
  collections/requirements.yml   # oxlorg.opnsense pin (tracks os-frr/OPNsense version)
  requirements.yml       # role pins — empty; the seam for extracting a role to its own repo
  controller-env/        # nix flake: python + httpx for the oxlorg modules
  <play>.yml             # thin role-callers (hosts + module_defaults + roles)
  roles/<name>/          # the LOGIC: tasks/ (+ handlers/, defaults/)
```

**Config vs logic split:** the **roles** hold the tasks; the **values** live in `group_vars`.
That keeps the playbooks one-liners and makes it easy to eyeball when a role has grown big enough
to extract to its own git repo (then pin it via `requirements.yml` by git tag — roles stay portable
because their real values are here, not baked in).

## Playbooks

| Playbook | Role | Manages |
|---|---|---|
| `opnsense-bgp.yml` | `opnsense-bgp` | FRR/BGP peering Cilium (AS 64512 ↔ 64513), LB VIPs `192.168.40.0/24` |
| `opnsense-acme.yml` | `opnsense-acme` | Let's Encrypt certs (DNS-01 via **Cloudflare** — `ACME_CF_TOKEN`) |
| `opnsense-haproxy.yml` | `opnsense-haproxy` | HTTPS reverse proxy → in-cluster service VIPs |
| `opnsense-unbound.yml` | `opnsense-unbound` | static Unbound host overrides (e.g. `ubiquiti.teststuff.net`) |
| `opnsense-wireguard.yml` | `opnsense-wireguard` | WireGuard full-LAN VPN (ADR-090) |
| `opnsense-ddclient.yml` | `opnsense-ddclient` | dynamic DNS (ddclient) — asserts the `os-ddclient` plugin, never installs it (a root act, FU-013) |
| `opnsense-system.yml` | `opnsense-system` | router-wide settings no service role owns: Interfaces > Settings (offloading, VLAN hw filter, Allow IPv6) + Reporting > NetFlow (Insight) — prod's values, pinned on drift only (FU-297) |
| `opnsense-users.yml` | `opnsense-users` | one API user per consumer (`backup-puller`, `automation`, `firmware` — the management box's firmware belt only) + ONE key pair each, identical on every router node (minted once, installed on the others; diverged keys are refused) — run via `bash scripts/opnsense-api-users.sh`, which stores what it mints (FU-013). The ONLY play that runs with root's key: every other play runs as `automation` (`scripts/opnsense-playbook.sh`), whose privileges are `opnsense_api_users` |
| `opnsense-carp.yml` | `opnsense-carp` | the router pair's CARP VIPs + pfsync (ADR-144); VIPs in `router-nodes/group_vars/opnsense.yml` (`router_carp_vips`) — a no-op where the list is undefined (test VM, drill); `scripts/opnsense-router-node.sh converge` runs it |
| `matchbox.yml` | `matchbox` | install Matchbox on the PXE LXC |
| `matchbox-ipxe-tftp.yml` | `matchbox-ipxe-tftp` | iPXE binaries + TFTP (PXE stage-1) |
| `matchbox-proxydhcp.yml` | `matchbox-proxydhcp` | dnsmasq proxy-DHCP boot server |
| `matchbox-talos-assets.yml` | `matchbox-talos-assets` | Talos kernel/initramfs into Matchbox assets |
| `pve-serial-console.yml` | `pve-serial-console` | the hypervisor's own console on its BMC's SOL: GRUB menu + kernel on ttyS1 beside VGA (nx-02 via host_vars; pve is a no-op); next boot, never reboots; `devbox run -- ansible-playbook ansible/pve-serial-console.yml` |
| (role only) | `pve-apt-repos` | the Proxmox repos as code — enterprise entries disabled, no-subscription declared (deb822, PVE ≥ 9); runs first in both pve plays, because a fresh install's enterprise-only apt 401s every cache refresh (nx-02, 2026-09-27) |
| `pve-upgrade.yml` | `pve-upgrade` | in-major Proxmox dist-upgrade + `/etc/pve` snapshot (never reboots); `devbox run -- ansible-playbook ansible/pve-upgrade.yml` |
| `pve-node-exporter.yml` | `pve-node-exporter` | the pve thin-pool meter (FU-093) + the guest memory-placement meter (FU-289): node_exporter (+ meminfo_numa, reclaim vmstat) + textfile timer on the hypervisor; `devbox run -- ansible-playbook ansible/pve-node-exporter.yml` |
| `pve-router-killswitch.yml` | `pve-router-killswitch` | the router nodes' units on their hypervisor (ADR-144): the WAN gate `router-wangate@<vmid>` (WAN link iff CARP MASTER) and the standing-node kill switch, armed before `pve-guests` autostarts a node — retired for a LIVE node (`pve_router_live_vmids`; both since window 2); `scripts/opnsense-router-node.sh killswitch-arm\|disarm\|status <node>` drives the units |
| `garage-backup.yml` | `garage-backup` | the Longhorn backup-target Garage on its LXC (FU-299, `docs/longhorn-backup.md`) |
| `pve-serial-log.yml` | `pve-serial-log` | serial-console capture for the VMs flagged `serial = true` in `tofu/variables.tf` (#882): a `qemu-serial-log@<vmid>` socat unit per vmid → `/var/log/qemu-serial/<vmid>.log`; `devbox run -- ansible-playbook ansible/pve-serial-log.yml` |

## Running

**OPNsense** — through the wrapper (handles the httpx interpreter, API creds, and `ANSIBLE_CONFIG`):

```bash
bash scripts/opnsense-playbook.sh ansible/opnsense-haproxy.yml          # or any opnsense-*.yml
```

**Matchbox** — the MANAGEMENT BOX applies these on merge (ADR-152 program step 2;
[`docs/management-box.md`](../docs/management-box.md) §Ansible applies — the `apply_ansible.matchbox`
row of `policy/mgmt/plan-input.yaml`, `on` since 2026-10-27). The router pair is converged the same way
(`apply_ansible.opnsense`: the CARP BACKUP, `backup-only` since 2026-10-27, then the MASTER through CARP
maintenance, `master: on` since 2026-12-29 — §Router config converge). Every Matchbox play
must therefore stay **check-clean**: a second `--check` after a run must report `changed=0` (the box's
confirm), and `--check` must not fail where a real run would succeed (no task that reads what an
earlier task only *would* have written — guard it with `not ansible_check_mode`). By hand, over SSH (the
Proxmox seed key: `PVE_SSH_KEY`, else the jail's `~/.claude/homelab-pve-ssh/id_ed25519` —
`group_vars/matchbox.yml`; no httpx needed):

```bash
export ANSIBLE_CONFIG=ansible/ansible.cfg
devbox run -- ansible-playbook ansible/matchbox.yml          # see docs/provisioning.md
```

To change a value, edit `group_vars/<target>.yml`. To change behaviour, edit the role's
`roles/<name>/tasks/main.yml`. LAN DHCP is **not** Ansible — it's `../opnsense/kea-dhcp.py` (Kea, since window 1 — ADR-145), whose LAN data
lives in `../opnsense/dnsmasq-dhcp.py`.

## Why the wrapper exists (the non-obvious bits)

`oxlorg.opnsense` needs **`httpx`** (the pinned `controller-env/` flake provides it); `devbox run`
strips `ANSIBLE_PYTHON_INTERPRETER`, so the interpreter is passed as `-e`; the collection isn't
preinstalled in a fresh jail. Full detail in `../docs/runbook.md`. API/module gotchas (the `raw`
module needs `action: post`; `unbound_host` needs a reconfigure handler) are documented in the
role tasks + the runbook.
