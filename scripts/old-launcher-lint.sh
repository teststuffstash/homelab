#!/usr/bin/env bash
# old-launcher-lint — a change to an old launcher file says why it cannot wait for the launch
# island, and carries the island's page with it (ADR-178).
#
#   bash scripts/old-launcher-lint.sh --files <changed-paths> --text <pr-body|commit-messages> [--head-ref <ref>]
#
# The members are READ from islands/launch/README.md §What this replaces (never a second list here):
# every `agents/…` file a row links in its first cell, except a row whose last cell says **yes** (read
# in place, not replaced) and `*-test.sh`. A member that retires leaves the table and this check.
# When a member changed, the text needs, each alone on its line:
#   Old-launcher: outage|proxy-retirement|switch-over|operator-ruling [<owner>/<repo>]#<n>
#   Old-launcher: no-behaviour — <why>          (comments, formatting; no page is asked for)
# and the change needs a page, `islands/launch/specs/*.md`, or the line
#   Launch-spec: none — <why>
# Whether a reason is TRUE is the reviewer's read (.agents/review.md), not this script's.
# A `goal/*` head is an assembly: each of its children passed this check on its way in.
# Callers: ci.yaml (the PR body, read live) and githooks/pre-push (the pushed commits' messages).
# Exit 0 pass, 1 a line or the page is missing, 2 cannot judge (fails closed).
set -euo pipefail
cd "$(dirname "$0")/.."

files=""; text=""; head_ref=""
while [ $# -gt 0 ]; do
  case "$1" in
    --files) files="${2:?--files needs a path}"; shift 2 ;;
    --text) text="${2:?--text needs a path}"; shift 2 ;;
    --head-ref) head_ref="${2-}"; shift 2 ;;
    *) echo "old-launcher-lint: unknown argument '$1'" >&2; exit 2 ;;
  esac
done
if [ -z "$files" ] || [ ! -r "$files" ] || [ -z "$text" ] || [ ! -r "$text" ]; then
  echo "old-launcher-lint: FAIL — needs a readable --files and --text; refusing to report success." >&2; exit 2
fi

TABLE=islands/launch/README.md
members="$(awk '
  /^## /{on = ($0 ~ /^## What this replaces/)}
  on && /^\| *\[/{
    n = split($0, cell, "|"); last = cell[n-1]
    if (last ~ /^ *\*\*yes/) next
    s = cell[2]
    while (match(s, /\[`agents\/[^`]+`\]/)) {
      p = substr(s, RSTART+2, RLENGTH-4); s = substr(s, RSTART+RLENGTH)
      if (p !~ /-test\.sh$/) print p
    }
  }' "$TABLE" 2>/dev/null || true)"
if [ -z "$members" ]; then
  echo "old-launcher-lint: FAIL — no member read from $TABLE §What this replaces. If the old launcher is retired, drop this check; else fix the table." >&2; exit 2
fi

hit="$(grep -Fxf <(printf '%s\n' "$members") "$files" || true)"
if [ -z "$hit" ]; then echo "old-launcher-lint: ok — no old launcher file changed"; exit 0; fi
case "$head_ref" in goal/*) echo "old-launcher-lint: ok — assembly head '$head_ref'; its children passed this check"; exit 0 ;; esac

lines="$(tr -d '\r' < "$text")"
said() { grep -qE "$1" <<< "$lines"; }
WHY='(—|–|-|:) *[^ ].*$'
bad=0
if said "^Old-launcher: *no-behaviour *$WHY"; then
  echo "old-launcher-lint: ok — no behaviour changed, as stated; the reviewer checks it"; exit 0
fi
if ! said '^Old-launcher: *(outage|proxy-retirement|switch-over|operator-ruling) +([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)?#[0-9]+([^0-9].*)?$'; then
  bad=1
  echo "::error::old-launcher-lint: an old launcher file changed and nothing says why it cannot wait for the launch island (ADR-178)."
fi
if ! grep -qE '^islands/launch/specs/[^/]+\.md$' "$files" && ! said "^Launch-spec: *none *$WHY"; then
  bad=1
  echo "::error::old-launcher-lint: an old launcher file changed and no page under islands/launch/specs/ changed with it (ADR-178)."
fi
[ "$bad" -eq 0 ] && { echo "old-launcher-lint: ok — reason given, launch page covered"; exit 0; }
cat <<MSG
changed: $(tr '\n' ' ' <<< "$hit")
Not urgent? Then it is launch island work: file it as "launch island: …", not a change here.
Else put these in the PR description (a direct push: in the commit message), each alone on its line:
  Old-launcher: outage #<n>             or proxy-retirement / switch-over / operator-ruling #<n>
  Old-launcher: no-behaviour — <why>    comments or formatting only; nothing else is needed then
and change the page under islands/launch/specs/ that holds the behaviour, or say why none does:
  Launch-spec: none — <why>
The description is read live: edit it, then re-run the failed job.
MSG
exit 1
