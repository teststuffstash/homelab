#!/usr/bin/env python3
"""review-late-findings — FU-291's detector: does the reviewer find in round N what already
existed at round N-1's reviewed head?

For every bot CHANGES_REQUESTED verdict at round N>=2 on a PR (round = ordinal of the bot's
APPROVED/CHANGES_REQUESTED verdicts), each finding (a body paragraph/bullet or an inline
comment that cites a path) is reduced to (path, quoted snippets | cited line) and tested
against the two reviewed heads with local git only (`git show <oid>:<path>`):

  repeat         the snippet/path was already cited in review N-1 (an unfixed ask, not late)
  late           snippet present at head N-1 and that text is untouched by N-1..N; the
                 snippet is a phrase (>=20 chars with a space) or the cited line itself
  late-weak      the same, but the evidence is a bare identifier/short token or a spec
                 requirement id (E-NO_EVIDENCE-style keys with no case) — existence of a
                 name is not proof the defect existed
  late-touched   snippet present at head N-1, but the N-1..N diff edits a line carrying it
  new            snippet absent at head N-1, present at head N (the fix round introduced it),
                 or the cited line range at head N was written by the N-1..N diff
  indeterminate  no usable snippet, path/oid unreadable, or snippet absent at both heads

A finding with several snippets takes the most conservative class any snippet earns, by the
fixed rank new > late-touched > late > late-weak (CLASS_RANK) — never by snippet order.

Subcommands (data flow: GitHub GraphQL -> cache JSON -> local git -> results JSON):
  fetch    --repo O/R --since YYYY-MM-DD   phase 1: date-windowed PR search, verdict skeleton
                                           only; phase 2: bodies+inline comments for PRs with
                                           a bot CR at round>=2. List pages are re-fetched
                                           every run (candidates must see current verdicts);
                                           details are cached per PR, OPEN PRs re-fetched,
                                           --refresh re-fetches all (~1 point per page/batch)
  analyze  --repo O/R --git <clone>        offline from the cache; `git fetch origin <oids>`
                                           for missing reviewed heads unless --offline
  report   <results.json>...               per-repo counts, late rate, worst examples (md)

The cache defaults to $XDG_CACHE_HOME/review-late-findings (else ~/.cache/…): it holds review
bodies of private repos and must never land inside a (public) checkout.

Heuristic by construction: findings are free prose (agents/reviewer-session.sh STEP FINAL
asks for a one-paragraph summary; the bot's habit is `path:line` + a backticked quote). The
classifier errs toward `indeterminate`, never toward `late`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
from pathlib import Path

# Phase 1 (cheap): every PR in a created-date window with only its verdict skeleton.
LIST_QUERY = """
query($q:String!,$after:String){
  search(type:ISSUE, first:100, query:$q, after:$after){
    issueCount pageInfo{hasNextPage endCursor}
    nodes{... on PullRequest{
      number
      reviews(first:30, states:[APPROVED, CHANGES_REQUESTED]){
        pageInfo{hasNextPage} nodes{state author{login}}}
    }}
  }
  rateLimit{cost remaining}
}"""
# Phase 2 (detail): bodies + inline comments, only for PRs with a CR verdict at round >= 2.
DETAIL_FRAGMENT = """
  p%(n)d: pullRequest(number:%(n)d){
    number title state createdAt mergedAt url
    reviews(first:30, states:[APPROVED, CHANGES_REQUESTED]){pageInfo{hasNextPage} nodes{
      state submittedAt body author{login} commit{oid}
      comments(first:25){pageInfo{hasNextPage} nodes{path line originalLine body}}
    }}
  }"""

# Free-form reviews: a heading/lead-in after which nothing is a blocking finding.
NONBLOCK_RE = re.compile(
    r"^[ \t>#*_\-]*(?:checked,? no finding|checked and fine|checked[^.\n]{0,40}no finding|"
    r"[\w ,]*\(?non-?blocking\)?\s*[:*]|[\w ,]*\(?not blocking\)?\s*[:*]|context,? not blocking|"
    r"follow-?ups?\s*:|operator-lane|nits?\s*:|what i (?:checked|verified)|"
    r"verified[\w ]*[:*]|also checked|everything else checks out|why none of this blocks|"
    r"advisory[\w ,()-]*:|notes,? not findings|other context|i did not verify|evidence checks|"
    r"(?:digest items|precomputed findings)[\w ]*:|dropped precomputed|prior findings:|"
    r"what changed since|what would change my verdict|hygiene notes:|rows:|evidence:|terms:|"
    r"shape:|## (?:context|evidence|comments))",
    re.I | re.M)
BLOCK_HEAD_RE = re.compile(r"^[ \t#*_]*(?:blocking|findings:|requested adaptation)", re.I | re.M)
# Specs reviews (allure-behavior-snippets process): keyed findings in a Findings: section.
SPEC_KEY_RE = re.compile(r"^(?P<code>E-[A-Z_]+|R\d+)/(?P<page>[^#\s]+)#(?P<req>[A-Z0-9][A-Z0-9-]+)"
                         r"(?:/(?P<case>.+))?$", re.M)
TICK_RE = re.compile(r"`([^`\n]{2,400})`")
DQ_RE = re.compile(r"\"([^\"\n]{10,300})\"|“([^”\n]{10,300})”")
PATH_RE = re.compile(
    r"^(?P<path>(?:[\w.@+-]+/)*[\w.@+-]+\.[A-Za-z0-9]{1,8}|(?:[\w.@+-]+/)+[\w.@+-]+)"
    r"(?::(?P<l1>\d+)(?:[-–](?P<l2>\d+))?)?$")
# A path cited in plain prose (no backticks): dir/file.ext[:L[-M]]; absolute /work/<repo>/…
# cites point into ANOTHER checkout and are skipped.
BARE_PATH_RE = re.compile(r"(?<![\w/.`-])((?:[\w.@+-]+/)+[\w.@+-]+\.[A-Za-z0-9]{1,8})"
                          r"(?::(\d+)(?:[-–](\d+))?)?(?![\w/`])")
MIN_SNIP = 10
# Most conservative first: a finding any of whose snippets the fix wrote is not late.
CLASS_RANK = {"new": 0, "late-touched": 1, "late": 2, "late-weak": 3}
# The finding's own prose says it was raised before (an unfixed ask / a standing hold).
REPEAT_TEXT_RE = re.compile(
    r"unchanged (?:from|since) (?:my )?(?:the )?(?:earlier|previous|prior|last|round)|"
    r"same (?:read|defect|finding|hold|ask|item) as|(?:raised|flagged|named|asked) (?:last|in (?:the )?"
    r"(?:previous|prior|earlier|last) )?round|still (?:not|unfixed|open|unaddressed|missing)|"
    r"(?:previous|prior|earlier|last) round'?s? (?:finding|item|ask)|carried (?:over )?from (?:my )?"
    r"(?:earlier|previous|prior)|not yet (?:fixed|addressed)|remains? (?:unfixed|open|blocking)", re.I)
# The reviewer's own admission that an earlier round missed it — an independent cross-check.
ADMIT_RE = re.compile(r"should have (?:caught|flagged|seen|named|listed)|I missed|missed (?:it|this) "
                      r"in round|was already present|already (?:present|there) (?:at|in) round|"
                      r"existed (?:at|in) round|earlier rounds? missed", re.I)


def die(msg: str) -> None:
    print(f"review-late-findings: {msg}", file=sys.stderr)
    sys.exit(2)


# ── fetch ────────────────────────────────────────────────────────────────────
def gql(query: str, floor: int, **vars) -> dict:
    args = ["gh", "api", "graphql", "-f", f"query={query}"]
    for k, v in vars.items():
        if v is not None:
            args += ["-f", f"{k}={v}"]
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        die(f"graphql failed: {r.stderr.strip()}")
    data = json.loads(r.stdout)
    if data.get("errors"):
        die(f"graphql errors: {data['errors']}")
    rl = data["data"]["rateLimit"]
    print(f"  graphql cost {rl['cost']} remaining {rl['remaining']}", file=sys.stderr)
    if rl["remaining"] < floor:
        die(f"graphql remaining {rl['remaining']} < floor {floor}; stopping")
    return data


def windows(since: str, until: str, days: int):
    from datetime import date, timedelta
    d, end = date.fromisoformat(since), date.fromisoformat(until)
    while d <= end:
        e = min(d + timedelta(days=days - 1), end)
        yield d.isoformat(), e.isoformat()
        d = e + timedelta(days=1)


def cmd_fetch(a) -> None:
    from datetime import date
    out = Path(a.cache) / a.repo.replace("/", "__")
    out.mkdir(parents=True, exist_ok=True)
    bot = re.compile(a.bot)
    today = date.today().isoformat()
    until = a.until or today
    cands: set[int] = set()
    for w0, w1 in windows(a.since, until, a.window):
        # List pages are always re-fetched (~1 point each): candidates are chosen from this
        # skeleton, and a cached page freezes the verdicts of PRs that were OPEN when it was taken.
        # The copy on disk is a record of the last run, never read back.
        after, page = None, 0
        while True:
            f = out / f"list-{w0}_{w1}-{page:02d}.json"
            data = gql(LIST_QUERY, a.floor, after=after,
                       q=f"repo:{a.repo} is:pr created:{w0}..{w1}")
            f.write_text(json.dumps(data))
            s = data["data"]["search"]
            if page == 0 and s["issueCount"] > 1000:
                die(f"window {w0}..{w1} has {s['issueCount']} PRs (>1000 search cap): lower --window")
            for n in s["nodes"]:
                rv = (n or {}).get("reviews", {})
                if rv.get("pageInfo", {}).get("hasNextPage"):
                    warn(f"{a.repo}#{n['number']}: >30 verdicts, skeleton truncated")
                vs = [r for r in rv.get("nodes", [])
                      if r.get("author") and bot.search(r["author"]["login"])]
                if any(r["state"] == "CHANGES_REQUESTED" for r in vs[1:]):
                    cands.add(n["number"])
            if not s["pageInfo"]["hasNextPage"]:
                break
            after, page = s["pageInfo"]["endCursor"], page + 1
    cands_l = sorted(cands)
    print(f"{a.repo}: {len(cands_l)} PRs with a bot CR at round>=2", file=sys.stderr)

    def needs(n: int) -> bool:  # one file per PR; an OPEN PR can still gain verdicts
        f = out / f"pr-{n}.json"
        return a.refresh or not f.exists() or json.loads(f.read_text()).get("state") == "OPEN"

    todo = [n for n in cands_l if needs(n)]
    owner, name = a.repo.split("/")
    for i in range(0, len(todo), a.batch):
        chunk = todo[i:i + a.batch]
        q = ('query{repository(owner:"%s",name:"%s"){' % (owner, name)
             + "".join(DETAIL_FRAGMENT % {"n": n} for n in chunk) + "} rateLimit{cost remaining}}")
        for node in gql(q, a.floor)["data"]["repository"].values():
            if node:
                (out / f"pr-{node['number']}.json").write_text(json.dumps(node))
    print(f"{a.repo}: {len(todo)} PR details fetched, cached in {out}", file=sys.stderr)


def warn(msg: str) -> None:
    print(f"review-late-findings: warning: {msg}", file=sys.stderr)


def load_prs(cache: str, repo: str) -> list[dict]:
    d = Path(cache) / repo.replace("/", "__")
    prs = [json.loads(f.read_text()) for f in d.glob("pr-*.json")]
    if not prs:
        die(f"no cached PRs for {repo} under {d} (run fetch first)")
    for pr in prs:
        rv = pr["reviews"]
        if rv.get("pageInfo", {}).get("hasNextPage"):
            warn(f"{repo}#{pr['number']}: >30 verdicts cached, later rounds missing")
        for r in rv["nodes"]:
            if r["comments"].get("pageInfo", {}).get("hasNextPage"):
                warn(f"{repo}#{pr['number']}: a review has >25 inline comments, rest missing")
    return sorted(prs, key=lambda p: p["number"])


# ── git helpers ──────────────────────────────────────────────────────────────
class Git:
    def __init__(self, path: str, offline: bool):
        self.path, self.offline, self._blob = path, offline, {}

    def run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", self.path, *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace")

    def has(self, oid: str) -> bool:
        return self.run("cat-file", "-e", f"{oid}^{{commit}}").returncode == 0

    def ensure(self, oids: set[str]) -> set[str]:
        missing = sorted(o for o in oids if not self.has(o))
        if missing and not self.offline:
            for i in range(0, len(missing), 50):
                self.run("fetch", "-q", "--no-tags", "origin", *missing[i:i + 50])
            still = [o for o in missing if not self.has(o)]
            for o in still:  # one bad oid fails a batched fetch; retry singly
                self.run("fetch", "-q", "--no-tags", "origin", o)
            missing = [o for o in missing if not self.has(o)]
        return set(missing)

    def show(self, oid: str, path: str) -> str | None:
        k = (oid, path)
        if k not in self._blob:
            r = self.run("show", f"{oid}:{path}")
            self._blob[k] = r.stdout if r.returncode == 0 else None
        return self._blob[k]

    def tree(self, oid: str) -> set[str]:
        if ("tree", oid) not in self._blob:
            r = self.run("ls-tree", "-r", "--name-only", oid)
            self._blob[("tree", oid)] = set(r.stdout.splitlines())
        return self._blob[("tree", oid)]

    def grep_l(self, oid: str, needle: str) -> list[str]:
        r = self.run("grep", "-l", "-F", needle, oid, "--")
        return [ln.split(":", 1)[1] for ln in r.stdout.splitlines() if ":" in ln]

    def new_ranges(self, a: str, b: str, path: str) -> list[tuple[int, int]]:
        """New-side line ranges the a..b diff added/rewrote on path (hunk +start,count)."""
        r = self.run("diff", "-U0", a, b, "--", path)
        out = []
        for m in re.finditer(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", r.stdout, re.M):
            st, n = int(m[1]), int(m[2] if m[2] is not None else 1)
            if n:
                out.append((st, st + n - 1))
        return out

    def touched_lines(self, a: str, b: str, path: str) -> list[str]:
        """Old-side (removed) lines of the a..b diff on path — the text the fix edited."""
        r = self.run("diff", "-U0", a, b, "--", path)
        return [ln[1:] for ln in r.stdout.splitlines()
                if ln.startswith("-") and not ln.startswith("---")]


# ── finding extraction ───────────────────────────────────────────────────────
def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def snippet_pieces(span: str) -> list[str]:
    """A quote may elide with … or ...; keep each long-enough piece."""
    span = span.strip().strip('"').strip("'")
    return [p.strip() for p in re.split(r"…|\.\.\.", span) if len(p.strip()) >= MIN_SNIP]


def blocking_text(body: str) -> str:
    """Free-form body -> the blocking part: from an explicit BLOCKING/Findings heading when
    present (else the top), up to the first non-blocking heading after it."""
    body = body or ""
    m = BLOCK_HEAD_RE.search(body)
    start = m.end() if m else 0
    n = NONBLOCK_RE.search(body, start)
    return body[start: n.start()] if n else body[start:]


def split_units(text: str) -> list[str]:
    units, cur = [], []
    for ln in text.splitlines():
        if not ln.strip() or re.match(r"^\s*(?:[-*]|\d+[.)])\s", ln):
            if cur:
                units.append("\n".join(cur))
            cur = [ln] if ln.strip() else []
        else:
            cur.append(ln)
    if cur:
        units.append("\n".join(cur))
    return units


def parse_unit(text: str, default_path: str | None = None, default_line: int | None = None):
    paths, snips = [], []
    for span in TICK_RE.findall(text):
        m = PATH_RE.match(span.strip())
        if m and " " not in span and not span.startswith(("http", "--")):
            paths.append((m["path"], int(m["l1"]) if m["l1"] else None,
                          int(m["l2"]) if m["l2"] else None))
        else:
            snips += snippet_pieces(span)
    plain = re.sub(r"`[^`]*`", "", text)
    for g1, g2 in DQ_RE.findall(plain):
        snips += snippet_pieces(g1 or g2)
    for pth, l1, l2 in BARE_PATH_RE.findall(plain):
        if not any(p[0] == pth for p in paths):
            paths.append((pth, int(l1) if l1 else None, int(l2) if l2 else None))
    if default_path and not any(p[0] == default_path for p in paths):
        paths.insert(0, (default_path, default_line, None))
    return paths, snips


def spec_findings(body: str) -> list[dict]:
    """Specs-review Findings: section -> one finding per E-<CODE>/<page>#<REQ>/<case> key."""
    out, seen = [], set()
    for sec in re.finditer(r"^Findings:\s*$(.*?)(?=^(?:Rows|Evidence|Hygiene notes|Terms|Shape|"
                           r"What would change my verdict)\b|^## |\Z)", body, re.M | re.S):
        keys = list(SPEC_KEY_RE.finditer(sec.group(1)))
        for i, k in enumerate(keys):
            if k.group(0) in seen:
                continue
            seen.add(k.group(0))
            chunk = sec.group(1)[k.start(): keys[i + 1].start() if i + 1 < len(keys) else None]
            case = re.sub(r"\s*\([A-Z_]+\)$", "", (k["case"] or "").strip())
            snips = [case] if len(case) >= MIN_SNIP else [k["req"]]
            if ": " in case and len(case.split(": ", 1)[1]) >= MIN_SNIP:
                snips.append(case.split(": ", 1)[1])
            out.append({"src": "spec", "key": k.group(0), "text": norm(chunk)[:400],
                        "page": k["page"], "req": k["req"], "paths": [], "snips": snips})
    return out


