#!/usr/bin/env python3
"""Configure OPNsense dnsmasq as the LAN DHCP server (config-as-code).

Replaces the deprecated ISC dhcpd (which has no settings API) with dnsmasq, which
DOES expose a clean API. dnsmasq here is DHCP-only (port=0) so Unbound keeps :53.
Idempotent: clears and rebuilds the DHCP arrays, then sets general + applies.

PXE/iPXE is intentionally NOT configured here — OPNsense's dnsmasq plugin doesn't
expose pxe-service and won't emit the bootfile. PXE boot is delivered by a dnsmasq
proxy-DHCP on the Matchbox LXC instead (see ansible/matchbox-proxydhcp.yml).

Run:
    export OPN_API_KEY=...  OPN_API_SECRET=...      # same creds as ansible/opnsense-*.yml
    python3 opnsense/dnsmasq-dhcp.py

OPN_CHECK=1: READ-ONLY — compare live with the data below, print each difference and an
ansible-shaped recap line (`<host> : ok=1 changed=N unreachable=0 failed=0`), write nothing.
The management box's applier (mgmt/scripts/mgmt-ansible.sh) reads that line as this script's
`--check` (preflight + confirm); an apply run prints the same line (changed = the differences it
found before rebuilding). An API that does not answer → `unreachable=1`, exit 4.

Reboot-safety: ISC dhcpd must also be DISABLED. There is no API for it — uncheck
Services > ISC DHCPv4 > [LAN] > Enable in the OPNsense UI (one-time manual step).
"""
import base64, json, os, ssl, sys, urllib.error, urllib.request

HOST = os.environ.get("OPN_HOST", "192.168.2.1")
# OPN_DHCP_ENABLE=0: the STANDBY profile (docs/router-move.md) — the config converges, the
# server stays off, so a node standing on the real LAN never answers prod's clients.
ENABLE = os.environ.get("OPN_DHCP_ENABLE", "1")
# OPN_DHCP_SERVER: which server answers on this box — kea (the router since window 1, ADR-145;
# opnsense/kea-dhcp.py) or dnsmasq (Big Data, the fallback — run it with OPN_DHCP_SERVER=dnsmasq).
# The one home of the choice: kea-dhcp.py reads it from here.
# The other server converges OFF, so two never bind :67 (the drill runs every opnsense/*.py).
SERVER = os.environ.get("OPN_DHCP_SERVER", "kea")
if SERVER not in ("dnsmasq", "kea"):
    sys.exit("OPN_DHCP_SERVER must be dnsmasq or kea")
KEY = os.environ["OPN_API_KEY"]
SEC = os.environ["OPN_API_SECRET"]
BASE = f"https://{HOST}/api/dnsmasq"
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
AUTH = "Basic " + base64.b64encode(f"{KEY}:{SEC}".encode()).decode()

# --- LAN DHCP definition (mirrors the migrated-from ISC dhcpd config) -----------
INTERFACE = "lan"
# DHCP pool starts at .100 so .2-.99 is a generous STATIC range (cluster LAN VIPs,
# infrastructure, reservations). Was .10-.245 (only .2-.9 static, which filled up).
# Devices that were leased below .100 are pinned via HOSTS below so they don't
# renumber; new dynamic clients land in .100-.245 (146 addrs, ample).
RANGE = {"interface": INTERFACE, "start_addr": "192.168.2.100", "end_addr": "192.168.2.245",
         "subnet_mask": "255.255.255.0", "lease_time": "7200", "domain_type": "range",
         "domain": "teststuff.net", "description": "LAN pool"}
