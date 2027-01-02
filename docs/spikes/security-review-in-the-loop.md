# Spike: a security review in the loop

**Status:** opened 2027-01-02. The operator ruled most of the shape the same day (§Ruled); four questions wait on a
design sitting (§What would settle it). Nothing is built. The home for the build is the
[review island](../../islands/review/README.md), as its third reviewer type.

**In one line:** no step of the loop looks at a diff for security defects as such, and the one lens meant to help rarely
reaches the code it is for.

## The ask

From the idp stack's session, 2026-12-30, in the operator's words:

1. "All goal assemblies get a security review [...] add a third reviewer next to specs reviewer."
2. "I would do review rubric for daily stuff, or maybe let some of the roles (intake, coordinator or reviewer) decide
   that a full security review is warranted, label the issue in some way and it does not merge without the seperate
   security review."
3. "And to top it all off a scheduled weekly security review when there are enough code changes, similar to a retro"

His worry, the same evening: "not sure how to fine tune them, I cannot give all the results to a worker. There are always
a lot of low things that can be ignored but need reasoning. And some can be follow-ups not block the PR".

The rubric half of 2 is done on the idp side (idp-system #68, merged) and needs nothing here.

## Evidence: what the ASVS lens does

Read 2027-01-02 from Loki, GitHub and a replay of the predicate over 187 local diffs. The window is 2026-12-26 to
2027-01-02, 6.95 days. The lens is [`agents/lenses/asvs.md`](../../agents/lenses/asvs.md); how lenses work:
[roles.md §Lenses](../agents/roles.md#lenses-fu-101).

| Question | Answer |
|---|---|
| How often does it attach? | 130 of 463 reviewer sessions (28 %), 56 of 233 pull requests; only in homelab (32) and idp-system (24) |
| What makes it attach? | mostly prose. Production code is 10 of the 145 matching lines in idp-system and 5 of the 111 in homelab, and those 5 are accidents |
| What did it find? | 6 distinct findings, in 19 bullets, on 3 idp-system pull requests. None on the 32 in homelab |
| Where did they go? | 1 was harvested into an issue. For the other 5 the merged code or spec covers the point now; nothing shows the bullet caused it |
| Does it know its standard? | No. It says "pinned to ASVS v5.0", and its headings V2, V3 and V5 are the chapters of 4.0.3. In 5.0 those topics are V6, V7, and V1 with V2. It names no authorization (V8), token (V9) or OAuth/OIDC (V10) chapter |
| Can it block? | Not as set: no claim sets a posture |

Three faults behind those numbers:

- **The predicate matches words, not code.** It misses a plain Node listener and a Python standard-library handler. It
  matches "**def**ault … token" in a spec. Of 7 idp-system pull requests that changed login, token or listener code, 5
  got the lens, 3 of them by a production line.
- **A failed diff read selects no lens and logs nothing.** Run with a failing `gh`: exit 0, no output. A rate limit takes
  the same path.
- **A finding on a pull request without a container is dropped.** The lens says its findings are always `Follow-ups:`
  bullets; the review has no such section without a container
  ([ADR-127](../adr.md#adr-127--no-container-no-follow-ups-the-reviewer-defers-only-into-an-open-epic-elsewhere-in-diff-findings-block-comprehensively-the-round-caps-rise-35-2026-09-11)),
  and the harvest reads only that heading. The same holds for every advisory lens.

The handoff that raised this said the predicate "matches almost none" of idp-system's code. By pull request that is wrong
(24 of 67 reviewed ones got the lens); by matching line it is close to right.

Not verified: a live oversized or rate-limited diff read; whether the harvest runs in every stack; why homelab's reviews
never mention the lens.

## Prior art

- **ROADMAP Goal G-B** ([ROADMAP.md](../../ROADMAP.md)) holds the lens tail: ASVS, e-ITS and the blocking knob.
- **The `audit-pass`** row of [roles.md §Lenses](../agents/roles.md#lenses-fu-101): a scheduled e-ITS pass over a whole
  stack, banked 2026-10-14 to "revisit with the IdP stack". The weekly review below may be that slot.
- **One-off reviews** found real things (#3768 and #4360, cited in [follow-ups.md](../follow-ups.md)).
- **Shapes to copy**: the [specs reviewer](../agents/specs-reviewer.md) for a second identity with its own tick, the
  [retro](../agents/observability-and-retro.md) for a weekly session.
- A grep of the tracker, its archive and `adr.md` for `review island|security review|ASVS|re-review` found no open item or
  ADR for a security reviewer.

## Ruled (2027-01-02)

The operator accepted the seat's recommendations:

- **(a) Every Goal assembly gets a security review.** It reads the whole net diff of the Goal's branch against its base.
  Its approval is required there. The ruleset change is the operator's.
- **(b) On demand, by a label.** Any role can set it. It holds the merge until the security reviewer approved.
- **(c) Weekly, on a schedule**, when enough code changed, like the retro.
- **(d) Three output classes**, sorted by the reviewer and never by the worker:

  | Class | Test | Where it goes |
  |---|---|---|
  | **blocking** | the reviewer names the input an attacker sends and the line in THIS diff that takes it | a review comment; the worker sees only these |
  | **follow-up** | real but outside the diff, or hardening with no input named | one issue each, for intake to decide |
  | **dismissed** | cannot apply here | one line of reasoning in a file in the repo, which the next review reads so that it is not raised again |

- **(e) The per-pull-request ASVS lens is retired once (a) exists.** Until then it gets a small repair: the 5.0 chapter
  numbers, with V8, V9 and V10 added, and a predicate on production paths.
- **(f) Advisory findings are harvested through intake on pull requests without a container too**, for every lens.
- **(g) A hand-run trial comes before the design sitting** (§The trial).
- **(h) Still open**: the next section.

Together with this: the security reviewer is a member of the review island from its first requirements, and is not built
into the old `agents/reviewer-session.sh`.

## What would settle it

The design sitting, with the trial's result in hand:

| Open | Proposed so far |
|---|---|
| Who may clear the hold label. If the role that set it can remove it, the hold is weak | only the security reviewer's approval, or the operator |
| Where the weekly findings go | the retro's way: one report, and each finding an issue for intake |
| What "enough code changes" means | nothing; no number was given |
| What the reviewer is | Claude Code's `/security-review`, a brief of its own, or a lens made blocking |

Two facts the sitting needs, both read in the repo:

- **A ruleset counts approvals for the whole repo and cannot name one reviewer.** The specs reviewer therefore approves
  mechanically where it has nothing to read (the comment on `required_approvals` in
  [`tofu/github/variables.tf`](../../tofu/github/variables.tf)). "Required on an assembly only" needs the same trick, or
  a required status instead of an approval.
- **A reviewer with its own verdict is a new writing role**, which by
  [ADR-130](../adr.md#adr-130--one-github-app-per-writing-role-and-every-required-status-context-pinned-to-its-poster-2026-09-13)
  means its own App.

## The trial

The seat runs the security brief by hand on one homelab assembly, 2027-01-02. What it should tell: how many findings fall
in each class, how many of the blocking ones are real, and what it costs.

**Result:** ⚑ not in yet; the seat adds it here.

To measure a later change to the reviewer: run it on past pull requests with known defects, and count what it finds and
what it raises wrongly. The `asvs` replay fixture tests when the lens fires, not what a review finds.
