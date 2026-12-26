map(if (.body | test("^AGENT_STRIKE:")) then .body += "\n\nResumable branch pushed: fix/a+b" else . end)
