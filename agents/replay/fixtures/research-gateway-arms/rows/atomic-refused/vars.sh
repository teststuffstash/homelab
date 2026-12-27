# row atomic-refused — arm 1 loses the pod create after its dispatch line (PREFLIGHT REFUSED (atomic), exit 3):
# it never rode, so it reads `no ride`
ARM_OUT_1='→ gateway(sessions): dispatch claude/opus [rail=anthropic,harness=claude,session=s1,context_tokens=null] (task=research-210-arm1, round=1) — bound
PREFLIGHT REFUSED (atomic): create of agent-homelab-research-210-arm1-r1 failed — a racing dispatcher won the (task, round) key, or the manifest is invalid (see kubectl error above).'
ARM_RC_1=3
ARM_OUT_2='→ gateway(sessions): dispatch claude/sonnet [rail=anthropic,harness=claude,session=s2,context_tokens=null] (task=research-210-arm2, round=1) — bound'
