# row island-answers
ADMIT_ARGS=(--stack platform --role worker --task issue-42 --round 1 --attempt 1 --harness '' --rail '' --canary '' --bind homelab/agentstack-worker/agent-homelab-issue-42-r1)
LAUNCH_ISLAND_FALLBACK=0
# stands for `python3 -m launch.switch admit --out <file> -- …`: one defer, handed back as the island does
python3() { printf "GW_DEFER_REASON\0island-stand-in\0GW_RETRY_AFTER\0007\0GW_RC\0001\0" > "$5"; }
