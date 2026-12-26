"""The replay family `stale-armed-retry` as a ruled comparison against the updater's dead-run leg (SCAN-UPDATER-DEADRUN).

Old: the case replayed through the adapter (`replay.run_actions_case`: the old scan's `stale-armed-retry` block), its
stream equal to its expected file. New: the leg alone (`updater_deadrun.leg`), run as a process against the island's fake
`gh` over the recorded world `pr-board` (a copy) holding the case's answers. The other legs are not run: the old block
has no counterpart of them.

The lift. The case's open list is laid over the recorded one (`compare.lift_answer`: a field the case's list lacks, such as
`createdAt`, keeps its recorded value). The runs, jobs and comments answers are recorded wire answers of the same
endpoints, so each is served as the case holds it, under the argv the leg asks with. `IN_NOW` is the pass's clock; a
`STUB_GH_<call>=fail` is the fault "that call fails".

The decision of a side is computed from its own stream, never written: the re-runs and event re-fires it issued, the
`ci-retry` event it wrote (`k/max`), and its refused, exhausted and held reports. A ruling's reason states both, and
starts `decision differs:` when they are not equal. `compare.py`, `replay.py` and `world.py` are imported, not edited.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .compare import _json_fields, _provenance_text, call_lines, lift_answer, stub_file, stub_slug
from .compare import parse_rulings as _parse_rulings
from .replay import FIXTURES, actions_world, build_stream, load_family, run_actions_case
from .world import WORLDS, World, parse_provenance

FAMILY = FIXTURES / "stale-armed-retry"
RULINGS_FILE = Path(__file__).resolve().parent / "comparison" / "stale-armed-retry.rulings"
CASES = sorted(d.name for d in FAMILY.iterdir() if (d / "fixture.yaml").is_file())
DIFFERS = "decision differs:"
TOKEN = "lifted-label-token"
# The leg alone, over the lifted world's open list: what the pass hands it when it updated and handed back nothing.
LEG = [
    sys.executable,
    "-c",
    "import datetime, json, sys\n"
    "from scan_island import gh, updater, updater_deadrun\n"
    "slug, now = sys.argv[1], datetime.datetime.fromisoformat(sys.argv[2])\n"
    "listed = gh.run('pr', 'list', '--repo', slug, '--state', 'open', '--limit', '100', '--json', updater.LIST_FIELDS)\n"
    "updater_deadrun.leg(slug, json.loads(listed.stdout), set(), now)\n",
]


class NotLifted(Exception):
    """The case cannot be lifted onto the recorded world."""


def load_rulings() -> dict[str, tuple[str, str]]:
    return _parse_rulings(RULINGS_FILE.read_text("utf-8"), set(CASES), RULINGS_FILE.name)


# ── the lift ─────────────────────────────────────────────────────────────────────────────────────


def _serve(out: Path, gh_dir: Path, argv: list[str], old_argv: list[str], reads: list[dict]) -> list | dict | None:
    """Serve `argv` from the file the old member's stub answers `old_argv` with; None when the case holds none."""
    file = stub_file(gh_dir, tuple(old_argv))
    if file is None:
        return None
    name = f"lifted.{file.name}"
    shutil.copy(file, out / name)
    reads.append({"argv": argv, "file": name})
    return json.loads(file.read_text("utf-8"))


