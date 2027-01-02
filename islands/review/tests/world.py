"""World `own-verdict` as one case holds it, and the command run against it as a process.

The answers start as recorded. A case changes values or adds copies of recorded list elements
(specs/worlds/README.md); only a fault takes something away. `gh` is a stand-in on PATH that answers
exactly the recorded argvs: any other call is logged as unheld and fails the case.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import allure
from jsonschema import Draft202012Validator

SPECS = Path(__file__).resolve().parent.parent / "specs"
REPO = "teststuffstash/homelab"
OWN = "homelab-reviewer"
SCHEMA = json.loads((SPECS / "own-verdict.schema.json").read_text("utf-8"))

STAND_IN = """#!{python}
import json, pathlib, sys
here = pathlib.Path(__file__).resolve().parent
argv = ["gh", *sys.argv[1:]]
held = {{json.dumps(a): f for a, f in json.loads((here / "reads.json").read_text())}}
name = held.get(json.dumps(argv))
with (here / "calls.jsonl").open("a") as log:
    log.write(json.dumps([name, argv]) + "\\n")
if name is None or not (here / name).exists():
    sys.exit(1)
sys.stdout.buffer.write((here / name).read_bytes())
"""


@dataclass
class Run:
    answer: dict
    warnings: list[str]
    calls: list[str]  # the read names, in order


class World:
    def __init__(self, name: str, pr: int):
        self.pr = pr
        directory = SPECS / "worlds" / name
        provenance = json.loads((directory / "provenance.json").read_text("utf-8"))
        self.argv = {entry["file"]: entry["argv"] for entry in provenance["reads"]}
        self.files = {file: (directory / file).read_bytes() for file in self.argv}
        self.view = self._load(f"pr-view.{pr}.json")
        self.listed = self._load(f"pulls.{pr}.commits.json")
        self.edits = self._load(f"graphql.user-content-edits.{pr}.json")
        self.faulted: set[str] = set()  # answers a fault replaced or took away

    def _load(self, file: str):
        return json.loads(self.files[file])

    # -- commits ---------------------------------------------------------------------------------
    def oid(self, prefix: str) -> str:
        """The full id of the recorded commit a cell names by its first characters."""
        known = [c["oid"] for c in self.view["commits"]]
        known += [f.split("...")[1].removesuffix(".diff") for f in self.argv if "..." in f]
        [full] = {o for o in known if o.startswith(prefix)}
        return full

    def set_commit(self, index: int, *, parents: int, at: str, headline: str | None = None) -> None:
        view = self.view["commits"][index]
        view["committedDate"] = at
        entry = next(e for e in self.listed if e["sha"] == view["oid"])
        entry["parents"] = [copy.deepcopy(entry["parents"][0]) for _ in range(parents)]
        entry["commit"]["committer"]["date"] = at
        if headline is not None:
            view["messageHeadline"] = entry["commit"]["message"] = headline

    def add_commit(self, oid: str, *, parents: int, at: str) -> None:
        self.view["commits"].append(copy.deepcopy(self.view["commits"][-1]) | {"oid": oid})
        self.listed.append(copy.deepcopy(self.listed[-1]) | {"sha": oid})
        self.set_commit(-1, parents=parents, at=at)

    # -- reviews ---------------------------------------------------------------------------------
    def set_reviews(self, wanted: list[tuple[str, str, str]], shown_on: str | None = None) -> None:
        """The reviews that are not COMMENTED become exactly `wanted`: (login, state, time)."""
        reviews = self.view["reviews"]
        slots = [r for r in reviews if r["state"] != "COMMENTED"]
        template = copy.deepcopy(slots[-1])
        while len(slots) < len(wanted):
            slots.append(copy.deepcopy(template))
            reviews.append(slots[-1])
        for spare in slots[len(wanted):]:
            spare["state"] = "COMMENTED"
        for review, (login, state, at) in zip(slots, wanted, strict=False):
            review["author"]["login"] = login
            review["state"] = state
            review["submittedAt"] = at
            if shown_on is not None:
                review["commit"]["oid"] = shown_on

    def review_at(self, time: str) -> dict:
        [review] = [r for r in self.view["reviews"] if r["submittedAt"] == time]
        return review

    # -- body edits ------------------------------------------------------------------------------
    def add_edits(self, times: list[str]) -> None:
        nodes = self.edits["data"]["repository"]["pullRequest"]["userContentEdits"]["nodes"]
        other = self._load("graphql.user-content-edits.4673.json")
        template = other["data"]["repository"]["pullRequest"]["userContentEdits"]["nodes"][0]
        nodes += [copy.deepcopy(template) | {"editedAt": at} for at in times]

    # -- diffs -----------------------------------------------------------------------------------
    def diff_file(self, oid: str) -> str:
        return f"compare.master...{oid}.diff"

    def change_diff(self, oid: str, old: str, new: str) -> None:
        """Changes characters inside recorded lines; adds and removes no line."""
        recorded = self.files[self.diff_file(oid)]
        changed = recorded.replace(old.encode(), new.encode(), 1)
        assert changed != recorded and changed.count(b"\n") == recorded.count(b"\n"), old
        self.files[self.diff_file(oid)] = changed

    # -- faults ----------------------------------------------------------------------------------
    def fail(self, file: str) -> None:
        del self.files[file]
        self.faulted.add(file)

    def answer_text(self, file: str) -> None:
        self.files[file] = b"upstream connect error\n"
        self.faulted.add(file)

    # -- the run ---------------------------------------------------------------------------------
    def run(self, directory: Path) -> Run:
        written = dict(self.files)
        for file, value in (
            (f"pr-view.{self.pr}.json", self.view),
            (f"pulls.{self.pr}.commits.json", self.listed),
            (f"graphql.user-content-edits.{self.pr}.json", self.edits),
        ):
            if file not in self.faulted and value != json.loads(written[file]):
                written[file] = json.dumps(value).encode()
        for file, content in written.items():
            (directory / file).write_bytes(content)
        (directory / "reads.json").write_text(json.dumps([[argv, file] for file, argv in self.argv.items()]))
        stand_in = directory / "gh"
        stand_in.write_text(STAND_IN.format(python=sys.executable))
        stand_in.chmod(0o755)

        command = [sys.executable, "-m", "review_island.own_verdict", REPO, str(self.pr)]
        env = os.environ | {"PATH": f"{directory}{os.pathsep}{os.environ['PATH']}"}
        with allure.step(f"When: {' '.join(command[1:])}"):
            done = subprocess.run(command, capture_output=True, text=True, env=env, check=False, timeout=60)
            log = directory / "calls.jsonl"
            logged = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
            for name, text in (("stdout", done.stdout), ("stderr", done.stderr)):
                allure.attach(text, name, allure.attachment_type.TEXT)
            for name, argv in logged:
                body = written.get(name, b"(the call failed)") if name else b"(not held by the world)"
                allure.attach(body, " ".join(argv), allure.attachment_type.TEXT)
        unheld = [argv for name, argv in logged if name is None]
        assert not unheld, f"reads the world does not hold: {unheld}"
        assert done.returncode == 0, done.stderr
        answer = json.loads(done.stdout)
        Draft202012Validator(SCHEMA["properties"]["answer"] | {"$defs": SCHEMA["$defs"]}).validate(answer)
        assert len(done.stdout.splitlines()) == 1
        return Run(answer, done.stderr.splitlines(), [self.read_name(n) for n, _ in logged])

    def read_name(self, file: str) -> str:
        if file.startswith("pr-view."):
            return "view"
        if file.startswith("pulls."):
            return "commits"
        if file.startswith("graphql."):
            return "edits"
        return "diff " + file.split("...")[1][:8]


def reads(*, edits: bool, diffs: tuple[str, ...] = ()) -> list[str]:
    """The calls the page's read table names for a case, sorted."""
    return sorted(["view", "commits", *(["edits"] if edits else []), *(f"diff {d}" for d in diffs)])
