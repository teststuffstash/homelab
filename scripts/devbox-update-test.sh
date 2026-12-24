#!/usr/bin/env bash
# devbox-update-test — the lock-diff gate of scripts/devbox-update.sh (`lock_moves`, loaded through
# its DEVBOX_UPDATE_LIB seam — no clone, no push, no gh) over the RECORDED #2260 lock diff
# (scripts/fixtures/devbox-update/, gap register G17) plus two synthetic locks. Every expectation is
# derived from the rule in the script's header, never from running it:
#   majors     = exactly argo-workflows (3.6.10 → 4.0.5 — the leading integer moved; the other 17 did not)
#   downgrades = exactly openssl (3.6.0 → 3.5.8 — numerically lower, same major)
#   lines      = exactly python3 3.12→3.14, opentofu 1.12→1.13, kubectl 1.36→1.37 (LINE_PACKAGES whose
#                major.minor moved; openssl is in the set but its minor move is reported ONCE, as the
#                downgrade — a line-move row for it would double-count the same fact)
#   a no-move lock → all three empty and the body section prints "none" twice
#   an unparseable version pair (a hash) → majors (changed + unparseable), never downgrades
#   regen_generated (G12b): the head lock's gh ref renders the allowlist and LISTS it; a render failure
#                warns, lists nothing, never aborts; no generator in the repo → nothing, silently
#   lane (lock_lane, 2026-10-07): #2260 → arm (argo-workflows is a major, opentofu only a line move);
#                an opentofu MAJOR → human; HUMAN_PACKAGES is the seam (empty set → always arm)
#   cache hold (homelab#3233): scripts/lock-cache-check.sh's own offline self-test runs here (one ci
#                step, one MAP row), and the body section names a held and an un-holdable package
#   claude-code stamp (ADR-179): the entry comes from Anthropic's pointer + manifest (version, binary
#                URL, sha256); a wrong-version manifest, a non-x.y.z version, a bad checksum or a
#                pathy binary name → refused; an unreadable pointer keeps the committed entry and
#                warns on the schedule and FAILS a hand run (workflow_dispatch); none to keep →
#                rc 1; stamping twice is byte-identical; version-sets/claude-code.pin holds the
#                stamp at its x.y.z over a newer latest (comment-only / absent = no pin; malformed
#                → rc 1; an unreadable pinned release keeps the committed entry, never latest)
#   island lock sync (homelab#4012): sync_island_lock gives every shared key the root's entry, whole; a key the root lacks stays; idempotent
#   known issues (2026-12-12): judged against the COMMITTED lock — removed only when closed AS
#                COMPLETED ∧ committed version ≠ `since` ∧ committed last_modified > closed_at (each
#                failing alone → kept, its line); an un-landed move (human lane / red / un-merged lock
#                PR) → kept, no prune PR; a still-removable entry is removed again on a run with no
#                move; not_planned / duplicate / no reason → kept; a failed read or a missing
#                closed_at → unread; no readable committed lock (incl. the caller with none) → a
#                warning, nothing judged; the prune PR is one commit on the base touching only that
#                file, on the mechanical lane, never touching HEAD/the working tree; a failure only warns
#   devbox run devbox-update-test
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
command -v jq >/dev/null || { echo "FAIL: jq not on PATH — run via \`devbox run devbox-update-test\`"; exit 1; }
# shellcheck source=devbox-update.sh
DEVBOX_UPDATE_LIB=1 . "$HERE/devbox-update.sh" || { echo "FAIL: could not load lock_moves from devbox-update.sh"; exit 1; }
F="$HERE/fixtures/devbox-update"
fails=0; n=0
check() {  # check <name> <want> <got>
  n=$((n+1))
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1"; echo "  want: $2"; echo "  got:  $3"; fails=$((fails+1)); fi
}

moves="$(lock_moves "$(cat "$F/pr2260-old.lock")" "$(cat "$F/pr2260-new.lock")")" || { echo "FAIL: lock_moves errored on the #2260 fixture"; exit 1; }
check "2260: one major, argo-workflows"      "argo-workflows: 3.6.10 → 4.0.5" "$(jq -r '.majors | join(";")' <<<"$moves")"
check "2260: one downgrade, openssl"         "openssl: 3.6.0 → 3.5.8"         "$(jq -r '.downgrades | join(";")' <<<"$moves")"
check "2260: line moves python3/opentofu/kubectl" "kubectl: 1.36.3 → 1.37.1;opentofu: 1.12.5 → 1.13.1;python3: 3.12.8 → 3.14.7" \
      "$(jq -r '.lines | sort | join(";")' <<<"$moves")"
check "2260: 18 packages moved in the fixture (the recorded diff is intact)" 18 \
      "$(jq -rn --argjson o "$(cat "$F/pr2260-old.lock")" --argjson n "$(cat "$F/pr2260-new.lock")" '[$n.packages | to_entries[] | select($o.packages[.key].version != .value.version)] | length')"

# the body section renders one bullet per item under the two labelled lists
sec="$(lock_moves_section "$(jq -r '.downgrades[]' <<<"$moves")" "$(jq -r '.lines[]' <<<"$moves")")"
check "2260: section names the downgrade"    1 "$(grep -c -- '^- openssl: 3.6.0 → 3.5.8$' <<<"$sec")"
check "2260: section names the three lines"  3 "$(grep -cE -- '^- (python3|opentofu|kubectl): ' <<<"$sec")"
check "2260: section heading is the G17 one" 1 "$(grep -c '^### Downgrades and compatibility-line moves' <<<"$sec")"

