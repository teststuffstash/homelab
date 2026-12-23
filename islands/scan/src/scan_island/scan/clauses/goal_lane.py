"""The goal lane's entry (specs/scan-decision.md §SCAN-CLAUSE-GOAL): the Goal issue's own units.

    python -m scan_island.scan.clauses.goal_lane <owner/repo>

An `agent/queued` Goal (class `goal`) gets `unit goal-decompose|<repo>|issue-<n> <Base>`, or a refusal report line
and no unit. An open Goal that is not queued gets, per Goal in number order, one `unit goal-checkpoint|<repo>|issue-<g>
<Base>` line when any trigger wakes its checkpoint — (a) findings, (b) the child set complete pre-launch (the hold of
`scan_island.checkpoint_b`, reused), (c) undispositioned members, (e) a theme complete — and, apart from the unit, one
`report goal-checkpoint-due …` line naming every reason that holds. A reason held by a marker is a `report` line of its own.
A Goal that carries `goal/validated`, `goal/reverted` or `goal/abandoned` is ruled: it gets no checkpoint and is not decomposed, and
the entry reads neither its tree of 300 issues nor its comments. For `goal/validated` it reads the Goal's issue (`Verdict-authority:`, title), its events
and its whole tree live, and prints `report goal-validated <owner/repo>#<g> bucket=<b>` (nothing open below it but its own empty bucket),
`report goal-validated-open <owner/repo>#<g> <ref>,…` (something is open), or `report goal-verdict-refused <owner/repo>#<g> authority|bot|unreadable`;
a failed read of the tree is one warning and no line. A Goal whose `Base:` is a `goal/**` branch and that carries none of `goal/post-launch`, `goal/validated`, `goal/reverted` and
`goal/abandoned` also gets one `report goal-assembly-complete <owner/repo>#<g> pr=<m>` line when a merged pull request of that branch
carries the line `Assembly-for: #<g>` (and then (b) is no reason), or `report goal-assembly-no-trailer …` for a merged one without it;
a Goal whose merged list cannot be read (one warning) has no reason (b).
A read that fails is one `warning:` line on standard error and that trigger (or that Goal) is held this pass; a read the
entry cannot continue without prints `UNREADABLE: …` and exits 4 at the end. Writes nothing to GitHub.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass, field

from ... import gh
from ...checkpoint_b import decide as decide_b
from ...item_facts import Refusal, parse_body
from ...strict import Nullable, lacking
from ..snapshot import ISSUE_FIELDS, ISSUE_LIMIT, ISSUE_SHAPE, Unreadable, _list, label_names

NAME = "goal-lane"

TREE_FIELDS = "number,title,state,closedAt,parent,labels"
TREE_LIMIT = 300
TREE_SHAPE = [{"number": int, "title": str, "state": str, "parent": Nullable({"number": int, "url": str}), "labels": [{"name": str}]}]
COMMENTS_SHAPE = [{"body": str}]
EVENTS_SHAPE = [{"event": str}]
LIFECYCLE = frozenset(f"agent/{s}" for s in ("queued", "in-progress", "review", "blocked", "arbitrate", "error", "done", "linked"))
FINDINGS_MARK = "<!-- goal-findings v1 -->"
DISPOSITIONS_MARK = "<!-- epic-dispositions v1 -->"
ROW = re.compile(r"^#(?P<member>(?:[a-z][a-z0-9-]*#)?[0-9]+)[ \t]+(?P<disposition>[a-z]+)[ \t]+\S+[ \t]+by=(?P<by>[a-z]+)[ \t]*$")
C_MARKER = re.compile(r"state-fp:goal-checkpoint-c:([0-9a-f]{6,64})")
THEME = re.compile(r"^theme:", re.I)
BUCKET = "post-launch:"
VERDICTS = frozenset(f"goal/{x}" for x in ("post-launch", "validated", "reverted", "abandoned"))
RULED = frozenset(f"goal/{x}" for x in ("validated", "reverted", "abandoned"))  # a person's verdict: the Goal starts no session
VALIDATED = "goal/validated"
ISSUE_SHAPE_G = {"title": str, "body": Nullable(str)}
SUB_SHAPE = [
    {
        "number": int,
        "title": str,
        "state": str,
        "repository_url": str,
        "user": {"type": str},
        "sub_issues_summary": {"total": int, "completed": int},
    }
]
MERGED_FIELDS = "number,body,mergedAt"
MERGED_SHAPE = [{"number": int, "body": Nullable(str), "mergedAt": str}]


class Held(Exception):
    """A read the entry cannot go on without for this item: the line is the warning."""


def warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def threshold() -> int:
    raw = os.environ.get("GOAL_CHECKPOINT_N", "")
    return int(raw) if raw.isdigit() else 5


def _read_json(*args: str) -> tuple[object | None, str]:
    """(the parsed answer, why not): one of the two is None."""
    result = gh.run(*args)
    if result.returncode:
        return None, "failed: " + (result.stderr[-200:].replace("\n", " ").strip() or "no stderr")
    try:
        return json.loads(result.stdout), ""
    except ValueError:
        return None, "answered no parseable JSON"


def _paged(slug: str, path: str, shape: object) -> tuple[list | None, str]:
    """Every page of a REST list read, flattened (`--paginate --slurp`)."""
    pages, why = _read_json("api", "--paginate", "--slurp", path)
    if pages is None:
        return None, why
    flat = [x for page in pages for x in page] if isinstance(pages, list) and all(isinstance(p, list) for p in pages) else pages
    missing = lacking(flat, shape)
    return (None, f"answered {missing}") if missing else (flat, "")


# ── the Goal's tree ──────────────────────────────────────────────────────────────────────────────────


@dataclass
class Tree:
    slug: str
    issues: dict[int, dict]
    children: dict[int, list[int]] = field(default_factory=dict)

    @classmethod
    def read(cls, slug: str) -> Tree:
        data, why = _read_json("issue", "list", "--repo", slug, "--state", "all", "--limit", str(TREE_LIMIT), "--json", TREE_FIELDS)
        if data is None:
            raise Held(f"the tree read {why}")
        missing = lacking(data, TREE_SHAPE)
        if missing:
            raise Held(f"the tree read answered {missing}")
        tree = cls(slug, {e["number"]: e for e in data})  # type: ignore[union-attr]
        for e in tree.issues.values():
            parent = e["parent"]
            if parent is not None and parent["url"].rstrip("/").split("/")[-4:-2] == slug.split("/"):  # a parent of another repository is not read
                tree.children.setdefault(parent["number"], []).append(e["number"])
        return tree

    def descendants(self, root: int, skip: frozenset[int] = frozenset()) -> list[int]:
        """Every descendant of `root`, breadth first, each once; a member in `skip` is left out with its subtree."""
        seen: dict[int, None] = {}
        queue = [root]
        while queue:
            for child in sorted(self.children.get(queue.pop(0), [])):
                if child not in seen and child not in skip:
                    seen[child] = None
                    queue.append(child)
        return list(seen)

    def is_open(self, n: int) -> bool:
        return self.issues[n]["state"] == "OPEN"

    def is_bucket(self, n: int) -> bool:
        return self.issues[n]["title"].startswith(BUCKET)

    def labelled(self, n: int) -> bool:
        return bool(label_names(self.issues[n]) & LIFECYCLE)


# ── the Goal's comments: its two stores and its markers ──────────────────────────────────────────────


@dataclass
class Store:
    total: int
    dispositioned: int
    adopted: frozenset[int]
    deferred: frozenset[int]
    c_marker: str


def parse_store(comments: list[dict]) -> Store:
    findings = next((c["body"] for c in comments if c["body"].startswith(FINDINGS_MARK)), "")
    total = dispositioned = 0
    for line in findings.splitlines():
        if m := re.match(r"([0-9]+)\. ", line):
            total = int(m.group(1))
        elif line.startswith("dispositioned-through:"):
            dispositioned = int(line.split()[1]) if len(line.split()) > 1 and line.split()[1].isdigit() else 0
    rows = next((c["body"] for c in comments if c["body"].startswith(DISPOSITIONS_MARK)), "")
    adopted, deferred = set(), set()
    for line in rows.splitlines():
        m = ROW.match(line.strip())
        # a member of the Goal's own repository is keyed bare; a qualified key names another repository and is not read here
        if m and m.group("member").isdigit() and m.group("by") in ("checkpoint", "closeout", "bucket"):
            {"adopted": adopted, "deferred": deferred}.get(m.group("disposition"), set()).add(int(m.group("member")))
    marked = [c for c in comments if C_MARKER.search(c["body"])]
    newest = max(marked, key=lambda c: c.get("created_at", ""), default=None)
    return Store(total, dispositioned, frozenset(adopted), frozenset(deferred), C_MARKER.search(newest["body"]).group(1) if newest else "")


# ── a ruled Goal ─────────────────────────────────────────────────────────────────────────────────────


def _repo_of(url: str) -> str:
    """`owner/repo` of an issue's `repository_url`."""
    return "/".join(url.rstrip("/").split("/")[-2:])


