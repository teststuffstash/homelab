"""The stand-ins of one harvest run (RETRO-HARVEST-RUN): a real `git` report repo (a bare `origin` and a clone of it), and
GitHub, the Pushgateway, the wait, the clock and the entry point stood in for. Nothing here leaves the machine."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from retro_island import harvest

MERGED_AT = "2026-12-21T06:02:54Z"


def isolate_git(monkeypatch) -> None:
    """No config of the machine's, and no `GIT_DIR` of a caller's, reaches a case's repositories or the command's `git`."""
    for name in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)


def git(directory: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(directory), *args], capture_output=True, text=True, check=True).stdout.strip()


class Repo:
    """`origin` = a bare repository with the branch `base` at a commit that holds `files` beside README.md."""

    def __init__(self, tmp: Path, base: str = "master", files: dict[str, str] | None = None) -> None:
        self.tmp, self.base = tmp, base
        self.origin, self.seed, self.checkout = tmp / "origin.git", tmp / "seed", tmp / "checkout"
        for directory, bare in ((self.origin, ["--bare"]), (self.seed, [])):
            subprocess.run(["git", "init", "--quiet", *bare, f"--initial-branch={base}", str(directory)], check=True)
        git(self.seed, "remote", "add", "origin", str(self.origin))
        self.base_commit = self.commit({"README.md": "readme\n", **(files or {})})
        git(self.seed, "push", "--quiet", "origin", base)

    def commit(self, files: dict[str, str]) -> str:
        for name, text in files.items():
            (self.seed / name).parent.mkdir(parents=True, exist_ok=True)
            (self.seed / name).write_text(text)
        git(self.seed, "add", "-A")
        git(self.seed, "-c", "user.name=seed", "-c", "user.email=seed@example.invalid", "commit", "--quiet", "-m", "seed")
        return git(self.seed, "rev-parse", "HEAD")

    def pull_head(self, number: int, files: dict[str, str]) -> str:
        """`refs/pull/<number>/head` of origin: one commit on the base that adds `files`."""
        git(self.seed, "checkout", "--quiet", "--detach", self.base_commit)
        head = self.commit(files)
        git(self.seed, "push", "--quiet", "origin", f"HEAD:refs/pull/{number}/head")
        return head

    def orphan_branch(self, branch: str) -> str:
        """`branch` of origin at a commit that has no parent and holds the one file README.md."""
        git(self.seed, "checkout", "--quiet", "--orphan", "orphan")
        git(self.seed, "rm", "--quiet", "-rf", ".")
        tip = self.commit({"README.md": "another history\n"})
        git(self.seed, "push", "--quiet", "origin", f"HEAD:refs/heads/{branch}")
        return tip

    def clone(self) -> Path:
        subprocess.run(["git", "clone", "--quiet", "--branch", self.base, str(self.origin), str(self.checkout)], check=True)
        return self.checkout

    def tip(self, branch: str) -> str | None:
        out = git(self.origin, "for-each-ref", "--format=%(objectname)", f"refs/heads/{branch}")
        return out or None

    def parents(self, commit: str) -> list[str]:
        return git(self.origin, "log", "-1", "--format=%P", commit).split()

    def files(self, commit: str) -> list[str]:
        return git(self.origin, "ls-tree", "-r", "--name-only", commit).splitlines()


def pull(repo: str, number: int, merged_at: str | None = None) -> dict:
    return {"number": number, "html_url": f"https://github.com/{repo}/pull/{number}", "merged_at": merged_at}


class World:
    """GitHub, the Pushgateway, the wait, the clock and the entry point of one run: what each was asked, in order.

    `open_answer` / `closed_answer` / `patch_status` are a list, an int or None; None = no answer."""

    def __init__(self, *, open_prs=(), closed_prs=(), created: dict | None = None, pushes=(200,), patch_status=200, publish_exit=0) -> None:
        self.prs = {"open": None if open_prs is None else list(open_prs), "closed": list(closed_prs)}
        self.created, self.push_answers = created, list(pushes)
        self.patch_status, self.publish_exit = patch_status, publish_exit
        self.gets: list[tuple[str, dict]] = []
        self.posts: list[tuple[str, dict]] = []
        self.patches: list[tuple[str, dict]] = []
        self.pushed: list[tuple[str, str, str, int]] = []
        self.waits: list[int] = []
        self.started: list[list[str]] = []

    def get(self, path, query):
        self.gets.append((path, dict(query)))
        items = self.prs[query["state"]]
        return (None, None) if items is None else (200, json.dumps(items))

    def send(self, path, payload):
        self.posts.append((path, dict(payload)))
        return 201, json.dumps(self.created)

    def patch(self, path, payload):
        self.patches.append((path, dict(payload)))
        return self.patch_status, "{}"

    def push(self, method, url, body, timeout):
        self.pushed.append((method, url, body, timeout))
        return self.push_answers.pop(0)

    def start(self, argv):
        self.started.append(list(argv))
        return self.publish_exit

    def run(self, argv: list[str]) -> int:
        return harvest.main(
            argv, get=self.get, send=self.send, patch=self.patch, push=self.push, wait=self.waits.append,
            clock=lambda: 1798002384, start=self.start,
        )

    def publish_args(self) -> list[str]:
        """The arguments that follow `publish` on the one start of the entry point."""
        (argv,) = self.started
        assert argv[:3] == ["bash", str(harvest.ENTRY_POINT), "publish"]
        return argv[3:]


def values(args: list[str], option: str) -> list[str]:
    return [args[i + 1] for i, a in enumerate(args) if a == option]


def reporting_log(harness: str, model: str) -> str:
    """The reporting log of the page's legend."""
    lines = [
        f"→ oracle r3 cell {harness} (role retro — the gateway serves the model) — brief /tmp/b.md (1 bytes)",
        f"→ gateway(sessions): dispatch {model} [rail=r,harness={harness},session=s,context_tokens=null] (task=retro-r3, round=1)",
        "→ streaming pod log",
        "BEGIN-RETRO-REPORT",
        *["x"] * 20,
        "END-RETRO-REPORT",
    ]
    return "".join(line + "\n" for line in lines)


def dead_log(harness: str, model: str) -> str:
    """The head alone."""
    return "".join(line + "\n" for line in reporting_log(harness, model).split("\n")[:3])


REPORT_TEXT = "x\n" * 20