# island lock sync (homelab#4012)
ISL="$(mktemp -d)/devbox.lock"
printf '%s' '{"lockfile_version":"1","packages":{"jq@latest":{"version":"0.0.0"},"only-in-island@latest":{"version":"9.9.9"}}}' > "$ISL"
sync_island_lock "$F/pr2260-new.lock" "$ISL"
check "4012: shared key takes the root's entry, whole" "$(jq -c '.packages["jq@latest"]' "$F/pr2260-new.lock")" "$(jq -c '.packages["jq@latest"]' "$ISL")"
check "4012: a key the root lacks is untouched" "9.9.9" "$(jq -r '.packages["only-in-island@latest"].version' "$ISL")"
cp "$ISL" "$ISL.1"; sync_island_lock "$F/pr2260-new.lock" "$ISL"; cmp -s "$ISL" "$ISL.1"; check "4012: second sync is byte-identical" 0 "$?"
# no move at all → empty lists, "none" twice
same='{"packages":{"jq@latest":{"version":"1.8.1"},"python3@latest":{"version":"3.14.7"}}}'
moves="$(lock_moves "$same" "$same")"
check "no-move: all three lists empty"       "0 0 0" "$(jq -r '"\(.majors|length) \(.downgrades|length) \(.lines|length)"' <<<"$moves")"
check "no-move: section says none twice"     2 "$(lock_moves_section "" "" | grep -c -- '^- none$')"

# synthetic edge cases: a pin change keyed by base name; an unparseable pair; a pre-release component
old='{"packages":{"kubernetes-helm@3":{"version":"3.18.0"},"foo@latest":{"version":"abc123"},"bar@latest":{"version":"2.4.0"},"opentofu@latest":{"version":"1.12.5"},"kubectl@latest":{"version":"1.36.3"}}}'
new='{"packages":{"kubernetes-helm@latest":{"version":"4.0.1"},"foo@latest":{"version":"def456"},"bar@latest":{"version":"2.4.0-rc1"},"opentofu@latest":{"version":"1.12.9"},"kubectl@latest":{"version":"1.35.0"}}}'
moves="$(lock_moves "$old" "$new")"
check "edge: pin change still a major (base-name keyed) + unparseable pair is a major" \
      "foo: abc123 → def456;kubernetes-helm: 3.18.0 → 4.0.1" "$(jq -r '.majors | sort | join(";")' <<<"$moves")"
check "edge: unparseable pair never a downgrade; rc suffix compares on leading digits (equal → not a downgrade); kubectl 1.36 → 1.35 IS one" \
      "kubectl: 1.36.3 → 1.35.0" "$(jq -r '.downgrades | join(";")' <<<"$moves")"
check "edge: opentofu patch move is no line move; kubectl's downward minor move is the downgrade row only" \
      "" "$(jq -r '.lines | join(";")' <<<"$moves")"

# the lane (lock_lane): only a HUMAN_PACKAGES member among the MAJORS parks the PR on a human
moves="$(lock_moves "$(cat "$F/pr2260-old.lock")" "$(cat "$F/pr2260-new.lock")")"
check "lane: 2260 arms (argo-workflows major; opentofu 1.12 → 1.13 is a line move, not a major)" arm "$(lock_lane "$moves")"
old='{"packages":{"opentofu@latest":{"version":"1.13.1"},"argo-workflows@latest":{"version":"3.6.10"}}}'
new='{"packages":{"opentofu@latest":{"version":"2.0.0"},"argo-workflows@latest":{"version":"4.0.5"}}}'
moves="$(lock_moves "$old" "$new")"
check "lane: an opentofu major parks (human), naming the move" "human opentofu: 1.13.1 → 2.0.0" "$(lock_lane "$moves")"
check "lane: HUMAN_PACKAGES is the seam — an empty set always arms" arm "$(HUMAN_PACKAGES="" lock_lane "$moves")"
check "lane: no majors at all → arm (the body writer makes it the mechanical lane)" arm "$(lock_lane "$(lock_moves "$same" "$same")")"
check "lane: a HUMAN_PACKAGES member that only moved a minor does not park" arm \
      "$(lock_lane "$(lock_moves '{"packages":{"opentofu@latest":{"version":"1.12.5"}}}' '{"packages":{"opentofu@latest":{"version":"1.13.1"}}}')")"


# the version-set stamp's seams (homelab#2014): the fleet minor bound + the stamp's moves joining the lane
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
cat > "$T/variables.tf" <<'TF'
variable "talos_version" {
  default = "v1.14.1"
}
variable "kubernetes_version" {
  description = "Kubernetes version to install."
  type        = string
  default     = "v1.36.1"
}
TF
# the kubernetes_version block's default, NOT the first default in the file (talos v1.14.1 → 1.14 would be wrong)
check "stamp: fleet minor from the kubernetes_version default" "1.36" "$(fleet_minor "$T/variables.tf")"
check "stamp: the real tofu/variables.tf yields a major.minor (fails loud when the variable moves)" 1 \
      "$(fleet_minor "$HERE/../tofu/variables.tf" | grep -cE '^[0-9]+\.[0-9]+$')"
printf 'variable "x" {\n  default = "1"\n}\n' > "$T/none.tf"
check "stamp: no kubernetes_version → empty (the caller refuses to stamp)" "" "$(fleet_minor "$T/none.tf")"
printf '{"packages":{"kind":{"version":"latest"},"kubectl":{"version":"1.36"}}}\n' > "$T/devbox.json"
check "stamp: kubectl already on the fleet minor → no move, file unchanged" "|1.36" \
      "$(bound_kubectl "$T/devbox.json" 1.36)|$(jq -r '.packages.kubectl.version' "$T/devbox.json")"
check "stamp: the fleet moved a minor → kubectl rebound, other packages untouched" "moved 1.36 → 1.37|1.37|latest" \
      "$(bound_kubectl "$T/devbox.json" 1.37)|$(jq -r '.packages.kubectl.version' "$T/devbox.json")|$(jq -r '.packages["kind"].version' "$T/devbox.json")"
# the stamp lock's moves JOIN the repo lock's: a claude-code major in the stamp makes the whole PR a major
repo_m="$(lock_moves "$same" "$same")"
stamp_m="$(lock_moves '{"packages":{"claude-code@latest":{"version":"2.1.291"},"kubectl@1.36":{"version":"1.36.3"}}}' \
                      '{"packages":{"claude-code@latest":{"version":"3.0.1"},"kubectl@1.37":{"version":"1.37.1"}}}')"
