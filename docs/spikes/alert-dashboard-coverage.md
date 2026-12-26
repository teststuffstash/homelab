# Spike: which alerts have a dashboard that shows their data, and which island owns each dashboard

> Opened 2026-12-22 (second-jail session) from the operator's question "go through all the alerts and see
> which ones have a dashboard that monitors the data the alert is firing on". The trigger was
> `LonghornVolumesOnOldEngine` ("40 Longhorn volume(s) still run an engine image other than the manager's
> default after 2h"), which no panel could break down by engine version, and the question "is there a
> breakdown of the [management box](../management-box.md)'s upgrades: successful, in flight, failed?". Sibling of FU-332, which
> asks the same question per `SERVICES.md` row (what watches each service); this one asks it per
> alerting rule. The contract for where dashboards live is [`../patterns/observability.md`](../patterns/observability.md) §2.

## Method: a script, not this page

[`scripts/alert-dashboard-coverage.py`](../../scripts/alert-dashboard-coverage.py) is the source of
truth. Re-run it before trusting any number below:

```bash
devbox run -- python3 scripts/alert-dashboard-coverage.py            # the live state, markdown
devbox run -- python3 scripts/alert-dashboard-coverage.py --with argocd/resources/<dir>/dashboard-<x>.json   # a PR's preview
```

It reads the **live** rules from Prometheus (platform, chart-default and stack rules) and every dashboard
the Grafana sidecar loads (`grafana_dashboard=1` ConfigMaps, all namespaces). An alert counts as covered
when a panel query reads at least one metric that the alert's expression reads. Recording rules are
expanded to their inputs on both sides. Join helpers (`kube_pod_info`, `kube_pod_container_info`, `up`, …)
count only when the alert reads nothing else. The island column comes from the island table's own
longest-prefix rule (`island_members` in
[`intake-select.sh`](../../islands/intake/scripts/intake-select.sh)); a stack namespace is attributed to
its stack.

**Limits.** The match is by metric name. A hit means the series appears on some panel. It does not mean
the panel shows the alert's threshold or the labels the alert groups by. When building a dashboard, read
the alert first. A miss also does not prove that nobody can see the data: the Explore view and the alert's
own `description` PromQL still work.

## Findings (2026-12-22)

| | alerting rules | on a dashboard | uncovered |
|---|---|---|---|
| before this spike | 492 | 229 | 263 |
| with the four dashboards below | 492 | 297 | 195 |

New dashboards, each shipped beside the rules it covers:

| dashboard (uid) | file | island | closes |
|---|---|---|---|
| Management box — upgrades (`mgmt-box-upgrades`) | `argocd/resources/mgmt-metrics/dashboard-mgmt-upgrades.json` | mgmt-box | Each upgrade lane's status now (ok / in flight / waiting / failed), with the next step for that status. Also every leased upgrade in the time range (chart applies, Longhorn engine moves, ansible groups, router firmware, the kube-prometheus-stack PreSync), the reconciler's per-node syncs, the router firmware legs, and the box's drift and failed-read belts. mgmt-box coverage goes from 28 to 52 of 52. |
| Longhorn — engines, disks, backups (`longhorn-engines`) | `argocd/resources/longhorn-alerts/dashboard-longhorn-engines.yaml` | substrate | The engine-version breakdown: volumes per running engine, declared vs running image, EngineImage refCounts, and the to-do list of volumes off the default engine joined to their PVCs. Also disk ready/schedulable and backup age. |
| Hardware — disks, hypervisors, links (`hardware-belts`) | `argocd/resources/smartctl-exporter/dashboard-hardware-belts.json` | substrate | disk-health, pve-metrics, node-fstrim, link speed, apiserver GC, undeclared kube-system workloads: 33 alerts, each with a "what is over the line now" table and a next-step column |
| Version sets — pinned vs running (`version-sets`) | `argocd/resources/version-sets/dashboard-version-sets.json` | dependency-upgrades | Each tool's pin vs what every consumer runs, version splits, kubectl skew, and off-pin images per namespace. Coverage goes from 0 to 6 of 6. |

What the new dashboards showed on their first reading. All of it was already tracked; nothing new was filed:

- The box's helm lane is **STOPPED** after the Longhorn 1.13.1 engines bracket (`MgmtHelmApplyStopped`).
  40 volumes still run engine v1.13.0: 39 were never asked to move, and 1 is mid-move. This was handed to
  the responder on 2026-12-22 (meta-state).
- Router master `opnsense-nx02` runs 26.7.5, and 26.7.11p3 has been offered since 2026-10-09. The master
  firmware leg is still in `shadow` mode (meta-state router MASTER pickup, FU-297/FU-298).
- Kubernetes is 2 minors behind upstream (FU-319).

## What is still uncovered, and a proposed owner

Proposed owners for dashboards whose path no island claims yet (the island table marks some of these
paths "nobody's" on purpose). Each row is a proposal for the operator to rule on:

| rule source / dashboard | uncovered alerts | proposed island | proposed home |
|---|---|---|---|
| `argocd/resources/openrouter-proxy/prometheusrule.yaml` | 10 of 10 | agent-loop | the *Agent subscriptions — headroom* dashboard (same dir) gains the router rows |
| `argocd/resources/agentstack/prometheusrule.yaml` | 5 of 5 | agent-loop | a claims row on *Agents — running & stalls* |
| `argocd/resources/garage-*` | 10 of 22 | substrate | write-probe, backup-skew and zone rows on *Garage — S3 SLO* |
| `argocd/resources/opnsense-config-backup/` + the `RouterPair*` rules in `pve-metrics/` | 3 + (shown on hardware-belts) | router-pair | a *Router pair* dashboard that takes the CARP panels from hardware-belts |
| `argocd/resources/pushgateway/prometheusrule.yaml` (27) | 15 | intake / scan / retro / agent-loop by alert prefix | the *Islands* dashboard, one row per island |
| `argocd/resources/github-exporter/` (31) | 11 | agent-loop (`Renovate*` / `DependencyClass*` → dependency-upgrades) | *CI Health* and *GitHub CI & Billing* |
| `argocd/resources/github-mirror/` | 6 of 6 | substrate (Forgejo fallback) | a row on *Caches*, or a mirror dashboard |
| argocd-metrics, crossplane, pod-admission, kargo, loki, live-pages, job-health, argo-workflows-alerts, cloudflare-exporter, ci-runner-metrics | 24 | substrate (cluster services + the public edge, per its facts file) | one *Platform services* dashboard with a row per rule file |
| `homeassistant-alerts/` | 3 of 3 | none: home automation, not platform | *Office Plants* and *Power* (both already in `tofu/dashboards/`) |
| kube-prometheus-stack chart defaults | 87 of 149 | substrate (vendor) | mostly the chart's own mixin alerts, read through its bundled dashboards. Not worth hand-built panels until one of them fires without a view. |
| agent-gateway dashboards (`argocd/resources/agent-gateway/`, nobody's by path) | n/a | gateway (content: `GW-METRICS`) | unchanged |

**What would settle it:** the operator rules on the owner column. Each island's intake then carries its
gaps as ordinary items, and the script's per-island table is the experiment: an island's uncovered count
falls to 0, or each remaining gap is ruled acceptable in its intake.
