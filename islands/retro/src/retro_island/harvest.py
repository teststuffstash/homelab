"""RETRO-HARVEST-RUN (specs/harvest.md): the harvest step as one command.

    python3 -m retro_island.harvest --stack S [--series NAME] --harness-a A [--harness-b B] --bundle FILE [--log-a FILE]
        [--log-b FILE] [--report-repo R] [--report-dir D] --checkout DIR

It joins the built parts and states none of their rules: the naming and staging (`harvest_stage`), the PR's decision
(`harvest_pr`), the publication (through the entry point, bin/pipeline.sh) and the success push (`harvest_belt`).
It works on the report repo with `git` in the checkout it is given; its GitHub requests are one `gh api` run each
(`gh_transport`). Exit 0 = landed and published; 1 = `HARVEST FAILED: …` last on stderr; 2 = usage.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import posixpath
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from retro_island import gh_transport
from retro_island.harvest_belt import push_success
from retro_island.harvest_name import Leg, report_file_name
from retro_island.harvest_pr import branch_name, decide, new_pr
from retro_island.harvest_stage import stage_reports

ENTRY_POINT = Path(__file__).resolve().parents[4] / "islands" / "retro" / "bin" / "pipeline.sh"
GIT_TIMEOUT_SECONDS = 300
AUTHOR_NAME, AUTHOR_EMAIL = "retro-session", "noreply@teststuff.net"


class HarvestFailed(RuntimeError):
    """A step failed; the run ends there and takes nothing back."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def push_request(method: str, url: str, body: str, timeout: int) -> int | None:
    """`harvest_belt.Send`: the HTTP status, or None when there was no answer."""
    request = urllib.request.Request(url, data=body.encode("utf-8"), method=method)
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout) as answer:
            return answer.status
    except urllib.error.HTTPError as e:
        return e.code
    except (OSError, http.client.HTTPException):
        return None


def start_entry_point(argv: list[str]) -> int:
    """Start the command with this run's streams; its exit code."""
    sys.stdout.flush()
    sys.stderr.flush()
    return subprocess.run(argv, check=False).returncode


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="python3 -m retro_island.harvest", allow_abbrev=False)
    for name in ("--stack", "--harness-a", "--bundle", "--checkout"):
        ap.add_argument(name, required=True)
    for name in ("--series", "--harness-b", "--log-a", "--log-b"):
        ap.add_argument(name)
    ap.add_argument("--report-repo", default="teststuffstash/homelab")
    ap.add_argument("--report-dir", default="docs/agents/retros")
    return ap.parse_args(argv)