OPTIONS = [  # explicit router + DNS so clients get the gateway / Unbound resolver
    {"type": "set", "option": "3", "interface": INTERFACE, "value": "192.168.2.1"},
    {"type": "set", "option": "6", "interface": INTERFACE, "value": "192.168.2.1"},
]
HOSTS = [  # static reservations preserved from ISC
    {"host": "pve", "hwaddr": "22:24:4d:07:03:76", "ip": "192.168.2.3",
     "descr": "Proxmox host pve (X99) — hosts the BACKUP router node"},
    {"host": "BRN_8D63B8", "hwaddr": "00:80:77:8d:63:b8", "ip": "192.168.2.4"},
    # bare-metal Talos worker (ThinkPad X240) — pinned so the maintenance-mode IP
    # == the ongoing node IP (clean tofu apply target).
    {"host": "wk-metal-01", "hwaddr": "50:7b:9d:01:b3:54", "ip": "192.168.2.182"},
    # bare-metal Talos worker (ThinkPad X250) — same maintenance==node pinning, adjacent .183.
    {"host": "wk-metal-02", "hwaddr": "68:f7:28:80:84:09", "ip": "192.168.2.183"},
    {"host": "wk-metal-03", "hwaddr": "c8:5b:76:fa:8e:fb", "ip": "192.168.2.184"},  # kata spike laptop
    {"host": "wk-metal-04", "hwaddr": "00:22:4d:4f:ab:2e", "ip": "192.168.2.186",
     "descr": "kata desktop (HP Big Data) since 2026-10-20"},  # kata desktop — Big Data (HP, i5-2500, onboard em0) since 2026-10-20; the dead i5-3570K box was d4:3d:7e:93:00:92
    # ThinkCentre Edge — storage-tier worker (its "flaky PXE" was a bad NIC cable, fixed 2026-06-11;
    # PXE-onboards fine now).
    {"host": "thinkcentre", "hwaddr": "8c:89:a5:23:49:da", "ip": "192.168.2.53"},
    # HP desktop — bare-metal Talos worker (storage-tier candidate).
    {"host": "hp-01", "hwaddr": "b4:b5:2f:df:01:bc", "ip": "192.168.2.54"},
    # Lenovo ThinkCentre M70s SFF — bare-metal Talos worker, the third PHYSICAL Garage zone
    # (FU-137 / ADR-114). Storage tier, always-on, so it takes a .5x cluster-node address
    # (docs/ip-plan.md: .51-.99) rather than the .18x laptop/ephemeral block. maintenance IP
    # == node IP, same pinning as the others.
    {"host": "m70s", "hwaddr": "e0:be:03:3d:8a:d1", "ip": "192.168.2.56"},
    # Droplet ESP32 plant-waterer — pin its canonical .245 (was a bare dynamic lease
    # under ISC; drifted to .19 after the dnsmasq migration, which broke HA's ESPHome
    # integration that's addressed at .245). Any HA/integration device referenced by a
    # fixed IP needs a reservation here.
    {"host": "office-plants-irrigation", "hwaddr": "30:c6:f7:22:a8:fc", "ip": "192.168.2.245"},
    # The NX twin's two BMCs are NOT here: since 2026-10-31 they sit at static addresses on the
    # management segment (192.168.15.0/24, machines.yaml `bmc:`, docs/management-box.md §MB4
    # item 7), behind the management box's second NIC — never on this LAN, never DHCP.
    # Nutanix NX-6035-G5 node 1 itself — bare-metal Talos worker, compute-only (no Longhorn).
    # eno1 only: eno2 is the second onboard I350 port and is deliberately NOT reserved, so a
    # second cable cannot hand this node an ambiguous second address. Takes a .5x cluster-node
    # address (docs/ip-plan.md: .51-.99) like m70s/hp-01, and maintenance IP == node IP so the
    # tofu apply target is clean.
    {"host": "nx-01", "hwaddr": "ac:1f:6b:60:ed:9a", "ip": "192.168.2.58"},
    # HP EliteBook 830 G6 — bare-metal Talos CONTROL PLANE `cp-03` (FU-315: replaces wk-metal-02,
    # the X250 that cannot hold the apiserver). Built-in RJ-45. Always-on infra, so a .5x
    # cluster-node address; maintenance IP == node IP. .57 cleared 2026-12-09 (git grep + nmap -sn).
    {"host": "cp-03", "hwaddr": "84:2a:fd:3a:e4:a6", "ip": "192.168.2.57"},
    # NX-6035-G5 node 2 itself (eno1). NOT a Talos node: this is the Proxmox trial box, installed
    # unattended from an answer-file ISO served to the BMC over NFS. .5x cluster-node range like
    # its sibling nx-01 (.58). eno2 deliberately unreserved, same reason as node 1.
    {"host": "nx-02", "hwaddr": "ac:1f:6b:60:ed:fe", "ip": "192.168.2.59"},
    # --- pinned so they survive the .10->.100 pool move (were dynamic leases <.100) ---
    # UniFi network backbone — keep the switch + APs at stable IPs.
    {"host": "USW-Lite-8-PoE", "hwaddr": "68:d7:9a:5d:bb:48", "ip": "192.168.2.11"},
    {"host": "U6Lite2ndfloor", "hwaddr": "f4:92:bf:aa:1b:08", "ip": "192.168.2.12"},
    {"host": "UAP-AC-LiteOffice", "hwaddr": "e0:63:da:70:2e:28", "ip": "192.168.2.14"},
    {"host": "U6LiteBasement", "hwaddr": "f4:92:bf:aa:1e:10", "ip": "192.168.2.13"},  # ⚠ was .63 — COLLIDED with wk-03 (static, tofu) since the reservation was written; the 2026-08-18 flapping root cause (#553)
    # snore-recorder Raspberry Pi — pinned at its leased address so the sleep-iac
    # ArgoCD deploy hook (ansible over SSH) has a stable target; mDNS (.local)
    # doesn't resolve from in-cluster pods. FU-051.
    {"host": "snore-recorder", "hwaddr": "b8:27:eb:fc:e8:7c", "ip": "192.168.2.185"},
    # pop-os — the operator's laptop, the Docker host running the mono jail (machines.yaml). Its WIFI
    # interface, pinned at the lease it held (inside the pool, like the Tuya set): homelab Prometheus
    # scrapes its node-exporter at this address (argocd/resources/jail-host-metrics/). The address is
    # not the identity — the scrape pins the exporter's own certificate, so another device on this IP
    # fails TLS. The wired side stays a dynamic lease (plugged in only for bulk transfers).
    {"host": "pop-os", "hwaddr": "e8:2a:ea:09:8a:58", "ip": "192.168.2.165"},
    # named leaf devices referenced by IP elsewhere / worth keeping stable.
    {"host": "lwip0", "hwaddr": "c0:f8:53:db:62:80", "ip": "192.168.2.16"},   # = Tuya "Smart plug 2" (opnsense) — see the tuya block below
    {"host": "rockrobo", "hwaddr": "7c:49:eb:9f:bf:f4", "ip": "192.168.2.26"},
    {"host": "ESP-1CF343", "hwaddr": "c4:dd:57:1c:f3:43", "ip": "192.168.2.80"},  # = Tuya "hp" — ex-"Konditsioneer" (NOUS A1, renamed 2026-08-18)
    # --- Tuya smart plugs: MANDATORY reservations, not a nicety (FU-038) ------------
    # tuya-local addresses each device by IP, and these have NO reliable rediscovery path:
    # the four `Smart plug` units (9y0qx7npuny0pnwt, protocol 3.5) never answer UDP discovery
    # on 6666/6667 — not once in 150s. They were located only by scanning TCP 6668 across the
    # /24 and then handshaking every candidate IP against every local_key. If DHCP renumbers
    # one, local control breaks silently and that whole exercise repeats. The NOUS A1 pair and
    # the temp sensor DO broadcast, but are pinned too so the set is uniform.
    # Device material (device_id/local_key/version): KeePass `tuya-local` / devices.json.
    # ⚠ These IPs sit INSIDE the .100-.245 pool, like wk-metal-0x and the irrigation ESP32 —
    # dnsmasq honours reservations inside the range, and pinning the CURRENT lease means
    # nothing has to renumber.
    {"host": "tuya-plug-pve", "hwaddr": "00:33:7a:d6:88:be", "ip": "192.168.2.215"},      # "K&M black 1"
    {"host": "tuya-plug-laptop3", "hwaddr": "c0:f8:53:83:0a:db", "ip": "192.168.2.209"},  # "Smart plug 3" -> wk-metal-01
    {"host": "tuya-plug-laptop4", "hwaddr": "00:33:7a:d6:ad:76", "ip": "192.168.2.130"},  # "Smart plug 4" -> wk-metal-02
    {"host": "tuya-thinkcentre", "hwaddr": "c4:dd:57:1c:f4:87", "ip": "192.168.2.139"},      # NOUS A1
    {"host": "tuya-gaas", "hwaddr": "38:a5:c9:39:14:e0", "ip": "192.168.2.243"},          # Temp-5 sensor
]

