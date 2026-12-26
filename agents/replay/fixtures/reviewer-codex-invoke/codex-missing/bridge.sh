# ── bridge ── an image without agent-codex: every PATH dir holding one (the stub, or a real one on
# the machine running the harness) is dropped.
_p=""; IFS=: read -ra _dirs <<< "$PATH"
for _d in "${_dirs[@]}"; do [ -x "$_d/agent-codex" ] || _p="${_p:+$_p:}$_d"; done
PATH="$_p"
PROMPT='Review PR #42.'
# Code-loading binding only: post.sh calls the historical entry name `review_codex`; the one
# codex arm function now lives in agents/harness-run.sh as harness_run_codex.
review_codex() { harness_run_codex "$@"; }
