#!/usr/bin/env python3
"""alert-dashboard-coverage — which alerts fire on data that some Grafana dashboard shows.

Reads the LIVE truth, never the repo's idea of it:
  * every alerting + recording rule from Prometheus (/api/v1/rules) — platform, chart-default and stack rules alike;
  * every dashboard the Grafana sidecar loads (ConfigMaps labelled grafana_dashboard=1, all namespaces).

An alert is COVERED when a dashboard's panel queries read at least one of the metrics the alert's expr reads,
recording rules expanded to their inputs on both sides. Join helpers (kube_pod_info, kube_pod_container_info, …)
count only when the alert reads nothing else. A static name match: a hit means "the series is on a panel",
not "the panel shows the alert's threshold" — read the dashboard before trusting a hit.

Each rule file and dashboard is attributed to an island with the island table's own longest-prefix rule
(island_members in islands/intake/scripts/intake-select.sh — one home); a stack namespace is the stack's.

Usage:  devbox run -- python3 scripts/alert-dashboard-coverage.py [--prom URL] [--kubeconfig PATH] [--json]
Output: markdown on stdout (the island summary, per-file coverage, the uncovered alerts, the dashboard owners).
"""
import argparse, collections, json, os, re, subprocess, sys, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUNCS = set("""sum min max avg count stddev stdvar topk bottomk quantile count_values group by without on ignoring
group_left group_right bool and or unless offset rate irate increase delta idelta deriv predict_linear
histogram_quantile label_replace label_join abs absent absent_over_time ceil floor round clamp clamp_min clamp_max
changes resets time timestamp vector scalar sort sort_desc sqrt exp ln log2 log10 day_of_month day_of_week
days_in_month hour minute month year avg_over_time min_over_time max_over_time sum_over_time count_over_time
quantile_over_time stddev_over_time last_over_time present_over_time sgn inf nan""".split())
JOIN_HELPERS = set("""up kube_pod_info kube_node_info kube_namespace_labels kube_pod_labels kube_node_labels ALERTS
ALERTS_FOR_STATE kube_pod_owner kube_node_status_condition kube_node_spec_taint kube_pod_container_info kube_node_role
kube_pod_completion_time""".split())
META_ALERTS = {"Watchdog", "InfoInhibitor"}


def metrics(expr):
    """Metric (and recording-rule) names an expr reads."""
    e = re.sub(r'"(?:[^"\\]|\\.)*"', '""', expr)
    e = re.sub(r'\{[^}]*\}', '{}', e)
    e = re.sub(r'\[[^\]]*\]', '[]', e)
    e = re.sub(r'\$\{?\w+\}?', '', e)                       # Grafana variables
    for m in re.finditer(r'\b(?:by|without|on|ignoring|group_left|group_right)\s*\(([^)]*)\)', e):
        e = e.replace(m.group(0), ' ')
    toks = set(re.findall(r'(?<![\w.])[a-zA-Z_:][a-zA-Z0-9_:]*', e))
    return {t for t in toks if t not in FUNCS and not re.fullmatch(r'\d+[smhdwy]?', t) and t not in ("e",)}


def prom(url, path):
    with urllib.request.urlopen(url.rstrip("/") + path, timeout=60) as r:
        return json.load(r)["data"]


def island_table():
    """(prefix, island) pairs from the island table's own function, in ISLANDS precedence order."""
    sel = os.path.join(ROOT, "islands/intake/scripts/intake-select.sh")
    src = open(sel).read()
    fn = re.search(r'^island_members\(\) \{.*?^\}', src, re.S | re.M).group(0)
    order = re.search(r'^ISLANDS="([^"]+)"', src, re.M).group(1).split()
    out = []
    for isl in order:
        lines = subprocess.run(["bash", "-c", fn + f'\nisland_members {isl}'], capture_output=True, text=True).stdout.splitlines()
        out += [(p, isl) for p in lines[1:] if p]
    return out