merged="$(merge_moves "$repo_m" "$stamp_m")"
check "stamp: merged majors carry the stamp's claude-code major" "claude-code: 2.1.291 → 3.0.1" "$(jq -r '.majors | join(";")' <<<"$merged")"
check "stamp: a rebound kubectl (1.36 → 1.37 spec) is a line move keyed by base name" "kubectl: 1.36.3 → 1.37.1" "$(jq -r '.lines | join(";")' <<<"$merged")"
check "stamp: merging with an empty repo diff loses nothing" 0 "$(jq -r '.downgrades | length' <<<"$merged")"

# stamp_claude_code reads GITHUB_EVENT_NAME (a hand run fails where the schedule keeps the entry):
# the schedule-path cases below must not inherit a `workflow_dispatch` ci run's value.
unset GITHUB_EVENT_NAME
# claude-code from Anthropic's release pointer (ADR-179). `curl` is stubbed by a shell function keyed
# on the URL's tail; every expected value is read off the synthetic manifest by the header's rule.
SUM="$(printf 'a%.0s' $(seq 64))"
MAN="{\"version\":\"2.1.358\",\"buildDate\":\"2026-12-24T02:07:36Z\",\"platforms\":{\"linux-x64\":{\"binary\":\"claude\",\"checksum\":\"$SUM\"}}}"
check "claude: the entry carries version, binary URL, sha256, build date, source" \
      "2.1.358|https://rel.test/2.1.358/linux-x64/claude|$SUM|2026-12-24T02:07:36Z|anthropic-releases" \
      "$(CLAUDE_RELEASES_URL=https://rel.test claude_code_entry 2.1.358 "$MAN" | jq -r '[.version, .resolved, .systems["x86_64-linux"].sha256, .last_modified, .source] | join("|")')"
check "claude: a manifest of ANOTHER version is refused" "" "$(claude_code_entry 2.1.359 "$MAN" 2>/dev/null)"
check "claude: a non-x.y.z version is refused" "" "$(claude_code_entry 'latest' "$(jq -c '.version = "latest"' <<<"$MAN")" 2>/dev/null)"
check "claude: a checksum that is not 64 hex is refused" "" "$(claude_code_entry 2.1.358 "$(jq -c '.platforms["linux-x64"].checksum = "abc"' <<<"$MAN")" 2>/dev/null)"
check "claude: a binary name with a path in it is refused" "" "$(claude_code_entry 2.1.358 "$(jq -c '.platforms["linux-x64"].binary = "../x"' <<<"$MAN")" 2>/dev/null)"
check "claude: no linux-x64 platform is refused" "" "$(claude_code_entry 2.1.358 '{"version":"2.1.358","platforms":{}}' 2>/dev/null)"
OLDL='{"lockfile_version":"1","packages":{"claude-code@latest":{"version":"2.1.347","source":"devbox-search"},"kind@latest":{"version":"0.33.0"},"kubectl@1.36":{"version":"1.36.3"}}}'
AFTER='{"lockfile_version":"1","packages":{"kind@latest":{"version":"0.33.0"},"kubectl@1.36":{"version":"1.36.3"}}}'   # what `devbox update` leaves: the unlisted entry dropped
CURL_MODE=ok
curl() { local u="${*: -1}"; case "$CURL_MODE:$u" in
  ok:*/latest) echo "2.1.358" ;; ok:*/2.1.358/manifest.json) printf '%s\n' "$MAN" ;;
  badver:*/latest) echo "2.1.358; rm -rf /" ;; badman:*/latest) echo "2.1.358" ;; badman:*/manifest.json) echo '{"version":"9.9.9"}' ;;
  *) return 22 ;; esac; }
printf '%s\n' "$AFTER" > "$T/vs.lock"; rc=0; stamp_claude_code "$T/vs.lock" "$OLDL" 2>"$T/vs.err" || rc=$?
check "claude: stamped from the pointer — version, keys sorted, other members untouched, silent" \
      "0|2.1.358|claude-code@latest,kind@latest,kubectl@1.36|0.33.0|0" \
      "$rc|$(jq -r '.packages["claude-code@latest"].version' "$T/vs.lock")|$(jq -r '.packages | keys_unsorted | join(",")' "$T/vs.lock")|$(jq -r '.packages["kind@latest"].version' "$T/vs.lock")|$(wc -c < "$T/vs.err" | tr -d ' ')"
check "claude: the stamp's move is a plain bump for lock_moves (no major, no downgrade)" "0 0" \
      "$(lock_moves "$OLDL" "$(cat "$T/vs.lock")" | jq -r '"\(.majors|length) \(.downgrades|length)"')"
cp "$T/vs.lock" "$T/vs.once"; stamp_claude_code "$T/vs.lock" "$(cat "$T/vs.once")" 2>/dev/null
check "claude: stamping twice is byte-identical" "" "$(diff "$T/vs.once" "$T/vs.lock")"
for mode in down badver badman; do
  CURL_MODE=$mode; printf '%s\n' "$AFTER" > "$T/vs.lock"; rc=0; stamp_claude_code "$T/vs.lock" "$OLDL" 2>"$T/vs.err" || rc=$?
  check "claude: pointer $mode → the committed entry is kept, with a warning, rc 0" "0|2.1.347|1" \
        "$rc|$(jq -r '.packages["claude-code@latest"].version' "$T/vs.lock")|$(grep -c '^::warning::.*kept at the committed stamp entry' "$T/vs.err")"
done
CURL_MODE=down; printf '%s\n' "$AFTER" > "$T/vs.lock"; rc=0; stamp_claude_code "$T/vs.lock" "$AFTER" 2>"$T/vs.err" || rc=$?
check "claude: pointer down AND no committed entry → rc 1, an error, the lock untouched" "1|1|$AFTER" \
      "$rc|$(grep -c '^::error::' "$T/vs.err")|$(cat "$T/vs.lock")"
