# row oracle-refused-fail-closed — an oracle worker admission refused (rc 3) fails closed: router-defer exit 1, no pod, no old-proxy fallback (#4749)
GW_REPLY_HTTP="503"
GW_REPLY_BODY='{"error":{"code":"credential-transient","message":"kube API unreachable while resolving platform-agents/claude-session"}}'
_srow='{"name":"oracle","repos":["oracle-fleet"]}'