def extract_findings(review: dict) -> list[dict]:
    body = (review["body"] or "").replace("\\`", "`")  # some bodies arrive with \` escapes
    if body.lstrip().startswith("## Specs review") or SPEC_KEY_RE.search(body):
        out = spec_findings(body)
    else:
        if body.lstrip().startswith("## Upstream"):  # dependency-bump verdict: the asks live
            m = re.search(r"^## Platform compatibility\s*$(.*?)(?=^## |\Z)", body, re.M | re.S)
            body = m.group(1) if m else ""        # in Platform compatibility, nowhere else
        out = []
        for u in split_units(blocking_text(body)):
            paths, snips = parse_unit(u)
            if paths:
                out.append({"src": "body", "text": norm(u)[:400], "paths": paths, "snips": snips})
    for c in review["comments"]["nodes"]:
        if not c.get("path"):
            continue
        # an outdated comment has line=None; originalLine counts lines at ANOTHER commit, so
        # it would point at the wrong text in head N — keep the path, drop the line
        line = c.get("line")
        paths, snips = parse_unit(c["body"] or "", c["path"], line)
        out.append({"src": "inline", "text": norm(c["body"] or "")[:400],
                    "paths": paths, "snips": snips})
    return out


def resolve_paths(f: dict, git: "Git", oids: list[str]) -> list[tuple]:
    """Cited paths -> repo paths readable at either head. A bare/relative cite (`glossary.md`)
    resolves by unique path-suffix match; a spec key's page by `*/specs/<page>.md` or, failing
    that, the files that mention its requirement id."""
    real = []
    for oid in oids:
        tree = git.tree(oid)
        if f.get("page"):
            hits = [t for t in tree if t.endswith(f"specs/{f['page']}.md")]
            hits = hits or git.grep_l(oid, f["req"])
            real += [(h, None, None) for h in hits]
        for path, l1, l2 in f["paths"]:
            if path in tree:
                real.append((path, l1, l2))
                continue
            rel = path.removeprefix("./").lstrip("/")  # never strip the dot of `.github`
            hits = [t for t in tree if t == rel or t.endswith("/" + rel)]
            if len(hits) == 1:
                real.append((hits[0], l1, l2))
    seen, out = set(), []
    for r in real:
        if r[0] not in seen:
            seen.add(r[0])
            out.append(r)
    return out