CURL_MODE=down; printf '%s\n' "$AFTER" > "$T/vs.lock"; rc=0; GITHUB_EVENT_NAME=workflow_dispatch stamp_claude_code "$T/vs.lock" "$OLDL" 2>"$T/vs.err" || rc=$?
check "claude: pointer down on a HAND run → rc 1, an error, the lock untouched (never green having changed nothing)" "1|1|$AFTER" \
      "$rc|$(grep -c '^::error::.*a hand run that cannot bump fails' "$T/vs.err")|$(cat "$T/vs.lock")"
# the hold-back: version-sets/claude-code.pin. `latest` says 2.1.358; the pin names 2.1.357.
MAN7="$(jq -c '.version = "2.1.357"' <<<"$MAN")"
curl() { local u="${*: -1}"; case "$u" in
  */latest) echo "2.1.358" ;; */2.1.358/manifest.json) printf '%s\n' "$MAN" ;; */2.1.357/manifest.json) printf '%s\n' "$MAN7" ;; *) return 22 ;; esac; }
printf '# held: 2.1.358 was reverted\n2.1.357\n' > "$T/cc.pin"
printf '%s\n' "$AFTER" > "$T/vs.lock"; rc=0; stamp_claude_code "$T/vs.lock" "$OLDL" "$T/cc.pin" 2>"$T/vs.err" || rc=$?
check "claude: a pin holds the stamp at its version though latest is newer, and says so" "0|2.1.357|1" \
      "$rc|$(jq -r '.packages["claude-code@latest"].version' "$T/vs.lock")|$(grep -c '^::warning::.*HELD at 2.1.357' "$T/vs.err")"
printf '# nothing held\n\n' > "$T/cc.pin"
printf '%s\n' "$AFTER" > "$T/vs.lock"; stamp_claude_code "$T/vs.lock" "$OLDL" "$T/cc.pin" 2>/dev/null
check "claude: a comment-only pin file is no pin → latest" "2.1.358" "$(jq -r '.packages["claude-code@latest"].version' "$T/vs.lock")"
printf '%s\n' "$AFTER" > "$T/vs.lock"; stamp_claude_code "$T/vs.lock" "$OLDL" "$T/absent.pin" 2>/dev/null
check "claude: an absent pin file is no pin → latest" "2.1.358" "$(jq -r '.packages["claude-code@latest"].version' "$T/vs.lock")"
printf 'v2.1.357\n' > "$T/cc.pin"
printf '%s\n' "$AFTER" > "$T/vs.lock"; rc=0; stamp_claude_code "$T/vs.lock" "$OLDL" "$T/cc.pin" 2>"$T/vs.err" || rc=$?
check "claude: a malformed pin → rc 1, an error, the lock untouched (a typo never reads as no pin)" "1|1|$AFTER" \
      "$rc|$(grep -c '^::error::.*want one x.y.z line' "$T/vs.err")|$(cat "$T/vs.lock")"
printf '2.1.300\n' > "$T/cc.pin"
printf '%s\n' "$AFTER" > "$T/vs.lock"; rc=0; stamp_claude_code "$T/vs.lock" "$OLDL" "$T/cc.pin" 2>"$T/vs.err" || rc=$?
check "claude: a pin whose release cannot be read keeps the committed entry (never latest)" "0|2.1.347" \
      "$rc|$(jq -r '.packages["claude-code@latest"].version' "$T/vs.lock")"
unset -f curl
check "claude: the real stamp's devbox.json no longer lists claude-code (devbox must not re-resolve it)" "null" \
      "$(jq -r '.packages["claude-code"] // "null"' "$HERE/../version-sets/devbox.json")"

# THE BOX FLAKE (class 13, 2026-10-10): flake_moves over two synthetic flake locks. Expected values
# are computed from the inputs by the header's rule: a move = a non-root input present in both whose
# locked rev changed, printed "<input>: <rev7> (<UTC date of lastModified>) → …"; a downgrade = a move
# whose lastModified decreased. 1789114715 = 2026-09-11T08:18:35Z, 1791600000 = 2026-10-10T02:40:00Z.
fl_old='{"nodes":{"root":{"inputs":{"nixpkgs":"nixpkgs","disko":"disko"}},
  "nixpkgs":{"locked":{"type":"github","owner":"NixOS","repo":"nixpkgs","rev":"21a67dc470149f337cecafbe965d8d252a390518","lastModified":1789114715}},
  "disko":{"locked":{"type":"github","owner":"nix-community","repo":"disko","rev":"ff8702b4de27f72b4c78573dfb89ec74e36abdf1","lastModified":1781152676}}}}'
fl_new="$(jq -c '.nodes.nixpkgs.locked.rev = "abcdef0123456789abcdef0123456789abcdef01" | .nodes.nixpkgs.locked.lastModified = 1791600000' <<<"$fl_old")"
fm="$(flake_moves "$fl_old" "$fl_new")"
check "flake: nixpkgs moved forward — one move, rev7 + dates" "nixpkgs: 21a67dc (2026-09-11) → abcdef0 (2026-10-10)" "$(jq -r '.moves | join(";")' <<<"$fm")"
check "flake: a forward move is no downgrade (disko unchanged → no row)" 0 "$(jq -r '.downgrades | length' <<<"$fm")"
fm="$(flake_moves "$fl_new" "$fl_old")"
check "flake: lastModified went backwards → the move is ALSO a downgrade" "nixpkgs: abcdef0 (2026-10-10) → 21a67dc (2026-09-11)" "$(jq -r '.downgrades | join(";")' <<<"$fm")"
check "flake: no change → no moves" 0 "$(jq -r '.moves | length' <<<"$(flake_moves "$fl_old" "$fl_old")")"
check "flake: the real mgmt/nixos/flake.lock parses (no-move against itself)" 0 \
      "$(jq -r '.moves | length' <<<"$(flake_moves "$(cat "$HERE/../mgmt/nixos/flake.lock")" "$(cat "$HERE/../mgmt/nixos/flake.lock")")")"

