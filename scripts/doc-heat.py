#!/usr/bin/env python3
"""doc-heat — transcript-derived read heat over this repo's markdown (docs/spikes/doc-heat.md).

Parses agent session transcripts for three channels of doc consumption:
  - Read tool calls (file_path + offset/limit -> file- and line-range heat)
  - grep-shaped hits (any `path.md:NNN` reference inside tool results -> line heat)
  - shell reads (v1: a .md path given to cat/sed/head/tail/awk/less in a Bash/shell call -> file heat)
and renders a static coverage-style report.

Two SOURCES, kept separate AND combined (operator requirement, spike §v1 — not a full merge):
  - jail     the jail's Claude Code archive (v0; always on)
  - cluster  a local download of `s3://agent-transcripts` (v1; on when a cluster dir is given):
             Claude Code *.jsonl (coordinator/reviewer/worker/intake/responder/dig, subagent
             files included) and goose `sessions.db` (the August-era workers).
Cluster path normalization: `/work/homelab/` (every stack's coordinator clone) and
`/work/context-repos/homelab/` always map to this repo; `/work/repo/` and cwd-relative paths only
when the session's project IS homelab; `/work/context/homelab/` only before 2026-09-05 (the
context-repos pilot's first path — from then on `/work/context/` is the read-only pre-fetch BUNDLE,
never a repo; spike context-repos.md §Measurement void).

The cluster pass also emits the context-repos sweep (docs/spikes/context-repos.md §Measurement):
per ride, whether context repos were advertised/mounted and every tool call that touched one.
The (a) load-bearing / (b) redundant judgement needs the issue text and stays human/seat work —
the sweep lists the evidence, it does not classify (a) vs (b).

Heat doctrine (the spike): deletion signal = heat x class x age, never heat alone.
The living/historical class is docs-graph-lint's split, consumed not re-invented.
Line heat is APPROXIMATE: counts anchor to line numbers at read time; files drift.

Usage:
  python3 scripts/doc-heat.py                       # v0: jail only -> ~/.claude/doc-heat/
  python3 scripts/doc-heat.py --cluster DIR         # + cluster source (separate + combined views)
  python3 scripts/doc-heat.py --fetch DIR --since YYYYMMDD   # download the cluster slice first
  env: DOC_HEAT_SRC (jail transcript dir), DOC_HEAT_OUT (output dir), DOC_HEAT_CLUSTER (= --cluster),
       DOC_HEAT_SINCE (= --since: window both sources — jail by file mtime, cluster by session ts)
"""
from __future__ import annotations

import argparse
import collections
import datetime
import glob
import html
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.environ.get("DOC_HEAT_SRC", os.path.expanduser("~/.claude/projects/-workspace-homelab"))
OUT = os.environ.get("DOC_HEAT_OUT", os.path.expanduser("~/.claude/doc-heat"))
BUNDLE_SINCE = "20260905"  # #1386: /work/context became the pre-fetch bundle (context-repos.md)

# the docs-graph-lint living/historical split — consume, don't re-invent
def is_historical(p: str) -> bool:
    return p.startswith(("docs/agents/retros/", "docs/incidents/")) or p == "docs/follow-ups-archive.md"

# a leading "/" is part of the ref: absolute refs (/workspace/homelab/x.md:12) normalize too
MD_REF = re.compile(r"(/?[A-Za-z0-9_][A-Za-z0-9_./-]*\.md):(\d+)")
SHELL_TOOLS = {"Bash", "shell"}
# a .md path handed to a file-printing command inside one shell segment (the shell-read channel)
SHELL_READ = re.compile(r"\b(?:cat|sed|head|tail|less|awk|bat|nl)\b[^|;&\n]*?((?:/|\./)?[A-Za-z0-9_][A-Za-z0-9_./-]*\.md)\b")
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "write", "edit", "recipe__final_output", "todo__todo_write", "TodoWrite"}
READ_TOOLS = {"Read", "read", "cat", "load"}  # claude Read; goose developer read/cat/load
# `-crashnet-<id>` = the nightly salvage copy of a session (transcripts-sync-script.yaml): counted
# only when its transcript was never uploaded from its own run dir
SESSION_DIR = re.compile(r"^(?P<role>[a-z][a-z-]*?)-r(?P<round>\d+)-(?P<ts>\d{8}T\d{6}Z)(?P<salvage>-crashnet-\w+)?$")
# a jail clone of this repo (the clone rule: subagents and second jails work in scratchpad clones)
JAIL_CLONE = re.compile(r"^/tmp/claude-\d+/[^/]+/[^/]+/scratchpad/(?:[^/]+/){0,3}?homelab/")
CTX_REF = re.compile(r"/work/context-repos(?:/([A-Za-z0-9_.-]+))?|/work/context/([A-Za-z0-9_.-]+)")


