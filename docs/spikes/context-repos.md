# Spike — context repos: mount more, let the ride grep

_Opened 2026-08-04 (operator + jail session). Status: **pilot BUILT 2026-08-04** —
`agent-session.sh` grew a repeatable `--context-repo` flag, a circles-only default
(circles-iac + homelab), a clone prelude on the launcher-owned RUN_CMD (agent-runtime
untouched), and an env-card bullet; first test ride = a circles#6 proxy run. Sightings home:
`docs/agents/roles.md` §Context delivery (FU-117); this spike was that item's first deliberate
data-gathering leg — FU-117 closed 2026-08-23 WITHOUT it; the sweep ran 2026-12-12 on FU-164's
v1 cluster leg (§Sweep result: **mostly (c)** — the close criterion; the call is the operator's)._

## Question

Should rides get read-only **context repos** cloned next to `/work/repo` (for circles: circles-iac
+ homelab on every ride, workers included), instead of the current doctrine that ALL cross-repo
context is injected into the issue by its author?

Operator hypothesis, stated 2026-08-04: *mount as much context as possible, let the agent grep if
it wants to* — the failure class to eliminate is "I did not know due to the environment". That
class has already-paid instances on record: #71-r1 downloaded a kind binary into a read-only nix
profile; the #48 rounds never configured the registry mirror (both CLAUDE.md-rule gaps that never
reached the goose worker — roles.md §Context delivery).

## What the record shows (history dig, 2026-08-04)

The single `/work/repo` clone **was never decided — no ADR owns it**:

- **ADR-004** (apps live in their own repos) and **ADR-078/081** (agent-sandbox pods; minted
  per-repo ~1h tokens + Cilium egress, 2026-06-25) shaped the *boundary*, but none of them says
  "one repo per ride". The clone step (agent-runtime entrypoint, one `REPO_URL` from the
  launcher) made it an implementation fact, not a ruling.
- It hardened into doctrine via the **FU-117 sighting 2026-07-28**: "the ride clones ONLY
  `/work/repo` — and it *shouldn't* grep SERVICES.md; service context is the issue author's job
  to inject" (the meta-15 add-then-remove flip-flop). Stack CLAUDE.md files then stated it as an
  invariant ("Workers clone ONLY this repo; the dispatched issue carries all cross-repo context").
- The early argument — *"homelab is public; an agent that needs it can clone it from GitHub"* —
  survives only in this spike (its launcher comment has since been rewritten) and **remains network-true**:
  `github.com` / `codeload.github.com` / `*.githubusercontent.com` are in the baseline `toFQDNs`
  allowlist (agentstack `composition.yaml` §egress). What forbids the clone today is recipe text
  ("no homelab checkout" — the research recipes) — **prompt, not policy**. We are one sentence
  away from either world.
- **ADR-094** already formalized the adjacent notion for the *scan*: "context-only repos become a
  visible predicate, not an implicit clone-but-can't-work state" — claims can mark a repo as
  context, but nothing delivers it to the ride's filesystem.

## The tension (why a spike, not a decision)

- **For issue-injection (status quo):** "Elicit, don't inject" (lean worker context; FU-095
  model-comparison purity); the coordinator/issue-author is *supposed* to distill; more mounted
  text = more tokens burned grepping.
