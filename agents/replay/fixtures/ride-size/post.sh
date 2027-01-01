set -u; unset AGENT_LARGE_RIDE_NODES
AVX2=$'  affinity:\n    nodeAffinity:\n      requiredDuringSchedulingIgnoredDuringExecution:\n        nodeSelectorTerms:\n          - matchExpressions:\n              - { key: homelab.io/cpu-avx2, operator: In, values: ["true"] }'
for row in ":" "1:" ":standard" "1:standard" ":large" "1:large" "1:xl" ":Large"; do
  DOCKER="${row%%:*}"; RIDE_SIZE="${row#*:}"
  AGENT_REQUESTS=""; AGENT_LIMITS=""; DIND_REQUESTS=""; DIND_LIMITS=""; AFFINITY=""
  ride_size_envelope 2>&1
  printf 'row docker=%s in=%s → size=%s agent=%s/%s dind=%s/%s\n' "${DOCKER:-0}" "${row#*:}" "$RIDE_SIZE" \
    "$AGENT_REQUESTS" "$AGENT_LIMITS" "$DIND_REQUESTS" "$DIND_LIMITS"
  printf 'affinity: [%s]\n' "$AFFINITY"
done
# large composes with an existing (opencode AVX2) pin: one term, both expressions ANDed
DOCKER=""; RIDE_SIZE=large; AFFINITY="$AVX2"; ride_size_envelope >/dev/null 2>&1
printf 'composed: [%s]\n' "$AFFINITY"
# the pin list is an override (a second ride-tier node joins without a code change)
DOCKER=1; RIDE_SIZE=large; AFFINITY=""; AGENT_LARGE_RIDE_NODES="nx-01 nx-03"; ride_size_envelope >/dev/null 2>&1
printf 'override: [%s]\n' "$AFFINITY"; unset AGENT_LARGE_RIDE_NODES
# fixer.rideMemory (homelab#5739): per-container memory over the class's; a docker ride that sets
# either value runs on kata-docker (the runtime is printed for a docker ride only — no pod field reads it
# otherwise); CPU stays the class's; a malformed value is ignored, loudly.
for row in "1:1Gi:3Gi" "1::3584Mi" ":3Gi:3Gi" "1:3G:" "1:large:2Gi:" ; do
  DOCKER="${row%%:*}"; rest="${row#*:}"; RIDE_SIZE=standard
  case "$rest" in large:*) RIDE_SIZE=large; rest="${rest#large:}";; esac
  RIDE_MEMORY_AGENT="${rest%%:*}"; RIDE_MEMORY_DIND="${rest#*:}"
  AGENT_REQUESTS=""; AGENT_LIMITS=""; DIND_REQUESTS=""; DIND_LIMITS=""; AFFINITY=""; KATA_RUNTIME=""
  ride_size_envelope 2>&1
  printf 'row docker=%s in=mem:%s/%s → size=%s agent=%s/%s dind=%s/%s runtime=%s\n' "${DOCKER:-0}" \
    "$RIDE_MEMORY_AGENT" "$RIDE_MEMORY_DIND" "$RIDE_SIZE" "$AGENT_REQUESTS" "$AGENT_LIMITS" "$DIND_REQUESTS" "$DIND_LIMITS" "${DOCKER:+$KATA_RUNTIME}"
done
RIDE_MEMORY_AGENT=""; RIDE_MEMORY_DIND=""