def island_of(path, table):
    best, blen = "", 0
    for p, isl in table:
        if path.startswith(p) and len(p) > blen:
            best, blen = isl, len(p)
    return best


def alert_sources():
    """alert name -> repo-relative file defining it (homelab rules only)."""
    out = {}
    r = subprocess.run(["git", "-C", ROOT, "grep", "-nE", r"^\s*- alert:\s*[A-Za-z0-9_]+", "--", "*.yaml", "*.yml"],
                       capture_output=True, text=True).stdout
    for line in r.splitlines():
        f, _, rest = line.split(":", 2)
        out.setdefault(rest.split("alert:")[1].strip(), f)
    return out


def dash_sources():
    """dashboard CM base name -> repo file that ships it."""
    out = {}
    r = subprocess.run(["git", "-C", ROOT, "grep", "-nE", r'(name:|name\s*=)\s*"?grafana-dashboard-', "--", "*.yaml", "*.tf"],
                       capture_output=True, text=True).stdout
    for line in r.splitlines():
        f, _, rest = line.split(":", 2)
        m = re.search(r'grafana-dashboard-[a-z0-9-]+(\$\{each\.key\})?', rest)
        if m:
            out.setdefault(m.group(0), f)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prom", default=os.environ.get("PROM_URL", "https://prometheus.teststuff.net"))
    ap.add_argument("--kubeconfig", default=os.path.join(ROOT, "tofu/kubeconfig"))
    ap.add_argument("--json", action="store_true", help="the per-alert rows as JSON instead of markdown")
    ap.add_argument("--with", dest="extra", action="append", default=[], metavar="FILE",
                    help="also count a dashboard not deployed yet (a .json body, or a ConfigMap .yaml with the body inline) — a PR's preview")
    a = ap.parse_args()

    groups = prom(a.prom, "/api/v1/rules")["groups"]
    rec = {}
    for g in groups:
        for r in g["rules"]:
            if r["type"] == "recording":
                rec[r["name"]] = metrics(r["query"])

    def expand(ms, depth=0):
        out = set(ms)
        for m in ms:
            if m in rec and depth < 5:
                out |= expand(rec[m], depth + 1)
        return out

    cms = json.loads(subprocess.run(["kubectl", "--kubeconfig", a.kubeconfig, "get", "cm", "-A", "-l", "grafana_dashboard=1", "-o", "json"],
                                    capture_output=True, text=True, check=True).stdout)["items"]
    if not cms:
        sys.exit("alert-dashboard-coverage: no grafana_dashboard ConfigMaps read — refusing to report every alert uncovered")
    for f in a.extra:
        body = open(f).read()
        if not f.endswith(".json"):   # a ConfigMap with the body inline under one data key
            body = "\n".join(l[4:] for l in body.split(".json: |\n", 1)[1].splitlines())
        cms.append({"metadata": {"namespace": "monitoring", "name": "preview:" + os.path.relpath(os.path.abspath(f), ROOT)}, "data": {"d": body}})
    dsrc = dash_sources()
    table = island_table()
    dashes = {}   # title -> {metrics, ns, cm, source, island}
    for cm in cms:
        ns, name = cm["metadata"]["namespace"], cm["metadata"]["name"]
        base = re.sub(r'-[a-z0-9]{10}$', '', name)
        preview = name.startswith("preview:")
        for _, body in (cm.get("data") or {}).items():
            try:
                d = json.loads(body)
            except ValueError:
                continue
            exprs = []
            def walk(o):
                if isinstance(o, dict):
                    for k, v in o.items():
                        if k in ("expr", "query") and isinstance(v, str):
                            exprs.append(v)
                        else:
                            walk(v)
                elif isinstance(o, list):
                    for x in o:
                        walk(x)
            walk(d)
            ms = set()
            for x in exprs:
                ms |= metrics(x)
            src = name[len("preview:"):] if preview else dsrc.get(base) or ("tofu/monitoring.tf" if base in ("grafana-dashboard-cilium-metrics", "grafana-dashboard-cilium-network", "grafana-dashboard-longhorn") else "")
            if name.startswith("kube-prometheus-stack-"):
                src, isl = "chart default (kube-prometheus-stack)", "substrate (vendor)"
            elif ns not in ("monitoring", "agent-coordinator", "agent-egress", "registry-cache") and not src:
                src, isl = f"stack repo ({ns})", f"stack: {ns}"
            else:
                isl = island_of(src, table) or "none"
            dashes[d.get("title", base)] = {"metrics": expand(ms), "ns": ns, "cm": base, "uid": d.get("uid", ""), "source": src, "island": isl}

    asrc = alert_sources()
    rows = []
    for g in groups:
        f = re.sub(r'-[0-9a-f]{8}-[0-9a-f-]+\.yaml$', '', g["file"].split("/")[-1])
        for r in g["rules"]:
            if r["type"] != "alerting" or r["name"] in META_ALERTS:
                continue
            ms = expand(metrics(r["query"]))
            core = ms - JOIN_HELPERS or ms
            hits = sorted(t for t, d in dashes.items() if core & d["metrics"])
            src = asrc.get(r["name"], "")
            ns = f.split("-", 1)[0]
            if src:
                isl = island_of(src, table) or "none"
            elif f.startswith("monitoring-kube-prometheus-stack-"):
                src, isl = "argocd/platform/values/kube-prometheus-stack.yaml (chart default or additionalPrometheusRules)", "substrate (vendor)"
            else:
                src, isl = f"stack rule ({g['file'].split('/')[-1][:40]})", f"stack: {ns}"
            rows.append({"alert": r["name"], "state": r["state"], "group": g["name"], "source": src, "island": isl,
                         "metrics": sorted(core), "dashboards": hits})

    if a.json:
        json.dump(rows, sys.stdout, indent=1)
        return

    tot = len(rows); cov = sum(1 for x in rows if x["dashboards"])
    print(f"# Alert → dashboard coverage (generated)\n\n{cov} of {tot} alerting rules read a metric some dashboard panel reads; "
          f"{tot - cov} read none. Dashboards scanned: {len(dashes)}.\n")
    print("## By island\n\n| island | alerts | on a dashboard | uncovered | firing/pending now, uncovered |\n|---|---|---|---|---|")
    by = collections.defaultdict(list)
    for x in rows:
        by[x["island"]].append(x)
    for isl, xs in sorted(by.items(), key=lambda kv: -sum(1 for x in kv[1] if not x["dashboards"])):
        unc = [x for x in xs if not x["dashboards"]]
        live = sorted({x["alert"] for x in unc if x["state"] != "inactive"})
        print(f"| {isl} | {len(xs)} | {len(xs) - len(unc)} | {len(unc)} | {', '.join(live) or '—'} |")
    print("\n## By rule source\n\n| source | island | alerts | covered | uncovered alerts |\n|---|---|---|---|---|")
    bys = collections.defaultdict(list)
    for x in rows:
        bys[(x["source"], x["island"])].append(x)
    for (src, isl), xs in sorted(bys.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        unc = [x["alert"] for x in xs if not x["dashboards"]]
        print(f"| `{src}` | {isl} | {len(xs)} | {len(xs) - len(unc)} | {', '.join(unc) or '—'} |")
    print("\n## Dashboards and their owners\n\n| dashboard | uid | shipped from | island | alerts whose data it shows |\n|---|---|---|---|---|")
    for t, d in sorted(dashes.items(), key=lambda kv: (kv[1]["island"], kv[0])):
        n = sum(1 for x in rows if t in x["dashboards"])
        print(f"| {t} | `{d['uid']}` | `{d['source'] or d['ns'] + '/' + d['cm']}` | {d['island']} | {n} |")


if __name__ == "__main__":
    main()