def goal_keys(slug: str, n: int) -> tuple[dict, str]:
    """(the Goal's block through the one parser, its title) from its issue read; raises `Held(<what>)`."""
    data, why = _read_json("api", f"repos/{slug}/issues/{n}")
    if data is None:
        raise Held(f"the issue read {why}")
    missing = lacking(data, ISSUE_SHAPE_G)
    if missing:
        raise Held(f"the issue read answered {missing}")
    try:
        keys, _stderr = parse_body(f"{slug}#{n}", data["body"] or "")  # type: ignore[index]
    except Refusal as r:
        raise Held(r.line.removeprefix("UNREADABLE: ").removeprefix("HELD: ")) from None
    return keys, data["title"]  # type: ignore[index]


def verdict_actor(slug: str, g: int) -> str:
    """Who applied `goal/validated` (its newest `labeled` event): `person`, `bot` or `unreadable` (no such event, or the events cannot be read)."""
    events, _why = _paged(slug, f"repos/{slug}/issues/{g}/events?per_page=100", EVENTS_SHAPE)
    if events is None:
        return "unreadable"
    applied = [e for e in events if e["event"] == "labeled" and (e.get("label") or {}).get("name") == VALIDATED]
    if not applied:
        return "unreadable"
    kind = (applied[-1].get("actor") or {}).get("type")
    return "person" if kind == "User" else "bot" if kind == "Bot" else "unreadable"


