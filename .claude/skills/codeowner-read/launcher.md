# codeowner-read family — the launchers

Paths: ^agents/(agent-session|reviewer-session|coordinator-session|gateway-admit)\.sh$

The old launchers and their shared admission helper: the members the
[launch island](../../../islands/launch/README.md) replaces, live until its switch-overs. A PR
whose non-replay `agents/` paths are all in the line above is read against this slice.

## Read once, at the reader's start

| file | why |
|---|---|
| [`docs/adr.md`](../../../docs/adr.md), the ADR-110 block only | the big/small rubric the verdict uses |
| [`.agents/review.md`](../../../.agents/review.md) | what the code reviewer has already judged — not repeated here |
| [`agents/gateway-admit.sh`](../../../agents/gateway-admit.sh), whole | the one seam all three launchers call |
| [`islands/launch/README.md`](../../../islands/launch/README.md) | the member table, the consumer contracts, which replay family belongs to which member |
| [`islands/launch/specs/README.md`](../../../islands/launch/specs/README.md) | the requirement index: which page holds a clause's rows |
| [`islands/launch/specs/switch-over.md`](../../../islands/launch/specs/switch-over.md) | which member is in shadow or flipped, and the fallback flag |
| [`docs/intake/agent-loop.md`](../../../docs/intake/agent-loop.md), [`docs/intake/launch.md`](../../../docs/intake/launch.md) | write tiers, gates, what deploys on merge |

## Read per PR

- The diff, and around each hunk the whole clause it sits in (the `>>>REPLAY:<name>>>>` block, or
  the function). Never a launcher whole: `agent-session.sh` alone is about 90k tokens.
- The launch page that holds the touched clause's rows (found through the requirement index).
- Each [gateway sessions](../../../gateway/specs/endpoints/sessions.md) requirement the diff or the PR
  body names, at that anchor only.
- The issue the PR closes, and the Goal it names as parent.

Never `docs/agents/` or `agents/coordinator/README.md` as a whole. A section of either that the
diff's own comments point to is read at that section.

## Live preconditions this family usually has

- **The other half is deployed.** A launcher change that leans on a gateway answer (a new status,
  a new field) is safe only when the gateway commit is an ancestor of the running image:
  `kubectl -n agent-egress get deploy agent-gateway -o jsonpath='{.spec.template.spec.containers[*].image}'`
  gives the image's commit, `git merge-base --is-ancestor <commit> <image commit>` the answer.
- **A merge is the deploy.** The loop pods clone master, so every stack named in
  `gw_stack_in_set` takes the change at its next launch. Name the stacks the change reaches.
- **Exit codes and stderr lines are a contract** ([`specs/dispatch.md`](../../../islands/launch/specs/dispatch.md)):
  a changed exit code names the caller that reads it and what that caller does with the new value.

## The island row

Every fix here is a behaviour the launch island must also have. The reader reports which
`LAUNCH-` requirement holds the changed behaviour, or `none`. On `none` the main session records
it as a comment on the island's open switch-over plan (the open issue titled
`launch island: the first switch-over …`), one line: the PR, the behaviour, the page it belongs on.