- **For mounting:** the paid "didn't know" incidents; **FU-134's 2026-08-04 ruling generalizes
  here** — "nothing that decides whether a ride can SEE something should be a property of the
  binary we happened to spawn"; an issue author cannot predict every fact a ride will need
  (that's the same golden-master trap as perfect upfront specs).

Both positions are on record. Neither has data. Hence: pilot + measure.

## Pilot design (circles stack ONLY)

- Launcher `--context-repo <url>` (repeatable) on `agents/agent-session.sh`; for circles rides
  default it to `teststuffstash/circles-iac` + `teststuffstash/homelab`. **Anonymous depth-1
  https clones into `/work/context-repos/<name>`** (was `/work/context/<name>` until 2026-10-28 — see
  §Measurement void below) — public repos, no token, so no push path exists:
  ADR-081 credential scoping and the org-pin rule are untouched, and no egress change is needed
  (github.com is baseline).
- Env card gains a line: `Context repos: /work/context-repos/{circles-iac,homelab} — read-only
  reference; grep freely (SERVICES.md lives in homelab).` Capability truth in the card, per the
  FU-126 folklore lesson.
- Circles recipes drop the "you have ONLY this repo" sentence (folklore removal, same move as
  the egress sighting).
- NOT in the pilot: claim knob, other stacks, private context repos (a forgejo read credential is
  a credential-boundary extension needing its own ruling — see the org-pin HARD RULE).

## Measurement (the point of the pilot)

Transcripts land in `s3://agent-transcripts` (transcripts-sync). After ~2–4 weeks or ≥10 circles
rides, sweep the transcripts for tool calls touching `/work/context-repos/` and classify per ride:

1. **(a) load-bearing** — a fact from a context repo shaped the work AND was not in the issue;
2. **(b) redundant** — context repo consulted, but the issue already carried the fact;
3. **(c) untouched** — mounted, never read.

Secondary signal: tokens/rounds per ride vs pre-pilot circles rides (mounting is not free if
models compulsively re-grep).

**Measurement void 2026-09-05 → 2026-10-28.** The context pre-fetch bundle (#1386, 0825b983)
mounts a read-only ConfigMap at `/work/context`, the same path the pilot's prelude cloned into,
so every clone died (`could not create work tree dir … Read-only file system` + `WARN: context
clone failed`). The repos were NEVER mounted on any ride in that window (found live on
agent-circles-issue-135-r1; fixed by moving the clones to `/work/context-repos/`). Transcripts from
that window prove nothing about context-repo use, and reads under `/work/context/` (`index.txt`,
`issue.md`, …) are BUNDLE reads, never context-repo reads. The sweep counts rides after the fix only.

## Sweep result (2026-12-12 — doc-heat v1, `scripts/doc-heat.py --cluster`)

Every circles worker ride in `s3://agent-transcripts` (all time) whose rendered prompt carried the
env card's context-repos line (claude `prompt_snapshot`, goose `recipe_json`), with every
read-type tool call that names a context-repo path; Write/Edit calls that only *mention* one are
excluded. **62 rides advertised the repos; 61 had them mounted** (60 in the 2026-08-04 → 08-11
pilot at `/work/context/<name>`, plus circles#135 r1 on 2026-11-23 at `/work/context-repos/`; the
2026-10-20 ride is a void-window clone failure). **After the 10-28 fix exactly one ride produced a
transcript** — the other 11-23 rounds and both 10-28 rides died on `Model unavailable` before
their first turn — so the post-fix sample is n=1.

| class | rides | which |
|---|---|---|
| (a) load-bearing | 1 | circles#78 (port oracle-fleet's incremental-WRITE rule): the issue pointed at a homelab retro by path; the ride read it and grepped the rule's wording out of the 2026-07-25 r2 retro — text the issue did not carry |
| consulted, fact absent | 1 | circles#77 (copy oracle-fleet's §Maturity block): grepped homelab's `.agents/review.md`, which has no §Maturity — the fact lived in oracle-fleet, which was not mounted. Neither (a) nor (b): the default repo set was the wrong one for this item |
| (b) redundant / ambient | 2 | research-6 compare-terra (one `rg` over SERVICES.md for deploy hints) and proxy-mimo (SERVICES.md head + circles-iac `agentstack.yaml`, cited as "platform facts a real builder would have"); no decision traces to either |
| (c) untouched | 57 | including the one post-fix ride (circles#135 r1) |

By repo: homelab was touched in 4 rides, circles-iac in 1 (mimo, read-only browsing). Per-ride
call detail is in the generated `data.json` (`context_repos`). **Reading against the criteria
below: mostly (c).** The one (a) is the pointer pattern — the issue named the file and the mount
saved a fetch — and the one near-miss shows the cost side: a fixed default set guesses which repo
an item needs. Caveat for the operator's call: circles has had almost no worker rides since the
mount was fixed, so the post-fix evidence is a single untouched ride.

## Decision criteria

- Mostly **(a)** → promote: `contextRepos:` claim knob rendered by the Composition + an ADR;
  retire the "issue carries ALL cross-repo context" invariant (issue-injection stays for facts
  that live in no repo).
- Mostly **(c)** → close the spike: keep the doctrine, delete the flag, and the refactor stays on the
  issue-injection model (which is what SHIPPED — S4 2026-08-23, FU-117 archived: the
  role×context×source map at `docs/agents/roles.md` §Context delivery landed WITHOUT this
  pilot's data; the open question left for this spike is only whether its data argues for a
  `contextRepos:` claim knob on top).
- Mixed / **(b)**-heavy → the role × context × source map (`docs/agents/roles.md` §Context delivery) decides per context class.

## Links

FU-117 (sightings + eventual refactor) · FU-134 (capability-belongs-to-platform ruling) ·
ADR-004 · ADR-081 · ADR-094 · `docs/agents/roles.md` §Context delivery ·
`docs/agents/fixer-context.md`