def live_tree(slug: str, g: int) -> dict[tuple[str, int], dict]:
    """Every descendant of Goal `g`, each once, read live: the sub-issues of the Goal, then those of each element whose `sub_issues_summary.total`
    is not 0, in the element's own repository. Each value is the REST element plus `repo` and `parent` (the (repo, number) it hangs under).
    Raises `Held(<what>)` when a read fails."""
    seen: dict[tuple[str, int], dict] = {}
    queue: list[tuple[str, int]] = [(slug, g)]
    done = {(slug, g)}
    while queue:
        repo, n = queue.pop(0)
        items, why = _paged(repo, f"repos/{repo}/issues/{n}/sub_issues?per_page=100", SUB_SHAPE)
        if items is None:
            raise Held(f"the sub-issues read of {repo}#{n} {why}")
        for e in items:
            key = (_repo_of(e["repository_url"]), e["number"])
            if key in seen or key in done:
                continue
            seen[key] = {**e, "repo": key[0], "parent": (repo, n)}
            if e["sub_issues_summary"]["total"]:
                queue.append(key)
    return seen


def validated_line(slug: str, g: int) -> str | None:
    """The line of a `goal/validated` Goal: refused, open, or ready to close; None (one warning) when the tree cannot be read. Raises `Held` on the issue read."""
    item = f"{slug}#{g}"
    keys, title = goal_keys(slug, g)
    if (keys.get("Verdict-authority") or "human").strip() != "human":
        return f"report goal-verdict-refused {item} authority"
    actor = verdict_actor(slug, g)
    if actor != "person":
        return f"report goal-verdict-refused {item} {actor if actor == 'bot' else 'unreadable'}"
    try:
        tree = live_tree(slug, g)
    except Held as e:
        warn(f"goal #{g}: {e} — no line this pass")
        return None
    opened = {k for k, e in tree.items() if e["state"] == "open"}

    def below_open(key: tuple[str, int]) -> bool:
        for k in opened:
            up = tree[k]["parent"]
            while True:
                if up == key:
                    return True
                if up not in tree:
                    break
                up = tree[up]["parent"]
        return False

    mark = f"post-launch: {title}"
    candidates = [
        k
        for k, e in tree.items()
        if e["parent"] == (slug, g) and k[0] == slug and e["state"] == "open" and e["user"]["type"] == "Bot" and e["title"] == mark and not below_open(k)
    ]
    bucket = candidates[0] if len(candidates) == 1 else None
    if opened - ({bucket} if bucket else set()):
        return f"report goal-validated-open {item} " + ",".join(f"{r}#{n}" for r, n in sorted(opened))
    return f"report goal-validated {item} bucket={bucket[1] if bucket else '-'}"


