#!/usr/bin/env bash
# renovate-lane-lint — run Renovate ITSELF over this checkout and assert that every branch it would
# open lands in exactly one lane. The mermaid-lint shape (the real parser over the real input): the
# config validator checks syntax, this checks what the rule engine DOES with it.
#
# Why: Renovate arms a grouped branch only when EVERY member has `automerge: true`
# (lib/workers/repository/updates/generate.ts — `config.automerge = upgrades.every(u => u.automerge)`),
# while labels are the UNION of the members'. A group whose members disagree is born lane-labelled
# but un-armed, and an un-armed non-major Renovate PR has no reader: the review reflex admits armed
# PRs only, the coordinator's un-armed clause admits `major` only (gap register G15 — #2295 sat 16 h
# green and untouched; docs/dependency-upgrades.md). The static config cannot show this: matching is
# per dependency, per update type, at lookup time. Only Renovate can.
#
# How: `renovate --platform=local --dry-run=lookup` (the local platform FORCES lookup: it reads the
# cwd, writes nothing to the tree, needs no platform token) at LOG_LEVEL=trace, where
# generateBranchConfig traces the member list of every branch it computes — each member with the
# `automerge` + `labels`/`addLabels` the packageRules resolved for it. The JSON report
# (`reportType`) is NOT usable: the local platform never reaches the write phase that fills it, and
# the report strips upgrades to dashboard fields with no `automerge` anyway (checked in 41.x/44.x).
#
# Cost: ~2 min and a lookup against every datasource (Docker Hub, GitHub releases, Helm repos) —
# the FU-130 WAN class, so this is a SEAT verb run before landing a change to
# .github/renovate-global.json, not a CI check (operator, 2026-10-06). `GITHUB_COM_TOKEN` (falls
# back to `gh auth token`) keeps the github-releases lookups off the anonymous 60/h limit.
#
# Invariants (one branch = one PR):
#   mixed-arm     members disagree on `automerge`           → the branch arms false (every) — G15
#   mixed-lane    members carry different lane label sets   → one PR, two contracts
#   unarmed-lane  lane-labelled (`automerge`/`deps-review`), no `major`, yet automerge false
#   no-lane       no lane label at all — the #1988 "unlabelled class" nobody owns
#   two-lanes     one member carries both `automerge` and `deps-review`
#   split-set     a VERSION SET (a group with a member declaring `minimumGroupSize` >= 2 — the config's
#                 own "never alone" key) computed into two branches past the major/non-major split:
#                 `patch-<group>` beside `<group>` is `separateMinorPatch` dealing one set into two PRs
#                 (gap G16, #3036) — each half is either a half set or held forever by its own size
#   lone-partner  a branch Renovate WILL open moves a chart whose Application declares
#                 `homelab.teststuff.net/app-version-of: <partner>` without <partner> (#3280's shape);
#                 the same annotation argocd-validate-pins asserts on every PR — one declaration
#   substrate-armed  a cluster-substrate update (class 6: Talos, Kubernetes, Cilium) has `automerge: true`
#                 outside SUBSTRATE_ARMED below. A merge is a deploy there, so a member arms only
#                 where the management box rolls it unattended — today a Talos patch and nothing
#                 else (docs/management-box.md capability ledger). Checked per MEMBER and for majors
#                 too: this is the one class where an armed major is never legitimate by default.
#   substrate-lane   a substrate member is not in the lane its row names: the armed one must be
#                 `deps-review` alone (a reader for the release notes), every other one `major` alone
#                 (the only un-armed label the scan owns — it ends on a person)
# A branch with fewer members than its highest `minimumGroupSize` is printed `held`: Renovate skips
# creating it (update/branch/index.ts — unless the branch already exists), so lone-partner skips it.
# Majors are not asserted either way: ADR-141's armed-major rules make both states legitimate —
# except the substrate's (above).
#
# ⚠ COMMIT FIRST: the local platform lists the tree through git, so an UNTRACKED file is invisible
# to it — the first #2348 run (2026-10-06) extracted 340 deps and showed the new CRD Application's
# group with one member; the same run on the committed tree extracted 341 and showed both.
# Usage: devbox run renovate-lane-lint            # run renovate, then assert (prints the branch table)
#        … -- --trace FILE                        # assert on an existing trace (no renovate run)
#        … -- --self-test                         # the fixture: one good group, one legit major, one held lone partner, the four substrate lanes, one of each violation
set -euo pipefail
cd "$(dirname "$0")/.."

cfg=.github/renovate-global.json
trace=''; selftest=0
while [ $# -gt 0 ]; do
  case "$1" in
    --trace) trace="$2"; shift 2 ;;
    --self-test) selftest=1; shift ;;
    *) echo "renovate-lane-lint: unknown argument $1" >&2; exit 2 ;;
  esac
done

if [ "$selftest" = 1 ]; then
  trace=scripts/renovate-lane-lint.fixture.jsonl
fi