def classify(f: dict, prev: dict, cur: dict, git: "Git", earlier: list[dict]) -> dict:
    """earlier = every prior verdict in the lane (repeat = asked before, at any round)."""
    p_oid, c_oid = prev["commit"]["oid"], cur["commit"]["oid"]
    prev_body = norm(" ".join((r["body"] or "") + " " +
                              " ".join(c["body"] or "" for c in r["comments"]["nodes"])
                              for r in earlier))
    if f.get("key"):  # specs review: an exact key, or its case text, named by review N-1
        tail = f["key"].split("/", 1)[1]  # page#REQ[/case] without the E-CODE
        if f["key"].startswith("E-HYGIENE_REPEAT/") or norm(tail) in prev_body:
            return {"cls": "repeat", "snip": f["key"]}
    if not f.get("key") and REPEAT_TEXT_RE.search(f["text"]):
        return {"cls": "repeat", "snip": "(prose: raised before)"}
    real = resolve_paths(f, git, [c_oid, p_oid])
    if not real:
        return {"cls": "indeterminate", "why": "no cited path readable at either head"}
    tests = []  # (path, snippet, method)
    for path, l1, l2 in real:
        for s in f["snips"]:
            tests.append((path, s, "req" if s == f.get("req") else "quote"))
        if not f["snips"] and l1:
            blob = git.show(c_oid, path)
            if blob:
                for ln in blob.splitlines()[l1 - 1:(l2 or l1)][:5]:
                    if len(ln.strip()) >= MIN_SNIP:
                        tests.append((path, ln.strip(), "line"))
    # A cited line range at head N that the N-1..N fix wrote is fix-introduced, whatever the quote.
    for path, l1, l2 in real:
        if l1 and any(a <= (l2 or l1) and l1 <= b for a, b in git.new_ranges(p_oid, c_oid, path)):
            return {"cls": "new", "path": path, "snip": f"{path}:{l1}" + (f"-{l2}" if l2 else ""),
                    "how": "range"}
    if not tests:
        return {"cls": "indeterminate", "why": "no quote and no usable cited line"}
    for path, s, how in tests:
        if how == "quote" and not f.get("key") and norm(s) in prev_body:
            return {"cls": "repeat", "path": path, "snip": s}
    if not f["snips"] and all(f"{p[0]}:{p[1]}" in prev_body for p in real if p[1]):
        return {"cls": "repeat", "path": real[0][0], "snip": "(same path:line)"}
    cands = []
    for path, s, how in tests:
        pb, cb = git.show(p_oid, path), git.show(c_oid, path)
        in_p = pb is not None and s in pb
        in_c = cb is not None and s in cb
        if in_p:
            touched = any(s in t or (len(t.strip()) >= MIN_SNIP and t.strip() in s)
                          for t in git.touched_lines(p_oid, c_oid, path))
            weak = how == "req" or (how == "quote" and (len(s) < 20 or " " not in s))
            cls = "late-touched" if touched else ("late-weak" if weak else "late")
            r = {"cls": cls, "path": path, "snip": s, "how": how}
            r["file_touched"] = bool(git.new_ranges(p_oid, c_oid, path))
            cands.append(r)
        elif in_c:
            cands.append({"cls": "new", "path": path, "snip": s, "how": how})
    if cands:
        return min(cands, key=lambda r: CLASS_RANK[r["cls"]])  # stable: first of the best rank
    return {"cls": "indeterminate", "why": "snippet absent at both heads (paraphrase?)"}