# regen_generated (G12b, #2919): a tool-generated file rides the lock bump. `nix` is stubbed on PATH:
# it records the flake ref and runs the `-c` command (or fails when NIX_STUB_FAIL=1), so the cases
# pin the contract — the head lock's gh ref is used, the file is LISTED (so the PR is not "already
# current" on a gh-only move), and a render failure warns without aborting or listing.
rg="$(mktemp -d)"; mkdir -p "$rg/bin" "$rg/repo/agents/replay/stubs"
cat >"$rg/bin/nix" <<'STUB'
#!/usr/bin/env bash
echo "$2" >"$NIX_STUB_LOG"
[ "${NIX_STUB_FAIL:-0}" = 1 ] && exit 1
[ "$3" = -c ] || exit 3; shift 3; exec "$@"
STUB
printf '#!/usr/bin/env bash\necho rendered >"$(dirname "$0")/stubs/gh-json-fields.tsv"\n' >"$rg/repo/agents/replay/gh-json-fields.sh"
chmod +x "$rg/bin/nix"
echo '{"packages":{"gh@latest":{"resolved":"github:NixOS/nixpkgs/674a2028#gh"}}}' >"$rg/repo/devbox.lock"
export NIX_STUB_LOG="$rg/nix.log"
out="$(cd "$rg/repo" && PATH="$rg/bin:$PATH" regen_generated 2>"$rg/err")"
check "regen: lists the allowlist (a gh-only move is not 'already current')" "agents/replay/stubs/gh-json-fields.tsv" "$out"
check "regen: renders through the HEAD lock's gh flake ref" "github:NixOS/nixpkgs/674a2028#gh" "$(cat "$rg/nix.log")"
check "regen: the file was re-rendered" rendered "$(cat "$rg/repo/agents/replay/stubs/gh-json-fields.tsv")"
out="$(cd "$rg/repo" && NIX_STUB_FAIL=1 PATH="$rg/bin:$PATH" regen_generated 2>"$rg/err")"; rc=$?
check "regen: a render failure lists nothing" "" "$out"
check "regen: a render failure does not abort" 0 "$rc"
check "regen: a render failure warns" 1 "$(grep -c '^::warning::.*could not regenerate the gh --json allowlist' "$rg/err")"
echo '{"packages":{}}' >"$rg/repo/devbox.lock"; : >"$rg/nix.log"
out="$(cd "$rg/repo" && PATH="$rg/bin:$PATH" regen_generated 2>"$rg/err")"
check "regen: no gh in the lock → nothing listed, nix not called, a warning" "||1" "$out|$(cat "$rg/nix.log")|$(grep -c '::warning::' "$rg/err")"
rm "$rg/repo/agents/replay/gh-json-fields.sh"
out="$(cd "$rg/repo" && PATH="$rg/bin:$PATH" regen_generated 2>"$rg/err")"
check "regen: a repo without the generator → nothing, silently" "|0" "$out|$(grep -c . "$rg/err")"
rm -rf "$rg"

# the cache hold (homelab#3233): the script's own offline self-test, then the body section
st="$(bash "$HERE/lock-cache-check.sh" --self-test 2>&1)"; rc=$?
check "cache hold: lock-cache-check self-test passes" 0 "$rc"
[ "$rc" = 0 ] || printf '%s\n' "$st" | sed 's/^/  /'
sec="$(cache_hold_section "$(printf 'held argocd@latest 3.5.6 /nix/store/x7lc-argocd-3.5.6\nunheld newtool@latest 1.0 /nix/store/abcd-newtool-1.0')")"
check "cache hold: the section names the held package" 1 "$(grep -c -- '^- `argocd@latest` 3.5.6 — `/nix/store/x7lc-argocd-3.5.6`$' <<<"$sec")"
check "cache hold: an un-holdable package is marked NOT held" 1 "$(grep -c -- '^- \*\*NOT held.*`newtool@latest` 1.0' <<<"$sec")"
check "cache hold: nothing held → no section" "" "$(cache_hold_section "")"

# THE KNOWN ISSUES (the header's rule): `gh` is stubbed on PATH — `gh api <path> --jq …` prints the
# rest of the TAB-separated map line for <path> (state, state_reason, closed_at — what the real
# `@tsv` prints) and fails for a path not in the map (a failed read). Expected decisions follow the
# header: removed ⇔ closed AS COMPLETED ∧ the COMMITTED version ≠ the entry's `since` ∧ the committed
# entry's last_modified > closed_at; the proposed lock is informational only. Dates: the close is
# 2026-12-20T00:00:00Z; "after" builds are 2026-12-22, "before" builds 2026-12-15.
ki="$(mktemp -d)"; mkdir -p "$ki/bin"
cat >"$ki/bin/gh" <<'STUB'
#!/usr/bin/env bash
[ "$1" = api ] && [ "$3" = --jq ] || exit 9
awk -F'\t' -v p="$2" '$1 == p { sub(/^[^\t]*\t/, ""); print; f = 1 } END { exit !f }' "$GH_STUB_MAP"
STUB
chmod +x "$ki/bin/gh"
export GH_STUB_MAP="$ki/map"
RGP="repos/BurntSushi/ripgrep/issues/3642"; CLOSED_AT="2026-12-20T00:00:00Z"
ki_map() { printf '%s\t%s\t%s\t%s\n' "$RGP" "$1" "$2" "$3" >"$ki/map"; }   # ki_map <state> <reason> <closed_at>
ki_lock() { jq -cn --arg v "$1" --arg lm "$2" '{packages: {"ripgrep@latest": ({version: $v} + (if $lm == "" then {} else {last_modified: $lm} end)), "jq@latest": {version: "1.8.1", last_modified: "2026-12-01T00:00:00Z"}}}'; }
ki_lock 16.0.1 2026-12-22T10:00:00Z >"$ki/fixed.lock"        # not `since`, built after the close
ki_lock 16.0.0 2026-12-22T10:00:00Z >"$ki/affected.lock"     # still the recorded affected version
ki_lock 16.0.1 2026-12-15T10:00:00Z >"$ki/oldbuild.lock"     # not `since`, but built before the close
ki_lock 16.0.1 ""                   >"$ki/nolm.lock"         # no last_modified to compare
rg_entry='{"package":"ripgrep","upstream":"BurntSushi/ripgrep#3642","since":"16.0.0","symptom":"two -g globs skip every file","workaround":"grep -rn"}'
jq_entry='{"package":"jq","upstream":"jqlang/jq#1","since":"1.8.0","symptom":"s","workaround":"w"}'
ki_same() { cmp -s "$ki/before" "$ki/known-issues.json" && echo 0 || echo 1; }  # errexit-safe (the sourced lib sets -e)
ki_write() { jq --indent 2 -n --argjson e "$1" '{issues: $e}' >"$ki/known-issues.json"; cp "$ki/known-issues.json" "$ki/before"; }
# ki_run <committed-lock> [<proposed-lock>] → judge into a fresh $ki/o, then render the lock PR section (prune ref "#77")
ki_run() {
  rm -rf "$ki/o"; mkdir "$ki/o"
  (PATH="$ki/bin:$PATH" known_issues_judge "$ki/known-issues.json" "$1" "${2:-$1}" "$ki/o" agent-base/known-issues.json) 2>"$ki/err"
  known_issues_section "$ki/o/decisions.tsv" agent-base/known-issues.json "#77"
}
ki_pruned() { [ -f "$ki/o/pruned.json" ] && jq -c . "$ki/o/pruned.json" || echo none; }

