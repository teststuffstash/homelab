# The management box (R12) — ADR-129. Mechanism, phases and the probe contract:
# docs/management-box.md. Keep this file SMALL: "no workloads, no storage, the fewest reasons to
# break" is the requirement, not a style note.
#
# The shape of the update loop below is the product of a review (2026-09-12) that found the first
# draft would have rebooted the box every 15 minutes forever. Two rules came out of it and they
# are load-bearing:
#   1. The DRIFT BELT and the DEADMAN are different units with different triggers. A fleet fault
#      (Garage unreachable, a node down, real drift) must never reboot this box — that is the
#      inverse of why it exists.
#   2. `nixos-rebuild test` does not touch the boot default, so the undo for a bad activation is a
#      plain REBOOT. Never `--rollback`: it demotes the generation BEFORE the good one.
{ config, lib, pkgs, ... }:

let
  # Public keys are config, not secrets (docs/secrets.md §Minting doctrine: a credential's
  # existence and scope are config; only the private half is data). Drop the operator's and the
  # jail's pubkeys in keys/ — two of them, because rotation is add-new → verify → remove-old.
  # ⚠ `git add` them: a flake sees only TRACKED files, so an untracked key is invisible here.
  keyDir = ./keys;
  # The management segment's hosts (docs/management-box.md §MB4 item 7) — rendered from
  # machines/machines.yaml `bmc:` by machines/generate.py; never hand-edited.
  bmcHosts = builtins.fromJSON (builtins.readFile ./bmc.json);
  authorizedKeys =
    let files = builtins.filter (n: lib.hasSuffix ".pub" n)
      (builtins.attrNames (builtins.readDir keyDir));
    in map (n: lib.removeSuffix "\n" (builtins.readFile (keyDir + "/${n}"))) files;

  repoPath = "/var/lib/homelab";
  repoUrl = "https://github.com/teststuffstash/homelab.git";

  # The ref the box follows: MASTER (ADR-129 as amended 2026-09-14). The human gate is the
  # `/mgmt/` CODEOWNERS row — every change to this closure (mgmt/nixos/) and to the box scripts
  # (mgmt/scripts/) is a human read before it merges — plus `scripts/` (the shared verbs) and
  # `policy/` staying owned, so everything the box executes from its checkout is codeowner-gated
  # at merge. The operator-advanced `mgmt-release` ref this was born with (2026-09-12) was a
  # SECOND promotion of already-reviewed commits, not safety: it was never created, and the box
  # had pull + gate + rollback the whole time. What stays deliberate is the ACTIVATION: mgmt-pull
  # rebuilds the closure only when `mgmt/nixos/` changed between the activated revision and the
  # target; a master move that touches only scripts or policy advances the checkout (the units
  # read those files at each start) and activates nothing.
  mgmtRef = "master";

  # Written after a successful `nixos-rebuild test`, read to decide whether a promotion is even
  # allowed. Without it, a crash between `git reset` and `test` silently stops updates forever,
  # and the belt could promote a closure nothing ever activated.
  activatedStamp = "/var/lib/mgmt/activated-rev";

  # Set at install time — see the boot.loader block. "bios" is the conservative default for the
  # pilot; "uefi" is the better one on hardware that supports it.
  # "bios" ON EVIDENCE, not for lack of UEFI (2026-09-13): the installer booted UEFI and a UEFI
  # install DID land (a "Linux Boot Manager" entry was written). But this is a CSM firmware whose
  # BIOS-setup boot priority (operator-set: USB, disk, PXE) is authoritative — it re-derives the
  # NVRAM BootOrder from that list on every boot, legacy device entries first, so `efibootmgr -o`
  # was overwritten and the UEFI entry sat behind the legacy "Hard Drive" one. GRUB in the
  # BIOS-boot partition IS what that legacy entry boots, and it needs no NVRAM at all. Nothing is
  # lost: boot counting does not exist in this pin either way (docs/management-box.md §Rollback).
  bootMode = "bios";

  # The loops' TOOLS (FU-305, operator order 2026-10-10): the gate's own machinery never depends on
  # the tree it judges, nor on master's devbox toolchain — a bad devbox.lock on master wedged the
  # sentinel silent (2026-10-07), so the revert PR could never get its required check. These come
  # from THIS closure, pinned by mgmt/nixos/flake.lock, on every loop unit's `path`. The three
  # tools whose version is part of the change a loop acts on — tofu, talosctl, helm — are read
  # from the checkout's devbox.lock as DATA and realised by nix (mgmt/scripts/mgmt-tools.sh,
  # mgmt_tree_path); devbox itself never runs in a gate loop. A bump of this list's versions is a
  # flake.lock bump (docs/dependency-classes.yaml, the mgmt-flake class).
  boxTools = with pkgs; [
    bash coreutils findutils util-linux gnugrep gawk gnused
    git nix curl jq openssl openssh
    yq-go kubectl awscli2
    python3    # mgmt-kata-probe.sh asks the launch island for the ride's volume (standard library only)
    iproute2 iputils dnsutils netcat-gnu
    ipmitool   # the bmc verbs run it HERE: after the move only this box can reach a BMC
  ];
