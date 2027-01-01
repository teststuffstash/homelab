# intake specs — the contract, and how it is worked

The spec root of [island intake](../README.md), in the shape of its siblings
([`../../launch/specs/README.md`](../../launch/specs/README.md),
[`../../scan/specs/README.md`](../../scan/specs/README.md)): **the reviewer reviews the result, not
the diff.** Rows are decision tables of key examples. Unlike the siblings, island intake is running
code ([../README.md](../README.md)), so a row here describes the sitting as it runs, and the
records it cites are live. **The rule files (`../rules/*.md`) are not specified here** — how a
sitting judges is theirs; this root holds what the sitting's surroundings must give it.

## Rules — the pinned process, and what this island adds

The numbered rules 1–11, the test & evidence conventions and the reviewer briefs live ONCE in
allure-behavior-snippets ([ADR-156](../../../docs/adr.md#adr-156--one-portable-specevidence-process-homed-in-allure-behavior-snippets-one-reviewer-runs-two-briefs-2026-10-16)),
pinned by version: **[RULES.md @ v0.6.9](https://github.com/teststuffstash/allure-behavior-snippets/blob/v0.6.9/allure_behavior_snippets/process/RULES.md)**,
**[CONVENTIONS.md @ v0.6.9](https://github.com/teststuffstash/allure-behavior-snippets/blob/v0.6.9/allure_behavior_snippets/process/CONVENTIONS.md)**.
"Rule N" anywhere in this island means rule N there.

What this island adds, by rule:

- **Rule 1 (gate):** reviewer-gated, not codeowner-gated. homelab's claim lists this root under
  `extraSpecs`, and the selector's `island_specs_root` names it for the intake island
  ([`docs/intake/intake.md`](../../../docs/intake/intake.md)). The gap source reads the marks of
  this index only, so each row of the Index below repeats, in its `Status` cell, the mark or marks
  of the requirement's Status cell on its page — the marks alone (`🚧 WIP`, `⚑ gap`, or both as
  `🚧 WIP · ⚑ gap`), never their text. The page's own requirement index holds the full Status; a
  PR that changes a requirement's mark there changes the cell here.
- **Rule 3 (IDs):** the prefix is `INTAKE-`; the areas are `ACCESS`, `FACTS`, `ISLANDS`, `PIPELINE`, `PUBLISH`, `SITTING` and `WAIT-LEDGER`.
- **Rule 5 (evidence):** the tests root is [`../specs-tests/`](../specs-tests/) (its own devbox and
  uv project, apart from `../devbox.json`, which every live sitting installs), run by
  [`../scripts/ci.sh`](../scripts/ci.sh) through `diff-ci` — the pre-push hook and a worker's
  `pr-open`. GitHub CI does not run it yet. A case carries `rule("INTAKE-…")` and the row's
  description as its id, and writes raw Allure results locally; nothing is published, so every row
  stays unproven to the specs reviewer. The Status forms: `🚧 WIP — no evidence publisher for this
  root (<cases> pass locally against <target>)` for a requirement with cases; `🚧 WIP — no evidence
  pipeline yet: missing proof — <what>` for one without; a `⚑ gap` names its date, PR and work
  issue (rule 10). The running code's bash harness (`../tests/island-intake-test.sh`) is not this
  root's evidence; it rides `deep-dig-test`.
- **Rule 9 (external facts):** GitHub REST and ruleset behaviour, and the shape of the cluster's claims answer, marked `> **External:**` at the
  requirement that rests on it, with where it was observed or "verify".
- **Worlds:** a row runs over the declared records at the commit under test, or a recorded GitHub or cluster
  answer ([worlds/README.md](worlds/README.md)) — mined, never invented. A row whose input is a file's
  text states that text in its own cells and names no world.

## Index

| Requirement | Page | What it pins | Status |
|---|---|---|---|
| [INTAKE-ACCESS-IDENTITY](access.md#intake-access-identity) | access | which identity the sitting acts as, followed through the declared records | 🚧 WIP |
| [INTAKE-ACCESS-GOAL-BRANCH](access.md#intake-access-goal-branch) | access | the sitting can cut a Goal's branch at the default branch's head | 🚧 WIP · ⚑ gap |
| [INTAKE-ACCESS-ISSUES](access.md#intake-access-issues) | access | label, comment, close, file, edit, sub-issue | 🚧 WIP |
| [INTAKE-ACCESS-READ-PR](access.md#intake-access-read-pr) | access | a PR's body, reviews and checks | 🚧 WIP |
| [INTAKE-ACCESS-CLONE](access.md#intake-access-clone) | access | homelab and a stack island's repo | 🚧 WIP |
| [INTAKE-ACCESS-GATEWAY](access.md#intake-access-gateway) | access | the gateway admits the sitting's sessions | 🚧 WIP |
| [INTAKE-ACCESS-TRANSCRIPTS](access.md#intake-access-transcripts) | access | ride records read, receipts written | 🚧 WIP |
| [INTAKE-ACCESS-METRICS](access.md#intake-access-metrics) | access | alerts and gauges read, the sitting's gauges pushed | 🚧 WIP |
| [INTAKE-ACCESS-DENIED](access.md#intake-access-denied) | access | no bypass, no unchecked update, no unreviewed change, no administration, no workflow push, no PR write, no rerun | 🚧 WIP |
| [INTAKE-ACCESS-OWN-APP](access.md#intake-access-own-app) | access | the sitting's own App: one mint site, one consumer, exactly the least permission set | 🚧 WIP |
| [INTAKE-FACTS-USABLE](facts.md#intake-facts-usable) | facts | which facts file can carry a sitting, and the line printed for each missing part | 🚧 WIP |
| [INTAKE-FACTS-LISTED](facts.md#intake-facts-listed) | facts | every platform island the scheduled run lists has a usable facts file | 🚧 WIP |
| [INTAKE-ISLANDS-LIST](islands.md#intake-islands-list) | islands | the islands the scheduled run holds a sitting for | 🚧 WIP |
| [INTAKE-ISLANDS-RESOLVE](islands.md#intake-islands-resolve) | islands | the repo and facts file a name of the island table resolves to | 🚧 WIP |
| [INTAKE-ISLANDS-CLAIMS](islands.md#intake-islands-claims) | islands | the stack islands a claims file declares | 🚧 WIP |
| [INTAKE-PIPELINE-STATE](pipeline.md#intake-pipeline-state) | pipeline | which state each member item of an island is in, and how many items each state holds | 🚧 WIP |
| [INTAKE-PIPELINE-WAIT](pipeline.md#intake-pipeline-wait) | pipeline | what a blocked item waits on, whether that wait has ended, and who moves next | 🚧 WIP |
| [INTAKE-PUBLISH-GROUP](publish.md#intake-publish-group) | publish | the one Pushgateway group that carries every listed island's pipeline read | 🚧 WIP |
| [INTAKE-SITTING-ADMIT](sitting.md#intake-sitting-admit) | sitting | which session a sitting asks the gateway for, and what it does when it is not given one | 🚧 WIP |
| [INTAKE-SITTING-MASK](sitting.md#intake-sitting-mask) | sitting | what the first pass of the rows lens is given of a body, and what the launcher does when a description would stay readable | 🚧 WIP |
| [INTAKE-WAIT-LEDGER-KEY](wait-ledger.md#intake-wait-ledger-key) | wait-ledger | the key two records share when they name the same rule line | 🚧 WIP |
| [INTAKE-WAIT-LEDGER-BAR](wait-ledger.md#intake-wait-ledger-bar) | wait-ledger | which records count, and when a key is at the bar | 🚧 WIP |
