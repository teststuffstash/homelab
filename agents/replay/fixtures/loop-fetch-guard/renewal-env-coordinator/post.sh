cat() {
  if [ "$1" = "/var/run/secrets/kubernetes.io/serviceaccount/token" ]; then printf 'mock-sa-bearer'; return 0; fi
  command cat "$@"
}
export -f cat
curl() {
  case "$*" in
    *role=intake*) [ "$INTAKE_RC" = 0 ] || return "$INTAKE_RC"; printf 'intake-token' ;;
    *role=coordinator*) [ "$START_RC" = 0 ] || return "$START_RC"; printf 'coordinator-token' ;;
    *) echo "UNEXPECTED_CURL: $*" >&2; return 1 ;;
  esac
}
export -f curl
SHOW="$(mktemp)"; export SHOW
# Read the variables from a CHILD process: a plain assignment without `export` shows as <unset>.
# Unset first — the runner's own environment (an agent pod exports GH_TOKEN) must not answer.
command cat > "$SHOW" <<'EOF'
echo "ROLE=${LOOP_GIT_ROLE-<unset>}"
echo "GH_TOKEN=${GH_TOKEN-<unset>}"
echo "START=${LOOP_GIT_START_TOKEN-<unset>}"
echo "INTAKE=${GH_TOKEN_INTAKE-<unset>}"
EOF
run() {  # $1 label
  echo ">>> $1"
  set +e
  bash -c "unset LOOP_GIT_ROLE LOOP_GIT_START_TOKEN GH_TOKEN GH_TOKEN_INTAKE; set -e; ${LOOP_FETCH}bash \"$SHOW\"" 2>&1
  echo "EXIT: $?"
  set -e
}
export START_RC=0 INTAKE_RC=0;  run "Case 1: the start fetch serves — both variables, the coordinator token, not the intake one"
export START_RC=0 INTAKE_RC=22; run "Case 2: only the intake fetch fails — a warning, an empty intake token, both variables set"
export START_RC=22 INTAKE_RC=0; run "Case 3: the start fetch fails — FATAL, exit 1"
