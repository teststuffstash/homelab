# row held — the gateway answers 409 held: this (pr, head) has a live review (GW-SESSIONS-RETRY)
GW_REPLY_HTTP="409"
GW_REPLY_BODY='{"error":{"code":"held","message":"the earlier session s1 of this (stack, task, round, attempt) is still being served: its pod platform-agents/<pod> is running"}}'
