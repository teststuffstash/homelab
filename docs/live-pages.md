# Live pages — requirements with their Prometheus numbers, where agents grep

**Decision:** [ADR-171](adr.md). **Pages:** storage
([template](../argocd/resources/live-pages/pages/storage.md), rules
[`storage-ledger.yaml`](../argocd/resources/longhorn-alerts/storage-ledger.yaml)); disks — every
physical drive and its wear horizon ([template](../argocd/resources/live-pages/pages/disks.md), rules
[`disk-inventory.yaml`](../argocd/resources/smartctl-exporter/disk-inventory.yaml)). The spec system's
two sources are requirements (the page) and test evidence (the suite); a live page adds the third,
what production measures now, next to the requirement it measures.

## Why it exists

On 2026-12-01 island intake sized a Prometheus volume grow (homelab#4034) from the storage ledger's
hand-typed table, read 2026-10-31. Its `std` total was a month old and divided by a figure that
included an unschedulable disk, and nothing on the table said which disk holds which replica. The
live numbers on 2026-12-05: `std` 84 % committed, not 64 %, and the hp-01 disk holding Prometheus's
replica (`hg5d`) already 19 GiB short of holding its volumes at their caps — before a 45 GiB grow.
The facts file listed the live read on the next row, marked `experiment`; the stale table was the
one a reader found.

## How a page is written

A template is markdown under [`argocd/resources/live-pages/pages/`](../argocd/resources/live-pages/pages/).
Each requirement carries a fenced `promql live` block: one `name: <PromQL>` line per column, joined
on the `by` labels; `format` (bytes, percent, days, number), `target` ("<op> <number>" against the
first column), `scope` (the target's rows), `expect=empty` (passes when the query succeeds and
matches nothing). The attribute reference is the docstring of
[`render.py`](../argocd/resources/live-pages/render.py). Keep queries short by reading recording
rules owned beside their source (the storage page's: `storage:*`).

## How it reaches a reader

| Step | Where | Freshness |
|---|---|---|
| render every block at ONE instant, write `<page>.md` + `index.txt`, read each object back | `monitoring/live-pages-renderer` (Deployment, `python:slim`, stdlib only) | 60 s |
| hold the rendered pages | Garage bucket `homelab-live`, website-enabled, anonymous read on `garage-s3:3902` | — |
| sync into the checkout | an Argo sidecar in the island-intake sitting ([`island-intake-argo.yaml`](../agents/coordinator/island-intake-argo.yaml)): `curl` the index, then each page, temp + rename into `/work/homelab/live/` | 60 s |
| find it | `live/` is gitignored and re-included by the committed `.ignore`, so ripgrep (Claude's Grep) and `grep -r` both see it and `git add -A` never commits it | — |

Worst case a reader's copy is ~2 minutes old; every page opens with its render time, and older than
5 minutes is stale. Readers without the sidecar (a jail, a worker pod) run
`python3 argocd/resources/live-pages/render.py --once --out live` against a reachable Prometheus.

## Failure

- A query that fails prints **LIVE READ FAILED** in place of its table, never a cached value; a query
  that succeeds with no series says so as a finding (absence is shown only once the query succeeded).
- A page counts as a success only when it was written, read back, and EVERY block answered — a
  block that failed or returned no series withholds it. `LivePagesStale` fires when a page's last
  success is >5 min old for 10 min, or no page ever succeeded ([`prometheusrule.yaml`](../argocd/resources/live-pages/prometheusrule.yaml), promtool fixture beside it).
- The sidecar keeps the last good copy when a fetch fails; its render stamp ages visibly.

## Open — the POC's next legs

- The sidecar for the other agent pods (workers, the coordinator) and the jail (the claude-jail
  entrypoint), so every reader greps the same files.
- Rendering open spec PRs' templates (`ref/<branch>/`) so a reviewer sees a new target against today.
- A replay CLI (`--at <ts>`) so a decision can cite the instant it read.
- The storage ledger doc itself: its rule is ADR-089, its numbers are this page, and the rest is
  dated history — retire it once the live page has carried a sizing decision.
- The test that decides whether this works: island intake re-reads homelab#4034 against
  `live/storage.md` and finds the `hg5d` replica problem itself (the seat's answer is parked as a
  draft PR, a grading key).
