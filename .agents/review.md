# homelab review rubric (appended to the reviewer's system prompt)

This repo is the PLATFORM'S OWN -iac, and it is **public**. ArgoCD watches `argocd/`,
`agents/coordinator` and `agents/fixer`, so for those paths **a merge syncs to the live cluster
within minutes**. It is also where the agent loop's own machinery lives, which is why scope here is
judged PER PATH (`docs/agents/iac-lane.md` §The platform lane) rather than per repo.

## BLOCKING

- **A literal secret or credential value, anywhere.** References only (ExternalSecret,
  `existingSecret`, `ref:<ns>/<name>`). The repo is public; this is not a style question.
- **A diff outside the author's declared `Touches:` footprint** that lands in a governance path —
  `agents/**`, `.agents/**`, `mgmt/scripts/**` + the box-executed `scripts/` verbs, `policy/**`,
  `.github/**`, `tofu/github/**`, `tofu/cloudflare/**`. (The rest of `scripts/**` left this list in
  the ADR-142 trial — the BLOCKING gate-change lens reads it instead.)
  Those are the launcher, the scan, the reflex and the rulesets over them. A worker editing its own
  governor is ungated whatever the ruleset says. Block regardless of how good the change looks.
  **Worker-authored PRs only** — the author (`gh pr view <N> --json author`) matches the master
  copy of `WORKER_PATTERN` in `scripts/governance-lint.sh` (the one home of that test; never a
  second regex here). For any other author (the human codeowner, whose CODEOWNERS gate is the
  control — ADR-106) state the governance escapes as context, not BLOCK. A closing issue with no
  declared footprint (inert-filed reports carry none) is itself stated as context, not as an
  escape — except that a worker PR still blocks, since undeclared means every path escapes
  (`agents/touches-check.sh`; operator ruling 2026-10-09 on homelab#1794's open case: undeclared is
  never a worker exemption — the BLOCK stands).
  ⚠ The ADR-097 compelled-counterpart classes are NEVER escapes and NEVER governance-blocking —
  `agents/replay/**`, top-level `agents/*-test.sh`/`agents/*-replay.sh` (not `agents/*/*`), and
  `docs/agents/*-fsm.{yaml,md}` (`agents/footprint.sh` `fp_replay_exempt` is the one predicate;
  do not re-derive an escape from the raw `Touches:` line, and do not trust a PR-body
  `Touches-escapes:` entry for these classes over the predicate — PR#893 manufactured a blocked
  round exactly that way). The FOURTH class is content-keyed, not path-keyed (addendum 3,
  homelab#944): a file whose ENTIRE diff is `# >>>REPLAY:<name>>>>` / `# <<<REPLAY:<name><<<`
  marker comments is a compelled edit (the harness extractor cannot pin a block without them)
  and is already excluded from TOUCHES-ESCAPES by `sentinel_only_paths` — do not re-derive an
  escape for it (PR#941 blocked a round exactly this way). A file with even ONE non-marker
  changed line keeps full escape/governance semantics, and the marker lines themselves are
  still ordinary review content (a sentinel-shaped line inside a heredoc/string is code).
- **An old launcher change whose stated reason is not true** (ADR-178). `ci` checks that the lines are
  there; you check what they say. `Old-launcher: <reason> #<n>`: read that issue. It must be a fault that
  breaks production now, the old proxy's retirement, a switch-over step, or an operator ruling that asks
  for this change. `no-behaviour`: the diff changes no behaviour. `Launch-spec: none — <why>`: no page
  under `islands/launch/specs/` states the behaviour the diff changes. A page the diff makes false blocks.
  A diff that takes a row out of `islands/launch/README.md` §What this replaces needs that member's switch-over, done.
- **A hand-edited chart or image pin** outside the deploy pipeline (ADR-084), unless the PR says
  why. `targetRevision:` and the agent-images Component (`argocd/components/agent-images/`) move via bump PRs.
- **A manifest that does not validate**, or a PR claiming green without saying WHICH lints ran —
  there is no single `devbox run ci` here, so "CI green" is not a meaningful claim on its own.
- **A `prune: true` Application edit that deletes a service** without its data story (PVCs,
  buckets, what happens to the objects).
- **An alert rule whose `description` asserts a CAUSE.** Descriptions state the SYMPTOM and what to
  check. A guessed cause in an alert is how a wrong diagnosis gets institutionalised — this
  platform has paid for that twice (#94, #103).
- **An edit or removal of an EXISTING replay assertion or recorded world** —
  `agents/replay/**` (worlds, `expected/actions.txt`) and the `agents/*-test.sh` behaviour pins.
  CI executes these from the PR branch, so weakening one changes what the required `ci` check
  PROVES before any human looks (#354 — the `agents/**` "authoring is not effect" rationale is
  false for exactly this subset). **Editing worlds is extraordinary**: additive rows are
  ordinary work; an edit/removal is acceptable ONLY when the same PR deliberately changes the
  pinned behaviour (the ADR-103 ratchet flow) and the body says so explicitly — an unexplained
  weakened assertion is blocking no matter how plausible the diff reads.
- **A VACUOUS pin** (retro r1 F3): a NEW replay world, `expected/actions.txt` row, or
  `agents/*-test.sh` pin that does not fail against the pre-fix source is blocking — the ratchet
  gates weakening, this gates vacuity ("additive rows are ordinary work" is not a licence for
  pins that prove nothing). The PR body shows the red run against the pre-fix source.

## In-diff findings BLOCK — fix them in THIS PR (codeowner economics, operator 2026-08-12)

A correctness or robustness finding the PR's own branch can absorb — a state leak, a fail-open
guard, a parser divergence, a missing edge-case the diff itself introduces — is
**CHANGES_REQUESTED**, never a follow-up. The author (seat or fixer round) pushes the fix, you
re-review; convergence is bounded by the round machinery. Why this repo differs from the stack
rubrics: master here IS the platform (merge = deploy), a follow-up costs a whole extra PR cycle,
and on the operator lane the `Follow-ups:` channel has NO machine harvester — deferral here is a
lossy channel to the most expensive resource there is (the codeowner's read time). "PR better
than master" almost never favours deferring an in-diff defect when master is load-bearing.

## NOT blocking — follow-ups, sparingly

Genuinely NEW scoped work only: a finding whose fix would materially grow the diff or leave the
PR's declared footprint — real work, filed as work (during a Goal it lands in the goal's findings
pile, never a 1:1 issue). Pure style (naming, comment polish) may stay a comment with no bullet
at all. What no longer qualifies as a follow-up: anything the branch could have fixed.

**And only into a container (ADR-127, 2026-09-11).** A `Follow-ups:` section exists only where
the PR closes an issue under an OPEN epic (Goal / [stint](../docs/glossary.md) / theme / post-launch bucket / retro
batch) or targets a `goal/**` base — the generic reviewer computes this (`epic-container-walk`)
and appends the NO CONTAINER rule otherwise. On a containerless master-lane PR every in-diff
finding past the harvest bar is `CHANGES_REQUESTED`, enumerated comprehensively in ONE review;
an out-of-diff finding on worker-authorable paths blocks too (name the paths — the coordinator
widens the issue's `Touches` before the fix round, so the same PR absorbs it); only operator-only
paths go under `Operator-lane (no container):` as a plain comment the codeowner lands directly —
never a bullet the harvest would mint into a standalone inert issue that no container adopts.

## Judge these carefully rather than by rule

- **`manifest-lint` SKIPS CRs it has no schema for** (Applications, AgentStacks,
  CiliumNetworkPolicies). PrometheusRules left this class 2026-08-11: `devbox run
  prometheus-rules-lint` (promtool, in `ci`) parses every expr — demand that check green
  instead. A PR whose whole diff is one of those kinds passed a
  validator that checked *nothing*. That is acceptable if the author SAYS so and describes what
  they did instead; it is not acceptable dressed up as "CI green".
- **Documentation is load-bearing here.** `docs/` carries the FU tracker, the ADRs and the incident
  record — the things the next session reads as ground truth. A doc change that contradicts what
  shipped is a real defect, not a nit. `docs/follow-ups.md` is single-writer (operator/meta): ANY
  worker write to it is blocking — appending, editing, or ARCHIVING an item. The verb matters: the
  ADR-128 trial week's one real cost was a worker PR archiving FU-213 on a premise refuted three
  days later, and the rule as worded ("appending") did not cover the removal.
- **Path tier decides who merges, and the PR should say so.** Standing since ADR-128 (the
  2026-09-11 trial week, ruled standing by FU-233 — read CODEOWNERS, not this list, when they
  disagree): only `agents/**`, `mgmt/**` (the box's closure + scripts), the three box-executed
  `scripts/` verbs, `policy/**`, `tofu/github/**`, `CODEOWNERS` and the governance dotdirs (`.agents/`,
  `.claude/`, `.github/` — its `workflows/` are un-owned, but `pin-only-lint` admits only verified
  action pin bumps there) need a human; `argocd/platform/**`, `tofu/`, `ansible/`, `opnsense/`,
  `machines/` and `docs/` merge on CI + your approval like tier 1 — so your read IS the gate
  there: a `docs/` line that contradicts what shipped, or an `argocd/platform/**` edit that prunes
  a service without its data story, is BLOCKING, not a nit. If the diff needs a human and the
  body does not say it, that is a follow-up — someone will otherwise wait in silence for an
  auto-merge that cannot come.
- **On a surface the management box applies on its own, your read replaces the codeowner read —
  so review INTENT** (FU-097; `docs/management-box.md` §The capability ledger: the main-root
  apply allowlist, Talos versions, Talos config). Does the plan + the sentinel's install-impact
  line do what the linked issue asked, given what the fleet and the box already run — a version
  that skips the canary type, a config that needs a reboot under `no_reboot`, a control-plane
  change while the CP toggle is off? Intent and plan disagreeing is BLOCKING even when every
  check is green.

Greenfield bias does NOT apply here: this repo is prod-serving and public. But "better than master"
still wins over "perfect" for a change that is contained, validated, and inside its tier.