# known_issue_state maps the @tsv line onto the decide input (header: only a completed close WITH a closed_at is closed)
for pair in "open		|open" "closed	completed	$CLOSED_AT|closed@$CLOSED_AT" "closed	not_planned	$CLOSED_AT|closed:not_planned" \
            "closed	duplicate	$CLOSED_AT|closed:duplicate" "closed		$CLOSED_AT|closed:" "closed	completed	|" "Closed	completed	$CLOSED_AT|"; do
  printf '%s\t%s\n' "$RGP" "${pair%%|*}" >"$ki/map"
  check "known: state '$(tr '\t' ' ' <<<"${pair%%|*}")' reads as '${pair#*|}'" "${pair#*|}" "$(PATH="$ki/bin:$PATH" known_issue_state BurntSushi/ripgrep#3642)"
done
: >"$ki/map"; check "known: a failed read → nothing" "" "$(PATH="$ki/bin:$PATH" known_issue_state BurntSushi/ripgrep#3642)"
check "known: a malformed reference → nothing (gh not called)" "" "$(PATH="$ki/bin:$PATH" known_issue_state 'not a ref')"

# ALL THREE hold (completed; master locks 16.0.1 ≠ since 16.0.0; built 2026-12-22 > closed 2026-12-20) → removed;
# the file itself untouched, pruned.json keeps "issues": [], the line links upstream and the prune PR
ki_map closed completed "$CLOSED_AT"; ki_write "[$rg_entry]"
sec="$(ki_run "$ki/fixed.lock")"
check "known: all three conditions → removed, the file itself untouched" "{\"issues\":[]}|0" "$(ki_pruned)|$(ki_same)"
check "known: all three → the section line names the evidence and links the prune PR" 1 \
      "$(grep -c -- '^- `ripgrep` — \[BurntSushi/ripgrep#3642\](https://github.com/BurntSushi/ripgrep/issues/3642) — upstream closed (completed) 2026-12-20; master locks 16.0.1 (not the affected 16.0.0), built 2026-12-22, after the close — entry removed in #77$' <<<"$sec")"
check "known: the section heading names the file" 1 "$(grep -c '^### Known issues (`agent-base/known-issues.json`)$' <<<"$sec")"
# still removable on a run where the package did NOT move (proposed == committed): level-triggered → removed again
check "known: a still-removable entry is removed again on a run with no move (proposed = committed)" '{"issues":[]}' \
      "$(ki_run "$ki/fixed.lock" "$ki/fixed.lock" >/dev/null; ki_pruned)"
# two entries, one removed: pruned.json holds the other verbatim, 2-space indent (jq --indent 2 of the expected doc)
printf '%s\t%s\t%s\t%s\n' "$RGP" closed completed "$CLOSED_AT" "repos/jqlang/jq/issues/1" open "" "" >"$ki/map"; ki_write "[$rg_entry,$jq_entry]"
sec="$(ki_run "$ki/fixed.lock")"
check "known: one of two removed → pruned.json keeps the other verbatim, stable formatting" \
      "$(jq --indent 2 -n --argjson e "$jq_entry" '{issues: [$e]}')" "$(cat "$ki/o/pruned.json")"
check "known: the kept open entry (no move) is a plain kept line, no prune ref" 1 "$(grep -c -- '^- `jq` — .* — upstream still open (master locks 1.8.1) — kept$' <<<"$sec")"
body="$(known_issues_prune_body "$ki/o/decisions.tsv" agent-base/known-issues.json)"
check "known: the prune body lists the removed entry with its link and why" 1 \
      "$(grep -c -- '^- `ripgrep` — \[BurntSushi/ripgrep#3642\](https://github.com/BurntSushi/ripgrep/issues/3642) — upstream closed (completed) 2026-12-20; master locks 16.0.1' <<<"$body")"
check "known: the prune body lists no kept entry, and says it depends on no lock PR" "0|1" \
      "$(grep -c -- '^- `jq`' <<<"$body" || true)|$(grep -c 'depends on no pending lock PR, and arming it on the mechanical lane is safe' <<<"$body")"
ki_map closed completed "$CLOSED_AT"; ki_write "[$rg_entry]"
# condition 2 fails alone: master still locks `since`
sec="$(ki_run "$ki/affected.lock")"
check "known: committed version = since → kept, no prune, line says so" "none|0|1" \
      "$(ki_pruned)|$(ki_same)|$(grep -c -- 'upstream closed (completed) 2026-12-20, but master still locks 16.0.0 — the recorded affected version — kept$' <<<"$sec")"
