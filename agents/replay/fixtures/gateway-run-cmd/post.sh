# ── observation point ── the `--model` word of the pod command, and what it resolves to in a pod whose
# pulled env says ANTHROPIC_MODEL=claude-opus-5-6 (single-quoted text is not expanded; the in-pod word is).
_word="$(printf '%s' "$RUN_CMD" | sed -n 's/.*claude -p --model \([^ ]*\) .*/\1/p')"
echo "model word: ${_word}"
ANTHROPIC_MODEL="claude-opus-5-6"; eval "_eff=${_word}"
echo "model in effect with the pulled env: ${_eff}"