# ── analyze ──────────────────────────────────────────────────────────────────
def lane(r: dict) -> str:
    """The bot posts two independent verdict streams under one login: the specs review
    (homelab-specs-reviewer, `## Specs review`, keyed findings) and the code review
    (homelab-reviewer). Rounds count per lane."""
    login = (r.get("author") or {}).get("login", "")
    specs = "specs" in login or (r["body"] or "").lstrip().startswith("## Specs review")
    return "specs" if specs else "code"


def verdicts(pr: dict, bot: re.Pattern) -> list[dict]:
    rs = [r for r in pr["reviews"]["nodes"]
          if r["state"] in ("APPROVED", "CHANGES_REQUESTED") and r.get("commit")
          and r.get("author") and bot.search(r["author"]["login"])]
    return sorted(rs, key=lambda r: r["submittedAt"])


def cmd_analyze(a) -> None:
    bot = re.compile(a.bot)
    prs = load_prs(a.cache, a.repo)
    git = Git(a.git, a.offline)
    need = {r["commit"]["oid"] for pr in prs for r in verdicts(pr, bot)}
    missing = git.ensure(need)
    rounds = []
    for pr in prs:
        for ln in ("code", "specs"):
            vs = [r for r in verdicts(pr, bot) if lane(r) == ln]
            for i in range(1, len(vs)):
                cur, prev = vs[i], vs[i - 1]
                if cur["state"] != "CHANGES_REQUESTED":
                    continue
                nxt = vs[i + 1]["submittedAt"] if i + 1 < len(vs) else None
                rec = {"pr": pr["number"], "url": pr["url"], "title": pr["title"], "lane": ln,
                       "round": i + 1, "prev_head": prev["commit"]["oid"],
                       "head": cur["commit"]["oid"], "prev_at": prev["submittedAt"],
                       "at": cur["submittedAt"], "next_at": nxt,
                       "same_head": prev["commit"]["oid"] == cur["commit"]["oid"],
                       "admits": bool(ADMIT_RE.search(cur["body"] or "")), "findings": []}
                if {rec["prev_head"], rec["head"]} & missing:
                    rec["skip"] = "reviewed head not fetchable"
                else:
                    for f in extract_findings(cur):
                        f.update(classify(f, prev, cur, git, vs[:i]))
                        f["paths"] = [list(p) for p in f["paths"]]
                        rec["findings"].append(f)
                rounds.append(rec)
    total_v = sum(len(verdicts(pr, bot)) for pr in prs)
    res = {"repo": a.repo, "prs": len(prs), "verdicts": total_v,
           "missing_oids": sorted(missing), "rounds": rounds}
    Path(a.out).write_text(json.dumps(res, indent=1))
    print(f"{a.repo}: {len(prs)} PRs, {total_v} bot verdicts, {len(rounds)} CR rounds N>=2, "
          f"{len(missing)} unfetchable heads -> {a.out}", file=sys.stderr)


