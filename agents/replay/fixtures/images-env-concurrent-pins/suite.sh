#!/usr/bin/env bash
# images-env-concurrent-pins suite (fixture.yaml has the condition). For every ordered pair of
# `*_IMAGE=` pins in the COMMITTED argocd/components/agent-images/images.env: fork two branches
# from one base, apply each producer's edit, squash-merge the first onto the base (what auto-merge
# does), then merge the new master into the second branch (what the updater's update-branch does)
# — that merge must be clean and carry BOTH new values, in images.env AND in the Component's
# kustomization.yaml beside it.
#
# The producer edits are the deploy-pin jobs' own sed expressions, copied as INPUT SHAPE (they live
# in other repos; this file cannot source them). agent-runtime and agent-coordinator
# .github/workflows/build-image.yaml deploy-pin, each for its own VAR/IMG (FU-328 layout):
#     sed -i -E "s#^(${VAR}=).*#\1${NEWREF}#" argocd/components/agent-images/images.env
#     sed -i -E "s#(name: ${IMG}, newTag: )[^ }]+#\1${TAG}#" argocd/components/agent-images/kustomization.yaml
set -u
cd "$(git rev-parse --show-toplevel)" || exit 1
ROOT="$PWD"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
rc=0
# merge-tree --write-tree (the real-merge seam below) is git >= 2.38; an older git would print usage
# and read as a CONFLICT, so refuse loudly instead.
git merge-tree --write-tree HEAD HEAD >/dev/null 2>&1 || { echo "✗ git $(git --version) lacks merge-tree --write-tree (need >= 2.38)"; exit 1; }
ok()  { echo "✓ $*"; }
bad() { echo "✗ $*"; rc=1; }

PINS=argocd/components/agent-images
# var_image <var> → the image whose Component line that var's deploy-pin also rewrites (empty: none)
var_image() {
  case "$1" in
    AGENT_BASE_IMAGE) echo registry.teststuff.net/agent-base ;;
    AGENT_COORDINATOR_IMAGE) echo registry.teststuff.net/agent-coordinator ;;
  esac
}

# pin_edit <var> → the producer's edit for <var> (cwd = the synthetic repo)
pin_edit() {
  local var="$1" tag img; tag="2099.1.1-g$(printf '%s' "$var" | sha1sum | cut -c1-12)"
  sed -i -E "s#^(${var}=).*#\1example.invalid/${var,,}:${tag}#" "$PINS/images.env"
  img="$(var_image "$var")"
  if [ -n "$img" ]; then
    # the producer refuses a half-bumped PR when the line is missing; so does the replay
    grep -qE "name: ${img}, newTag: " "$PINS/kustomization.yaml" || { echo "no '{ name: ${img}, newTag: … }' line" >&2; return 1; }
    sed -i -E "s#(name: ${img}, newTag: )[^ }]+#\1${tag}#" "$PINS/kustomization.yaml"
  fi
  printf '%s' "$tag"
}

# replay <repo-dir> <var1> <var2> → 0 when merging var2's branch after var1 landed is clean and
# both new tags are present in the merged images.env (and in the merged kustomization.yaml for each
# var that has a Component line); prints the reason otherwise.
replay() {
  local R="$1" v1="$2" v2="$3" t1 t2 tree merged k v t
  git -C "$R" checkout -q -B first base && t1="$(cd "$R" && pin_edit "$v1")" \
    && git -C "$R" commit -qam "deploy: $v1" || { echo "edit $v1 failed"; return 1; }
  git -C "$R" checkout -q -B second base && t2="$(cd "$R" && pin_edit "$v2")" \
    && git -C "$R" commit -qam "deploy: $v2" || { echo "edit $v2 failed"; return 1; }
  # `first` is master after its squash-merge (one commit on the base); update-branch merges it
  # into `second`. merge-tree --write-tree exits 1 on a conflict (git ≥2.38).
  if ! tree="$(git -C "$R" merge-tree --write-tree second first 2>&1)"; then
    echo "CONFLICT merging $v2 after $v1: ${tree##*$'\n'}"; return 1
  fi
  tree="${tree%%$'\n'*}"
  merged="$(git -C "$R" show "$tree:$PINS/images.env")"
  case "$merged" in *"$t1"*) ;; *) echo "merged images.env lost $v1's tag $t1"; return 1 ;; esac
  case "$merged" in *"$t2"*) ;; *) echo "merged images.env lost $v2's tag $t2"; return 1 ;; esac
  k="$(git -C "$R" show "$tree:$PINS/kustomization.yaml")"
  for v in "$v1:$t1" "$v2:$t2"; do
    t="${v#*:}"; v="${v%%:*}"
    [ -n "$(var_image "$v")" ] || continue
    case "$k" in *"name: $(var_image "$v"), newTag: $t }"*) ;; *) echo "merged kustomization.yaml lost $v's tag $t"; return 1 ;; esac
  done
  return 0
}

