# ── bridge ── no MCP, no rubric, a prompt with no /code-review sentence; codex exits 3.
PROMPT='Review PR #42 and submit the verdict.'
STUB_CODEX_RC=3
# Code-loading binding only: post.sh calls the historical entry name `review_codex`; the one
# codex arm function now lives in agents/harness-run.sh as harness_run_codex.
review_codex() { harness_run_codex "$@"; }
