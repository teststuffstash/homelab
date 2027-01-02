# ── bridge ── a goose ride with the egress proxy deliberately unset.
HARNESS="goose"
PROXY_URL=""
NS="oracle-fleet"
SECRET="oracle-fleet-openrouter"
GOOSE_PROXY_ENV=""
# the world: what a GET <broker>/healthz would answer; the launcher sends none (#4822). No case reaches
# the network — the stub answers, and logs each call so a case can say "no probe was sent".
PROBE_LOG="$(mktemp)"
curl() { echo "$*" >> "$PROBE_LOG"; return 7; }
