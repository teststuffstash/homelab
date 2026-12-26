# ── bridge ── an image without agent-codex: every PATH dir holding one (the stub, or a real one on
# the machine running the harness) is dropped.
_p=""; IFS=: read -ra _dirs <<< "$PATH"
for _d in "${_dirs[@]}"; do [ -x "$_d/agent-codex" ] || _p="${_p:+$_p:}$_d"; done
PATH="$_p"
PROMPT='Review PR #42.'
