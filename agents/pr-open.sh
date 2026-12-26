#!/usr/bin/env bash
# pr-open — the ONLY way a worker opens a PR, on every stack (docs/agents/workflow.md §Gate A).
#
# The launcher (agent-session.sh) writes this file into every recipe ride as /work/bin/pr-open and
# puts /work/bin on PATH; this file in homelab is its one home. Recipes and the card name NO gate
# command of their own: a worker that runs the gate by hand and then pr-open pays for it twice, and
# a recipe that names a different gate than the repo runs is how a ride ends up running nothing.
#
#   pr-open --title "<title>" --body-file <file> [--base <ref>] [--check-only] [-- <gh pr create args>]
#   pr-open --check-only --body-file <file>      # every check + the gate, no PR (stamps a green gate)
#   pr-open --self-test
#
# In order, cheapest first; the first refusal prints what to fix and exits 1:
#   1. the body references its issue with a closing keyword or Refs (`Fixes|Closes|Resolves|Refs #N`)
#   2. no uncommitted change to a tracked file (the PR is HEAD — an edit not committed is not in it)
#   3. this commit has not already landed: a MERGED PR from this branch whose head is HEAD ends the
#      call with exit 0 and no push hint (a PR that merges during a fix round deletes its branch — an
#      absent origin/<branch> is then the merge, not a lost push). Then HEAD is pushed:
#      origin/<branch> == HEAD (`git push -u origin HEAD` first)
#   4. THE GATE: `devbox run pr-gate` — each repo's one declared pre-PR gate (its devbox.json maps it
#      to `ci`, `diff-ci`, …), run with PR_OPEN_BASE=<base> in its env so a diff-scoped gate compares
#      against the PR's real base. No `pr-gate` script = refusal. A GREEN run stamps HEAD + the tree under
#      the git dir; a second call at the same HEAD + tree is served from the stamp (paid for once).
#   5. the repo's own body checks, when it has them: `scripts/pr-open-check --base B --body-file F`
#      (optional hook; non-zero = refusal)
#   6. `gh pr create --base B --head <branch>` (head explicit: a worker clone's master-only refspec
#      leaves `@{u}` unresolved and gh's own branch detection fails even after a push) — unless the
#      branch's PR merged at HEAD while the gate ran (as 3), or is already OPEN (a fix round: the
#      push updated it; exit 0, nothing created)
# The base defaults to $PR_OPEN_BASE (the launcher exports the ride's base), else master.
# Exit: 0 = done / all green, 1 = refused (the message says why), 2 = usage.
set -euo pipefail

