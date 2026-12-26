# row fail-closed — the gateway answers 503 (rc 3): one line naming the reason, exit 1, no parent run.
GW_REPLY_HTTP=503; GW_REPLY_BODY='{"error":"tokenreview-transient"}'
