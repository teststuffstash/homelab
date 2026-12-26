#!/usr/bin/env python3
"""Fence the Tuya devices off the internet (config-as-code). FU-038.

They are LAN-only by design since 2026-08-07: `tuya_local` polls them over TCP 6668 and the Tuya
cloud is needed ONLY for pairing and local_key extraction. Blocking egress is what turns
"cloud-capable" into "cloud-denied" — and it is what would have made the nine-day Tuya cloud
freeze a non-event instead of an outage.

WHY FENCED BY ADDRESS AND NOT BY VLAN/SSID — two independent reasons:
  1. A device must reach the cloud ONCE, during pairing. A permanently-blocked IoT SSID could
     never onboard one.
  2. Moving them to a new SSID/VLAN now would force a re-pair, and re-pairing ROTATES every
     local_key — invalidating the material in the wallet (`tuya-local`/devices.json). That cost
     did not exist before the keys were extracted; it does now.
So they stay on the LAN and are fenced by address: block <tuya_devices> -> NOT <rfc1918>.
Internet dies; Home Assistant keeps polling them on the LAN, and they can still reach the router
for DNS/NTP (some Tuya firmware sulks without NTP).

NTP CAVEAT → THE REROUTE (2026-08-13): "can reach the router for NTP" only helps firmware that
ASKS the router — Tuya firmware hardcodes public NTP servers, so its NTP died with the fence
(and pool IPs churn, so a whitelist is not expressible; "UDP 123 to anywhere" would be a
standing exfil hole). Instead a NAT redirect rewrites <tuya_devices> -> !<rfc1918> udp/123 to
the router's own ntpd (verified answering on LAN). NAT runs before the filter, so the rewritten
packet (dest = router, RFC1918) passes the block rule untouched — the fence itself is unchanged.
Plain NTP is unauthenticated (no NTS in this firmware), so the spoof is transparent.

DNS LEG (2026-12-22, trial): the fence alone leaves the devices RESOLVING the Tuya cloud, then retrying
TCP 443 (a*.tuyaeu.com) + 8886 (m*.tuyaeu.com, MQTT/TLS) forever — read from this rule's drop log. The
tuya-local README reports devices behave better offline when DNS is blocked too, and the 9y0qx7npuny0pnwt
plugs' measurement freeze is the candidate symptom. So an Unbound DNSBL policy answers NXDOMAIN for the
Tuya cloud zones (TUYA_DNS_ZONES) — scoped by `source_nets` to the fenced HOSTS only (the unfenced NOUS
pair and the operator's phone app still resolve them). Every other name still resolves, so the NTP
reroute keeps working (the firmware resolves its NTP host, then the NAT rewrites the packet).

⚠ The fence is only as strong as the DHCP pins in opnsense/dnsmasq-dhcp.py. If a device gets a new
address it silently leaves the fence — which is the same failure that would break tuya_local, so
both depend on those reservations.

⚠ NOUS A1 COLD-BOOT WEDGE (learned 2026-08-18, the #221 resolution): the two NOUS A1 sockets
(product m6ei1t46nqn0p0p9) WEDGE behind this fence — the frozen-measurement state that hit all
5 Tuya devices started the day after the fence went up (08-08/09), and a fenced COLD BOOT
leaves a NOUS A1 half-alive: TCP 6668 accepts but the local protocol never answers (tinytuya
err 902, looks exactly like a rotated key — it is not; the key survives). Recovery recipe,
verified live: open the door for the device (below), wait ≤1 min for its cloud registration
retry — the local protocol comes up IMMEDIATELY with the OLD key — then close the door; the
device keeps serving locally through the re-applied fence. The 9y0qx7npuny0pnwt plugs
(pve/opnsense/laptop3/laptop4) tolerate fenced cold boots; their "frozen measurements" are NOT a
wedge — the plug stops PUSHING its energy dps but answers a refresh request, which
scripts/ha-tuya-local.sh's overlay now makes tuya_local send every poll (2026-12-22,
docs/power-measurements.md §Stale readings). Expect a NOUS wedge again on any power loss:
door-open + close is the fix, no re-extraction needed.

TO PAIR A NEW DEVICE (or re-extract a rotated local_key): remove its IP from HOSTS below and
re-run (that drops it from the DNS block too), pair/extract, then put it back and re-run. Re-extraction needs the cloud too, so it is the
same door for both.

Why python and not the ansible opnsense role: the `oxlorg.opnsense.raw` module fails
`missing required arguments: firewall` on the firewall/* endpoints in the pinned collection
(25.7.8) regardless of module/controller/command or url form, while the same REST calls work
directly. This follows dnsmasq-dhcp.py, the established pattern for OPNsense config-as-code here.

Run:
    export OPN_API_KEY=...  OPN_API_SECRET=...      # same creds as ansible/opnsense-*.yml
    python3 opnsense/tuya-egress.py                 # idempotent
    python3 opnsense/tuya-egress.py --status        # show state, change nothing
"""
import base64, json, os, ssl, sys, urllib.request