# Test boxes only (the FU-297 rebuild drill, docs/opnsense-test-vm.md): OPN_DHCP_REMAP="<from>=<to>"
# moves every address above from one /24 prefix to another, e.g. "192.168.2.=192.168.1." for a
# drill VM whose isolated LAN is 1.0/24 — the same reservations and pool, on the LAN it has. Unset
# (always, for the router) = the data above, byte for byte; refused outright against the router.
REMAP = os.environ.get("OPN_DHCP_REMAP", "")
if REMAP:
    if HOST == "192.168.2.1":
        sys.exit("OPN_DHCP_REMAP is for test boxes — refusing against the router")
    _frm, _to = REMAP.split("=", 1)
    for _obj in [RANGE] + OPTIONS + HOSTS:
        for _k in ("start_addr", "end_addr", "value", "ip"):
            if _obj.get(_k, "").startswith(_frm):
                _obj[_k] = _to + _obj[_k][len(_frm):]


def call(path, body=None, method="POST"):
    get = method == "GET"   # a GET with a JSON content-type is a 400 on OPNsense
    req = urllib.request.Request(f"{BASE}/{path}", data=None if get else json.dumps(body or {}).encode(),
        method=method, headers={"Authorization": AUTH, **({} if get else {"Content-Type": "application/json"})})
    with urllib.request.urlopen(req, context=CTX, timeout=20) as r:
        return json.loads(r.read().decode())


