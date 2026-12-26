# Spike: how does a Goal say what ends it?

**Status:** parked 2026-12-10 — an observation and its cases, no design. Nothing here is built and
nothing here is a rule. A design pass reads the docs that own Goals and verdicts first (this page
was written without that read).

## The question

A Goal is a container with an end in sight. The MECHANICS of the end differ from Goal to Goal, and
today they are stated in several places, so nobody can look at one open Goal and say what it is
waiting for and whose move it is.

The operator, 2026-12-10:

> since this has caused confusion I think we have now created different goals and it will get
> harder to reason about them. Seems like a goal is by design a container with some end in sight
> but the mechanics of the end are different - tasks done, prod verification, a week of no alerts
> or some other issue/goal closing, etc. And not all of them are mechanical/machine readable

## The end-mechanics seen so far

| End | What ends the Goal | Who reads it today |
|---|---|---|
| tasks done | every child task merged (assembly) | the scan |
| production read | a named metric passes in production | oracle: `release-claim`, run by hand; elsewhere a person |
| quiet period | a named alert stays silent for some days | nobody — a person remembers |
| another item closing | an issue or Goal this one depends on closes | nobody |
| judgment | a person decides on evidence | the operator, with no stated evidence list |

Not every row is machine-readable, and the last one never will be.

## Where the end is stated today (as far as this session saw)

- a `Production-leg:` line in the Goal body ("nothing deploys" or a switch-over);
- a `Verdict-authority:` line (`human` parked 16 scan-island Goals at once);
- the scan island's practice, ruled 2026-12-08: a Goal that deploys nothing closes `goal/validated`
  at assembly, only a switch-over waits for a production read, production fallout is a new Goal;
- oracle-fleet `.agents/closeout.md` §Release verdict, still marked proposed;
- the ruling of 2026-12-10 for oracle release Goals: a metric claim gates the validated label, a
  Goal with no claim closes at assembly.

## The cases that exposed it

- **oracle-fleet#1056 → Goal #1060 (2026-11-13..25).** The Goal's claim passed and the Goal closed;
  the alert-filed finding it was cut from stayed open ten more days. Since fixed at the source:
  intake's `goal` outcome closes the finding it absorbs (operator, 2026-12-10), and an empty
  `post-launch:` bucket closes with its Goal (homelab#4279).
- **Sixteen scan-island Goals parked on `Verdict-authority: human` (2026-12-08).** Open Goals were
  the target of intake waits and stalled the island for three days (homelab#4219).
- **homelab#3991** stayed open after its Goal #4141 closed validated — the same shape as #1056.

## A sketch, not a proposal

One line in every Goal body naming its end from a short closed list (the five rows above), each
kind stating what is waited for and who reads it; a `judgment` Goal names the evidence the person
will look at. The test of any design: for every open Goal, "what is it waiting for, and whose move
is it" has one answer that a status panel can print.

## What would settle it

1. A read of the docs that own Goals, the verdict and the scan's goal clauses, to find which of
   these kinds already exist under other names.
2. A count over the open and recently closed Goals on every stack: which end each one actually
   had, and how long it waited after that end was reached.
3. The operator's ruling on the list of kinds, and on whether `judgment` may be used without a
   named evidence list.
