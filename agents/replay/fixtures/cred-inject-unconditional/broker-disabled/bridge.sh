# ── bridge ── a goose ride, proxy configured; the git broker's /healthz world below.
HARNESS="goose"
PROXY_URL="http://openrouter-proxy.agent-egress.svc.cluster.local:8080"
NS="homelab"
SECRET="homelab-openrouter"
GOOSE_PROXY_ENV=""
AGENT_GIT_BROKER=""
# the world: what the launcher's one GET <broker>/healthz probe answers (#5040). No case reaches
# the network — the stub answers, and logs each call so a case can say "no probe was sent".
PROBE_LOG="$(mktemp)"
curl() { echo "$*" >> "$PROBE_LOG"; printf 200; }
