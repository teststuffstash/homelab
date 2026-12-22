#!/usr/bin/env bash
# Install/refresh the `tuya_local` custom component in Home Assistant (FU-038).
#
# WHY A SCRIPT AND NOT HACS: this HA has no HACS and does not need it for one component. HA config
# here is applied imperatively (docs/runbook.md §Home Assistant — `kubectl cp` + restart), and the
# component lives on the /config Longhorn PVC, so it survives pod restarts and image bumps.
#
# WHY PINNED: an auto-updating integration would silently change the device-config YAMLs that map
# each model's DPs, and a wrong DP map is a wrong power reading — which is exactly the kind of
# quiet-wrong this repo's pin-only convention exists to prevent. Bump VERSION deliberately.
#
# The component is HALF the job: it needs one config entry per device (host + device_id +
# local_key + protocol version). Those are created by scripts/ha-tuya-local-devices.sh from the
# wallet material, which is the part that must never be hand-typed.
set -euo pipefail

VERSION="2026.7.2"                    # https://github.com/make-all/tuya-local/releases
NS="home-assistant"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KUBECONFIG="${KUBECONFIG:-$ROOT/tofu/kubeconfig}"; export KUBECONFIG
command -v kubectl >/dev/null 2>&1 || { PATH="$ROOT/.devbox/nix/profile/default/bin:$PATH"; export PATH; }

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
echo "→ fetching tuya-local $VERSION"
curl -fsSL "https://github.com/make-all/tuya-local/archive/refs/tags/${VERSION}.tar.gz" -o "$TMP/src.tgz"
echo "  sha256: $(sha256sum "$TMP/src.tgz" | cut -d' ' -f1)"
tar -xzf "$TMP/src.tgz" -C "$TMP"
SRC="$(find "$TMP" -maxdepth 3 -type d -name tuya_local -path '*/custom_components/*' | head -1)"
[ -d "$SRC" ] || { echo "tuya_local not found in the tarball" >&2; exit 1; }
echo "  device configs bundled: $(find "$SRC/devices" -name '*.yaml' 2>/dev/null | wc -l)"

POD="$(kubectl -n "$NS" get pod -l app=home-assistant -o jsonpath='{.items[0].metadata.name}' 2>/dev/null)"
[ -n "$POD" ] || POD="$(kubectl -n "$NS" get pod -o jsonpath='{.items[0].metadata.name}')"
echo "→ installing into $POD:/config/custom_components/tuya_local"
kubectl -n "$NS" exec "$POD" -- mkdir -p /config/custom_components
kubectl -n "$NS" exec "$POD" -- rm -rf /config/custom_components/tuya_local
kubectl -n "$NS" cp "$SRC" "$NS/$POD:/config/custom_components/tuya_local"
kubectl -n "$NS" exec "$POD" -- sh -c 'ls /config/custom_components/tuya_local/manifest.json >/dev/null' \
  || { echo "copy failed" >&2; exit 1; }
echo "  installed version: $(kubectl -n "$NS" exec "$POD" -- sh -c 'grep -o "\"version\": \"[^\"]*\"" /config/custom_components/tuya_local/manifest.json' || true)"

# OVERLAY — force-refresh the energy DPs of `smartplugv2_energy` (the profile tuya_local auto-detects
# for our four 9y0qx7npuny0pnwt plugs). Those plugs can stop PUSHING dps 18/19/20 (current/power/
# voltage) while staying reachable: HA then shows the last pushed value for days (12-16 → 12-22:
# pve 101.2 W, laptop4 9.9 W, `HomeAssistantPowerSensorStale`), and a plain status() returns the
# plug's cached copy, so polling alone does not see it. An UPDATEDPS request for those dps returns
# fresh readings (verified 2026-12-22 with tinytuya, then live in HA). `force: true` makes
# tuya_local send that request on every full poll (~30 s) — upstream's own smartplugv2_energyv2 /
# smartplugv2_polled_power profiles carry it; this one does not. Idempotent; CRLF-preserving.
# REMOVAL: when a bumped VERSION already forces these dps the patch adds 0 lines and says so —
# delete this block then.
echo "→ overlay: force-refresh dps 18/19/20 in smartplugv2_energy"
kubectl -n "$NS" exec -i "$POD" -- python3 - /config/custom_components/tuya_local/devices/smartplugv2_energy.yaml <<'PY'
import sys
p = sys.argv[1]
raw = open(p, newline="").read()
nl = "\r\n" if "\r\n" in raw else "\n"
lines, out, cur, added = raw.split(nl), [], None, 0
for i, l in enumerate(lines):
    s = l.strip()
    if s.startswith("- id:"):
        cur = s.split(":", 1)[1].strip()
    out.append(l)
    if cur in ("18", "19", "20") and s == "class: measurement":
        if (lines[i + 1].strip() if i + 1 < len(lines) else "") != "force: true":
            out.append(l[: len(l) - len(l.lstrip())] + "force: true")
            added += 1
if added == 0 and raw.count("force: true") >= 3:
    print("  upstream already forces dps 18/19/20 — this overlay can be deleted")
elif added not in (0, 3):
    sys.exit(f"  overlay matched {added} of 3 dps — the upstream profile changed shape; review it")
open(p, "w", newline="").write(nl.join(out))
print(f"  added force: true to {added} dps")
PY
echo "→ restarting Home Assistant (HA installs the component's python requirements on boot)"
kubectl -n "$NS" delete pod "$POD" --wait=false >/dev/null
echo "  done — wait for the pod to become Ready, then run scripts/ha-tuya-local-devices.sh"