in
{
  # ── identity + network ────────────────────────────────────────────────────────────────────────
  networking.hostName = "mgmt";
  networking.useDHCP = false;
  networking.useNetworkd = true;

  # Matched by MAC, not by interface name: a guessed `enpXsY` (or a rename after a kernel bump) is
  # a box that is simply gone, with no console to fix it. The MAC is already the one DHCP source
  # of truth — opnsense/dnsmasq-dhcp.py.
  systemd.network.networks."10-lan" = {
    matchConfig.MACAddress = "8c:89:a5:23:49:da";
    address = [ "192.168.2.53/24" ];
    # STATIC on purpose: a DHCP-reserved address makes the box's identity depend on the router's
    # dnsmasq being up when it boots (the ghost-node class in docs/runbook.md). The reservation
    # STAYS anyway — the installer boots before any config exists and needs a lease.
    gateway = [ "192.168.2.1" ];
    # Unbound on OPNsense. No second resolver: if the router is down there is no egress to resolve
    # FOR, and the box's own job does not need DNS to keep running.
    dns = [ "192.168.2.1" ];
  };
  # The management NIC (TP-Link, enp2s0 today — matched by MAC like the LAN leg) on its own 5-port
  # switch with the BMCs: 192.168.15.0/24 (docs/ip-plan.md), static, no gateway, no DHCP — and
  # the box never forwards, so nothing on the LAN can reach a BMC. `RequiredForOnline = "no"`: an
  # uncabled leg must never hold network-online.target, or systemd goes degraded and
  # mgmt-confirm's gate reboots the box back. Without carrier networkd configures nothing here.
  systemd.network.networks."20-mgmt" = {
    matchConfig.MACAddress = "50:3e:aa:10:ae:16";
    address = [ "192.168.15.53/24" ];
    linkConfig.RequiredForOnline = "no";
    networkConfig.LinkLocalAddressing = "no";
  };
  networking.hosts = lib.mapAttrs' (name: b: lib.nameValuePair b.ip [ name ]) bmcHosts;
  services.timesyncd.servers = [ "192.168.2.1" ];

  networking.firewall = {
    enable = true;
    allowedTCPPorts = [ 22 ];
  };

  # ── metrics (FU-252) ───────────────────────────────────────────────────────────────────────────
  # The box's loops had no series at all: a four-day standing refusal of `main` restated itself
  # 1101 times with nothing watching (docs/management-box.md §"A standing refusal is a THIRD
  # verdict shape"). Transport = the hypervisors' pattern (operator, 2026-09-21): node_exporter +
  # the textfile collector, scraped by the cluster Prometheus as a static target (job mgmt-node,
  # argocd/resources/mgmt-metrics/). The loops write /var/lib/node-exporter-textfile/*.prom.
  # Port 9100 opens to the LAN only (below) — cluster scrapes leave the pod network masqueraded to
  # a node address in 192.168.2.0/24.
  services.prometheus.exporters.node = {
    enable = true;
    port = 9100;
    extraFlags = [ "--collector.textfile.directory=/var/lib/node-exporter-textfile" ];
  };
  # NOT the module's openFirewall/firewallFilter: it wraps the filter in ip46tables, so an IPv4
  # `-s` is also fed to ip6tables, which rejects it — the firewall unit fails, systemd goes
  # degraded, and mgmt-confirm's gate reboots the box back (read from the evaluated
  # extraCommands, 2026-09-21). IPv4 only, by hand; the add is preceded by a delete so a firewall
  # reload never stacks duplicates.
  # Port 80 (the router package mirror, below) opens to the LAN the same way.
  networking.firewall.extraCommands = ''
    iptables -D nixos-fw -s 192.168.2.0/24 -p tcp -m tcp --dport 9100 -j nixos-fw-accept 2>/dev/null || true
    iptables -A nixos-fw -s 192.168.2.0/24 -p tcp -m tcp --dport 9100 -j nixos-fw-accept
    iptables -D nixos-fw -s 192.168.2.0/24 -p tcp -m tcp --dport 80 -j nixos-fw-accept 2>/dev/null || true
    iptables -A nixos-fw -s 192.168.2.0/24 -p tcp -m tcp --dport 80 -j nixos-fw-accept
  '';

  # ── the router PACKAGE MIRROR (FU-297 (1), docs/management-box.md §The router package mirror) ──
  # A pull-through cache of pkg.opnsense.org for the routers: the CARP BACKUP has no WAN behind the
  # gate, so it fetches firmware from here (same L2), and every router may. Packages and sets are
  # signed and the routers verify them, so plain HTTP on the LAN adds no trust. ONE caching rule
  # for every path — upstream sends ETag/Last-Modified and no cache headers, so a stored copy is
  # re-validated after a minute with a conditional GET (a 304 for an unchanged file) and served
  # stale when upstream is unreachable; no per-filename list to go stale. A rebuildable cache, not
  # storage: deleting /var/cache/nginx/opnsense-pkg loses nothing. The upstream name is resolved
  # at REQUEST time (a variable + resolved's stub), so a DNS outage at boot or activation cannot
  # fail the unit — a failed unit degrades systemd, which is what mgmt-confirm's gate reads.
  services.nginx = {
    enable = true;
    appendHttpConfig = ''
      proxy_cache_path /var/cache/nginx/opnsense-pkg levels=1:2 keys_zone=opnsense_pkg:16m
                       max_size=30g inactive=120d use_temp_path=off;
    '';
    virtualHosts."opnsense-pkg" = {
      default = true;
      listen = [ { addr = "0.0.0.0"; port = 80; } ];
      locations."/".extraConfig = ''
        resolver 127.0.0.53 valid=300s ipv6=off;
        set $opnsense_pkg pkg.opnsense.org;
        proxy_pass https://$opnsense_pkg;
        proxy_set_header Host $opnsense_pkg;
        proxy_ssl_server_name on;
        proxy_ssl_name $opnsense_pkg;
        proxy_ssl_verify on;
        proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;
        proxy_http_version 1.1;
        proxy_read_timeout 300s;
        proxy_cache opnsense_pkg;
        proxy_cache_valid 200 1m;
        proxy_cache_revalidate on;
        proxy_cache_lock on;
        proxy_cache_lock_timeout 15m;
        proxy_cache_use_stale error timeout updating http_500 http_502 http_503 http_504;
        add_header X-Cache-Status $upstream_cache_status always;
      '';
    };
  };

  # ── boot + rollback ───────────────────────────────────────────────────────────────────────────
  # ⚠ DECIDE `bootMode` AT INSTALL TIME, when the firmware is finally known. The pilot is a ~2011
  # ThinkCentre Edge and its firmware is UNVERIFIED. There is no "safely covers both": GRUB with
  # device = "nodev" installs an EFI binary ONLY, so on a legacy-BIOS box that combination yields
  # an UNBOOTABLE system. The disko layout carries both a BIOS-boot partition and an ESP so either
  # choice works without re-partitioning.
  #
  # Check first (in the installer): `[ -d /sys/firmware/efi ] && echo UEFI || echo legacy-BIOS`.
  #
  # ⚠ AUTOMATIC boot-failure rollback is NOT available on either branch. systemd-boot's boot
  # counting is the mechanism that would provide it, and `boot.loader.systemd-boot.bootCounting`
  # DOES NOT EXIST in this pin (nixos-26.05, rev 21a67dc — grepped, 2026-09-12). So a kernel or
  # initrd that activates cleanly and then fails to boot needs hands on this box, in both modes.
  # docs/management-box.md §Rollback layer 2 says the same. That is the pilot's accepted limit.
  boot.loader = lib.mkMerge [
    (lib.mkIf (bootMode == "bios") {
      # ⚠ Do NOT set `device` here: disko already registers the disk carrying the EF02 BIOS-boot
      # partition, and setting both trips "duplicated devices in mirroredBoots" (found by
      # evaluating this config, 2026-09-12). One home for the device: disko.nix.
      grub = {
        enable = true;
        efiSupport = false;
        # Keep the generation list short enough to fit the ESP — see disko.nix's sizing note.
        configurationLimit = 10;
      };
    })
    (lib.mkIf (bootMode == "uefi") {
      grub.enable = false;
      systemd-boot = {
        enable = true;
        configurationLimit = 10;
      };
      # TRUE on purpose, and it is a real choice: with `false` (bootctl --no-variables) no NVRAM
      # entry is written and booting depends on this 2011 firmware trying the removable fallback
      # path. On a headless box with no BMC that is a coin flip you cannot recover remotely. Flip
      # it only if the firmware is known to mangle NVRAM entries — decide with the stick in hand.
      efi.canTouchEfiVariables = true;
    })
  ];

  # ── access ────────────────────────────────────────────────────────────────────────────────────
  services.openssh = {
    enable = true;
    settings = {
      PasswordAuthentication = false;
      KbdInteractiveAuthentication = false;
      PermitRootLogin = "prohibit-password";
    };
    # ⚠ This does NOT import a host key — sshd GENERATES one at this path when it is missing. To
    # keep the jail's known_hosts stable across a reinstall, the wallet's key must be placed by
    # the installer: `nixos-anywhere --extra-files <dir>` with the key at
    # etc/ssh/ssh_host_ed25519_key (mode 600). See flake.nix's install command.
    hostKeys = [
      { path = "/etc/ssh/ssh_host_ed25519_key"; type = "ed25519"; }
    ];
  };
  users.users.root.openssh.authorizedKeys.keys = authorizedKeys;

  # An empty key list is a brick: no console, no password, no way in. Fail the BUILD instead.
  assertions = [{
    assertion = authorizedKeys != [ ];
    message = ''
      mgmt/nixos/hosts/mgmt/keys/ holds no TRACKED *.pub — the box would install with no way to log in.
      Add the operator's key AND the jail's (rotation = add-new → verify → remove-old), and
      `git add` them: a flake cannot see untracked files.
    '';
  }];

  # FU-240: the devbox CLI is ONE version fleet-wide (each release bakes its own plugin versions
  # into devbox.lock, so runners that disagree flip-flop the lock). nixos-26.05 ships 0.17.2; this
  # overlay rebuilds the nixpkgs derivation at the fleet version, so every `pkgs.devbox` below
  # follows. Moves TOGETHER with docker/arc-runner's `ARG DEVBOX_VERSION` and agent-base's
  # `jetpackio/devbox` tag (the Renovate `devbox CLI` group, #4100) — but Renovate cannot see or
  # bump this (the nix manager is disabled, and a bump needs both hashes recomputed by a build),
  # so it is a hand bump the same week, like the jail's ENV: set `version`, put `lib.fakeHash` in
  # both hashes, build, paste the reported hashes. 0.23.0's go.mod requires go >= 1.27 while
  # 26.05's default buildGoModule is go 1.26, hence buildGo127Module (in this same nixpkgs) — drop
  # that line once the default catches up.
  nixpkgs.overlays = [
    (final: prev: {
      devbox = (prev.devbox.override { buildGoModule = prev.buildGo127Module; }).overrideAttrs (finalAttrs: _: {
        version = "0.23.0";
        src = prev.fetchFromGitHub {
          owner = "jetify-com";
          repo = "devbox";
          tag = finalAttrs.version;
          hash = "sha256-GVUjN3FAxaW63YSDpRd4UdJZb0f9KSmTIgJ3O7GoTvU=";
        };
        vendorHash = "sha256-wZ39pbNsdfWhM/5Pw1Tctuj+W/RVQDKiAXg1qg8LFEs=";
      });
    })
  ];

  # ── the toolchain: boxTools above for the loops; devbox only for the report-only/attended rest ──
  # devbox stays installed for what is NOT gate machinery: the belt's OPNsense --check
  # (scripts/opnsense-playbook.sh), the weekly rebuild drill, an operator's shell. MGMT_BOX makes
  # mgmt-tools.sh refuse a devbox fallback in an ssh session too (mgmt-tf's remote half).
  environment.systemPackages = boxTools ++ (with pkgs; [
    devbox
    rsync
  ]);
  environment.variables.MGMT_BOX = "1";
  nix.settings = {
    experimental-features = [ "nix-command" "flakes" ];
    trusted-users = [ "root" ];
  };
  programs.git.config.safe.directory = repoPath;

  # A 120 GB disk and an hourly build loop: without GC the store fills, and a full root means nix
  # cannot build — which breaks the repair path itself, not just the next update.
  nix.gc = {
    automatic = true;
    dates = "weekly";
    options = "--delete-older-than 60d";
  };
  nix.settings.min-free = 5 * 1024 * 1024 * 1024;
  nix.settings.max-free = 20 * 1024 * 1024 * 1024;

  systemd.tmpfiles.rules = [
    "d /var/lib/mgmt 0700 root root -"
    # node_exporter's textfile dir (FU-252). Its own dir because /var/lib/mgmt is 0700 and holds the
    # credential env files — the exporter (a DynamicUser) must read these metrics and nothing else.
    "d /var/lib/node-exporter-textfile 0755 root root -"
  ];

  # ── the checkout the whole loop depends on ────────────────────────────────────────────────────
  systemd.services.mgmt-checkout = {
    description = "ensure ${repoPath} is a checkout of the expected remote";
    path = with pkgs; [ git coreutils ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      TimeoutStartSec = "10m";
      Environment = [ "HOME=/root" ];
    };
    script = ''
      set -euo pipefail
      if [ ! -d ${repoPath}/.git ]; then
        git clone --origin origin ${repoUrl} ${repoPath}
        exit 0
      fi
      # A hand-cloned repo with the wrong remote would let the loop reset to the wrong tree.
      have="$(git -C ${repoPath} remote get-url origin)"
      [ "$have" = "${repoUrl}" ] || { echo "origin is '$have', expected ${repoUrl}" >&2; exit 1; }
    '';
  };

  # ── the pull loop (ARMED 2026-09-14 — ADR-129 amended: follow master) ──────────────────
  # Fetch master AUTHENTICATED (the #1637 rule: never an anonymous request from this box),
  # advance the checkout, and ACTIVATE the closure only when `mgmt/nixos/` changed since the last
  # activated revision (`test` leaves the boot default alone); then hand the verdict to the
  # deadman. A move that touches nothing under mgmt/nixos/ only moves the checkout + the stamp.
  systemd.services.mgmt-pull = {
    description = "follow master; re-activate the closure only when mgmt/nixos/ changed";
    after = [ "mgmt-checkout.service" "network-online.target" ];
    wants = [ "mgmt-checkout.service" "network-online.target" ];
    # bash/curl/jq/openssl: mgmt/scripts/mgmt-lib.sh's mgmt_git mints the App token (JWT → installation
    # token) for the per-invocation auth header; no token (unprovisioned box) → plain git, loudly.
    path = with pkgs; [ bash git nix nixos-rebuild systemd curl jq openssl coreutils gnugrep gawk gnused ];
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = "45m"; # Type=oneshot has NO default timeout; an unreachable cache would hang forever
      Environment = [ "HOME=/root" ];
      EnvironmentFile = [ "-/var/lib/mgmt/env" ]; # the App id/installation/key path, root-only, never in the store
    };
    script = ''
      set -euo pipefail
      cd ${repoPath}
      # The lib is read from the checkout BEFORE the reset — the shape the sentinel/apply units
      # already rely on; a broken lib on master is a merged, codeowner-read commit, not a surprise.
      . ${repoPath}/mgmt/scripts/mgmt-lib.sh
      if ! mgmt_gh_token >/dev/null 2>&1; then
        echo "no App token available (/var/lib/mgmt/env unprovisioned?) — fetching unauthenticated" >&2
      fi
      mgmt_git fetch --quiet origin ${mgmtRef} || { echo "fetch of origin/${mgmtRef} FAILED — leaving the checkout as is" >&2; exit 1; }
      target="$(git rev-parse FETCH_HEAD)"
      # Compare against what was actually ACTIVATED, not against pre-fetch HEAD: a crash between
      # the reset and the activation would otherwise look like "no new commits" forever.
      activated=""
      [ -f ${activatedStamp} ] && activated="$(cat ${activatedStamp})"
      if [ "$target" = "$activated" ]; then
        echo "already at $target"
        exit 0
      fi
      if [ -n "$activated" ] && git cat-file -e "$activated^{commit}" 2>/dev/null \
         && git diff --quiet "$activated" "$target" -- mgmt/nixos/; then
        git reset --hard --quiet "$target"
        printf '%s' "$target" > ${activatedStamp}
        echo "advanced the checkout to $target — mgmt/nixos/ unchanged since $activated, closure not re-activated"
        exit 0
      fi
      git reset --hard --quiet "$target"
      echo "activating $target (mgmt/nixos/ changed; boot default unchanged until the gate passes)"
      nixos-rebuild test --flake ${repoPath}/mgmt/nixos#mgmt
      printf '%s' "$target" > ${activatedStamp}
      # --no-block: this oneshot must not wait on a unit that may reboot the machine.
      systemctl start --no-block mgmt-confirm.service
    '';
  };
  systemd.timers.mgmt-pull = {
    enable = true; # armed 2026-09-14 (the ADR-129 amendment); hourly level, the doorbell (FU-237 d) is the later edge
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "hourly";
      RandomizedDelaySec = "10m";
      Persistent = true;
    };
  };

  # ── the DEADMAN: box-local only, and its only action is a reboot ──────────────────────────────
  # Started by mgmt-pull, never by a timer. The gate checks only properties whose loss cannot be
  # recovered without carrying a stick to the box (sshd + keys + network + systemd + store), and
  # none of them may skip. On failure: reboot, which lands on the untouched boot default, because
  # `test` never promoted anything. NO `--rollback` — that would demote the generation before the
  # good one, and on a first update it exits non-zero and (under systemd's `set -e` script
  # wrapper) would skip the reboot entirely, leaving a broken closure live with no console.
  systemd.services.mgmt-confirm = {
    description = "post-activation gate: promote the closure, or reboot back to the boot default";
    # ⚠ gnugrep/gawk/gnused are NOT in coreutils. The probe's every parse uses them; without them
    # the gate's sshd + network checks fail on a healthy box → reboot loop (found 2026-09-13 by
    # running the belt under its unit: "unparseable version output" was awk missing, not talosctl).
    path = with pkgs; [ bash iproute2 iputils openssh systemd nix nixos-rebuild coreutils gnugrep gawk gnused ];
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = "15m";
      Environment = [ "HOME=/root" "MODE=gate" ];
    };
    script = ''
      set -uo pipefail
      if ${repoPath}/mgmt/scripts/mgmt-probe.sh; then
        echo "gate PASS — promoting this closure to the boot default"
        nixos-rebuild boot --flake ${repoPath}/mgmt/nixos#mgmt
      else
        echo "gate FAIL — rebooting into the untouched boot default" >&2
        rm -f ${activatedStamp}   # so the next pull re-activates and re-gates rather than skipping
        systemctl --no-block reboot
      fi
    '';
  };

  # ── the DRIFT BELT: reports, never acts ───────────────────────────────────────────────────────
  # FU-097's belt and this box's fleet-facing health check, on a timer. A failure here means
  # something OUT THERE is wrong (or genuinely drifted); it changes no generation and reboots
  # nothing. Publishes through node_exporter's textfile collector (mgmt_probe_belt.prom — the node
  # diff's mgmt_node_drift and the belt's own liveness), scraped as job mgmt-node (FU-252).
  systemd.services.mgmt-belt = {
    description = "drift belt: tofu plan + talosctl skew + opnsense --check (report only)";
    after = [ "mgmt-checkout.service" ];
    wants = [ "mgmt-checkout.service" ];
    # devbox: check_ansible's opnsense-playbook.sh only — every other belt check runs on boxTools
    path = boxTools ++ [ pkgs.devbox ];
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = "30m";
      # PVE_SSH_KEY: check_ansible's --check of the apply_ansible groups (Matchbox) rides it
      Environment = [ "HOME=/root" "MODE=belt" "MGMT_BOX=1" "PVE_SSH_KEY=/var/lib/mgmt/pve-ssh/id_ed25519" ];
      # The credentials. NOT in this closure (public repo, world-readable store): a root-only file
      # placed by mgmt/scripts/mgmt-provision-secrets.sh (--extra-files at install, --push to rotate),
      # read at each start so a rotation needs no restart. The leading "-" means a missing file
      # does not fail the unit — the probe then SKIPS loudly, which is the "not provisioned yet"
      # signal, not a fault. The same line goes on the apply unit when phase B adds one.
      EnvironmentFile = [ "-/var/lib/mgmt/env" ];
    };
    script = "${repoPath}/mgmt/scripts/mgmt-probe.sh";
  };
  systemd.timers.mgmt-belt = {
    # ARMED 2026-09-21. It was parked at phase A "the creds it probes are not here yet" — they have
    # been here since the 09-13 state migration, and the timer stayed masked, so the belt last ran
    # on 2026-09-13 09:32 and nothing said so for eight days. Evidence before arming: started by
    # hand on the box, 5 checks green in ~90 s (tofu:provisioning, tofu:github, talos skew, the
    # OPNsense --check, creds). Report-only by construction — it changes no generation and reboots
    # nothing (§Rollback layer 1), so the cost of arming it is one 90 s run per quarter hour.
    enable = true;
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "*:0/15";
      RandomizedDelaySec = "2m";
      Persistent = true;
    };
  };

  # ── state snapshots (docs/tofu-state.md §Snapshots, FU-012) ─────────────────────────────────
  # The level backstop. mgmt-tf and mgmt-apply already snapshot the root they just wrote, inside
  # their own lock span; this timer catches every state change made ANYWHERE else — the four
  # Garage-backed roots are applied from the host and the jail, never from here. Idempotent by
  # (serial, lineage), so an hour in which nothing changed costs a few jq reads and five S3 GETs.
  # Takes the loops' lock itself (standalone run), so it can never read main mid-write.
  systemd.services.mgmt-state-snapshot = {
    description = "tofu state snapshots: dated, encrypted, round-trip verified (every root)";
    after = [ "mgmt-checkout.service" "network-online.target" ];
    wants = [ "mgmt-checkout.service" ];
    path = boxTools;
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = "20m";
      Environment = [ "HOME=/root" "MGMT_BOX=1" ];
      EnvironmentFile = [ "-/var/lib/mgmt/env" ]; # TOFU_STATE_PASSPHRASE + the Garage state key
    };
    script = "${repoPath}/mgmt/scripts/mgmt-state-snapshot.sh";
  };
  systemd.timers.mgmt-state-snapshot = {
    enable = true;
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "hourly";
      RandomizedDelaySec = "5m";
      Persistent = true;
    };
  };

  # ── the SENTINEL: plan-on-PR (ADR-131, docs/management-box.md §MB3) ──────────────────────────
  # Plans open homelab PR heads behind the input allowlist (policy/mgmt/plan-input.yaml, read
  # from MASTER), posts the verdict under the homelab-sentinel App. The timer is the LEVEL
  # backstop; the cluster's doorbell is the later edge. Same env file as the belt (the
  # per-role split is FU-237's residual); the App key sits beside it, root-only.
  systemd.services.mgmt-sentinel = {
    description = "management sentinel: plan open PR heads behind the input allowlist, verdict-only back";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = boxTools;
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = "40m";
      Environment = [ "HOME=/root" "MGMT_BOX=1" ];
      EnvironmentFile = [ "-/var/lib/mgmt/env" ];
    };
    script = "${repoPath}/mgmt/scripts/mgmt-sentinel.sh";
  };
  systemd.timers.mgmt-sentinel = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "*:0/5";
      RandomizedDelaySec = "30s";
      Persistent = true;
    };
  };

  # ── the APPLY loop (phases B/C): master moved → plan → apply-allowlist → apply ────────────────
  # Applies ONLY plans whose every changed address is on the policy's apply allowlist (the
  # residue the operator ruled the test surface, 2026-09-13); anything else is refused with a
  # `management-apply` status on the commit and waits for a human. Shares the sentinel's flock:
  # the two read the same state file.
  systemd.services.mgmt-apply = {
    description = "management apply loop: master → plan → apply-allowlist → apply";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = boxTools;
    # restartIfChanged = false — the reconciler's/drill's rule, for the same reason: a mgmt-pull activation
    # that changes this unit must never kill a running tick. FU-301 drill 2 (2026-10-10): a closure
    # activation at 16:53:21Z SIGTERMed the tick 10 min after it applied argo-cd 9.5.22, mid-settle — no
    # verdict, the lease left to expire, the window left open. The timer's next tick picks up the new unit.
    restartIfChanged = false;
    serviceConfig = {
      Type = "oneshot";
      # 5h, was 40m: a box helm apply (FU-301, mgmt/scripts/mgmt-helm.sh) runs its whole bracket inside
      # this tick — a longhorn restore point (on-demand backups ≤30m + pg-backup.sh now ≤90m), the
      # apply (argo-cd's helm timeout 15m), one-at-a-time engine moves (≤15m each, stops at the first
      # failure) and the settle. Plain ticks still take a minute; the timer never stacks a oneshot.
      TimeoutStartSec = "5h";
      # PVE_SSH_KEY: the box's copy of the Proxmox seed key — the Matchbox plays' ssh identity
      # (ansible/group_vars/matchbox.yml defaults to the jail's path). The ansible applier (ADR-152
      # step 2, mgmt/scripts/mgmt-ansible.sh) runs ansible-core from the clone's devbox.lock as data.
      Environment = [ "HOME=/root" "MGMT_BOX=1" "PVE_SSH_KEY=/var/lib/mgmt/pve-ssh/id_ed25519" ];
      EnvironmentFile = [ "-/var/lib/mgmt/env" ];
    };
    script = "${repoPath}/mgmt/scripts/mgmt-apply.sh";
  };
  systemd.timers.mgmt-apply = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "*:2/5";
      RandomizedDelaySec = "30s";
      Persistent = true;
    };
  };

  # ── the UPGRADE-LEASE loop (ADR-150, docs/management-box.md §MB5): expired lease → revert PR ──
  # Commit-confirm for upgrades whose cone holds their own detector (kube-prometheus-stack IS
  # Prometheus): the actor's PreSync hook declares a lease, its PostSync hook verifies and deletes
  # it, and THIS loop opens ONE pin-only revert PR for every lease still declared past its
  # deadline (the reflex approves, CI gates, never a direct push). The box never diagnoses.
  # Same env file and App identity as the sentinel (homelab-sentinel — needs contents:write for
  # the push, the one operator click; pre-click every revert lands as outcome `error`, alerted).
  # Shares the sentinel/apply flock; its own clone under /var/lib/mgmt/lease. Offset from the
  # sentinel (*:0/5) and the apply loop (*:2/5) so the three never queue on the lock at once.
  # The longhorn ENGINE MOVES (FU-301, operator 2026-10-10): their own oneshot, started by the apply tick
  # (`systemctl start --no-block`) — never a timer — so a multi-hour run never holds the apply loop's tick.
  #   TimeoutStartSec = infinity — bounded by construction instead: one move ≤ HELM_ENGINE_TIMEOUT (60 min,
  #     then STOP), a finite move list, and the ⚓ lease renewed only on PROGRESS: a hung run stops renewing,
  #     its lease expires within one move budget and the lease loop's `forward_only` fires the dead-man
  #     (MgmtHelmApplyStopped). A wall-clock cap here would only re-create the 2026-10-10 kill.
  #   restartIfChanged = false — an activation never kills a run mid-move (the drill-2 lesson, #2466).
  systemd.services.mgmt-helm-engines = {
    description = "management box: longhorn engine moves under their own window + progress-renewed lease (FU-301)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = boxTools;
    restartIfChanged = false;
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = "infinity";
      Environment = [ "HOME=/root" "MGMT_BOX=1" ];
      EnvironmentFile = [ "-/var/lib/mgmt/env" ];
    };
    script = "${repoPath}/mgmt/scripts/mgmt-helm-engines.sh";
  };

  systemd.services.mgmt-lease = {
    description = "management upgrade-lease loop: expired lease → pin-only revert PR";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = boxTools;
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = "20m";
      Environment = [ "HOME=/root" "MGMT_BOX=1" ];
      EnvironmentFile = [ "-/var/lib/mgmt/env" ];
    };
    script = "${repoPath}/mgmt/scripts/mgmt-lease.sh";
  };
  systemd.timers.mgmt-lease = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "*:3/5";
      RandomizedDelaySec = "30s";
      Persistent = true;
    };
  };

  # ── the NODE RECONCILER (ADR-132 §MB4 layers 3–5): reconcile:auto nodes → the upgrade verb ─────
  # For each node machines/machines.yaml declares `reconcile: auto`, diff the declared install
  # (main's applied node_install_targets) against live (mgmt-probe.sh's check_nodes) and, on a
  # version/schematic gap, run `node-maintenance.sh upgrade <node>` — WIP 1, the verb's floors, one
  # attempt per declared target, then PARKED (state in /var/lib/mgmt/reconcile/, metrics via the
  # textfile). The sync runs INSIDE this oneshot, so the unit is the window: runs serialize and
  # the timer cannot start a second one. Two settings are load-bearing:
  #   restartIfChanged = false — a mgmt-pull activation that changes this unit must NEVER restart
  #     it: that would kill a window mid-install. A change takes effect at the next tick.
  #   TimeoutStartSec = 5h — past the verb's own bounds (settle 1h + drain + install + Ready 15m +
  #     storage/Garage/CNPG waits); a sync killed here is found "syncing" by the next tick and parked.
  systemd.services.mgmt-reconcile = {
    description = "node reconciler: reconcile:auto nodes to their declared install (report + one attempt)";
    after = [ "mgmt-checkout.service" "network-online.target" ];
    wants = [ "mgmt-checkout.service" "network-online.target" ];
    path = boxTools;
    restartIfChanged = false;
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = "5h";
      Environment = [ "HOME=/root" "MGMT_BOX=1" ];
      EnvironmentFile = [ "-/var/lib/mgmt/env" ];
    };
    script = "${repoPath}/mgmt/scripts/mgmt-reconcile.sh";
  };
  systemd.timers.mgmt-reconcile = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "*:4/10";
      RandomizedDelaySec = "1m";
      Persistent = true;
    };
  };

  # ── the OPNsense REBUILD DRILL (FU-297, docs/opnsense-test-vm.md §The rebuild drill) ──────────
  # Weekly: build a router VM from nothing on nx-02, converge ALL router code (the harness), probe
  # it by behaviour from a throwaway container on its isolated LAN (DHCP lease, DNS override,
  # HAProxy TLS on a VIP, a REAL BGP session from a fake ASN-64513 peer), score its config.xml
  # against prod's (GET only), destroy both. Report-only: it changes nothing on the router or the
  # fleet. Metrics → mgmt_opnsense_drill.prom (the textfile), belts in
  # argocd/resources/mgmt-metrics/opnsense-drill.yaml. Creds: the env file's prod OPNsense pair
  # (read into a 0600 curl config and unset before anything else runs) + the pve seed key; the
  # drill VM's own creds are minted per run in memory.
  #   restartIfChanged = false — an activation mid-drill must not kill it with a VM half-built
  #     (the script's trap destroys on exit, but a SIGKILL after TimeoutStopSec would skip it; the
  #     next run's preflight destroys a leftover `opnsense-drill` by name).
  systemd.services.mgmt-opnsense-drill = {
    description = "OPNsense rebuild drill: from-git router VM, converge, probe, score vs prod, destroy";
    after = [ "mgmt-checkout.service" "network-online.target" ];
    wants = [ "mgmt-checkout.service" "network-online.target" ];
    path = with pkgs; [ bash git devbox nix curl jq openssl openssh util-linux coreutils findutils gnugrep gawk gnused ];
    restartIfChanged = false;
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = "3h";
      Environment = [
        "HOME=/root"
        "OPN_TEST_PVE_KEY=/var/lib/mgmt/pve-ssh/id_ed25519"
        "OPN_DRILL_TEXTFILE=/var/lib/node-exporter-textfile/mgmt_opnsense_drill.prom"
        "OPN_DRILL_STATE=/var/lib/mgmt/opnsense-drill"
        "OPN_DRILL_LOCK=/var/lib/mgmt/opnsense-drill.lock"   # = mgmt-router-firmware's: one drill on vm 9199 at a time
      ];
      EnvironmentFile = [ "-/var/lib/mgmt/env" ];
    };
    # The drill runs ~16 min from a DETACHED WORKTREE of the checkout's current revision, not from
    # the checkout itself: mgmt-pull `git reset --hard`s the checkout hourly, and bash reads a
    # script as it runs — a reset mid-drill would execute a mix of two revisions.
    script = ''
      set -euo pipefail
      rev="$(git -C ${repoPath} rev-parse HEAD)"
      src="$(mktemp -d /var/lib/mgmt/opnsense-drill-src.XXXXXX)"
      trap 'git -C ${repoPath} worktree remove --force "$src" >/dev/null 2>&1 || rm -rf "$src"; git -C ${repoPath} worktree prune' EXIT
      git -C ${repoPath} worktree add --quiet --detach "$src" "$rev"
      bash "$src/scripts/opnsense-drill.sh" --ref "$rev"
    '';
  };
  systemd.timers.mgmt-opnsense-drill = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      # Sunday early morning: no rollout windows, CI quiet; the drill holds ~2.5 GiB of nx-02's
      # memory and a few GB of nvme-thin for under an hour, and refuses at preflight otherwise.
      OnCalendar = "Sun *-*-* 03:30:00";
      RandomizedDelaySec = "20m";
      Persistent = true;
    };
  };

  # ── the router CERTIFICATE CARRY (FU-297, docs/management-box.md §Router certificate carry) ─────
  # Nightly: the CARP BACKUP cannot order certificates (no WAN behind the gate), so the MASTER's renewals
  # reach it only through scripts/opnsense-cert-carry.sh. mgmt/scripts/mgmt-cert-carry.sh resolves
  # MASTER/BACKUP LIVE (mgmt-ansible.sh's CARP resolver — roles swap after a failover), yields to a
  # declared window (the apply loop's gate), and runs the carry as the `automation` API user (the env
  # file's pair; its trust access is page-system-certmanager in opnsense_api_users). Idempotent: an
  # up-to-date pair writes nothing. Metrics → mgmt_cert_carry.prom, the belt in
  # argocd/resources/mgmt-metrics/cert-carry.yaml. Runs from a DETACHED WORKTREE of the checkout (the
  # drill's reason: mgmt-pull resets the checkout hourly, bash reads scripts as it runs).
  #   restartIfChanged = false — an activation must not kill a carry between a trust write and the
  #     HAProxy reconfigure (the next night redoes an interrupted one: the copy reads `carry` again).
  systemd.services.mgmt-cert-carry = {
    description = "router cert carry: the CARP MASTER's renewed certificates onto the BACKUP";
    after = [ "mgmt-checkout.service" "network-online.target" ];
    wants = [ "mgmt-checkout.service" "network-online.target" ];
    path = boxTools;
    restartIfChanged = false;
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = "30m";
      Environment = [
        "HOME=/root"
        "MGMT_BOX=1"
        "MGMT_CERT_CARRY_TEXTFILE=/var/lib/node-exporter-textfile/mgmt_cert_carry.prom"
        "MGMT_CERT_CARRY_STATE=/var/lib/mgmt/cert-carry"
      ];
      EnvironmentFile = [ "-/var/lib/mgmt/env" ];
    };
    script = ''
      set -euo pipefail
      rev="$(git -C ${repoPath} rev-parse HEAD)"
      src="$(mktemp -d /var/lib/mgmt/cert-carry-src.XXXXXX)"
      trap 'git -C ${repoPath} worktree remove --force "$src" >/dev/null 2>&1 || rm -rf "$src"; git -C ${repoPath} worktree prune' EXIT
      git -C ${repoPath} worktree add --quiet --detach "$src" "$rev"
      bash "$src/mgmt/scripts/mgmt-cert-carry.sh"
    '';
  };
  systemd.timers.mgmt-cert-carry = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      # The routers' acme.sh cron renews at 00:00 Europe/Tallinn (22:00 / 21:00 UTC); the box runs UTC.
      # 03:15 UTC is hours after it in both seasons and clear of the Sunday drill's 03:30 start (which
      # touches only its own VM anyway).
      OnCalendar = "*-*-* 03:15:00";
      RandomizedDelaySec = "10m";
      Persistent = true;
    };
  };

  # ── the ROUTER VERDICT: `opnsense-test-vm` on every open PR head (ADR-152 step 1, §MB3 "The router
  # surface") ─────────────────────────────────────────────────────────────────────────────────────
  # Heads touching a router path (policy `router_test_vm.paths`) are validated on test VM 9110 by
  # master's harness; every other head gets the n/a success, so the context can be required. PR code
  # runs as `mgmt-opnsense-test` (no shell, no home secrets, a clean env) — the harness's OPN_TEST_RUN_AS.
  # Its own lock (one VM), its own clone under /var/lib/mgmt-router (0711: the sandbox user must
  # traverse to the run's worktrees; /var/lib/mgmt stays 0700). Runs from a DETACHED WORKTREE of the
  # checkout (the drill's reason: mgmt-pull resets the checkout hourly, bash reads scripts as it runs).
  #   restartIfChanged = false — an activation must not kill a run with the VM half-converged (the next
  #     run rolls back anyway, but the head would sit `pending` until the next tick).
  users.users.mgmt-opnsense-test = {
    isSystemUser = true;
    group = "mgmt-opnsense-test";
    home = "/var/lib/mgmt-opnsense-test";
    createHome = true;
    shell = "${pkgs.shadow}/bin/nologin";
  };
  users.groups.mgmt-opnsense-test = { };
  systemd.services.mgmt-router-verdict = {
    description = "router verdict: validate router-path PR heads on the OPNsense test VM, post opnsense-test-vm";
    after = [ "mgmt-checkout.service" "network-online.target" ];
    wants = [ "mgmt-checkout.service" "network-online.target" ];
    path = boxTools ++ (with pkgs; [ bash git devbox nix curl jq openssl openssh util-linux coreutils findutils gnugrep gawk gnused ]);
    restartIfChanged = false;
    serviceConfig = {
      Type = "oneshot";
      TimeoutStartSec = "4h";
      Environment = [
        "HOME=/root"
        "MGMT_BOX=1"
        "OPN_TEST_PVE_KEY=/var/lib/mgmt/pve-ssh/id_ed25519"
        "MGMT_ROUTER_DIR=/var/lib/mgmt-router"
        "MGMT_ROUTER_RUN_AS=mgmt-opnsense-test"
        "MGMT_ROUTER_TEXTFILE=/var/lib/node-exporter-textfile/mgmt_router_verdict.prom"
      ];
      EnvironmentFile = [ "-/var/lib/mgmt/env" ];
    };
    script = ''
      set -euo pipefail
      rev="$(git -C ${repoPath} rev-parse HEAD)"
      src="$(mktemp -d /var/lib/mgmt/router-verdict-src.XXXXXX)"
      trap 'git -C ${repoPath} worktree remove --force "$src" >/dev/null 2>&1 || rm -rf "$src"; git -C ${repoPath} worktree prune' EXIT
      git -C ${repoPath} worktree add --quiet --detach "$src" "$rev"
      bash "$src/mgmt/scripts/mgmt-router-verdict.sh"
    '';
  };
  systemd.timers.mgmt-router-verdict = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "*:1/10";   # offset from the sentinel (*:0/5) and the apply loop (*:2/5)
      RandomizedDelaySec = "1m";
      Persistent = true;
    };
  };

  # ── ROUTER FIRMWARE, the test-VM leg (ADR-152 step 4, §MB3 "Router firmware — the test-VM leg") ──
  # Daily: test VM 9110's own firmware/check on `baseline`; an offered update becomes a `candidate`
  # snapshot, master's harness judges it (router code as the sandbox user, as for a PR verdict), PASS
  # moves the baseline. Mode from master's policy (`router_firmware.mode`). Holds the router verdict's
  # flock (one VM). Its one CARP-node write is each node's firmware.mirror setting (policy
  # `router_firmware.mirror`). Then the BACKUP leg (`router_firmware.backup.mode`, §MB3 "Router firmware —
  # the BACKUP leg"): the live CARP BACKUP takes exactly the baseline's version under a window + lease,
  # snapshot first, rolled back on a bad confirm. Then the MASTER leg (`router_firmware.master.mode`, §MB3
  # "Router firmware — the MASTER leg"): once the BACKUP runs that version, the MASTER takes it through CARP
  # maintenance. Same detached-worktree shape as the verdict. An offered
  # MAJOR (mode on) runs the major trial instead: the rebuild drill's VM with `--major`, report-only.
  #   restartIfChanged = false — an activation must not kill a pass between candidate and promote (the
  #     next pass's offer rolls back to the untouched baseline anyway).
  systemd.services.mgmt-router-firmware = {
    description = "router firmware: the test-VM leg (candidate, harness, promote), then the BACKUP leg (the judged version onto the CARP BACKUP), then the MASTER leg (through CARP maintenance)";
    after = [ "mgmt-checkout.service" "network-online.target" ];
    wants = [ "mgmt-checkout.service" "network-online.target" ];
    path = boxTools ++ (with pkgs; [ bash git devbox nix curl jq openssl openssh util-linux coreutils findutils gnugrep gawk gnused ]);
    restartIfChanged = false;
    serviceConfig = {
      Type = "oneshot";
      # the test-VM leg + the BACKUP leg (lease ≤120 min) + the MASTER leg (lease ≤150 min) in one pass
      TimeoutStartSec = "6h";
      Environment = [
        "HOME=/root"
        "MGMT_BOX=1"
        "OPN_TEST_PVE_KEY=/var/lib/mgmt/pve-ssh/id_ed25519"
        "MGMT_ROUTER_DIR=/var/lib/mgmt-router"
        "MGMT_ROUTER_RUN_AS=mgmt-opnsense-test"
        "MGMT_ROUTER_FIRMWARE_TEXTFILE=/var/lib/node-exporter-textfile/mgmt_router_firmware_leg.prom"
        "MGMT_ROUTER_FIRMWARE_BACKUP_TEXTFILE=/var/lib/node-exporter-textfile/mgmt_router_firmware_backup.prom"
        "MGMT_ROUTER_FIRMWARE_MASTER_TEXTFILE=/var/lib/node-exporter-textfile/mgmt_router_firmware_master.prom"
        "PVE_SSH_KEY=/var/lib/mgmt/pve-ssh/id_ed25519"   # the CARP legs: the node check + the hypervisor verbs + the MASTER's maintenance toggle (root ssh)
        "OPN_DRILL_LOCK=/var/lib/mgmt/opnsense-drill.lock"   # the major trial's drill = the weekly drill's VM + lock
      ];
      EnvironmentFile = [ "-/var/lib/mgmt/env" ];
    };
    script = ''
      set -euo pipefail
      rev="$(git -C ${repoPath} rev-parse HEAD)"
      src="$(mktemp -d /var/lib/mgmt/router-firmware-src.XXXXXX)"
      trap 'git -C ${repoPath} worktree remove --force "$src" >/dev/null 2>&1 || rm -rf "$src"; git -C ${repoPath} worktree prune' EXIT
      git -C ${repoPath} worktree add --quiet --detach "$src" "$rev"
      rc=0
      bash "$src/mgmt/scripts/mgmt-router-firmware.sh" || rc=$?
      # the BACKUP leg after it, whatever its outcome: it installs only what the test VM's baseline holds
      bash "$src/mgmt/scripts/mgmt-router-firmware-backup.sh" || rc=$?
      # the MASTER leg last: it runs only once the live BACKUP already holds the judged version
      bash "$src/mgmt/scripts/mgmt-router-firmware-master.sh" || rc=$?
      exit "$rc"
    '';
  };
  systemd.timers.mgmt-router-firmware = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      # after the cert carry (03:15) and the Sunday drill's 03:30 start (its own VM); before the day's
      # PR traffic. A pass that finds the verdict holding the VM does nothing; the next day retries.
      OnCalendar = "*-*-* 04:40:00";
      RandomizedDelaySec = "10m";
      Persistent = true;
    };
  };

  # ── the box holds no workloads, no storage, no container runtime (the package mirror is a cache) ─
  documentation.enable = false;
  services.xserver.enable = false;
  system.stateVersion = "26.05";
}