class Session:
    """One transcript-bearing session: where its paths point, and its event stream."""

    def __init__(self, source, sid, files, project="homelab", role="jail", ts="", roots=(), relative_ok=True,
                 root_re=None):
        self.source, self.sid, self.files = source, sid, files
        self.project, self.role, self.ts = project, role, ts
        self.roots, self.relative_ok, self.root_re = roots, relative_ok, root_re

    def norm(self, path: str, repo_files: set[str]) -> str | None:
        path = path.strip().strip("'\"`")
        for r in self.roots:
            if path.startswith(r):
                p = path[len(r):]
                break
        else:
            m = self.root_re.match(path) if self.root_re else None
            if m:
                p = path[m.end():]
            elif path.startswith("/") or not self.relative_ok:
                return None
            else:
                p = path
        p = p.removeprefix("./")
        return p if p in repo_files else None

    def opening(self) -> str:
        """The session's rendered prompt before its first tool call: system prompt + first user turn
        (claude: the prompt_snapshot attachment; goose: sessions.recipe_json — where env cards live)."""
        f = self.files[0]
        if f.endswith(".db"):
            tmp = tempfile.mkdtemp(prefix="doc-heat-")
            try:
                for ext in ("", "-wal", "-shm"):
                    if os.path.exists(f + ext):
                        shutil.copy(f + ext, os.path.join(tmp, "s.db" + ext))
                con = sqlite3.connect(os.path.join(tmp, "s.db"))
                rec = con.execute("select recipe_json from sessions limit 1").fetchone()
                row = con.execute("select content_json from messages where role='user' order by id limit 1").fetchone()
                con.close()
                return ((rec[0] if rec else "") or "") + ((row[0] if row else "") or "")
            except sqlite3.Error:
                return ""
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        out = []
        for line in open(f, errors="ignore"):
            if '"tool_use"' in line:
                break
            if "prompt_snapshot" in line or '"type":"user"' in line.replace(" ", ""):
                out.append(line)
        return "".join(out)

    def events(self):
        """Yield ("call", name, input_dict) and ("result", text) in transcript order."""
        for f in self.files:
            yield from (_goose_events(f) if f.endswith(".db") else _claude_events(f))


