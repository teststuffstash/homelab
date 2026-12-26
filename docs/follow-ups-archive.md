# Follow-ups archive (rolling)

Resolved `FU-NNN` items land here, **trimmed to the grep residue**: what shipped, when, the
acceptance evidence, any gotcha. This is a *rolling* buffer, not a permanent record — an entry
stays while the work is fresh (≈a month) so in-flight sessions can still `git grep` the id, then
gets deleted; after that, `git log -S FU-NNN` is the record. `devbox run follow-ups-lint` treats
ids here as still defined (references elsewhere stay legal while archived) and warns when an
entry is past its freshness window. Deleting an expired entry (ADR-116, the name-anchor ruling):
scrub only the **TODO-shaped** references (`FU: FU-NNN` gap-register cells, `Tracked by` lines —
the lint reds them as TODO-RETIRED); every other reference is a **provenance name** — a stable
coordinate in a never-reused namespace — and stays untouched, forever.

- **FU-234** *(archived 2026-12-25)* — **Ride scratch has its own disk tag; the `fast` tier is retired.** #5475:
  `longhorn-scratch` selects `scratch` (nx-01 `intel7600p` alone, wk-metal-01 `mx500` beside `bulk`); `longhorn-fast`
  deleted. Applied 2026-12-25 19:56Z in window seat-1798228419-5699; a ride-shaped 20Gi block volume on nx-01 got its
  replica on `intel7600p`. Inert leftover: the AgentStack claim's `storage.fast` key and its ResourceQuota line. Design:
  [`storage-ledger.md`](storage-ledger.md) §Amendment, 2026-12-25.
- **FU-250** *(archived 2026-12-23)* — **The apex consumer claim's Workspace was red: RUM could not apply.** Ruling
  2026-11-30: RUM is set by hand in the Cloudflare dashboard; `.spec.rum` only declares it and a read-only drift
  Workspace reds on mismatch ([`docs/cloudflare.md`](cloudflare.md) §Web Analytics). Oracle set `rum: "off"` on the
  `minutark` claim; read 2026-12-23: route, mcp and `-rum` Workspaces all Synced/Ready. Closed with #1334 at Goal
  #1302's verdict.
