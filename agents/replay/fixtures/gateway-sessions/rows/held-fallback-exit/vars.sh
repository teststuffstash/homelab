# row held-fallback-exit — the gateway answers 409 held: the key has a live ride (GW-SESSIONS-RETRY)
TASK="issue-42"
GW_REPLY_HTTP="409"
GW_REPLY_BODY='{"error":{"code":"held","message":"the earlier session s1 of this (stack, task, round, attempt) is still being served: its pod homelab/<pod> is running"}}'