def _git(checkout: Path, *args: str, ok: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    identity = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER") for what, value in (("NAME", AUTHOR_NAME), ("EMAIL", AUTHOR_EMAIL))}
    done = subprocess.run(
        ["git", "-C", str(checkout), *args], capture_output=True, check=False, timeout=GIT_TIMEOUT_SECONDS, env=os.environ | identity
    )
    if done.returncode not in ok:
        said = done.stderr.decode("utf-8", errors="replace").strip()
        raise HarvestFailed(f"git {args[0]} exited {done.returncode}: {said}")
    return done


def _log(path: str | None) -> str | None:
    """The ride log, or None for a log that was never written."""
    if not path or not os.path.exists(path):
        return None
    return Path(path).read_bytes().decode("utf-8", errors="surrogateescape")


def _bundle(path: str) -> tuple[str, str]:
    bundle = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(bundle, dict) or not all(isinstance(bundle.get(k), str) and bundle[k] for k in ("prepared_at", "run_id")):
        raise HarvestFailed(f"{path} holds no JSON object with a prepared_at and a run_id")
    return bundle["prepared_at"], bundle["run_id"]


def _first_pr(get, repo: str, branch: str, state: str) -> dict | None:
    """The first PR of the branch in that state; a closed one counts only when it was merged."""
    status, body = get(f"/repos/{repo}/pulls", {"head": f"{repo.split('/')[0]}:{branch}", "state": state, "per_page": "100"})
    try:
        items = json.loads(body) if status == 200 else None
    except ValueError:
        items = None
    if not isinstance(items, list):
        raise HarvestFailed(f"the read of the {state} PRs of {branch} in {repo} failed (status {status})")
    if state == "closed":
        items = [item for item in items if item.get("merged_at") is not None]
    return items[0] if items else None


def _taken(answer: tuple[int | None, str | None], what: str) -> str:
    status, body = answer
    if status is None or not 200 <= status <= 299:
        raise HarvestFailed(f"GitHub did not take {what} (status {status}): {body}")
    return body


def _equals_base(checkout: Path, base: str, report_dir: str, staging: Path, files: tuple[str, ...]) -> bool:
    _git(checkout, "rev-parse", "--verify", "--quiet", f"origin/{base}")
    for name in files:
        held = _git(checkout, "cat-file", "blob", f"origin/{base}:{posixpath.normpath(posixpath.join(report_dir, name))}", ok=(0, 128))
        if held.returncode != 0 or held.stdout != (staging / name).read_bytes():
            return False
    return True


def _harvest(a: argparse.Namespace, *, get, send, patch, push, wait, clock, start) -> str:
    """The six steps, in order; the last stdout line of a run that ends well."""
    series = a.series or a.stack
    prepared_at, run_id = _bundle(a.bundle)
    checkout = Path(os.path.abspath(a.checkout))
    base = _git(checkout, "symbolic-ref", "--short", "HEAD").stdout.decode("utf-8").strip()
    leg_a = Leg(a.harness_a, _log(a.log_a))
    leg_b = Leg(a.harness_b, _log(a.log_b)) if a.harness_b else None

    with tempfile.TemporaryDirectory(prefix="retro-harvest-") as scratch:
        staging = Path(scratch)
        # 1. the reports
        staged = stage_reports(leg_a, leg_b, prepared_at=prepared_at, series=series, run_id=run_id, directory=staging)
        if staged.failed:
            raise HarvestFailed("no report from any cell")
        # 2. the branch's PRs
        branch = branch_name(prepared_at, series, run_id)
        open_pr = _first_pr(get, a.report_repo, branch, "open")
        merged_pr = None if open_pr else _first_pr(get, a.report_repo, branch, "closed")
        # 3. the commit
        if open_pr:
            _git(checkout, "fetch", "--quiet", "origin", f"refs/pull/{int(open_pr['number'])}/head")
            _git(checkout, "checkout", "--quiet", "-B", branch, "FETCH_HEAD")
        else:
            _git(checkout, "checkout", "--quiet", "-B", branch, base)
        reports = checkout / a.report_dir
        reports.mkdir(parents=True, exist_ok=True)
        for name in staged.files:
            shutil.copyfile(staging / name, reports / name)
        _git(checkout, "add", "--", *(str(reports / name) for name in staged.files))
        if _git(checkout, "diff", "--cached", "--quiet", ok=(0, 1)).returncode == 1:
            message = f"retros: {series} {run_id} — {len(staged.files)} report(s) from the scheduled retro (FU-058)"
            _git(checkout, "commit", "--quiet", "-m", message)
        # 4. the push and the PR
        equal = _equals_base(checkout, base, a.report_dir, staging, staged.files) if merged_pr and not open_pr else None

    decision = decide(open_pr and open_pr["html_url"], merged_pr and merged_pr["html_url"], equal)
    pr = new_pr(
        repo=a.report_repo, base=base, report_dir=a.report_dir, series=series, stack=a.stack, run_id=run_id,
        harness_b=a.harness_b, staged=staged,
    )
    if decision.push:
        _git(checkout, "push", "--quiet", "origin", f"{branch}:refs/heads/{branch}")
    if decision.opens:
        body = _taken(send(f"/repos/{pr.repo}/pulls", {"title": pr.title, "body": pr.body, "head": branch, "base": pr.base}), "the new PR")
        opened = json.loads(body)
        url, number = opened["html_url"], opened["number"]
    else:
        url, number = decision.reuse, (open_pr or merged_pr)["number"]

    # 5. the publication: every report of the run that the branch holds
    prefix = report_file_name(prepared_at, series, run_id, "").removesuffix(".md")
    argv = ["bash", str(ENTRY_POINT), "publish", "--series", series, "--bundle", a.bundle, "--pr", url]
    for path in sorted(reports.iterdir(), key=lambda p: p.name):
        if path.name.startswith(prefix) and path.name.endswith(".md"):
            argv += ["--report", f"{path.name}={path}"]
    rc = start(argv)
    if rc != 0:
        raise HarvestFailed(f"publish exited {rc}; the report PR is {url}")

    # 6. the success push
    pushed = push_success(series, pr.body, send=push, wait=wait, clock=clock)
    if pushed.amended_body is not None:
        print(f"WARN: the success push failed twice; amending {url}", file=sys.stderr)
        _taken(patch(f"/repos/{pr.repo}/pulls/{int(number)}", {"body": pushed.amended_body}), f"the amendment of {url}")
    return f"harvested {len(staged.files)} report(s) under {url}"


def main(argv=None, get=None, send=None, patch=None, push=None, wait=None, clock=None, start=None) -> int:
    """Run the harvest; every argument after `argv` is what the run uses instead of the live one."""
    try:
        a = _arguments(argv)
    except SystemExit as e:
        return e.code
    try:
        line = _harvest(
            a, get=get or gh_transport.get, send=send or gh_transport.send, patch=patch or gh_transport.patch,
            push=push or push_request, wait=wait or time.sleep, clock=clock or time.time, start=start or start_entry_point,
        )
    except Exception as e:  # any failed step is one line and exit 1
        said = " ".join(f"{e}".split()) if isinstance(e, HarvestFailed) else " ".join(f"{type(e).__name__}: {e}".split())
        print(f"HARVEST FAILED: {said}", file=sys.stderr)
        return 1
    print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
