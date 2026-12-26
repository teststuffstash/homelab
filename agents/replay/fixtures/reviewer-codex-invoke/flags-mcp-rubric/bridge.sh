# ── bridge ── an MCP-declaring stack (the PREP wrote /tmp/mcp-config.json and set MCP_FLAG), a
# rubric file, and the claude prompt's /code-review sentence.
MCP_FLAG='--mcp-config /tmp/mcp-config.json'
printf '%s\n' '{"mcpServers":{"stack-mcp":{"type":"http","url":"https://mcp.example.test/mcp"}}}' > /tmp/mcp-config.json
SYSFILE="$(mktemp)"; printf 'RUBRIC: block on an unpinned clause.\n' > "$SYSFILE"
PROMPT='Review PR #42. run /code-review to find correctness bugs and post them as inline PR comments. Then submit the verdict.'