HOST = os.environ.get("OPN_HOST", "192.168.2.1")
KEY = os.environ["OPN_API_KEY"]
SEC = os.environ["OPN_API_SECRET"]
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
AUTH = "Basic " + base64.b64encode(f"{KEY}:{SEC}".encode()).decode()

# The 7 devices, by their DHCP-reserved addresses (opnsense/dnsmasq-dhcp.py).
HOSTS = [
    ("192.168.2.215", "K&M black 1  -> pve"),
    ("192.168.2.16",  "Smart plug 2 -> opnsense"),
    ("192.168.2.209", "Smart plug 3 -> laptop3 / wk-metal-01"),
    ("192.168.2.130", "Smart plug 4 -> laptop4 / wk-metal-02"),
    ("192.168.2.243", "Temp-5       -> gaas"),
]
# UNFENCED BY OPERATOR RULING (2026-08-19, homelab#121): the two NOUS A1s wedge behind the fence
# on every cold boot (the ⚠ above) and both power CLUSTER NODES — a node that cannot be
# power-cycled remotely because its plug is protocol-dead defeats the plug's purpose. They roam
# the internet until REPLACED (the standing decision: swap them for plugs that tolerate a fenced
# cold boot; the 9y0qx7npuny0pnwt family does). Kept here, not deleted, so the fence re-admits
# them by moving the lines back up when the replacements land.
UNFENCED = [
    ("192.168.2.139", "NOUS A1      -> thinkcentre"),
    ("192.168.2.80",  "NOUS A1      -> hp"),
]
ALIASES = [
    {"name": "rfc1918", "type": "network",
     "description": "private networks (RFC1918) - inverted to mean 'the internet' in egress fences",
     "content": ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]},
    {"name": "tuya_devices", "type": "host",
     "description": "Tuya plugs/sensors - LAN-only (FU-038)",
     "content": [ip for ip, _ in HOSTS]},
]
RULE_DESC = "tuya: LAN-only, no internet egress (FU-038)"
RULE = {
    "enabled": "1", "sequence": "50", "action": "block", "quick": "1",
    "interface": "lan", "direction": "in", "ipprotocol": "inet", "protocol": "any",
    "source_net": "tuya_devices",
    "destination_net": "rfc1918", "destination_not": "1",   # i.e. destination == the internet
    "log": "1",              # so "it stopped working" can be checked against real drops
    "description": RULE_DESC,
}
NAT_RULE_DESC = "tuya: hardcoded NTP rerouted to the router (FU-038)"
NAT_RULE = {
    "disabled": "0", "sequence": "50",
    "interface": "lan", "ipprotocol": "inet", "protocol": "udp",
    "source": {"network": "tuya_devices"},
    "destination": {"network": "rfc1918", "not": "1", "port": "123"},
    "target": "192.168.2.1", "local-port": "123",   # the router's own ntpd (answers on LAN);
                                                    # literal, NOT HOST — OPN_HOST may be a name
    "log": "1",              # rdr hits are the proof the reroute is serving anyone
    "descr": NAT_RULE_DESC,
}
# The Tuya cloud's resolver-visible zones: the regional API/MQTT gateways (a*/m*.tuya<region>.com) and
# iot-dns.com, the firmware's HTTP-DNS fallback. A DNSBL wildcard covers the zone and every name under it.
TUYA_DNS_ZONES = ["tuya.com", "tuyaeu.com", "tuyaus.com", "tuyacn.com", "tuyain.com", "iot-dns.com"]
DNSBL_DESC = "tuya: cloud names NXDOMAIN for the fenced devices (tuya-egress.py)"
DNSBL = {
    "enabled": "1", "wildcards": ",".join(TUYA_DNS_ZONES), "nxdomain": "1",
    "source_nets": ",".join(f"{ip}/32" for ip, _ in HOSTS),
    "description": DNSBL_DESC,
}


