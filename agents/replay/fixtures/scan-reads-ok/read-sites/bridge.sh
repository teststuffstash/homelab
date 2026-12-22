}
run_pass() {   # $1 = the repo whose read fails (GH_FAIL kind), the rest read ok
  SCAN_READS_REPOS=0; SCAN_READS_FAILED=0; ITEM_CLASS_ROWS=""
  FAIL_REPO="$1"; GH_FAIL="$2"; shift 2
  for r in "$@"; do read_repo "$r"; done
}
{
  echo "=== control: two repos, every read ok, final flush -> board --reads-ok ==="
  run_pass x "" a b; item_class_flush --pass-complete
  echo "=== (i-a) first repo's gh issue list fails ==="
  run_pass a issue a b; item_class_flush --pass-complete
  echo "=== (i-b) first repo's gh pr list fails ==="
  run_pass a pr a b; item_class_flush --pass-complete
  echo "=== (ii) no repo read ==="
  run_pass x "" ; item_class_flush --pass-complete
  echo "=== (iii) early flush after every read succeeded ==="
  run_pass x "" a b
} >> "$REPLAY_ACTIONS"
dispatch_rc=7
