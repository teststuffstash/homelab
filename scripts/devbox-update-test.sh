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
#   island lock sync (homelab#4012): sync_island_lock gives every shared key the root's entry, whole; a key the root lacks stays; idempotent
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
printf '{"packages":{"claude-code":{"version":"latest"},"kubectl":{"version":"1.36"}}}\n' > "$T/devbox.json"
check "stamp: kubectl already on the fleet minor → no move, file unchanged" "|1.36" \
      "$(bound_kubectl "$T/devbox.json" 1.36)|$(jq -r '.packages.kubectl.version' "$T/devbox.json")"
check "stamp: the fleet moved a minor → kubectl rebound, other packages untouched" "moved 1.36 → 1.37|1.37|latest" \
      "$(bound_kubectl "$T/devbox.json" 1.37)|$(jq -r '.packages.kubectl.version' "$T/devbox.json")|$(jq -r '.packages["claude-code"].version' "$T/devbox.json")"
# the stamp lock's moves JOIN the repo lock's: a claude-code major in the stamp makes the whole PR a major
repo_m="$(lock_moves "$same" "$same")"
stamp_m="$(lock_moves '{"packages":{"claude-code@latest":{"version":"2.1.291"},"kubectl@1.36":{"version":"1.36.3"}}}' \
                      '{"packages":{"claude-code@latest":{"version":"3.0.1"},"kubectl@1.37":{"version":"1.37.1"}}}')"
merged="$(merge_moves "$repo_m" "$stamp_m")"
check "stamp: merged majors carry the stamp's claude-code major" "claude-code: 2.1.291 → 3.0.1" "$(jq -r '.majors | join(";")' <<<"$merged")"
check "stamp: a rebound kubectl (1.36 → 1.37 spec) is a line move keyed by base name" "kubectl: 1.36.3 → 1.37.1" "$(jq -r '.lines | join(";")' <<<"$merged")"
check "stamp: merging with an empty repo diff loses nothing" 0 "$(jq -r '.downgrades | length' <<<"$merged")"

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

echo "devbox-update-test: $n check(s), $fails failure(s)"
[ "$fails" -eq 0 ]