def _claude_events(path: str):
    for line in open(path, errors="ignore"):
        if '"tool_use"' not in line and '"tool_result"' not in line:
            continue
        try:
            o = json.loads(line)
        except json.JSONDecodeError:
            continue
        content = (o.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        for c in content:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "tool_use":
                yield "call", c.get("name"), c.get("input") or {}
            elif c.get("type") == "tool_result":
                r = c.get("content")
                yield "result", r if isinstance(r, str) else " ".join(
                    x.get("text", "") for x in r if isinstance(x, dict)
                ) if isinstance(r, list) else ""


def _goose_events(path: str):
    # copy db + WAL aside: sqlite would otherwise write -shm/-wal next to downloaded data
    tmp = tempfile.mkdtemp(prefix="doc-heat-")
    try:
        for ext in ("", "-wal", "-shm"):
            if os.path.exists(path + ext):
                shutil.copy(path + ext, os.path.join(tmp, "s.db" + ext))
        con = sqlite3.connect(os.path.join(tmp, "s.db"))
        rows = con.execute("select content_json from messages order by id").fetchall()
        con.close()
    except sqlite3.Error:
        rows = []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for (cj,) in rows:
        try:
            items = json.loads(cj)
        except json.JSONDecodeError:
            continue
        for x in items if isinstance(items, list) else []:
            if x.get("type") == "toolRequest":
                v = (x.get("toolCall") or {}).get("value") or {}
                yield "call", v.get("name"), v.get("arguments") or {}
            elif x.get("type") == "toolResponse":
                v = (x.get("toolResult") or {}).get("value") or {}
                content = v.get("content") if isinstance(v, dict) else None
                yield "result", " ".join(
                    c.get("text", "") for c in content if isinstance(c, dict)
                ) if isinstance(content, list) else ""


def jail_sessions(since: str | None) -> list[Session]:
    out = []
    for tf in sorted(glob.glob(os.path.join(SRC, "*.jsonl"))):
        if since and datetime.datetime.fromtimestamp(os.path.getmtime(tf)).strftime("%Y%m%d") < since:
            continue
        # the session's own subagents (<sid>/subagents/*.jsonl) count as that session (v1)
        subs = sorted(glob.glob(os.path.join(tf[:-len(".jsonl")], "**", "*.jsonl"), recursive=True))
        out.append(Session("jail", os.path.basename(tf)[:8], [tf] + subs, roots=("/workspace/homelab/",),
                           root_re=JAIL_CLONE))
    return out


def cluster_sessions(root: str, since: str | None) -> list[Session]:
    """<project>/<task>/<role>-r<n>-<ts>/ under a local mirror of s3://agent-transcripts."""
    out, salvage = [], []
    for proj in sorted(os.listdir(root)):
        pdir = os.path.join(root, proj)
        if proj.startswith("_") or not os.path.isdir(pdir):
            continue
        for task in sorted(os.listdir(pdir)):
            tdir = os.path.join(pdir, task)
            if not os.path.isdir(tdir):
                continue
            for run in sorted(os.listdir(tdir)):
                m = SESSION_DIR.match(run)
                if not m or (since and m["ts"][:8] < since):
                    continue
                rdir = os.path.join(tdir, run)
                files = sorted(glob.glob(os.path.join(rdir, "**", "*.jsonl"), recursive=True))
                files += sorted(glob.glob(os.path.join(rdir, "**", "sessions.db"), recursive=True))
                if not files:
                    continue
                roots = ["/work/homelab/", "/work/context-repos/homelab/"]
                if proj == "homelab":
                    roots.append("/work/repo/")
                if m["ts"][:8] < BUNDLE_SINCE:
                    roots.append("/work/context/homelab/")
                (salvage if m["salvage"] else out).append(
                    Session("cluster", f"{proj}/{task}/{run}", files, proj, m["role"], m["ts"],
                            tuple(roots), relative_ok=(proj == "homelab")))
    seen = {os.path.basename(f) for s in out for f in s.files}
    for s in salvage:
        s.files = [f for f in s.files if os.path.basename(f) not in seen]
        if s.files:
            out.append(s)
    return out


def new_heat():
    return collections.defaultdict(lambda: {
        "whole": 0, "ranged": 0, "grep": 0, "shell": 0, "lines": collections.defaultdict(lambda: [0, 0]),
        "sessions": set(), "roles": collections.Counter(),
    })


def scan(sessions: list[Session], repo_files: set[str]):
    heat = new_heat()
    reached = collections.Counter()  # role -> sessions that touched ANY of this repo's markdown
    for s in sessions:
        seen: set[str] = set()

        def touch(f):
            heat[f]["sessions"].add(s.sid)
            if f not in seen:
                seen.add(f)
                heat[f]["roles"][s.role] += 1

        for kind, *ev in s.events():
            if kind == "call":
                name, inp = ev
                if not isinstance(inp, dict):
                    continue
                if name in SHELL_TOOLS:
                    for f in {s.norm(m.group(1), repo_files) for m in SHELL_READ.finditer(str(inp.get("command", "")))}:
                        if f:
                            heat[f]["shell"] += 1
                            touch(f)
                    continue
                if name not in READ_TOOLS:
                    continue
                f = s.norm(str(inp.get("file_path") or inp.get("path") or ""), repo_files)
                if not f:
                    continue
                h = heat[f]
                touch(f)
                off, lim = inp.get("offset"), inp.get("limit")
                if off or lim:
                    h["ranged"] += 1
                    start = int(off or 1)
                    for ln in range(start, start + int(lim or 2000)):
                        h["lines"][ln][0] += 1
                else:
                    h["whole"] += 1
            else:
                for m in MD_REF.finditer(ev[0]):
                    f = s.norm(m.group(1), repo_files)
                    if f:
                        heat[f]["grep"] += 1
                        heat[f]["lines"][int(m.group(2))][1] += 1
                        touch(f)
        if seen:
            reached[s.role] += 1
    return heat, reached


def rows_of(heat, repo_files, ages) -> list[dict]:
    rows = []
    for f in sorted(repo_files):
        h = heat.get(f)
        rows.append({
            "file": f, "class": "historical" if is_historical(f) else "living",
            "whole": h["whole"] if h else 0, "ranged": h["ranged"] if h else 0,
            "grep": h["grep"] if h else 0, "shell": h["shell"] if h else 0, "sessions": len(h["sessions"]) if h else 0,
            "roles": dict(h["roles"]) if h else {}, "age": ages[f],
            "lines": {str(k): v for k, v in sorted(h["lines"].items())} if h else {},
        })
    rows.sort(key=lambda r: -score(r))
    return rows


def score(r: dict) -> int:
    return r["whole"] * 3 + r["ranged"] * 2 + r["shell"] * 2 + r["grep"]


def combine(views: dict[str, list[dict]]) -> list[dict]:
    """Sum the per-source rows; keep each source's numbers alongside (combined, not merged)."""
    by: dict[str, dict] = {}
    for src, rows in views.items():
        for r in rows:
            c = by.setdefault(r["file"], {"file": r["file"], "class": r["class"], "age": r["age"],
                                         "whole": 0, "ranged": 0, "grep": 0, "shell": 0, "sessions": 0,
                                         "roles": {}, "lines": {}, "by_source": {}})
            for k in ("whole", "ranged", "grep", "shell", "sessions"):
                c[k] += r[k]
            c["by_source"][src] = score(r)
            for ln, (rd, gp) in r["lines"].items():
                cur = c["lines"].setdefault(ln, [0, 0, {}])
                cur[0] += rd
                cur[1] += gp
                if rd or gp:
                    cur[2][src] = cur[2].get(src, 0) + rd + gp
    rows = list(by.values())
    rows.sort(key=lambda r: -score(r))
    return rows


def context_sweep(sessions: list[Session]) -> list[dict]:
    """context-repos.md §Measurement: per ride, advertised? mounted? which calls touched a repo."""
    out = []
    for s in sessions:
        if s.role != "worker":
            continue
        pre_bundle = s.ts[:8] < BUNDLE_SINCE
        advertised, touches = False, []
        for kind, *ev in s.events():
            if kind == "result":
                continue
            name, inp = ev
            if name in WRITE_TOOLS:
                continue  # a report that MENTIONS a context path is not a read of it
            blob = json.dumps(inp) if isinstance(inp, dict) else str(inp)
            for m in CTX_REF.finditer(blob):
                if m.group(0).startswith("/work/context-repos"):
                    repo = m.group(1) or "(root)"
                elif pre_bundle:
                    repo = m.group(2)
                else:
                    continue  # post-#1386 /work/context/* is the bundle, never a repo
                touches.append({"tool": name, "repo": repo, "call": blob[:300]})
                break
        rdir = os.path.dirname(s.files[0])
        while rdir and not SESSION_DIR.match(os.path.basename(rdir)):
            rdir = os.path.dirname(rdir)
        log = os.path.join(rdir, "run.log")
        logtext = open(log, errors="ignore").read() if os.path.exists(log) else ""
        # advertised = the env card's context-repos line is in the ride's opening prompt (a spec
        # that merely QUOTES the card, edited mid-ride, is not an advertisement)
        advertised = "Context repos:" in s.opening()
        mounted = "context clone failed" not in logtext
        if not advertised:
            continue  # no card line = no repos offered (pilot is circles-only; see agent-session.sh)
        out.append({
            "ride": s.sid, "ts": s.ts, "mounted": mounted,
            "touched_repos": sorted({t["repo"] for t in touches}),
            "n_calls": len(touches), "calls": touches,
            "verdict": "untouched" if not touches else "touched (judge a/b against the issue)",
        })
    return out


def fetch(dest: str, since: str) -> None:
    """Download the cluster slice: every session dir whose ts >= since, transcripts + manifests."""
    day = datetime.date(int(since[:4]), int(since[4:6]), int(since[6:8]))
    inc = []
    while day <= datetime.date.today():
        d = day.strftime("%Y%m%d")
        inc += ["--include", f"*-{d}T*/*.jsonl", "--include", f"*-{d}T*/manifest.json",
                "--include", f"*-{d}T*/run.log", "--include", f"*-{d}T*/sessions.db*"]
        day += datetime.timedelta(days=1)
    os.makedirs(dest, exist_ok=True)
    cmd = ["bash", os.path.join(REPO, "scripts/garage-s3.sh"), "s3", "sync", "--quiet",
           "s3://agent-transcripts/", dest, "--exclude", "*", *inc]
    rc = subprocess.run(cmd).returncode
    if rc:
        sys.exit(rc)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cluster", default=os.environ.get("DOC_HEAT_CLUSTER"))
    ap.add_argument("--since", default=os.environ.get("DOC_HEAT_SINCE"))
    ap.add_argument("--fetch", metavar="DIR")
    a = ap.parse_args()
    if a.fetch:
        if not a.since:
            ap.error("--fetch needs --since YYYYMMDD (the bucket is ~15 GB)")
        fetch(a.fetch, a.since)
        a.cluster = a.cluster or a.fetch

    repo_files = set(
        subprocess.run(["git", "ls-files", "*.md"], cwd=REPO, capture_output=True, text=True)
        .stdout.split()
    )
    ages = {}
    for f in repo_files:
        r = subprocess.run(["git", "log", "-1", "--format=%as", "--", f], cwd=REPO, capture_output=True, text=True)
        ages[f] = r.stdout.strip() or "?"

    srcs = {"jail": jail_sessions(a.since)}
    if a.cluster:
        srcs["cluster"] = cluster_sessions(a.cluster, a.since)
    scans = {k: scan(v, repo_files) for k, v in srcs.items()}
    views = {k: rows_of(h, repo_files, ages) for k, (h, _) in scans.items()}
    data = {"since": a.since, "sources": {k: {"sessions": len(srcs[k]), "reached": dict(scans[k][1]),
                                              "files": v} for k, v in views.items()}}
    if a.cluster:
        data["sources"]["cluster"]["roles"] = dict(collections.Counter(s.role for s in srcs["cluster"]))
        data["combined"] = combine(views)
        data["context_repos"] = context_sweep(srcs["cluster"])

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "data.json"), "w") as fh:
        json.dump(data, fh, indent=1)
    render(data)
    for k, v in views.items():
        print(f"doc-heat[{k}]: {len(srcs[k])} sessions ({sum(scans[k][1].values())} touched any .md) -> "
              f"{sum(1 for r in v if r['sessions'])}/{len(v)} files touched")
    if a.cluster:
        cr = data["context_repos"]
        print(f"context-repos sweep: {len(cr)} rides, {sum(1 for r in cr if r['n_calls'])} touched a context repo")
    print(f"report: {os.path.join(OUT, 'report.html')}")