def lift(case: str, tmp: Path) -> tuple[World, str, str]:
    """The case's answers on a copy of `pr-board`: the world, the repository and the pass's clock."""
    fam = load_family(FAMILY / case)
    env = dict(e.partition("=")[::2] for e in fam.lists.get("env", []))
    repo, now = env.pop("IN_SLUG"), env.pop("IN_NOW")
    env.pop("IN_REPO")
    gh_dir = actions_world(fam, tmp) / "gh"

    rec = WORLDS / "pr-board"
    prov = parse_provenance((rec / "provenance.yaml").read_text("utf-8"))
    if prov["repo"] != repo:
        raise NotLifted(f"the case's repository is {repo}, the recorded world's {prov['repo']}")
    out = tmp / "lifted" / "pr-board"
    out.mkdir(parents=True)
    shutil.copytree(rec / "writes", out / "writes")

    [listing] = [r for r in prov["reads"] if r["argv"][:2] == ["pr", "list"] and "open" in r["argv"]]
    recorded = json.loads((rec / listing["file"]).read_text("utf-8"))
    family = json.loads((gh_dir / "pr-list.json").read_text("utf-8"))
    entries = lift_answer([recorded], recorded, family, _json_fields(listing["argv"]), "pr-list.json")
    (out / listing["file"]).write_text(json.dumps(entries, ensure_ascii=False) + "\n", "utf-8")
    reads: list[dict] = [{"argv": listing["argv"], "file": listing["file"]}]

    for pr in family:
        n, head = pr["number"], pr["headRefOid"]
        runs_argv = ["api", f"repos/{repo}/actions/runs?head_sha={head}&per_page=100"]
        runs = _serve(out, gh_dir, runs_argv, runs_argv, reads)
        for run in [] if runs is None else runs["workflow_runs"]:
            jobs_argv = ["api", f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100"]
            _serve(out, gh_dir, jobs_argv, jobs_argv, reads)
        comments = f"repos/{repo}/issues/{n}/comments"
        _serve(out, gh_dir, ["api", f"{comments}?per_page=100"], ["api", comments], reads)

    (out / "provenance.yaml").write_text(_provenance_text({"world": "pr-board", "repo": repo, "reads": reads, "writes": prov["writes"]}), "utf-8")
    world = World("pr-board", root=out.parent)
    for key, value in env.items():
        if not key.startswith("STUB_GH_") or value != "fail":
            raise NotLifted(f"the case's condition {key}={value} has no counterpart on the leg")
        slug_us = key.removeprefix("STUB_GH_")
        hit = [r["file"] for r in reads if stub_slug(tuple(r["argv"])).replace("-", "_") == slug_us]
        if re.fullmatch(r"run_rerun_\d+", slug_us):
            hit = ["run-rerun", "run-rerun-failed"]
        if not hit:
            raise NotLifted(f"{key}: the lifted world holds no call of that key")
        for target in hit:
            world.fault(target, "fail", occurrence=None)
    return world, repo, now


# ── the decision, computed from a stream ─────────────────────────────────────────────────────────

_DECISIONS = (
    (r"^CALL gh run rerun (\d+) --repo \S+ --failed$", "rerun-failed {0}"),
    (r"^CALL gh run rerun (\d+) --repo \S+$", "rerun-whole {0}"),
    (r"^CALL gh api -X POST repos/\S+/issues/(\d+)/labels -f labels\[\]=ci-retry$", "label-add #{0}"),
    (r"^CALL gh api -X DELETE repos/\S+/issues/(\d+)/labels/ci-retry$", "label-remove #{0}"),
    (r"^CALL gh api (?:-X|--method) (?:POST|PATCH) repos/\S+/issues/(\d+)/comments .*CI-RETRY (\d+/\d+) at head", "event #{0} {1}"),
    (r"^OUT .*re-run of .+ run (\d+)(?: on PR #\d+)? REFUSED", "refused {0}"),
    (r"^OUT .*ci-retry EXHAUSTED — PR #(\d+):", "exhausted #{0}"),
    (r"^OUT .*#(\d+) ci-retry EXHAUSTED", "exhausted #{0}"),
    (r"^OUT .*workflow runs of PR #(\d+) unreadable", "held #{0}"),
    (r"^OUT .*#(\d+) workflow runs unreadable", "held #{0}"),
)


def decision(stream: bytes) -> str:
    """The acts and reports of a stream, sorted (the order the pull requests are walked in is not a decision)."""
    found = []
    for line in stream.decode().splitlines():
        for pattern, form in _DECISIONS:
            if m := re.search(pattern, line):
                found.append(form.format(*m.groups()))
                break
    return ", ".join(sorted(found)) or "nothing"


@dataclass
class Result:
    case: str
    old: bytes
    new: bytes | None
    failure: str | None = None  # a side did not decide: a failed comparison no ruling passes

    @property
    def differs(self) -> bool:
        return self.old != self.new

    @property
    def decisions_differ(self) -> bool:
        return decision(self.old) != decision(self.new or b"")

    def text(self) -> str:
        return f"old: {decision(self.old)}; new: {decision(self.new or b'')}"


def compare(case: str, subject: Sequence[str] | None = None) -> Result:
    old, expected = run_actions_case(FAMILY / case)
    if old != expected:
        return Result(case, old, None, "the old member's stream is not the case's expected stream")
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t).resolve()
        try:
            world, repo, now = lift(case, tmp)
        except NotLifted as e:
            return Result(case, old, None, f"not lifted: {e}")
        run = world.run([*(subject or LEG), repo, now], env={"UPDATER_LABEL_TOKEN": TOKEN})
        new = build_stream(load_family(FAMILY / case), call_lines(run.argvs, tmp), run.stdout.encode(), run.stderr.encode(), run.rc, tmp)
    return Result(case, old, new, None if run.rc == 0 else f"the new side exited {run.rc}: {run.stderr.strip()}")


def verdict(result: Result, ruling: tuple[str, str] | None) -> str | None:
    """None when the case passes: both sides decided, and a differing case ruled with both decisions stated."""
    if result.failure is not None:
        return f"failed comparison (no ruling passes it): {result.failure}"
    if not result.differs:
        return None if ruling is None else f"ruling `{ruling[0]}` for a case that does not differ — remove it"
    if ruling is None:
        return f"unruled difference — rule it spec/old/new in {RULINGS_FILE.name}: {result.text()}\n{result.old.decode()}\n--- new ---\n{(result.new or b'').decode()}"
    _word, reason = ruling
    if result.decisions_differ != reason.startswith(DIFFERS):
        return f"the reason starts `{DIFFERS}` exactly when the decisions differ ({result.text()})"
    if result.text() not in reason:
        return f"the ruling's reason does not state the decision on both sides as computed: `{result.text()}`"
    return None