mkrepo() {   # mkrepo <dir> <images.env content file> <kustomization.yaml content file>
  mkdir -p "$1/$PINS"
  cp "$2" "$1/$PINS/images.env"
  cp "$3" "$1/$PINS/kustomization.yaml"
  git -C "$1" init -q -b base && git -C "$1" add -A && git -C "$1" commit -qm base
}

# ── 1. the detector can fail: the PRE-FIX shape (#2454/#2455 — the two pins adjacent) must
# CONFLICT. Expected from git's merge rule: changes on adjacent lines form one hunk → conflict.
printf '%s\n' '# pins' \
  'AGENT_BASE_IMAGE=ghcr.io/teststuffstash/agent-base:2026.10.10-gecc27ef3a872' \
  'AGENT_COORDINATOR_IMAGE=ghcr.io/teststuffstash/agent-coordinator:2026.10.10-g56f8197a03de' \
  '# tail' > "$T/prefix.env"
mkrepo "$T/prefix" "$T/prefix.env" "$ROOT/$PINS/kustomization.yaml"
if why="$(replay "$T/prefix" AGENT_COORDINATOR_IMAGE AGENT_BASE_IMAGE)"; then
  bad "pre-fix adjacent shape merged clean — the replay cannot see the #2455 conflict"
else
  case "$why" in CONFLICT*) ok "pre-fix adjacent shape conflicts, as #2455 did ($why)" ;;
    *) bad "pre-fix adjacent shape failed for the wrong reason: $why" ;; esac
fi
# … and the same rule in the Component (FU-328): its two flow-style pin lines ADJACENT must
# conflict too, so section 2 passing on the committed file means the separator line is doing it.
printf '%s\n' 'images:' \
  '  - { name: registry.teststuff.net/agent-coordinator, newTag: 2026.12.7-g77e2e4a83f32.51 }' \
  '  - { name: registry.teststuff.net/agent-base, newTag: 2026.12.7-g8adf6c117731.145 }' \
  '# tail' > "$T/prefix-k.yaml"
mkrepo "$T/prefix-k" "$ROOT/$PINS/images.env" "$T/prefix-k.yaml"
if why="$(replay "$T/prefix-k" AGENT_COORDINATOR_IMAGE AGENT_BASE_IMAGE)"; then
  bad "adjacent Component pin lines merged clean — the replay cannot see a kustomization.yaml conflict"
else
  case "$why" in CONFLICT*) ok "adjacent Component pin lines conflict, as #2455 did ($why)" ;;
    *) bad "adjacent Component pin lines failed for the wrong reason: $why" ;; esac
fi

# ── 2. the committed pair: every ordered pair of pins merges clean, in both files.
mkrepo "$T/live" "$ROOT/$PINS/images.env" "$ROOT/$PINS/kustomization.yaml"
mapfile -t vars < <(grep -oE '^[A-Z_]+_IMAGE=' "$ROOT/$PINS/images.env" | tr -d =)
[ "${#vars[@]}" -ge 2 ] || bad "fewer than two *_IMAGE pins in $PINS/images.env (${#vars[@]}) — nothing to replay"
for a in "${vars[@]}"; do
  for b in "${vars[@]}"; do
    [ "$a" != "$b" ] || continue
    if why="$(replay "$T/live" "$a" "$b")"; then ok "$a lands, then $b merges clean (both tags kept)"
    else bad "$a then $b: $why — keep an unchanged line between pins, in both files (images.env header)"; fi
  done
done
exit "$rc"