def rebuild(item, key, rows):
    for r in call(f"settings/search{item}").get("rows", []):
        call(f"settings/del{item}/{r['uuid']}")
    for obj in rows:
        res = call(f"settings/add{item}", {key: obj}).get("result")
        print(f"  + {item}: {res}")


CHECK = os.environ.get("OPN_CHECK", "0") == "1"


def _sel(v):
    """An OPNsense list field as a sorted list: search rows give "a,b", `get` gives {k: {selected}}."""
    if isinstance(v, dict):
        return sorted(k for k, o in v.items() if isinstance(o, dict) and o.get("selected") in (1, "1") and k)
    return sorted(x for x in str(v or "").split(",") if x)


def diff():
    """The differences between live and the data above, one human line each (READ-ONLY)."""
    out = []
    want_enable = ENABLE if SERVER == "dnsmasq" else "0"
    rows = call("settings/searchRange").get("rows", [])
    keys = ("interface", "start_addr", "end_addr", "subnet_mask", "lease_time", "domain_type", "domain", "description")
    have = [{k: str(r.get(k, "")) for k in keys} for r in rows]
    if have != [{k: str(RANGE.get(k, "")) for k in keys}]:
        out.append(f"range: live {have} != {RANGE}")
    have = sorted((r.get("type"), r.get("option"), r.get("interface"), r.get("value")) for r in call("settings/searchOption").get("rows", []))
    want = sorted((o["type"], o["option"], o["interface"], o["value"]) for o in OPTIONS)
    if have != want:
        out.append(f"options: live {have} != {want}")
    # every field the data declares (host, ip, hwaddr, descr) — a field the data leaves out is not judged
    fields = ("host", "ip", "hwaddr", "descr")
    norm = lambda d: tuple(str(d.get(k, "") or "").lower() if k == "hwaddr" else str(d.get(k, "") or "") for k in fields)
    have = {norm(r) for r in call("settings/searchHost").get("rows", [])}
    want = {norm(h) for h in HOSTS}
    for h in sorted(have - want):
        out.append(f"host {' '.join(x for x in h if x)}: live only (or changed)")
    for h in sorted(want - have):
        out.append(f"host {' '.join(x for x in h if x)}: missing on live (or changed)")
    g = call("settings/get", method="GET")["dnsmasq"]
    for k, w in (("enable", want_enable), ("port", "0")):
        if str(g.get(k)) != w:
            out.append(f"general {k}: live {g.get(k)!r} != {w!r}")
    if _sel(g.get("interface")) != [INTERFACE]:
        out.append(f"general interface: live {_sel(g.get('interface'))} != [{INTERFACE!r}]")
    if str((g.get("dhcp") or {}).get("enable_ra")) != "0":
        out.append(f"general dhcp.enable_ra: live {(g.get('dhcp') or {}).get('enable_ra')!r} != '0'")
    return out


def recap(changed, unreachable=0, failed=0):
    print("\nPLAY RECAP *********")
    print(f"{HOST} : ok=1 changed={changed} unreachable={unreachable} failed={failed}")


def main():
    try:
        d = diff()
    except (urllib.error.URLError, OSError) as e:
        print(f"fatal: [{HOST}]: Unable to connect {BASE}: {e}")
        recap(0, unreachable=1)
        sys.exit(4)
    for line in d:
        print(f"  ~ {line}")
    if CHECK:
        print(f"dnsmasq on {HOST}: {len(d)} difference(s) — check mode, nothing written")
        recap(len(d))
        return
    print("Rebuilding dnsmasq DHCP config...")
    rebuild("Range", "range", [RANGE])
    rebuild("Option", "option", OPTIONS)
    rebuild("Host", "host", HOSTS)
    # enable_ra "0": no router advertisements from dnsmasq — prod's value (IPv6 is disallowed on
    # the router); a fresh install's default is "1" (the FU-297 rebuild drill found the drift).
    enable = ENABLE if SERVER == "dnsmasq" else "0"
    print(f"set general (enable={enable}, server={SERVER}, DNS off, bind LAN, no RA):",
          call("settings/set", {"dnsmasq": {"enable": enable, "port": "0", "interface": INTERFACE,
                                            "dhcp": {"enable_ra": "0"}}}).get("result"))
    print("apply:", call("service/reconfigure").get("status"))
    print("\nDone. Remember: disable ISC DHCPv4 in the OPNsense UI for reboot-safety.")
    recap(len(d))


if __name__ == "__main__":
    if ENABLE not in ("0", "1"):
        sys.exit("OPN_DHCP_ENABLE must be 0 or 1")
    if not (KEY and SEC):
        sys.exit("set OPN_API_KEY and OPN_API_SECRET")
    main()
