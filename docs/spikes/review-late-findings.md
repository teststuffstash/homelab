# FU-291 first measurement — late findings at review round N≥2

Window: PRs created 2026-10-13..2026-12-12, all 12 claim repos scanned (5 have a bot
CHANGES_REQUESTED at round ≥2: homelab, oracle-fleet, circles, sleep-tracking, agent-runtime).
Rounds counted per lane (homelab-reviewer = code, homelab-specs-reviewer = specs).
Tool: [`scripts/review-late-findings.py`](../../scripts/review-late-findings.py) (FU-291).
Raw cache + per-repo results were kept out of git (the cache defaults to
`$XDG_CACHE_HOME/review-late-findings`; re-run `fetch` to rebuild, ~70 GraphQL points).

Classes (see the script docstring): late = quoted phrase / cited line present at head N-1 and
untouched by the fix; late-weak = only a bare identifier or a spec requirement id proves it
(E-NO_EVIDENCE-style keys); late-touched = present at N-1 but the fix edited it; new = cited
range written by the fix, or quote absent at N-1; repeat = asked in an earlier round (key, quote,
or the finding's own "unchanged/still/same as" prose); indeterminate = no file cite usable.
A multi-snippet finding takes the most conservative class (new > late-touched > late > late-weak).
Avoidable round = every finding late/late-weak/late-touched; rounds that qualify only if their
indeterminate findings are ignored are counted apart (`+w/ indet.`).

Totals: 335 findings in 148 CR rounds N≥2 — repeat 166 (50%), indeterminate 78, late-weak 46,
new 27, late-touched 11, late 7. The fix-round cost is computed by `report` (Total line below).

| repo · lane | PRs | CR rounds N≥2 | findings | late | late-weak | late-touched | new | repeat | indeterminate | late rate strict–loose | rounds w/ late (incl. weak) | avoidable rounds (+w/ indet.) | median fix-round h |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| agent-runtime · code | 1 | 1 | 4 | 0 | 0 | 0 | 0 | 2 | 2 | – | 0 (0) | 0 (+0) | – |
| circles · code | 1 | 6 | 6 | 0 | 0 | 0 | 0 | 6 | 0 | – | 0 (0) | 0 (+0) | – |
| homelab · code | 28 | 36 | 97 | 5 | 7 | 3 | 24 | 19 | 39 | 13–31% (/39) | 4 (7) | 0 (+2) | – |
| homelab · specs | 46 | 66 | 154 | 1 | 35 | 3 | 2 | 113 | 0 | 2–88% (/41) | 1 (14) | 1 (+0) | 1.4 (n=1) |
| oracle-fleet · code | 3 | 19 | 44 | 1 | 1 | 0 | 1 | 11 | 30 | 33–67% (/3) | 1 (1) | 1 (+0) | 7.8 (n=1) |
| oracle-fleet · specs | 10 | 14 | 21 | 0 | 3 | 5 | 0 | 13 | 0 | 0–38% (/8) | 0 (3) | 0 (+0) | – |
| sleep-tracking · code | 2 | 6 | 9 | 0 | 0 | 0 | 0 | 2 | 7 | – | 0 (0) | 0 (+0) | – |

**Total:** 148 CR rounds N≥2; 7 late / 91 decided findings (8%; +46 weak); 6 rounds carry ≥1 late finding, 2 are wholly avoidable (+2 more if their indeterminate findings were late too). Fix-round cost (bot CR at N → the lane's next bot verdict = worker ride + CI + reviewer ride), all CR rounds N≥2: median 0.54 h, p75 3.7 h (n=143). Cross-check: the reviewer itself admits an earlier-round miss in 4 rounds; the detector flags 2 of them (late or late-weak). Of the strict late findings, 3 sit in a file the fix round edited elsewhere — the fix-induced-staleness share (text unchanged, made wrong by the fix) hides in there.

## Worst examples (most quote/line-proven late findings in one round)

- **homelab#3635** code round 3 (2 late; head N-1 `4ae0df50b` → N `3c31b499a`) — gateway specs residue: rail_choice_reason gains "order"; capacity/retry citation
  - `gateway/specs/endpoints/sessions.md` (quote): `### GW-SESSIONS-RETRY`
  - `gateway/specs/endpoints/health.md` (quote): `GW-SESSIONS-ADMIT §Kept across a restart`
- **oracle-fleet#965** code round 5 (1 late; head N-1 `a08062dc1` → N `36ef7a5db`) — Update dxflrs/garage Docker tag to v2.5.0
  - `scripts/e2e/garage.yaml` (quote): `Version matches the platform's vendored chart (`
- **homelab#3608** code round 2 (1 late; head N-1 `b9f4dfc8f` → N `1e9981a41`) — intake experiments: the experiment block's loader (experiment.py load)
  - `islands/intake/scripts/experiment.py` (line): `return m.group(1), float(m.group(2))`
- **homelab#3615** code round 2 (1 late; head N-1 `3aa957f2e` → N `2af33875c`) — Goal #3300 assembly: the gateway records vendor wire answers and serves them at 
  - `gateway/specs/endpoints/catalog.md` (quote): `no block: the policy loads with no rules, and the check refuses to run ⚖`
- **homelab#4159** code round 2 (1 late; head N-1 `33d5ec9b0` → N `b54d94182`) — live pages (ADR-171): the storage page — requirements with Prometheus numbers, s
  - `argocd/resources/live-pages/pages/storage.md` (quote): `python3 argocd/resources/live-pages/render.py --once --out live`
- **homelab#3336** specs round 2 (1 late; head N-1 `ddc9e0f20` → N `1e8cfa664`) — gateway: GW-MODEL-TIERS derives the tier lists at each catalog refresh and shows
  - `gateway/specs/endpoints/catalog.md` (quote): `a manual row scores an id the feed lacks ⚖`