# ── report ───────────────────────────────────────────────────────────────────
def hours(a: str, b: str) -> float:
    from datetime import datetime
    f = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
    return (f(b) - f(a)).total_seconds() / 3600


def cmd_report(a) -> None:
    CLS = ["late", "late-weak", "late-touched", "new", "repeat", "indeterminate"]
    hdr = ("| repo · lane | PRs | CR rounds N≥2 | findings | " + " | ".join(CLS) +
           " | late rate strict–loose | rounds w/ late (incl. weak) | avoidable rounds (+w/ indet.) | median fix-round h |")
    lines = [hdr, "|" + "---|" * hdr.count(" | ") + "---|"]
    worst, tot = [], {k: 0 for k in CLS + ["rounds", "w_late", "avoid", "avoid_ind", "admits", "admits_hit", "late_ft"]}
    gaps = []
    for p in a.results:
        r = json.loads(Path(p).read_text())
        for ln in ("code", "specs"):
            allr = [x for x in r["rounds"] if x["lane"] == ln]
            rounds = [x for x in allr if "skip" not in x]
            if not allr:
                continue
            fs = [f for x in rounds for f in x["findings"]]
            c = {k: sum(f["cls"] == k for f in fs) for k in CLS}
            decided = c["late"] + c["late-weak"] + c["late-touched"] + c["new"]
            rate = (f"{c['late'] / decided * 100:.0f}–{(c['late'] + c['late-weak']) / decided * 100:.0f}%"
                    f" (/{decided})" if decided else "–")
            w_late = [x for x in rounds if any(f["cls"] == "late" for f in x["findings"])]
            w_any = [x for x in rounds if any(f["cls"] in ("late", "late-weak") for f in x["findings"])]
            # avoidable: EVERY finding of the round was already visible at N-1's head (late /
            # late-weak / late-touched) — no new defect, no repeat, nothing unclassified; the
            # round would not exist. Rounds that qualify only by ignoring indeterminate findings
            # are counted apart (avoid_ind), never folded in.
            vis = ("late", "late-weak", "late-touched")
            avoid = [x for x in w_late if all(f["cls"] in vis for f in x["findings"])]
            avoid_ind = [x for x in w_late if x not in avoid and
                         all(f["cls"] in vis + ("indeterminate",) for f in x["findings"])]
            gaps += [hours(x["at"], x["next_at"]) for x in rounds if x.get("next_at")]
            cost = [hours(x["at"], x["next_at"]) for x in avoid if x.get("next_at")]
            med = f"{statistics.median(cost):.1f} (n={len(cost)})" if cost else "–"
            lines.append(f"| {r['repo'].split('/')[-1]} · {ln} | {len({x['pr'] for x in allr})} | "
                         f"{len(allr)}{f' ({len(allr) - len(rounds)} skipped)' if len(allr) != len(rounds) else ''}"
                         f" | {len(fs)} | " + " | ".join(str(c[k]) for k in CLS)
                         + f" | {rate} | {len(w_late)} ({len(w_any)}) | {len(avoid)} (+{len(avoid_ind)}) | {med} |")
            adm = [x for x in rounds if x.get("admits")]
            tot["admits"] += len(adm)
            tot["admits_hit"] += sum(1 for x in adm if x in w_any)
            tot["late_ft"] += sum(f["cls"] == "late" and f.get("file_touched") for f in fs)
            for k in CLS:
                tot[k] += c[k]
            tot["rounds"] += len(rounds); tot["w_late"] += len(w_late); tot["avoid"] += len(avoid)
            tot["avoid_ind"] += len(avoid_ind)
            for x in w_late:
                n = sum(f["cls"] == "late" and f.get("how") != "req" for f in x["findings"])
                worst.append((n, x["round"], r["repo"].split("/")[-1], x))
    d = tot["late"] + tot["late-weak"] + tot["late-touched"] + tot["new"]
    gs = sorted(gaps)
    fr = (f"median {statistics.median(gs):.2f} h, p75 {gs[int(len(gs) * .75)]:.1f} h (n={len(gs)})"
          if gs else "–")
    lines += ["", f"**Total:** {tot['rounds']} CR rounds N≥2; {tot['late']} late / {d} decided "
              f"findings ({(tot['late'] / d * 100 if d else 0):.0f}%; +{tot['late-weak']} weak); {tot['w_late']} rounds carry "
              f"≥1 late finding, {tot['avoid']} are wholly avoidable (+{tot['avoid_ind']} more if their "
              f"indeterminate findings were late too). Fix-round cost (bot CR at N → the lane's next "
              f"bot verdict = worker ride + CI + reviewer ride), all CR rounds N≥2: {fr}. Cross-check: the reviewer itself "
              f"admits an earlier-round miss in {tot['admits']} rounds; the detector flags "
              f"{tot['admits_hit']} of them (late or late-weak). Of the strict late findings, "
              f"{tot['late_ft']} sit in a file the fix round edited elsewhere — the fix-induced-"
              f"staleness share (text unchanged, made wrong by the fix) hides in there."]
    worst.sort(key=lambda t: (-t[0], -t[1]))
    lines += ["", "## Worst examples (most quote/line-proven late findings in one round)", ""]
    for n, rnd, repo, x in [w for w in worst if w[0]][: a.top]:
        lines.append(f"- **{repo}#{x['pr']}** {x['lane']} round {rnd} ({n} late; head N-1 "
                     f"`{x['prev_head'][:9]}` → N `{x['head'][:9]}`) — {x['title'][:80]}")
        for f in [f for f in x["findings"] if f["cls"] == "late" and f.get("how") != "req"][:3]:
            lines.append(f"  - `{f['path']}` ({f.get('how')}): `{f['snip'][:100]}`")
    print("\n".join(lines))


