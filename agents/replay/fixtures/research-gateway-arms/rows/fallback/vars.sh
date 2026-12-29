# row fallback — arm 1's admission is refused before any request: the arm's end, nothing else runs for it
ARM_OUT_1='PREFLIGHT REFUSED: could not mint a caller token for platform-agents/agentstack-loop (kubectl create token --audience agent-gateway) — GW-SESSIONS-AUTH. No session, no pod.'
ARM_RC_1=2
ARM_OUT_2='→ gateway(sessions): dispatch claude/sonnet [rail=anthropic,harness=claude,session=s2,context_tokens=null] (task=research-210-arm2, round=1) — bound'