# sequential blue ramp (dataviz reference palette; near-zero recedes toward the surface)
LIGHT_RAMP = ["#cde2fb", "#9ec5f4", "#6da7ec", "#2a78d6", "#184f95"]
DARK_RAMP = ["#184f95", "#256abf", "#3987e5", "#6da7ec", "#9ec5f4"]


def bucket(n: int) -> int:
    return 0 if n <= 0 else min(4, (1 if n == 1 else 2 if n <= 3 else 3 if n <= 9 else 4))


def render(data: dict) -> None:
    srcs = data["sources"]
    combined = data.get("combined")
    names = list(srcs) + (["combined"] if combined else [])
    css_ramp = "".join(
        f".b{i}{{background:{LIGHT_RAMP[i]}}}" for i in range(5)
    ) + "@media (prefers-color-scheme: dark){:root:where(:not([data-theme=light])) " + \
        " ".join(f".b{i}{{background:{DARK_RAMP[i]}}}" for i in range(5)) + "}" + \
        ":root[data-theme=dark] " + " ".join(f".b{i}{{background:{DARK_RAMP[i]}}}" for i in range(5))

    def view(name: str, rows: list[dict]) -> str:
        hot = [r for r in rows if r["sessions"]]
        cold_living = [r for r in rows if not r["sessions"] and r["class"] == "living"]
        multi = name == "combined"
        extra_h = "".join(f"<th>{s} score</th>" for s in srcs) if multi else (
            "<th>by role (sessions)</th>" if name == "cluster" else "")
        trs = []
        for r in hot:
            cls = "hist" if r["class"] == "historical" else ""
            if multi:
                extra = "".join(f"<td>{r['by_source'].get(s, 0)}</td>" for s in srcs)
            elif name == "cluster":
                extra = "<td>" + html.escape(", ".join(f"{k} {v}" for k, v in
                                                       sorted(r["roles"].items(), key=lambda x: -x[1]))) + "</td>"
            else:
                extra = ""
            trs.append(
                f"<tr class='{cls}'><td><a href='#f-{html.escape(r['file'])}'>{html.escape(r['file'])}</a></td>"
                f"<td>{r['class']}</td><td>{r['whole']}</td><td>{r['ranged']}</td>"
                f"<td>{r['grep']}</td><td>{r['shell']}</td><td>{r['sessions']}</td>{extra}<td>{r['age']}</td></tr>"
            )
        cold = "\n".join(f"<tr><td>{html.escape(r['file'])}</td><td>{r['age']}</td></tr>" for r in cold_living)
        sess = sum(srcs[s]["sessions"] for s in srcs) if multi else srcs[name]["sessions"]
        return f"""<section id="v-{name}"><h2>{name} — files by heat ({len(hot)} touched / {len(rows)} total · {sess} sessions)</h2>
<div style="overflow-x:auto"><table><tr><th>file</th><th>class</th><th>whole reads</th><th>ranged reads</th><th>grep hits</th><th>shell reads</th><th>sessions</th>{extra_h}<th>last commit</th></tr>
{''.join(trs)}</table></div>
<h3>Cold living docs in this view ({len(cold_living)}) — candidates to judge, not a delete list</h3>
<div style="overflow-x:auto"><table><tr><th>file</th><th>last commit</th></tr>{cold}</table></div></section>"""

    def gutters(rows: list[dict]) -> str:
        out = []
        for r in rows:
            if not r["sessions"] or not r["lines"]:
                continue
            path = os.path.join(REPO, r["file"])
            if not os.path.isfile(path):
                continue
            body = []
            for i, text in enumerate(open(path, errors="ignore").read().splitlines(), 1):
                cell = r["lines"].get(str(i), [0, 0])
                rd, gp = cell[0], cell[1]
                b = bucket(rd + gp)
                split = " · ".join(f"{k} {v}" for k, v in cell[2].items()) if len(cell) > 2 else ""
                tip = f" title='reads {rd} · grep {gp}{(' — ' + split) if split else ''}'" if b else ""
                body.append(
                    f"<div class='ln'><span class='no b{b}'{tip}>{i}</span>"
                    f"<span class='tx'>{html.escape(text) or ' '}</span></div>"
                )
            out.append(
                f"<details id='f-{html.escape(r['file'])}'><summary>{html.escape(r['file'])} "
                f"<span class='m'>(whole {r['whole']} · ranged {r['ranged']} · grep {r['grep']})</span>"
                f"</summary><div class='code'>{''.join(body)}</div></details>"
            )
        return "\n".join(out)

    def sweep() -> str:
        cr = data.get("context_repos")
        if cr is None:
            return ""
        trs = "".join(
            f"<tr><td>{html.escape(r['ride'])}</td><td>{'yes' if r['mounted'] else 'NO'}</td>"
            f"<td>{html.escape(', '.join(r['touched_repos']) or '—')}</td><td>{r['n_calls']}</td>"
            f"<td>{html.escape(r['verdict'])}</td></tr>" for r in cr)
        return (f"<h2>Context-repos sweep ({len(cr)} worker rides with context repos advertised)</h2>"
                "<p class='m'>(a) load-bearing vs (b) redundant needs the issue text — judged in "
                "docs/spikes/context-repos.md, not here. Call detail: data.json → context_repos.</p>"
                "<div style='overflow-x:auto'><table><tr><th>ride</th><th>mounted</th><th>repos touched</th>"
                f"<th>calls</th><th>verdict</th></tr>{trs}</table></div>")

    gutter_rows = combined if combined else srcs["jail"]["files"]
    tabs = "".join(f"<a href='#v-{n}'>{n}</a> " for n in names)
    sections = "".join(view(n, srcs[n]["files"]) for n in srcs) + (view("combined", combined) if combined else "")
    srcline = " · ".join(f"{k} ({v['sessions']} sessions)" for k, v in srcs.items())
    window = f" · window since {data['since']}" if data.get("since") else ""
    page = f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>doc-heat</title>
