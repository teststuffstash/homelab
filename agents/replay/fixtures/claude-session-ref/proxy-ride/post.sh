# ── observation point ── not launcher code. The block's output is one pod-env fragment; the two
# credential-bearing entries are printed as `name=value`, absent ones as `(not rendered)`.
for _n in ANTHROPIC_BASE_URL ANTHROPIC_AUTH_TOKEN; do
  _v="$(printf '%s\n' "$CLAUDE_ENV" | sed -n "/- name: ${_n}\$/{n;s/^ *value: \"\(.*\)\"\$/\1/p;}")"
  echo "${_n}=${_v:-(not rendered)}"
done
# the telemetry half survives either way
printf '%s\n' "$CLAUDE_ENV" | grep -c -- '- name: OTEL_' | sed 's/^/OTEL entries: /'