# ── the clause ───────────────────────────────────────────────────────────────────────────────────────


@dataclass
class Goal:
    slug: str
    number: int
    base: str

    @property
    def unit(self) -> str:
        return f"goal-checkpoint|{self.slug.split('/')[-1]}|issue-{self.number}"


def goal_base(slug: str, n: int) -> str:
    """The Goal's `Base:` through the one parser, from its issue read; `-` when it declares none."""
    data, why = _read_json("api", f"repos/{slug}/issues/{n}")
    if data is None:
        raise Held(f"the issue read {why}")
    missing = lacking(data, {"body": Nullable(str)})
    if missing:
        raise Held(f"the issue read answered {missing}")
    try:
        keys, _stderr = parse_body(f"{slug}#{n}", data["body"] or "")  # type: ignore[index]
    except Refusal as r:
        raise Held(r.line.removeprefix("UNREADABLE: ").removeprefix("HELD: ")) from None
    return keys.get("Base") or "-"


def theme_complete(slug: str, g: int, tree: Tree, store: Store, member: int) -> bool | None:
    """Trigger (e) for one open `theme:` member: its own descendants (a `deferred` one pruned with its subtree) are at least
    one and all closed, its `Base:` is `goal/<g>-<slug>`, and its branch has no pull request in any state. None: a read failed (held)."""
    own = tree.descendants(member, skip=store.deferred)
    if not own or not all(not tree.is_open(n) for n in own):
        return False
    data, why = _read_json("api", f"repos/{slug}/issues/{member}")
    if data is None or lacking(data, {"body": Nullable(str)}):
        warn(f"goal #{g}: the issue read of theme #{member} {why or 'answered no body'} — its assembly check is held this pass")
        return None
    try:
        keys, _stderr = parse_body(f"{slug}#{member}", data["body"] or "")  # type: ignore[index]
    except Refusal as r:
        warn(f"goal #{g}: theme #{member}: {r.line} — its assembly check is held this pass")
        return None
    base = (keys.get("Base") or "").strip()
    if not re.fullmatch(rf"goal/{g}-.+", base):
        return False
    prs, why = _read_json("pr", "list", "--repo", slug, "--head", base, "--state", "all", "--json", "number")
    if prs is None or lacking(prs, [{"number": int}]):
        warn(f"goal #{g}: the pull request list of {base} (theme #{member}) {why or 'answered no list'} — its assembly check is held this pass")
        return None
    return not prs


def member_sets(tree: Tree, g: int, store: Store | None) -> tuple[list[int], list[int], list[int]]:
    """(the open members of Goal `g` but its `post-launch:` bucket, those counted, those undispositioned); without a store every open member counts."""
    opened = [n for n in tree.descendants(g) if tree.is_open(n) and not tree.is_bucket(n)]
    if store is None:  # no disposition read: every open member counts
        return opened, opened, []
    counted = [n for n in opened if n in store.adopted or (n not in store.deferred and tree.labelled(n))]
    undisposed = [n for n in opened if n not in store.adopted and n not in store.deferred and not tree.labelled(n)]
    return opened, counted, undisposed


def members_digest(undisposed: list[int]) -> str:
    """The set marker's hash of trigger (c): the first 12 hex characters of the SHA-256 of `members=<n1>,<n2>,…`, the numbers ascending."""
    return hashlib.sha256(("members=" + ",".join(str(n) for n in sorted(undisposed))).encode()).hexdigest()[:12]