if [ -z "$trace" ]; then
  command -v renovate >/dev/null || { echo "renovate-lane-lint: renovate not on PATH — run under devbox" >&2; exit 2; }
  trace="$(mktemp -t renovate-lane-lint.XXXXXX)"
  export GITHUB_COM_TOKEN="${GITHUB_COM_TOKEN:-${GH_TOKEN:-$(gh auth token 2>/dev/null || true)}}"
  echo "renovate-lane-lint: renovate $(renovate --version) --platform=local --dry-run=lookup over $PWD ($cfg) — ~2 min, WAN lookups" >&2
  rc=0
  LOG_LEVEL=trace LOG_FORMAT=json \
  RENOVATE_PLATFORM=local RENOVATE_DRY_RUN=lookup \
  RENOVATE_CONFIG_FILE="$PWD/$cfg" RENOVATE_REQUIRE_CONFIG=optional RENOVATE_ONBOARDING=false \
    renovate >"$trace" 2>/dev/null || rc=$?
  if [ "$rc" != 0 ]; then
    echo "renovate-lane-lint: renovate exited $rc — last log lines:" >&2
    tail -n 5 "$trace" | cut -c1-400 >&2
    exit 1
  fi
  echo "renovate-lane-lint: trace at $trace" >&2
fi

# chart → the partner its Application must match (the app-version-of annotation, read with yq: the
# jail python has no yaml module). A failed read is fatal — an empty map would pass lone-partner vacuously.
partners="$(grep -rl 'kind: Application' argocd --include='*.yaml' | while IFS= read -r f; do
  yq -o=json "$f" | jq -c 'select(.kind == "Application" and .metadata.annotations["homelab.teststuff.net/app-version-of"] != null)
    | {(([ (.spec.source // empty) ] + (.spec.sources // []))[] | select(.chart != null) | .chart):
       .metadata.annotations["homelab.teststuff.net/app-version-of"]}'; done | jq -cs 'add // {}')"
[ "$partners" != '{}' ] || { echo "renovate-lane-lint: FAIL — no app-version-of annotation under argocd/ (lone-partner would assert nothing)" >&2; exit 1; }

python3 - "$trace" "$selftest" "$partners" <<'PY'
import json, re, sys
path, selftest = sys.argv[1], sys.argv[2] == "1"
PARTNER = json.loads(sys.argv[3])
LANE = {"automerge", "deps-review", "major", "major/awaiting-human"}
# Class 6 (docs/dependency-classes.yaml). SUBSTRATE_ARMED is the safety boundary, kept HERE as well as
# in the config on purpose: arming one more substrate update takes an edit to both files, and the
# edit to this one is made when that component's box path has been proven, not before.
SUBSTRATE = {"siderolabs/talos", "kubernetes/kubernetes", "cilium/cilium"}
SUBSTRATE_ARMED = {("siderolabs/talos", "patch")}
branches, stats, depcount, result = [], None, None, ""
for line in open(path, encoding="utf-8", errors="replace"):
    try:
        j = json.loads(line)
    except ValueError:
        continue
    msg = j.get("msg", "")
    if msg == "generateBranchConfig" and isinstance(j.get("config"), list) and j["config"]:
        branches.append(j["config"])
    elif msg == "Dependency extraction complete":
        stats = j.get("stats") or {}
        depcount = (stats.get("total") or {}).get("depCount")
    elif msg.startswith("Repository result:"):
        result = msg

if not selftest and not depcount:
    print("renovate-lane-lint: FAIL — no 'Dependency extraction complete' stats in the trace (renovate did not run to the lookup phase)")
    sys.exit(1)
if not selftest and not branches:
    # A run that aborts between lookup and branch generation (2026-10-06: one ECONNRESET on a
    # github-releases lookup → `Repository result: external-host-error`) leaves ZERO branches and would
    # otherwise pass vacuously — the lookups succeeded, nothing was asserted. Fail loudly; re-run.
    print(f"renovate-lane-lint: FAIL — zero branches computed after {depcount} extracted dependencies; nothing was asserted ({result or 'no Repository result line'}) — a lookup aborted the run, re-run")
    sys.exit(1)

def lane(u):
    return frozenset(set((u.get("labels") or []) + (u.get("addLabels") or [])) & LANE)

rows, violations = [], []
sets, setsize = {}, {}  # group → its computed branches, and the highest minimumGroupSize any member declares (split-set)
for ups in branches:
    name = ups[0].get("branchName", "?")
    mgs = max(int(u.get("minimumGroupSize") or 1) for u in ups)
    held = len(ups) < mgs
    group = ups[0].get("groupName")
    if group:
        sets.setdefault(group, set()).add(name)
        setsize[group] = max(setsize.get(group, 1), mgs)
    deps = {u.get("depName") for u in ups}
    for d in sorted(deps):
        if not held and d in PARTNER and PARTNER[d] not in deps:
            violations.append((name, "lone-partner", f"{d} moves without {PARTNER[d]} (app-version-of) — half a version set"))
    arms = [bool(u.get("automerge")) for u in ups]
    lanes = [lane(u) for u in ups]
    every = all(arms)
    union = frozenset().union(*lanes)
    members = "; ".join(
        f"{u.get('manager')}:{u.get('depName')}:{u.get('updateType')}:am={'T' if a else 'F'}:{','.join(sorted(l)) or '-'}"
        for u, a, l in zip(ups, arms, lanes))
    rows.append((name, every, union, ("[held: minimumGroupSize %d] " % mgs if held else "") + members))
    if len(set(arms)) > 1:
        violations.append((name, "mixed-arm", "members disagree on automerge → the branch arms false (G15)"))
    if len(set(lanes)) > 1:
        violations.append((name, "mixed-lane", "members carry different lane label sets"))
    if (union & {"automerge", "deps-review"}) and "major" not in union and not every:
        violations.append((name, "unarmed-lane", "lane-labelled, no major, yet automerge false — no reader will ever pick it"))
    if not union:
        violations.append((name, "no-lane", "no lane label — the un-owned class (#1988)"))
    if any({"automerge", "deps-review"} <= l for l in lanes):
        violations.append((name, "two-lanes", "one member carries both automerge and deps-review"))
    for u, a, l in zip(ups, arms, lanes):
        dep, ut = u.get("depName"), u.get("updateType")
        if dep not in SUBSTRATE:
            continue
        box_path = (dep, ut) in SUBSTRATE_ARMED
        if a and not box_path:
            violations.append((name, "substrate-armed", f"{dep} {ut} has automerge true — no unattended box path exists for it; a merge would deploy it"))
        want_lane = frozenset({"deps-review"}) if box_path else frozenset({"major"})
        if l != want_lane or (box_path and not a):
            violations.append((name, "substrate-lane", f"{dep} {ut} is am={'T' if a else 'F'} lane={','.join(sorted(l)) or '-'} — want {'armed ' if box_path else 'un-armed '}{','.join(want_lane)}"))

for group, names in sorted((g, n) for g, n in sets.items() if setsize[g] > 1):
    # strip the major/non-major split (separateMajorMinor — alternatives, each a whole set); what remains
    # must be ONE topic, or the set was dealt into several PRs by update type
    topics = {re.sub(r"^(renovate/)major-(\d+-)?", r"\1", n) for n in names}
    if len(topics) > 1:
        violations.append((group, "split-set", f"version set computed into {sorted(names)} — separateMinorPatch (or separateMultipleMinor) splits it (G16)"))

print(f"renovate-lane-lint: {len(branches)} branch(es) computed" + (f" from {depcount} extracted dependencies" if depcount else ""))
for name, every, union, members in rows:
    print(f"  {name[:48]:48} arm={'T' if every else 'F'} lane={','.join(sorted(union)) or '-':30} {members}")
if violations:
    print(f"renovate-lane-lint: FAIL — {len(violations)} violation(s):")
    for name, kind, why in violations:
        print(f"  {kind:13} {name}: {why}")
    if selftest:
        want = {"mixed-arm", "mixed-lane", "unarmed-lane", "no-lane", "two-lanes", "split-set", "lone-partner", "substrate-armed", "substrate-lane"}
        got = {k for _, k, _ in violations}
        good = {n for n, e, u, _ in rows} - {n for n, _, _ in violations}
        # the substrate rows: the four lanes as ruled pass; each wrong one fires exactly its class
        SUBSTRATE_GOOD = {"renovate/patch-siderolabs-talos-1.14.x", "renovate/siderolabs-talos-1.x", "renovate/patch-kubernetes-kubernetes-1.36.x", "renovate/patch-cilium-cilium-1.20.x"}
        SUBSTRATE_BAD = {"substrate-armed": {"renovate/substrate-k8s-patch-armed", "renovate/substrate-cilium-minor-armed", "renovate/substrate-talos-major-armed"},
                         "substrate-lane": {"renovate/substrate-k8s-patch-armed", "renovate/substrate-cilium-minor-armed", "renovate/substrate-talos-patch-unarmed", "renovate/substrate-talos-minor-two-labels"}}
        by_kind = {k: {n for n, kk, _ in violations if kk == k} for k in SUBSTRATE_BAD}
        held_ok = any(m.startswith("[held") for n, _, _, m in rows if n == "renovate/major-held")
        if got == want and good == {"renovate/good-group", "renovate/major-ok", "renovate/major-held", "renovate/held", "renovate/patch-split", "renovate/split"} | SUBSTRATE_GOOD and by_kind == SUBSTRATE_BAD and held_ok:
            print("renovate-lane-lint: self-test OK (every violation class fired once, the good group passed)")
            sys.exit(0)
        print(f"renovate-lane-lint: self-test FAILED — fired {sorted(got)}, clean {sorted(good)}")
    sys.exit(1)
if selftest:
    print("renovate-lane-lint: self-test FAILED — the fixture produced no violations")
    sys.exit(1)
print("renovate-lane-lint: OK — every branch sits in one lane and arms as its labels say")
PY