# the human-lane / red / un-merged lock PR: committed unchanged, THIS run proposes 16.0.1 → kept, no prune, the move informational
sec="$(ki_run "$ki/affected.lock" "$ki/fixed.lock")"
check "known: an un-landed move (human lane, red or un-merged lock PR) → kept, NO prune PR, the move informational" "none|1" \
      "$(ki_pruned)|$(grep -c -- 'but master still locks 16.0.0 — the recorded affected version — kept; this PR moves it 16.0.0 → 16.0.1 — the entry is judged again once that lands$' <<<"$sec")"
# condition 3 fails alone: master's build predates the close / carries no last_modified
sec="$(ki_run "$ki/oldbuild.lock")"
check "known: committed build predates the close → kept, no prune" "none|1" \
      "$(ki_pruned)|$(grep -c -- "but master's ripgrep build (16.0.1, 2026-12-15) predates the close — kept$" <<<"$sec")"
sec="$(ki_run "$ki/nolm.lock")"
check "known: committed entry without last_modified → kept, no prune" "none|1" \
      "$(ki_pruned)|$(grep -c -- "but master's ripgrep entry carries no last_modified — cannot show its build postdates the close — kept$" <<<"$sec")"
# condition 1 fails alone: closed NOT as completed (with both lock conditions true) → kept, the reason named
ki_map closed not_planned "$CLOSED_AT"; sec="$(ki_run "$ki/fixed.lock")"
check "known: not_planned (lock conditions true) → kept, no prune, reason named" "none|1" \
      "$(ki_pruned)|$(grep -c -- 'upstream closed as not_planned — kept: only a close as completed removes an entry$' <<<"$sec")"
ki_map closed duplicate "$CLOSED_AT"; sec="$(ki_run "$ki/fixed.lock")"
check "known: duplicate → kept, no prune, repoint by hand" "none|1" \
      "$(ki_pruned)|$(grep -c -- 'upstream closed as duplicate — kept; repoint the entry to the canonical issue by hand$' <<<"$sec")"
ki_map closed "" "$CLOSED_AT"; sec="$(ki_run "$ki/fixed.lock")"
check "known: closed with no state_reason → kept, no prune" "none|1" "$(ki_pruned)|$(grep -c -- 'upstream closed as (no reason recorded) — kept' <<<"$sec")"
ki_map open "" ""; sec="$(ki_run "$ki/fixed.lock")"
check "known: open (lock conditions true) → kept, no prune" "none|1" "$(ki_pruned)|$(grep -c -- 'upstream still open (master locks 16.0.1) — kept$' <<<"$sec")"
sec="$(ki_run "$ki/affected.lock" "$ki/fixed.lock")"
check "known: open + this run moves it → the new version may still be affected" 1 \
      "$(grep -c -- 'upstream still open (master locks 16.0.0); this PR moves it 16.0.0 → 16.0.1 — kept: the new version may still be affected$' <<<"$sec")"
