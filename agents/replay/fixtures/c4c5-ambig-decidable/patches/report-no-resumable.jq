map(if ((.body // "") | startswith("AGENT_STRIKE:")) then .body |= sub("^AGENT_STRIKE:"; "AGENT_REPORT:") else . end)