def default_cache() -> str:
    """Outside any checkout: private-repo review bodies must never sit in a public tree."""
    if os.environ.get("RLF_CACHE"):
        return os.environ["RLF_CACHE"]
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "review-late-findings")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--repo", required=True)
    f.add_argument("--since", required=True)
    f.add_argument("--cache", default=default_cache())
    f.add_argument("--refresh", action="store_true", help="re-fetch every cached page")
    f.add_argument("--until", help="default: today")
    f.add_argument("--window", type=int, default=10, help="days per search window (<1000 PRs each)")
    f.add_argument("--batch", type=int, default=8, help="PRs per detail query")
    f.add_argument("--bot", default=r"reviewer", help="regex on the reviewer's login")
    f.add_argument("--floor", type=int, default=2000, help="stop below this GraphQL remaining")
    n = sub.add_parser("analyze")
    n.add_argument("--repo", required=True)
    n.add_argument("--git", required=True, help="local clone whose origin is the GitHub repo")
    n.add_argument("--cache", default=default_cache())
    n.add_argument("--bot", default=r"reviewer", help="regex on the reviewer's login")
    n.add_argument("--offline", action="store_true")
    n.add_argument("--out", required=True)
    r = sub.add_parser("report")
    r.add_argument("results", nargs="+")
    r.add_argument("--top", type=int, default=10)
    a = ap.parse_args()
    {"fetch": cmd_fetch, "analyze": cmd_analyze, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    main()