def undispositioned(slug: str, g: int) -> list[int]:
    """The Goal's undispositioned members as the entry reads them (tree and comments read again); raises `Held(<what>)` when a read fails."""
    tree = Tree.read(slug)
    comments, why = _paged(slug, f"repos/{slug}/issues/{g}/comments?per_page=100", COMMENTS_SHAPE)
    if comments is None:
        raise Held(f"the comments read {why}")
    return member_sets(tree, g, parse_store(comments))[2]


def assembly_state(slug: str, g: int, base: str) -> tuple[bool, list[str]]:
    """(whether (b) stays a candidate reason, the report lines) of a Goal with no verdict label whose `Base:` is `base`.

    A `goal/**` base: the merged pull requests of that branch are read; one with the line `Assembly-for: #<g>` is the assembly (the one merged
    last) and (b) is no reason; none with it but some merged is `goal-assembly-no-trailer` and (b) stays; a failed read is one warning and (b)
    is no reason this pass. Any other base is not read."""
    if not base.startswith("goal/") or base == "goal/":
        return True, []
    data, why = _read_json("pr", "list", "--repo", slug, "--head", base, "--state", "merged", "--json", MERGED_FIELDS)
    missing = lacking(data, MERGED_SHAPE) if data is not None else None
    if data is None or missing:
        warn(f"goal #{g}: the merged pull request list of {base} {why or f'answered {missing}'} — trigger (b) is no reason this pass")
        return False, []
    trailer = re.compile(rf"^Assembly-for: #{g}[ \t]*$", re.M)
    newest = lambda prs: max(prs, key=lambda p: p["mergedAt"])  # noqa: E731
    built = [p for p in data if trailer.search(p["body"] or "")]  # type: ignore[union-attr]
    if built:
        return False, [f"report goal-assembly-complete {slug}#{g} pr={newest(built)['number']}"]
    if data:
        return True, [f"report goal-assembly-no-trailer {slug}#{g} pr={newest(data)['number']}"]  # type: ignore[arg-type]
    return True, []


def checkpoint(slug: str, issue: dict, tree: Tree | None, tree_why: str) -> tuple[Goal, list[str], Store | None, list[str]] | None:
    """The reasons that wake the Goal's checkpoint, in the order (a), (b), (c), (e), and the assembly report lines; None when the Goal gets no decision this pass."""
    g = issue["number"]
    if tree is None:
        warn(f"goal #{g}: {tree_why} — no unit this pass")
        return None
    comments, why = _paged(slug, f"repos/{slug}/issues/{g}/comments?per_page=100", COMMENTS_SHAPE)
    store: Store | None = None
    if comments is None:
        for t in ("a", "c", "e"):
            warn(f"goal #{g}: the comments read {why} — trigger ({t}) is held this pass")
    else:
        store = parse_store(comments)
    goal = Goal(slug, g, goal_base(slug, g))

    members = tree.descendants(g)
    opened, counted, undisposed = member_sets(tree, g, store)
    reasons: list[str] = []
    names = label_names(issue)
    if names & VERDICTS:  # ruled, or built: (b) is no reason
        b_open, report = False, []
    else:
        b_open, report = assembly_state(slug, g, goal.base)
    if store is not None and store.total - store.dispositioned >= threshold():
        reasons.append(f"findings {store.total - store.dispositioned} undispositioned")
    closed = [n for n in members if not tree.is_open(n)]
    if b_open and closed and not counted:
        decision = decide_b(slug, str(g))
        if decision is None:
            warn(f"goal #{g}: trigger (b) has no decision this pass (the open pull request list is unreadable)")
        elif decision.eligible:
            reasons.append("child-set complete pre-launch")
    if store is not None and undisposed:
        digest = members_digest(undisposed)
        if digest == store.c_marker:
            print(f"report goal-checkpoint-c-held {slug}#{g} {digest}")
        else:
            reasons.append(f"members {len(undisposed)} undispositioned")
    if store is not None:
        done = [n for n in sorted(opened) if THEME.match(tree.issues[n]["title"]) and theme_complete(slug, g, tree, store, n)]
        if done:
            reasons.append("theme " + " ".join(f"#{n}" for n in done) + " complete")
    return goal, reasons, store, report


