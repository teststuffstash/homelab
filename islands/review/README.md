# review — the loop's three reviewers (island)

> 🚧 **One component (2027-01-02).** The [own-verdict check](specs/own-verdict.md) exists, with its tests, and
> **nothing live calls it**: nothing in this directory runs in production. Every old member below is live and
> authoritative until a switch-over names it.

The review island will be built new under `islands/review/`, beside the old scripts it replaces, against the
pages listed in [specs/](specs/README.md). The location is **provisional**, as for every island
([islands/README.md](../README.md)). Counts on this page were read at homelab `a861b69c5` unless a line says
otherwise. Where the frame comes from and how far to trust it:
[the position page](../../docs/spikes/island-ladder/review.md).

**What it is.** A reviewer reads one pull request and ends in one verdict GitHub records. The island decides
whether a review may start, what the reviewer is given, how its session runs, and what counts as its end.
It has three members:

| Member | What it owns | State |
|---|---|---|
| **code reviewer** | the launch of one review: the gates before it, the own-verdict check, admission, the pod, the facts and [lenses](../../docs/agents/roles.md#lenses-fu-101) it is given, the verdict pin, the exit contract, the two rings after a verdict | old member live · 🚧 WIP here |
| **specs reviewer** ([glossary](../../docs/glossary.md)) | the whole tick over `**/specs/**`: which pull request, the context pack, the review, the verdict, its `specs_review_*` metrics and their alerts | old member live · 🚧 WIP here |
| **security reviewer** ([glossary](../../docs/glossary.md)) | the security review of every Goal assembly, the review a label asks for, and the weekly run | ⚑ gap: exists nowhere; waits on a design sitting ([spike](../../docs/spikes/security-review-in-the-loop.md)) |

## Rulings the frame stands on

Operator, 2027-01-02:

1. **Three reviewer types.** "the new review-island will get the new reviewer, I brought it up since now is a good
   time to place it into the requirements as a third type". The security reviewer is in the requirements from the
   start and is not built into the old `agents/reviewer-session.sh`.
2. **The IAC-G04 sentinel is not a member.** The island's pages name `iac-sentinel` as an external status.
3. **`agents/re-review.sh`, its snapshot writer and its six replay cases are retired.** The island gets no page for
   them. Removing the code is a separate item; until it lands the files are still there.
4. **`agents/harness-run.sh` goes to the launch island**, as a second page beside its worker command. Review links it.
   ⚑ gap: that page is not written.
5. **The #3895 ruling covers reviewer pods.** A launcher's exit does not release the gateway session of a pod that is
   still running ([the worker's rule](../launch/specs/admission.md#launch-admit-launcher)). The old reviewer
   launcher releases on every exit.
6. **A homelab goal pull request with no `.agents/review-goal.md` is reviewed with `.agents/review.md`, plus a
   warning.** Today the reflex's path runs it with an empty rubric.
7. **Security review**, in eight parts, one still open: the
   [spike](../../docs/spikes/security-review-in-the-loop.md#ruled-2027-01-02) holds them.

## What this replaces — still live

A build reads these to explain a difference, never as its source
([Built from the specs](../README.md#built-from-the-specs-never-copied)). This directory edits none of them.

| File | Role |
|---|---|
| [`agents/reviewer-session.sh`](../../agents/reviewer-session.sh) | the code reviewer's launcher: gates, own-verdict check, admission, prompt, pod, verdict pin, exit contract, rings |
| [`agents/reviewer-optout.sh`](../../agents/reviewer-optout.sh), [`agents/slo-teeth.sh`](../../agents/slo-teeth.sh) | the two gates before a review: the stack switched its reviewer off, the stack's error budget is burnt. The scan reads their answers and owns what its tick does with them |
| [`agents/pr-same-patch.sh`](../../agents/pr-same-patch.sh) | "is this the same patch after a rebase", read by the launcher and the old review reflex |
| [`agents/coordinator/review-argo.yaml`](../../agents/coordinator/review-argo.yaml) | **only** the `review` Sensor and the `review` WorkflowTemplate. The EventBus, the EventSource and the `sensor-review` account in the same file serve the whole loop and stay |
| [`agents/specs-reviewer-session.sh`](../../agents/specs-reviewer-session.sh), [`agents/specs-pack/`](../../agents/specs-pack/) | the specs reviewer's tick and the reduction of its context pack |
| [`agents/coordinator/specs-review-argo.yaml`](../../agents/coordinator/specs-review-argo.yaml) | the specs reviewer's cron, Sensor and hand-run shadow |

The security reviewer replaces no old member. The advisory ASVS lens it makes redundant is retired once it exists
([ruling 7(e)](../../docs/spikes/security-review-in-the-loop.md#ruled-2027-01-02)).

### The replay families it claims

`agents/replay/fixtures/**`, read-only, the comparison for the build: **163 cases in 20 families, and 5 suites**.

| Proposed page | Cases | Families (cases) |
|---|---|---|
| own-verdict | 23 | `reviewer-own-verdict` 23 |
| dispatch | 14 | `reviewer-currency` 4, `reviewer-create-refusal` 2, `reviewer-rail-label` 3, `review-stack-scope/workflow` 5 |
| gates | suites | `reviewer-optout`, `slo-teeth` |
| admission | 39 | `reviewer-gateway-admit` 18, `reviewer-gateway-outcome` 21 |
| session | 13 | `loop-fetch-guard/renewal-env-reviewer` 3, `loop-fetch-guard/reviewer-fetch-retry` 2, `reviewer-mcp-prep` 2, `reviewer-codex-invoke` 3, `reviewer-codex-result` 3 |
| facts | 24 + suite | `reviewer-touches` 8, `reviewer-sprout-depth` 7, `reviewer-epic-container` a–i 9, suite `issue-derivation` |
| lenses | suites | `asvs`, `lens-posture` |
| verdict | 47 | `reviewer-exit-contract` 15, `reviewer-verdict-pin` 11, `reviewer-epic-container` j–l 3, `reviewer-depth-lane-split` 5, `tool-gap-surfaces` 5, `ring-stack/reviewer` 8 |
| specs-gate | 3 | `specs-review-body-edit` 3 |

- **How it was counted**, in this tree: one case per `rows.psv` line that is neither blank nor a comment, else one
  per `fixture.yaml`. Five fixtures hold several cases in one run (`reviewer-sprout-depth`,
  `reviewer-epic-container`, `reviewer-depth-lane-split`, the two `loop-fetch-guard` ones); there the cases are
  the lettered rows or numbered cases of `expected/actions.txt`. The sum was 169 in 21 families. The six
  `harness-run-cmd/re-review-*` cases left with ruling 3, and they were the island's only claim on that family.
- **Nine more will leave.** `reviewer-codex-result` (3) and `reviewer-codex-invoke/codex-missing` (1) test the
  harness run, and go to the launch island when its page exists (ruling 4). The five `review-stack-scope/workflow`
  cases test the global `review` workflow, which cannot produce a review; they go when it is retired.
- [The spike's migration map](../../docs/spikes/island-ladder/replay-to-specs.md) counts by another unit, so its
  reviewer number is smaller.

**Not members** (read for a decision, owned elsewhere):

| What | Owner |
|---|---|
| which pull request is picked, when, and the breakers on review rounds | scan ([review-reflex.md](../scan/specs/review-reflex.md)) |
| the harvest of `Follow-ups:` bullets after a merge | the scan emits the unit, a coordinator session does it ([brief](../../agents/coordinator/README.md)) |
| the admission request, its answer checks, the env pull | launch ([admission.md](../launch/specs/admission.md)) |
| the `/sessions` contract, strikes, the choice of model | gateway ([sessions.md](../../gateway/specs/endpoints/sessions.md)) |
| comparing a diff with a footprint (`footprint.sh`, `touches-check.sh`) | a seam homed in scan, never forked ([scan README](../scan/README.md#open)) |
| `agents/harness-run.sh` | launch (ruling 4) |
| `.agents/review.md`, `CODEOWNERS`, the rulesets, which lenses block | governance: the operator's |
| the text of `agents/lenses/*.md` | stays under `agents/`, codeowned; the island reads it |
| the specs briefs, RULES and CONVENTIONS | [allure-behavior-snippets](https://github.com/teststuffstash/allure-behavior-snippets); the island owns the pin only |
| `scripts/iac-sentinel.sh` | not this island (ruling 2); home [iac-lane.md](../../docs/agents/iac-lane.md) |
| the `github_pull_request_*` metrics, and the exporter's own copy of the review pick | the GitHub exporter. ⚑ gap: no island claims that copy |

## Consumer contracts

What today's callers and readers rely on, and must not notice at a switch-over.

**Exposes:**

| Interface | Consumer |
|---|---|
| `reviewer-session.sh <repo> <pr> [--repo] [--rubric] [--round] [--loop-ns]` and its exit code | the callers below |
| the exit code: 0 a terminal or a quiet skip, 1 the launcher failed, 2 usage or an unclaimed repo, 3 another dispatcher holds this head, 10 the session ended with no terminal, else the pod's own | Argo only; both reflexes ignore it. ⚑ gap: 0 covers "reviewed" and every quiet skip |
| the GitHub review, pinned to the commit it judged, under the identities `homelab-reviewer` and `homelab-specs-reviewer` | auto-merge, the scan, the exporter; the specs reviewer waits for the first one |
| the pod label `app=agent-reviewer` with `project` and `pr` | the `review` Sensor and both reflexes, to see a live review |
| `POST /specs-review` and `POST /coordinate` after a verdict | the specs reviewer's Sensor; the scan's doorbell |
| `specs_review_*` on the pushgateway | three alerts in [`prometheusrule.yaml`](../../argocd/resources/pushgateway/prometheusrule.yaml) |

**The callers a switch-over repoints:**

| Caller | Calls | The line's lane |
|---|---|---|
| `agents/coordinator/review-argo.yaml`, the per-stack trigger | code reviewer; the fast event path of every stack | codeowner |
| `islands/scan/src/scan_island/review_tick.py` | code reviewer; the platform stack's 15-minute backstop | machine merge |
| `agents/review-reflex.sh` | code reviewer; the other stacks' backstop and the scan's fallback | codeowner |
| `agents/coordinator/README.md`, two command lines | code reviewer, run by a coordinator session | codeowner |
| `agents/coordinator/specs-review-argo.yaml`, two lines (tick, hand-run shadow) | specs reviewer | codeowner |

The four code-reviewer callers move together: moving only the reflex leaves the event path on the old launcher. The
specs reviewer can switch on its own. The global `review` WorkflowTemplate is a fifth call line that is retired, not
repointed.

**Consumes:** the gateway's `POST /sessions` through the launch island's helper; the claims (`reviewer.enabled`,
`lenses`, `mcp`, `specs`, `extraSpecs`); `agents/stacks.json`; the machine block parser `agents/issue_body.py`;
[`agents/pr-last-edited.sh`](../../agents/pr-last-edited.sh), shared with the scan; the pull request, its commits,
reviews, comments and diff from GitHub; the evidence packs in the bucket.

## Read set

A session building this island loads, in order: this README → [specs/README.md](specs/README.md) → the one page its
change touches (and its schema) → the replay family that page names → the old block it replaces, read to explain a
difference. When the change crosses a seam, the other side's page:
[review-reflex.md](../scan/specs/review-reflex.md) for the pick,
[admission.md](../launch/specs/admission.md) for admission. For the specs reviewer's design:
[specs-reviewer.md](../../docs/agents/specs-reviewer.md), the section a page cites. Never `docs/agents/` wholesale.

## Revert class

**Today: none.** Nothing live reads this directory, so there is nothing to revert. A bad change to an old member is
reverted by a revert pull request on that member.

⚑ gap, for the first switch-over: one fallback flag per member that selects the old one, and an alert on the new
member's errors, as [scan](../scan/README.md#revert-class) and [launch](../launch/README.md#revert-class) have.

## Open

- **One page of the list has a component** ([own-verdict](specs/own-verdict.md), in `src/review_island/`, gate
  `bash islands/review/scripts/ci.sh`); nothing live calls it. The order of work is in
  [the intake facts](../../docs/intake/review.md).
- **The security reviewer's open questions** are listed in
  [the spike](../../docs/spikes/security-review-in-the-loop.md#what-would-settle-it). Its pages are not written before
  that sitting.
- **Five rules must read the same on the scan's side and here**, starting with what a merge commit is:
  [the scan seam](../../docs/spikes/island-ladder/review.md#the-scan-seam).