- **FU-327** *(archived 2026-12-13)* — **A goal branch behind master wedged its assembly PR on false specs findings:
      fixed.** Mechanism confirmed on #3821: CI tested the merge ref while the pack's tree/specs were `pull/N/head`
      (affects ANY behind PR). #4410 (merged 2026-12-12 23:22Z): conftest records `git.tested` (+parents),
      `specs-reviewer-session.sh` `pack_tested_tree` overlays the merge tree, the goal/** graft is rebuilt with
      commit-tree. Unchecked: git ≥ 2.38 in the reviewer image (older git warns and falls back).
- **FU-315** *(archived 2026-12-10)* — **wk-metal-02's apiserver GC-thrash at its memory limit: the CP seat moved.**
  `cp-03` (HP EliteBook 830 G6, 12 GB) holds the laptop control-plane seat since 2026-12-09; wk-metal-02 left etcd and
  is an ephemeral/kata worker under the same name, IP and zone (#4250; recipe `controlplane-ha.md` §CP10). etcd =
  cp-01/cp-02/cp-03 (re-read 2026-12-10). No more refill restarts.
- **FU-211** *(archived 2026-12-06)* — **Storage ledger numbers generated: the ADR-171 live page.** `live/storage.md`
  renders every 60 s from `storage:*` rules (#4159, verified 2026-12-05 22:02Z); demand rows (Prometheus 30 d, Garage
  per-zone + oracle addition) #4194 and the physical-disk page `live/disks.md` #4195 followed 12-06. The ledger's
  hand-typed §Current shape table is a pointer. Open leg (checkout sync + the #4034 re-read test) lives in meta-state.
- **FU-240** *(archived 2026-12-04)* — **devbox version skew: converged on 0.23.0 everywhere.** ARC image runs its pin
  (`ENV DEVBOX_USE_VERSION`, #4100) + Renovate `devbox CLI` rule (runner ARG + agent-base tag, one lane/clock);
  agent-runtime `unit` on the baked CLI (agent-runtime#200/#201); jail ENV + host `.aliases` export (claude-jail#18/#19,
  host via `jail-pin`); mgmt box overlay (#4120, Go 1.27 builder). Jail/host/box bump by hand the same week.
- **FU-134** *(archived 2026-11-30)* — **Platform web search (`POST /search` on the old egress proxy): dropped by
      operator ruling** — 0 calls in 7 d (Loki, positive control), never ported to the gateway; claude rides keep
      native WebSearch, other harnesses' env card says "Web research: NO". Handler, `AGENT_SEARCH_URL` and the
      card line removed (PR #4022).
- **FU-168** *(archived 2026-11-25)* — **Dispatch revisit (cron-woken dispatches): handed to the scan island's intake.** Not resolved: the open points
      moved verbatim into homelab#3771 (operator ruling 2026-11-25), where the island's sitting re-tests each one.
- **FU-201** *(archived 2026-11-25)* — **Arbitrate 're-dispatch stronger' carrier: handed to the scan island's intake.** Not resolved: the open points
      moved verbatim into homelab#3772 (operator ruling 2026-11-25), where the island's sitting re-tests each one.
- **FU-147** *(archived 2026-11-25)* — **No-op changes-requested round detector: handed to the scan island's intake.** Not resolved: the open points
      moved verbatim into homelab#3773 (operator ruling 2026-11-25), where the island's sitting re-tests each one.
- **FU-199** *(archived 2026-11-25)* — **Silent holds freeze lanes: handed to the scan island's intake.** Not resolved: the open points
      moved verbatim into homelab#3774 (operator ruling 2026-11-25), where the island's sitting re-tests each one.
- **FU-221** *(archived 2026-11-25)* — **Updater burns CI on a relational red: handed to the scan island's intake.** Not resolved: the open points
      moved verbatim into homelab#3775 (operator ruling 2026-11-25), where the island's sitting re-tests each one.
- **FU-314** *(archived 2026-11-23)* — **Specs-reviewer legacy artifact fallback removed.** Packs come only from the
      `gateway-specs` bucket since #2796; #3718 (`bbf65572`) dropped `EVIDENCE_ARTIFACT`, the `gh run download|list`
      paths and `run download` from the shadow allow-list (now a refused write in the self-test, 187 ok).
- **FU-251** *(archived 2026-11-23)* — **opencode.ai session headers.** Proved on the wire (PR#1760); the gateway's
      GW-RAIL-OPENCODE covers all three seams (fixed UA, both headers passed through, own session id when absent).
      No more old-proxy work; it retires with the old proxy.
- **FU-095** *(archived 2026-11-23)* — **Task-class routing on the old router.** The flip child was never built (#778
      released 09-02); ladder promotion is the gateway's ADR-096-ladder ⚑ gap (GW-MODEL-RESOLVE), tiers from
      GW-MODEL-TIERS. History: model-routing.md.
- **FU-058** *(archived 2026-11-23)* — **Retro P3.** Weekly platform series r1–r13 live; the goose cell's findings
      block compliant since r10. The ADR-146 per-stack series moved to the retro island: homelab#3715. Design:
      observability-and-retro.md §B2.
- **FU-290** *(archived 2026-11-23)* — **homelab-agents pool drains.** Detectors live (#1979 graphql, #2442 core);
      label writes → REST (#2483/#2484), loop storms fixed (#2204/#2366). No drain in the 18 d Prometheus held on
      11-23 (coordinator-git min graphql 1215 / core 2157). Build the per-consumer meter on the next
      `GithubRateLimitLow{token=~".*-git"}`.
- **FU-324** *(archived 2026-11-23)* — **Coordinator double launch under `timeout 590`.** Not built — moved to the
      launch island (LAUNCH-POD-IDENTITY beyond pod create): homelab#3713.
- **FU-174** *(archived 2026-11-23)* — **Reasoning effort unmodeled.** Not built — moved to the gateway (policy, not
      the old `model-classes.json`): homelab#3714.
- **FU-170** *(archived 2026-11-23)* — **Go-rail spend/limit residual belts.** Window-draw admission (0.80, gateway
      `policy.json`) covers the near-limit leg; the account-headroom read that makes the jail-ingest gauge moot is
      the gateway's: Goal #3118 (post-launch) + #3538 (console read 403s — `GoCatalogStale`).
- **FU-181** *(archived 2026-11-23)* — **Go-rail meter-vs-console parity.** Moot once the gateway reads the account's
      own headroom — same home as FU-170: Goal #3118 + #3538.
- **FU-307** *(archived 2026-11-23)* — **No belt for "the pair's MASTER has no WAN".** Not built — moved to
      its island: homelab#3711 (router-pair intake; `RouterMasterWanDark` from the gate's carrier export).
- **FU-310** *(archived 2026-11-23)* — **dind tries HTTPS first against the HTTP-only mirrors.** Not built — moved
      to the launch island (rebuilding the launcher): homelab#3712, means decided by its intake.
- **FU-286** *(archived 2026-11-23)* — **Box talosctl flake-ref pin reverted to `latest`.** PR#1963's nixpkgs-rev
      pin (devbox index stuck at 1.13.8) switched back by #2899 (10-24, `latest` = 1.14.2; lock resolves nixpkgs
      e126e9e7, 11-13). `mgmt_probe_check{check="talos"}` = 1, 30-day minimum 1.
- **FU-186** *(archived 2026-11-23)* — **Provider selection priced per successful job (ADR-115).** Step 1
      (Exacto suffix on paid OpenRouter picks, PR#1639) stood on the old router; #1238 closed superseded
      2026-11-01 and per-job provider pricing is now the gateway's tier evidence (GW-MODEL-TIERS). Design
      record: [`spikes/model-routing-history.md`](spikes/model-routing-history.md) §M14.
- **FU-313** *(archived 2026-11-16)* — **OpenCode Go key: 30-day key → service-account key.** The operator minted a 1-year
      service-account key (permission `models: request` only) and rolled it 2026-11-16 (ExternalSecret synced 18:43:59Z,
      `agent-gateway` + `openrouter-proxy` restarted 18:44Z). Probed with the deployed key: `GET /console/api/v2/config` 200,
      `/zen/go/v1/chat/completions` 200. Expiry ≈ 2027-11; the pre-expiry warning stays FU-156's declared half.
- **FU-007** *(archived 2026-12-11)* — **Forgejo = major-outage FALLBACK ONLY (operator ruling 2026-09-13), never the
  live read path.** Closed by ADR-173: Forgejo repos are code (`tofu/forgejo/`), every GitHub repo is push-copied
  into org `teststuffstash-mirror` every 6 h (`argocd/resources/github-mirror/`, first sync 2026-12-11), and the two
  frozen `sleep-lab` pull-mirrors plus their org were deleted. The cutover recipe in `argocd/README.md` §Forgejo
  cutover stays an emergency procedure.