def decompose(slug: str, issue: dict) -> str | None:
    """The line for a queued Goal: its unit, or a refusal. None: the issue is not a queued Goal."""
    n = issue["number"]
    item = f"{slug}#{n}"
    try:
        keys, _stderr = parse_body(item, issue.get("body") or "")
    except Refusal as r:
        if "task/goal" not in label_names(issue):
            return None  # not a Goal by its label: the queued clause's entry reports the block
        if r.code == 3:
            return f"hold fail-closed body-block-malformed {item}"
        raise
    tasks = [x.removeprefix("task/") for x in sorted(label_names(issue)) if x.startswith("task/")]
    if (keys.get("Class") or (tasks[0] if tasks else "fix")) != "goal":
        return None
    actors, why = _paged(slug, f"repos/{slug}/issues/{n}/events?per_page=100", EVENTS_SHAPE)
    if actors is None:
        return f"report goal-decompose-refused {item} the events read {why} — who applied agent/queued is unreadable, and an unreadable authorisation is not one (breaker #1)"
    queued = [e for e in actors if e["event"] == "labeled" and (e.get("label") or {}).get("name") == "agent/queued"]
    if queued and (queued[-1].get("actor") or {}).get("type") == "Bot":
        return f"report goal-decompose-refused {item} agent/queued was applied by a Bot — a human must authorise a Goal (breaker #1)"
    if not queued:
        return f"report goal-decompose-refused {item} no agent/queued label event answers who applied it — an unreadable authorisation is not one (breaker #1)"
    if not keys.get("Base"):
        return f"report goal-decompose-refused {item} no `Base:` line — a Goal declares `Base: master` or `Base: goal/<branch>`"
    return f"unit goal-decompose|{slug.split('/')[-1]}|issue-{n} {keys['Base']}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m scan_island.scan.clauses.goal_lane")
    ap.add_argument("repo")
    slug = ap.parse_args(argv).repo
    try:
        issues = sorted(
            _list(slug, ["issue", "list", "--repo", slug, "--state", "open", "--limit", str(ISSUE_LIMIT), "--json", ISSUE_FIELDS], ISSUE_SHAPE, "open issue list", ISSUE_LIMIT),
            key=lambda i: i["number"],
        )
    except Unreadable as e:
        print(f"UNREADABLE: {slug} {e}", file=sys.stderr)
        return 4
    rc = 0
    for issue in issues:  # a queued issue: the Goal among them decomposes
        names = label_names(issue)
        if "agent/queued" in names and not names & ({"agent/error", "agent/blocked", "direction-change"} | RULED):
            try:
                line = decompose(slug, issue)
            except Refusal as r:
                print(f"UNREADABLE: {slug}#{issue['number']} {r.line.removeprefix('UNREADABLE: ')}", file=sys.stderr)
                rc = 4
                continue
            if line:
                print(line)
    for issue in issues:  # a ruled Goal: no session; a validated one is read for its close
        if "task/goal" in label_names(issue) and VALIDATED in label_names(issue):
            try:
                line = validated_line(slug, issue["number"])
            except Held as e:
                print(f"UNREADABLE: {slug}#{issue['number']} {e}", file=sys.stderr)
                rc = 4
                continue
            if line:
                print(line)
    goals = [i for i in issues if "task/goal" in label_names(i) and not label_names(i) & ({"agent/queued"} | RULED)]
    tree: Tree | None = None
    tree_why = ""
    if goals:
        try:
            tree = Tree.read(slug)
        except Held as e:
            tree_why = str(e)
    for issue in goals:
        try:
            decided = checkpoint(slug, issue, tree, tree_why)
        except Held as e:
            print(f"UNREADABLE: {slug}#{issue['number']} {e}", file=sys.stderr)
            rc = 4
            continue
        if decided:
            for line in decided[3]:
                print(line)
        if decided and decided[1]:
            goal, reasons, store, _report = decided
            print(f"unit {goal.unit} {goal.base}")
            counts = f"{store.total} total / {store.dispositioned} dispositioned" if store else "? total / ? dispositioned"
            print(f"report goal-checkpoint-due {slug}#{goal.number} {' + '.join(reasons)}; store {counts}")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