<style>
:root{{color-scheme:light;--s1:#fcfcfb;--pp:#f9f9f7;--ink:#0b0b0b;--ink2:#52514e;--mut:#898781;--grid:#e1e0d9;--bord:rgba(11,11,11,.10)}}
@media (prefers-color-scheme:dark){{:root:where(:not([data-theme=light])){{color-scheme:dark;--s1:#1a1a19;--pp:#0d0d0d;--ink:#fff;--ink2:#c3c2b7;--grid:#2c2c2a;--bord:rgba(255,255,255,.10)}}}}
:root[data-theme=dark]{{color-scheme:dark;--s1:#1a1a19;--pp:#0d0d0d;--ink:#fff;--ink2:#c3c2b7;--grid:#2c2c2a;--bord:rgba(255,255,255,.10)}}
body{{margin:0;padding:24px 16px;background:var(--pp);color:var(--ink);font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}}
h1{{font-size:20px}} h2{{font-size:16px;margin-top:28px}} h3{{font-size:14px}}
.banner{{background:var(--s1);border:1px solid var(--bord);border-radius:6px;padding:10px 14px;color:var(--ink2);max-width:72em}}
table{{border-collapse:collapse;background:var(--s1);font-variant-numeric:tabular-nums}}
th,td{{padding:4px 10px;border-bottom:1px solid var(--grid);text-align:left}}
th{{color:var(--mut);font-weight:600}} tr.hist td{{color:var(--mut)}}
.legend span{{display:inline-block;width:34px;height:12px;margin-right:2px;border:1px solid var(--bord)}}
.code{{background:var(--s1);border:1px solid var(--bord);border-radius:6px;padding:6px 0;overflow-x:auto;font:12px/1.45 ui-monospace,monospace}}
.ln{{display:flex;white-space:pre}} .no{{min-width:46px;text-align:right;padding:0 8px;color:var(--mut);user-select:none}}
.tx{{padding-left:10px}} details{{margin:8px 0}} summary{{cursor:pointer}} .m{{color:var(--mut)}}
a{{color:inherit}} nav a{{margin-right:12px}}
{css_ramp}
</style></head><body>
<h1>doc-heat — markdown read heat</h1>
<p class="banner"><b>Sources: {srcline}{window}</b> — each source has its own view; <i>combined</i> sums
them and keeps each source's score in its own column (viewable separately AND combined, not merged).
<b>Blind spots:</b> auto-injected context (CLAUDE.md, memory, skill bodies, cluster briefs/recipes/env
cards rendered into the prompt) never appears as a Read; the operator's own reading (GitHub/editor) is
invisible; /design sessions read owning docs in full, flattening their line signal. <b>Line heat is
approximate</b> — counts anchor to line numbers at read time and files drift. Deletion signal = heat ×
class × age — never heat alone; <i>historical</i> rows (muted) are expected cold by doctrine
(docs/spikes/doc-heat.md).</p>
<nav>views: {tabs}{"<a href='#sweep'>context-repos sweep</a>" if data.get("context_repos") is not None else ""}</nav>
<p class="legend">line heat: <span class="b0"></span><span class="b1"></span><span class="b2"></span><span class="b3"></span><span class="b4"></span> 0 · 1 · 2–3 · 4–9 · 10+</p>
{sections}
<div id="sweep">{sweep()}</div>
<h2>Line detail ({'combined — tooltips split by source' if combined else 'jail'})</h2>
{gutters(gutter_rows)}
</body></html>"""
    with open(os.path.join(OUT, "report.html"), "w") as fh:
        fh.write(page)


if __name__ == "__main__":
    sys.exit(main())
