# ── bridge ── the four variables the block reads, plus the /sessions marker.
HARNESS="opencode"
PROXY_URL="http://openrouter-proxy.agent-egress.svc.cluster.local:8080"
NS="homelab"
SECRET="homelab-openrouter"
GOOSE_PROXY_ENV=""
GW_SESSIONS=1
# the world: what a GET <broker>/healthz would answer; the launcher sends none (#4822). No case reaches
# the network — the stub answers, and logs each call so a case can say "no probe was sent".
PROBE_LOG="$(mktemp)"
curl() { echo "$*" >> "$PROBE_LOG"; return 7; }