usage() { sed -n '8,10p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }
say() { printf 'pr-open: %s\n' "$*"; }
refuse() { printf 'pr-open: REFUSED — %s\n' "$*" >&2; exit 1; }

# stamp_key → HEAD sha + a hash of the working tree's status (untracked files included, the body
# file excluded): any change after a green gate voids its stamp.
stamp_key() {
  local head st
  head="$(git rev-parse HEAD)"
  st="$(git status --porcelain=v1 -uall | grep -vF -- " ${BODY_REL:-/dev/null}" || true)"
  printf '%s-%s' "$head" "$(printf '%s' "$st" | sha256sum | cut -c1-16)"
}

# branch_prs <branch> → this branch's PRs as JSON (scoped by head: a merged listing sorts by
# creation, so an unscoped one misses). A failed read prints `[]`: the lookup never blocks a PR.
branch_prs() {
  gh pr list --head "$1" --state all --json number,state,mergedAt,headRefOid,url 2>/dev/null || echo '[]'
}
# landed <prs-json> <branch> <head> → when a MERGED PR's head is this commit, say so and return 0.
landed() {
  local hit
  hit="$(printf '%s' "$1" | jq -r --arg h "$3" 'first(.[] | select(.state == "MERGED" and .headRefOid == $h)) | "#\(.number) (\(.url)) merged at \(.mergedAt)"' 2>/dev/null)" || hit=""
  [ -n "$hit" ] || return 1
  say "PR ${hit} with this commit (${3:0:12}) as its head — your work has LANDED. Nothing to push and nothing to open: if origin/${2} is absent, the merge deleted it. Do NOT push the branch again; end the run and report the merged PR."
}

main() {
  local base="${PR_OPEN_BASE:-master}" title="" body="" check_only="" ; local -a extra=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --base) base="${2:-}"; shift 2;;
      --title) title="${2:-}"; shift 2;;
      --body-file) body="${2:-}"; shift 2;;
      --check-only) check_only=1; shift;;
      --self-test) self_test; return $?;;
      --) shift; extra=("$@"); break;;
      -h|--help) usage;;
      *) echo "pr-open: unknown argument '$1'" >&2; usage;;
    esac
  done
  [ -n "$body" ] && [ -f "$body" ] || { echo "pr-open: --body-file <file> is required" >&2; usage; }
  [ -n "$check_only" ] || [ -n "$title" ] || { echo "pr-open: --title is required" >&2; usage; }
  [ -n "$base" ] || { echo "pr-open: --base is empty" >&2; usage; }
  local root; root="$(git rev-parse --show-toplevel 2>/dev/null)" || refuse "not inside a git checkout — run pr-open from your repo"
  body="$(cd "$(dirname "$body")" && pwd)/$(basename "$body")"
  cd "$root"
  BODY_REL=""; case "$body" in "$root"/*) BODY_REL="${body#"$root"/}";; esac

  # 1. the issue reference
  grep -qiE '\b(fixes|closes|resolves|refs) #[0-9]+' "$body" \
    || refuse "the body names no issue — write 'Fixes #<n>' (a PR to master) or 'Refs #<n>' (a PR to any other base, or an issue this PR does not finish)"
  # 2. the tree
  if [ -n "$(git status --porcelain=v1 --untracked-files=no)" ]; then
    git status --short --untracked-files=no >&2
    refuse "uncommitted changes to tracked files (above) — commit them (they belong in the PR) or revert them"
  fi
  # 3. pushed
  local branch head remote
  branch="$(git rev-parse --abbrev-ref HEAD)"; head="$(git rev-parse HEAD)"
  [ "$branch" != HEAD ] || refuse "detached HEAD — work on your branch"
  [ "$branch" != "$base" ] || refuse "you are on the base branch '$base' — commit to your own branch"
  local prs; prs="$(branch_prs "$branch")"
  if landed "$prs" "$branch" "$head"; then return 0; fi
  remote="$(git ls-remote origin "refs/heads/${branch}" 2>/dev/null | cut -f1)"
  [ "$remote" = "$head" ] || refuse "origin/${branch} is ${remote:-absent}, HEAD is ${head:0:12} — push first: git push -u origin HEAD"
  # 4. the gate
  [ -f devbox.json ] && jq -e '.shell.scripts["pr-gate"] // empty' devbox.json >/dev/null 2>&1 \
    || refuse "this repo declares no 'pr-gate' devbox script, so there is no gate to run — do not open the PR; report the missing gate as a blocker"
  local sdir key; sdir="$(git rev-parse --absolute-git-dir)/pr-open"; mkdir -p "$sdir"; key="$(stamp_key)"
  if [ -f "$sdir/green-$key" ]; then
    say "gate: PR-GATE GREEN at ${head:0:12} (served from this HEAD + tree's stamp — not re-run)"
  else
    say "gate: devbox run pr-gate at ${head:0:12} (log: $sdir/gate.log)"
    local rc=0
    PR_OPEN_BASE="$base" devbox run pr-gate > "$sdir/gate.log" 2>&1 || rc=$?
    if [ "$rc" -ne 0 ]; then
      tail -n 40 "$sdir/gate.log" >&2
      guest_kmsg >&2
      refuse "the gate is RED (devbox run pr-gate exit ${rc}; the last 40 lines above, the whole log at $sdir/gate.log) — fix it, commit, push, and call pr-open again"
    fi
    [ "$(stamp_key)" = "$key" ] || refuse "the gate changed the working tree (a formatter or a generated file?) — commit what it wrote, push, and call pr-open again"
    : > "$sdir/green-$key"
    say "gate: PR-GATE GREEN at ${head:0:12}"
  fi
  # 5. the repo's body checks
  if [ -f scripts/pr-open-check ]; then
    say "repo check: scripts/pr-open-check"
    bash scripts/pr-open-check --base "$base" --body-file "$body" || refuse "scripts/pr-open-check refused the PR (its message above) — fix the body or the branch, then call pr-open again"
  fi
  if [ -n "$check_only" ]; then say "check-only: every check passed — no PR opened"; return 0; fi
  # 6. open it — unless the PR merged while the gate ran, or is already open
  prs="$(branch_prs "$branch")"
  if landed "$prs" "$branch" "$head"; then return 0; fi
  local open; open="$(printf '%s' "$prs" | jq -r 'first(.[] | select(.state == "OPEN")) | "#\(.number) (\(.url))"' 2>/dev/null)" || open=""
  if [ -n "$open" ]; then say "PR ${open} is already open for ${branch} and your push at ${head:0:12} updated it — nothing to create"; return 0; fi
  gh pr create --base "$base" --head "$branch" --title "$title" --body-file "$body" "${extra[@]}"
}

# A docker ride's dind sidecar writes the kata guest's kernel log to the shared docker-run volume
# (agents/agent-session.sh). On a red gate its storage and memory lines are printed with the gate's
# tail: a mount or a write the guest kernel refused is visible nowhere else. Nothing on any other ride.
guest_kmsg() {
  local f="${PR_OPEN_GUEST_KMSG:-/docker-run/guest-kmsg.log}" hits
  [ -r "$f" ] || return 0
  hits="$(grep -iE 'overlay|ext4|i/o error|blk_|virtio|nvme|out of memory|oom|segfault|squashfs|erofs' "$f" | tail -n 30)" || true
  echo "pr-open: guest kernel log, storage and memory lines ($(wc -l < "$f" | tr -d ' ') records in $f; '(none)' below = the guest kernel logged no such line):"
  printf '%s\n' "${hits:-(none)}" | sed 's/^/  guest-kmsg| /'
  echo "pr-open: if the gate failed on infrastructure and not on your diff, quote these lines in your report."
}

# ── self-test: a throwaway repo + a bare origin, devbox and gh stubbed on PATH ─────────────────────
self_test() {
  local t fails=0 me; me="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
  t="$(mktemp -d)"
  mkdir -p "$t/bin"
  # devbox stub: counts gate runs; red when $t/red exists
  printf '#!/bin/sh\necho "run base=$PR_OPEN_BASE" >> "%s/gate.count"\n[ -f "%s/red" ] && { echo "1 test FAILED"; exit 1; }\necho "all green"\n' "$t" "$t" > "$t/bin/devbox"
  # gh stub: `pr list` answers $t/prs.json (absent = no PR for the branch) and is counted apart;
  # every other call (the `pr create`) is recorded in gh.calls
  printf '#!/bin/sh\nif [ "$1 $2" = "pr list" ]; then echo "$@" >> "%s/gh.lists"; cat "%s/prs.json" 2>/dev/null || echo "[]"; exit 0; fi\necho "$@" >> "%s/gh.calls"\n' "$t" "$t" "$t" > "$t/bin/gh"
  chmod +x "$t/bin/devbox" "$t/bin/gh"
  git init -q --bare "$t/origin.git"
  git init -q -b master "$t/repo"
  (cd "$t/repo" && git config user.email t@t && git config user.name t \
    && printf '{"shell":{"scripts":{"pr-gate":["echo"]}}}\n' > devbox.json && git add . && git commit -qm init \
    && git remote add origin "$t/origin.git" && git push -q origin master \
    && git checkout -qb fix/x && echo a > a && git add a && git commit -qm a)
  printf 'Fixes #7\n' > "$t/body.md"; printf 'no ref\n' > "$t/noref.md"
  run() { (cd "$t/repo" && PATH="$t/bin:$PATH" PR_OPEN_BASE="" bash "$me" "$@") >"$t/out" 2>&1; echo $?; }
  gates() { cat "$t/gate.count" 2>/dev/null | wc -l | tr -d ' '; }
  check() { if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1: expected '$2' got '$3'"; sed 's/^/       | /' "$t/out"; fails=$((fails+1)); fi; }

  check "no issue reference → refused"            1 "$(run --title x --body-file "$t/noref.md")"
  check "not pushed → refused"                    1 "$(run --title x --body-file "$t/body.md")"
  (cd "$t/repo" && git push -q -u origin fix/x)
  echo b >> "$t/repo/a"
  check "uncommitted tracked change → refused"    1 "$(run --title x --body-file "$t/body.md")"
  (cd "$t/repo" && git checkout -q -- a)
  touch "$t/red"
  check "red gate → refused"                      1 "$(run --title x --body-file "$t/body.md")"
  check "red gate: no PR"                         0 "$(cat "$t/gh.calls" 2>/dev/null | wc -l | tr -d ' ')"
  check "red gate, no guest log: nothing printed" 0 "$(grep -c 'guest-kmsg|' "$t/out")"
  printf '6,1,1,-;EXT4-fs (vdb): mounted filesystem\n3,2,2,-;overlayfs: failed to resolve lowerdir\n6,3,3,-;eth0: link up\n' > "$t/kmsg"
  check "red gate with a guest log → refused"     1 "$(PR_OPEN_GUEST_KMSG="$t/kmsg" run --title x --body-file "$t/body.md")"
  check "…its storage lines are printed"          2 "$(grep -c 'guest-kmsg|' "$t/out")"
  rm -f "$t/red"
  check "check-only: green, no PR"                0 "$(run --check-only --body-file "$t/body.md")"
  check "check-only ran the gate once"            3 "$(gates)"
  check "green → PR opened"                       0 "$(run --title x --body-file "$t/body.md")"
  check "…from the stamp: the gate did not re-run" 3 "$(gates)"
  check "…with explicit base + head"              1 "$(grep -c -- '--base master --head fix/x --title x' "$t/gh.calls")"
  echo c > "$t/repo/untracked"
  check "a new untracked file voids the stamp"    0 "$(run --check-only --body-file "$t/body.md")"
  check "…so the gate re-ran"                     4 "$(gates)"
  rm -f "$t/repo/untracked"
  cp "$t/body.md" "$t/repo/body.md"
  check "a body file inside the repo keeps the stamp" 0 "$(run --check-only --body-file "$t/repo/body.md")"
  check "…gate not re-run"                        4 "$(gates)"
  rm -f "$t/repo/body.md"
  mkdir -p "$t/repo/scripts"; printf 'echo "acceptance row 2 unverified"; exit 1\n' > "$t/repo/scripts/pr-open-check"
  (cd "$t/repo" && git add scripts && git commit -qm hook && git push -q)
  check "repo hook refusal → refused"             1 "$(run --title x --body-file "$t/body.md")"
  check "…and says why"                           1 "$(grep -c 'acceptance row 2 unverified' "$t/out")"
  (cd "$t/repo" && git rm -q scripts/pr-open-check && printf '{}\n' > devbox.json && git commit -qam nogate && git push -q)
  check "no pr-gate script → refused"             1 "$(run --title x --body-file "$t/body.md")"
  check "base from PR_OPEN_BASE"                  1 "$( (cd "$t/repo" && printf '{"shell":{"scripts":{"pr-gate":["echo"]}}}\n' > devbox.json && git commit -qam gate && git push -q); (cd "$t/repo" && PATH="$t/bin:$PATH" PR_OPEN_BASE=goal/1-x bash "$me" --title y --body-file "$t/body.md") >/dev/null 2>&1; grep -c -- '--base goal/1-x --head fix/x --title y' "$t/gh.calls")"
  check "the gate saw the PR's base"               1 "$(grep -c 'base=goal/1-x' "$t/gate.count")"
  check "usage: no body → 2"                      2 "$(run --title x)"
  # The PR merged during the round (oracle-fleet#1166 → #1167): the merge deleted origin/<branch>.
  # Expected from the contract in the header (step 3 / step 6): exit 0, no `pr create`, no push hint.
  local h creates; h="$(cd "$t/repo" && git rev-parse HEAD)"; creates="$(wc -l < "$t/gh.calls" | tr -d ' ')"
  pr_json() { printf '[{"number":66,"state":"%s","mergedAt":"2026-12-03T08:39:33Z","headRefOid":"%s","url":"https://example.test/pull/66"}]\n' "$1" "$2" > "$t/prs.json"; }
  (cd "$t/repo" && git push -q origin --delete fix/x)
  pr_json MERGED "$h"
  check "merged at HEAD, branch deleted → exit 0"  0 "$(run --title x --body-file "$t/body.md")"
  check "…says the work landed"                    1 "$(grep -c 'PR #66 .* merged at 2026-12-03T08:39:33Z .* LANDED' "$t/out")"
  check "…and never says push first"               0 "$(grep -c 'push first' "$t/out")"
  check "…the lookup is scoped by head branch"     1 "$(tail -n 1 "$t/gh.lists" | grep -c -- '--head fix/x --state all')"
  (cd "$t/repo" && git push -q -u origin fix/x)
  check "merged at HEAD, branch re-pushed → exit 0" 0 "$(run --title x --body-file "$t/body.md")"
  check "…no second PR"                            "$creates" "$(wc -l < "$t/gh.calls" | tr -d ' ')"
  (cd "$t/repo" && git push -q origin --delete fix/x)
  pr_json MERGED 0000000000000000000000000000000000000000
  check "merged at ANOTHER commit, branch absent → the push refusal stands" 1 "$(run --title x --body-file "$t/body.md")"
  check "…with the push hint"                      1 "$(grep -c 'push first' "$t/out")"
  (cd "$t/repo" && git push -q -u origin fix/x)
  check "merged at another commit, pushed → a new PR opens" $((creates+1)) "$(run --title x --body-file "$t/body.md" >/dev/null; wc -l < "$t/gh.calls" | tr -d ' ')"
  pr_json OPEN "$h"
  check "PR already open (a fix round) → exit 0"   0 "$(run --title x --body-file "$t/body.md")"
  check "…nothing created"                         $((creates+1)) "$(wc -l < "$t/gh.calls" | tr -d ' ')"
  check "…and says which PR"                       1 "$(grep -c 'PR #66 .* is already open for fix/x' "$t/out")"
  rm -rf "$t"
  [ "$fails" -eq 0 ] && { echo "pr-open self-test: ok"; return 0; }
  echo "pr-open self-test: $fails FAILED"; return 1
}

main "$@"