def call(path, body=None):
    req = urllib.request.Request(f"https://{HOST}/api/{path}", data=json.dumps(body or {}).encode(),
        method="POST", headers={"Authorization": AUTH, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, context=CTX, timeout=25) as r:
        return json.loads(r.read().decode())


def status():
    al = {r["name"]: r for r in call("firewall/alias/searchItem").get("rows", [])}
    print("aliases:")
    for a in ALIASES:
        row = al.get(a["name"])
        print(f"  {a['name']:14} {'present' if row else 'MISSING'}")
    rules = [r for r in call("firewall/filter/searchRule").get("rows", [])
             if r.get("description") == RULE_DESC]
    print(f"rule: {'present, enabled=' + str(rules[0].get('enabled')) if rules else 'MISSING'}")
    nat = [r for r in call("firewall/d_nat/search_rule").get("rows", [])
           if r.get("descr") == NAT_RULE_DESC]
    print(f"ntp reroute: {'present, disabled=' + str(nat[0].get('disabled')) if nat else 'MISSING'}")
    bl = dnsbl_row()
    print(f"dns block: {'present, ' + ('in sync' if bl and not dnsbl_drift(bl) else 'DRIFTED ' + str(dnsbl_drift(bl))) if bl else 'MISSING'}")
    return bool(rules) and bool(nat) and bool(bl) and not dnsbl_drift(bl)


def dnsbl_row():
    rows = call("unbound/settings/search_dnsbl").get("rows", [])
    return next((r for r in rows if r.get("description") == DNSBL_DESC), None)


def _norm(v):
    return ",".join(sorted(x.strip() for x in str(v or "").split(",") if x.strip()))


def dnsbl_drift(row):
    """Keys whose live value differs from DNSBL (list fields compared as sets)."""
    return [k for k, want in DNSBL.items()
            if (_norm(row.get(k)) if k in ("wildcards", "source_nets") else str(row.get(k, "")))
            != (_norm(want) if k in ("wildcards", "source_nets") else want)]


def main():
    if "--status" in sys.argv:
        status(); return
    print("Applying the Tuya egress fence...")
    live = {r["name"]: r for r in call("firewall/alias/searchItem").get("rows", [])}
    for a in ALIASES:
        body = {"alias": {"enabled": "1", "name": a["name"], "type": a["type"],
                          "content": "\n".join(a["content"]), "description": a["description"]}}
        if a["name"] in live:
            # setItem, not addItem: content drifts when a device is added/removed and addItem
            # will not correct an existing alias.
            res = call(f"firewall/alias/setItem/{live[a['name']]['uuid']}", body)
            print(f"  ~ alias {a['name']}: {res.get('result')}")
        else:
            res = call("firewall/alias/addItem", body)
            print(f"  + alias {a['name']}: {res.get('result')}")
    print("  apply aliases:", call("firewall/alias/reconfigure").get("status"))

    have = [r for r in call("firewall/filter/searchRule").get("rows", [])
            if r.get("description") == RULE_DESC]
    if have:
        print(f"  = rule already present ({len(have)})")
    else:
        print("  + rule:", call("firewall/filter/addRule", {"rule": RULE}).get("result"))
    print("  apply firewall:", call("firewall/filter/apply").get("status"))

    have_nat = [r for r in call("firewall/d_nat/search_rule").get("rows", [])
                if r.get("descr") == NAT_RULE_DESC]
    if have_nat:
        print(f"  = ntp reroute already present ({len(have_nat)})")
    else:
        print("  + ntp reroute:", call("firewall/d_nat/add_rule", {"rule": NAT_RULE}).get("result"))
    print("  apply nat:", call("firewall/d_nat/apply").get("status"))

    row = dnsbl_row()
    if row and not dnsbl_drift(row):
        print("  = dns block already in sync")
    else:
        if row:
            print(f"  ~ dns block {dnsbl_drift(row)}:",
                  call(f"unbound/settings/set_dnsbl/{row['uuid']}", {"blocklist": DNSBL}).get("result"))
        else:
            print("  + dns block:", call("unbound/settings/add_dnsbl", {"blocklist": DNSBL}).get("result"))
        # same two steps as ansible/roles/opnsense-unbound: regenerate the DNSBL data, then reconfigure
        print("  regenerate dnsbl:", call("unbound/service/dnsbl").get("status"))
        print("  reconfigure unbound:", call("unbound/service/reconfigure").get("status"))
    print()
    status()


if __name__ == "__main__":
    main()
