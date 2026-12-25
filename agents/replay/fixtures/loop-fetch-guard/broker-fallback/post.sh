cat() {
  if [ "$1" = "/var/run/secrets/kubernetes.io/serviceaccount/token" ]; then printf 'mock-sa-bearer'; return 0; fi
  command cat "$@"
}
export -f cat
# World switches: BROKER_RC = curl's exit for the broker's coordinator call (0 = serves); INTAKE_RC for intake.
# The mock records the host it was asked, so each case shows who was called.
curl() {
  case "$*" in
    *git-broker.agent-egress.svc.cluster.local:8080/loop-git-token\?ns=test-ns\&role=*)
      echo "CALL broker" >> "$CALLS"
      case "$*" in *role=intake*) _rc="$INTAKE_RC";; *) _rc="$BROKER_RC";; esac
      [ "$_rc" = 0 ] || return "$_rc"
      printf 'broker-token'; return 0 ;;
    *openrouter-proxy.agent-egress.svc.cluster.local:8080/loop-git-token\?ns=test-ns\&role=*)
      echo "CALL old-proxy" >> "$CALLS"
      printf 'old-proxy-token'; return 0 ;;
    *) echo "UNEXPECTED_CURL: $*" >&2; return 1 ;;
  esac
}
export -f curl
CALLS="$(mktemp)"; export CALLS
run() {  # $1 label  — runs LOOP_FETCH, stderr merged so the fallback line is visible
  : > "$CALLS"
  echo ">>> $1"
  set +e
  bash -c "set -e; ${LOOP_FETCH}echo \"GH_TOKEN_HEX=\$(printf %s \"\$GH_TOKEN\" | od -An -tx1 | tr -d ' \\n')\"; echo \"INTAKE=\${GH_TOKEN_INTAKE:-}\"; echo REACHED" 2>&1
  echo "EXIT: $?"
  set -e
  echo "calls: $(tr '\n' ' ' < "$CALLS")"
}
export BROKER_RC=0 INTAKE_RC=0;   run "Case 1: the broker serves — its token"
export BROKER_RC=22 INTAKE_RC=22; run "Case 2: the broker answers non-2xx (22) — the guard fires, no token"
export BROKER_RC=7 INTAKE_RC=7;   run "Case 3: the broker does not answer (7) — the guard fires, no token"
export BROKER_RC=0 INTAKE_RC=22;  run "Case 4: only the intake fetch fails — a warning, an empty intake token"