# unread: a completed close without closed_at, a failed read, a garbage answer — all kept even though the lock conditions hold
ki_map closed completed ""; rc=0; sec="$(ki_run "$ki/fixed.lock")" || rc=$?
check "known: completed close without closed_at → unread, no prune, rc 0" "none|0|1" "$(ki_pruned)|$rc|$(grep -c -- 'upstream state could not be read — kept' <<<"$sec")"
: >"$ki/map"; sec="$(ki_run "$ki/fixed.lock")"
check "known: failed read → unread, no prune, file untouched" "none|0|1" "$(ki_pruned)|$(ki_same)|$(grep -c 'could not be read' <<<"$sec")"
ki_map Closed completed "$CLOSED_AT"; sec="$(ki_run "$ki/fixed.lock")"
check "known: an answer that is not exactly open/closed is unread, no prune" "none|1" "$(ki_pruned)|$(grep -c 'could not be read' <<<"$sec")"
check "known: decide — an empty state never removes" unread "$(known_issue_decide "$rg_entry" "$(cat "$ki/fixed.lock")" '{}' "" | cut -f1)"
check "known: decide — an unparseable closed_at is unread" unread "$(known_issue_decide "$rg_entry" "$(cat "$ki/fixed.lock")" '{}' "closed@yesterday" | cut -f1)"
# package not in the committed lock → kept, a line saying so
ki_map closed completed "$CLOSED_AT"; printf '%s' '{"packages":{"jq@latest":{"version":"1.8.1"}}}' >"$ki/norg.lock"
sec="$(ki_run "$ki/norg.lock")"
check "known: package not in master's lock → kept, no prune" "none|1" "$(ki_pruned)|$(grep -c -- "^- \`ripgrep\` — .* — package not in master's lock — kept$" <<<"$sec")"
# an unreadable committed lock, or the cache hold's `{}` placeholder → a warning, nothing judged
printf 'not json' >"$ki/bad.lock"; printf '{}' >"$ki/empty.lock"
for l in bad empty; do
  rc=0; sec="$(ki_run "$ki/$l.lock" "$ki/fixed.lock")" || rc=$?
  check "known: committed lock '$l' → no section, no prune, rc 0, untouched, a ::warning::" "|none|0|0|1" \
        "$sec|$(ki_pruned)|$rc|$(ki_same)|$(grep -c '^::warning::.*cannot read the committed lock' "$ki/err")"
done
# absent file → no section, no output at all; empty list → no section
rm "$ki/known-issues.json"
out="$(ki_run "$ki/fixed.lock")"; check "known: absent file → no section, nothing on stderr, nothing written" "||0" "$out|$(cat "$ki/err")|$(ls "$ki/o" | wc -l)"
ki_write '[]'; check "known: an empty list → no section" "" "$(ki_run "$ki/fixed.lock")"
# a malformed file → a warning, untouched, still rc 0
printf '{"issues": {"x": 1}}\n' >"$ki/known-issues.json"; cp "$ki/known-issues.json" "$ki/before"
rc=0; out="$(ki_run "$ki/fixed.lock")" || rc=$?
check "known: malformed → no section, rc 0, untouched, a ::warning::" "|0|0|1" "$out|$rc|$(ki_same)|$(grep -c '^::warning::' "$ki/err")"

# THE CALLER PATH (known_issues_pass, then known_issues_prune_pr) in a real git repo with a bare
# `origin`, `gh` stubbed to log its calls. Contract (header): the COMMITTED lock (HEAD) is judged, not
# the working tree's; no committed lock → a warning, nothing judged; the prune branch is ONE commit
# on <base> changing only the known-issues file, labels automerge,dependencies (the mechanical lock
# PR's), armed --auto --squash, number on stdout; HEAD and the working tree untouched; a create
# failure warns, prints nothing, returns 0.
pp="$ki/pp"; mkdir -p "$pp/bin" "$pp/o"
git init -q --bare "$pp/origin.git"
git init -q -b master "$pp/r"; git -C "$pp/r" config user.name t; git -C "$pp/r" config user.email t@t
mkdir -p "$pp/r/agent-base"; jq --indent 2 -n --argjson e "[$rg_entry,$jq_entry]" '{issues: $e}' >"$pp/r/agent-base/known-issues.json"
git -C "$pp/r" add -A; git -C "$pp/r" commit -qm "no lock yet"; git -C "$pp/r" remote add origin "$pp/origin.git"
printf '%s\t%s\t%s\t%s\n' "$RGP" closed completed "$CLOSED_AT" "repos/jqlang/jq/issues/1" open "" "" >"$ki/map"
rc=0; (cd "$pp/r" && PATH="$ki/bin:$PATH" known_issues_pass agent-base "$pp/o" agent-base/devbox.lock) 2>"$pp/err" || rc=$?
check "caller: no committed lock → rc 0, a ::warning::, nothing judged (never the {} fallback)" "0|1|0" \
      "$rc|$(grep -c '^::warning::.*no committed agent-base/devbox.lock to judge against' "$pp/err")|$(find "$pp/o" -mindepth 1 | wc -l)"
cp "$ki/fixed.lock" "$pp/r/agent-base/devbox.lock"; git -C "$pp/r" add -A; git -C "$pp/r" commit -qm "fixed lock"
pbase="$(git -C "$pp/r" rev-parse HEAD)"
cp "$ki/affected.lock" "$pp/r/agent-base/devbox.lock"    # the working tree's (proposed) lock says otherwise — must not be read as committed
(cd "$pp/r" && PATH="$ki/bin:$PATH" known_issues_pass agent-base "$pp/o" agent-base/devbox.lock) 2>"$pp/err"
check "caller: judged against HEAD's lock, not the working tree's → removed" "$(jq --indent 2 -n --argjson e "[$jq_entry]" '{issues: $e}')" "$(cat "$pp/o/pruned.json" 2>&1)"
check "caller: the working tree's lock is the informational proposal" 1 "$(grep -c 'removed.*master locks 16.0.1' "$pp/o/decisions.tsv")"
cat >"$pp/bin/gh" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$GH_PP_LOG"
case "$1 $2" in
  "pr list") echo "" ;;
  "pr create") [ "${GH_PP_FAIL:-0}" = 1 ] && exit 1; echo "https://github.com/o/r/pull/77" ;;
esac
exit 0
STUB
chmod +x "$pp/bin/gh"; export GH_PP_LOG="$pp/gh.log"; : >"$GH_PP_LOG"
rc=0; out="$(cd "$pp/r" && REPO=o/r PATH="$pp/bin:$PATH" known_issues_prune_pr agent-base/known-issues.json "$pp/o/pruned.json" "$pbase" "$pp/o/decisions.tsv" 2>"$pp/err")" || rc=$?
check "prune: prints the new PR's number, rc 0" "77|0" "$out|$rc"
check "prune: the pushed branch changes ONLY the known-issues file, from the base" "agent-base/known-issues.json" \
      "$(git -C "$pp/origin.git" diff --name-only "$pbase" known-issues-prune 2>&1)"
check "prune: the pushed file is the pruned one" "$(cat "$pp/o/pruned.json")" "$(git -C "$pp/origin.git" show known-issues-prune:agent-base/known-issues.json 2>&1)"
check "prune: one commit whose parent is the base" "$pbase" "$(git -C "$pp/origin.git" rev-parse known-issues-prune^ 2>&1)"
check "prune: created on the mechanical lane's labels with the title" 1 \
      "$(grep -c -- '^pr create --repo o/r --base master --head known-issues-prune --label automerge,dependencies --title chore: known-issues — drop entries fixed upstream --body ' "$GH_PP_LOG")"
check "prune: armed --auto --squash" 1 "$(grep -c -- '^pr merge 77 --repo o/r --auto --squash$' "$GH_PP_LOG")"
check "prune: HEAD and the working tree untouched (the proposed lock edit survives, the json unchanged)" "$pbase|M agent-base/devbox.lock" \
      "$(git -C "$pp/r" rev-parse HEAD)|$(git -C "$pp/r" status --porcelain | sed 's/^ //')"
: >"$GH_PP_LOG"; rc=0
out="$(cd "$pp/r" && GH_PP_FAIL=1 REPO=o/r PATH="$pp/bin:$PATH" known_issues_prune_pr agent-base/known-issues.json "$pp/o/pruned.json" "$pbase" "$pp/o/decisions.tsv" 2>"$pp/err")" || rc=$?
check "prune: a create failure prints nothing, rc 0, warns, never arms" "|0|1|0" \
      "$out|$rc|$(grep -c '^::warning::.*could not open the known-issues prune PR' "$pp/err")|$(grep -c '^pr merge' "$GH_PP_LOG" || true)"
check "known: a failed prune → the lock section says so on the removed line" 1 \
      "$(known_issues_section "$pp/o/decisions.tsv" agent-base/known-issues.json "no prune PR (it could not be opened — see the job log; remove by hand)" | grep -c 'entry removed in no prune PR (it could not be opened')"
rm -rf "$ki"

echo "devbox-update-test: $n check(s), $fails failure(s)"
[ "$fails" -eq 0 ]
