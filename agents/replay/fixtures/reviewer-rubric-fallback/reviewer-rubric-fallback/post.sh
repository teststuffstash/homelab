}
SRC="$REPLAY_ROOT/agents/reviewer-session.sh"
# Expand a piece of the PREP heredoc exactly as the unquoted heredoc does.
as_heredoc() { eval "cat <<EOT
$1
EOT"; }
lens_loop=$(awk '/^# >>>REPLAY:lens-posture-handling>>>$/{f=1;next} /^# <<<REPLAY:lens-posture-handling<<<$/{f=0} f' "$SRC")
call=$(sed -n '/^\$(declare -f review-rubric)$/,/^review-rubric /p' "$SRC")
flag=$(sed -n '/^RUBRIC_FLAG=""$/,/^\[ -s /p' "$SRC")
[ -n "$lens_loop" ] && [ -n "$call" ] && [ -n "$flag" ] || { echo "PREP lines not found"; exit 1; }

row() {   # <label> <files in the checkout: names> [launcher args...]
  local label="$1" files="$2" d f; shift 2
  d=$(mktemp -d); mkdir "$d/.agents"
  for f in $files; do echo "CONTENT OF $f" > "$d/.agents/$f"; done
  launcher_args "$@"
  {
    echo 'set -e'
    echo 'SYSFILE=system.md; LENSES="helm k8s-prod"; LENS_MAP="{}"; LENS_BASE=lens'
    echo 'curl() { echo "LENS ${!#}"; }'
    echo "RUBRIC='$RUBRIC'"   # the pod's env var: what record_review_state hashes
    as_heredoc "$call"
    echo 'echo "rubric after: $RUBRIC"'
    as_heredoc "$lens_loop"
    as_heredoc "$flag"
    echo 'echo "flag: $RUBRIC_FLAG"'
  } > "$d/prep.sh"
  echo "== $label"
  (cd "$d" && bash prep.sh && echo "-- system file" && cat system.md)
  rm -rf "$d"
}

row "1 goal rubric absent"    "review.md"                --rubric .agents/review-goal.md
row "2 goal rubric present"   "review.md review-goal.md" --rubric .agents/review-goal.md
row "3 no --rubric"           "review.md"
row "4 neither file"          ""                         --rubric .agents/review-goal.md
row "5 no --rubric, no file"  ""
