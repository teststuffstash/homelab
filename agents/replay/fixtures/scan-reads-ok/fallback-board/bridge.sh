CURL_RC=0
curl() {
  printf 'CALL curl %s\n' "$*" >> "$REPLAY_ACTIONS"
  while IFS= read -r l; do printf 'STDIN %s\n' "$l" >> "$REPLAY_ACTIONS"; done
  return "${CURL_RC:-0}"
}
{
  echo "=== 4a: no row, reads succeeded -> one empty PUT, no GET ==="
  ITEM_CLASS_ROWS=""; SCAN_READS_REPOS=2; SCAN_READS_FAILED=0
  item_class_flush --pass-complete; printf 'FLUSH_DONE %s\n' "$?"
  echo "=== 4b: no row, a read failed -> no request ==="
  SCAN_READS_REPOS=2; SCAN_READS_FAILED=1
  item_class_flush --pass-complete; printf 'FLUSH_DONE %s\n' "$?"
  echo "=== 4c: no row, reads succeeded, SCAN_PHASE_POD empty -> no request ==="
  SCAN_READS_REPOS=2; SCAN_READS_FAILED=0; _pod="$SCAN_PHASE_POD"; SCAN_PHASE_POD=""
  item_class_flush --pass-complete; printf 'FLUSH_DONE %s\n' "$?"
  SCAN_PHASE_POD="$_pod"
  echo "=== 4d: the PUT fails -> silent, returns 0 ==="
  SCAN_READS_REPOS=1; SCAN_READS_FAILED=0; CURL_RC=1
  item_class_flush --pass-complete; printf 'FLUSH_DONE %s\n' "$?"
  CURL_RC=0
  echo "=== 4e: the early flush (no flag) never empties ==="
  SCAN_READS_REPOS=2; SCAN_READS_FAILED=0
  item_class_flush; printf 'FLUSH_DONE %s\n' "$?"
  echo "=== end ==="
} >> "$REPLAY_ACTIONS"
