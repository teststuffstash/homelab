"""Command-line shim from the `context-prefetch` clause to `read_bundle` (`bundle.py`) and `BundleRun`.

`bundle-run-adapter.py <out> <namespace> <pod> <slug> <issue> <work branch> <pr>` makes the island's reads over
the harness's `gh`, then its ConfigMap calls over the harness's `kubectl` and the real clock, prints the
component's lines, and writes shell assignments to <out>. The replayed script creates no pod, so the launch is
settled as `never tried`.

It translates only. The translations of an answer the recorded worlds need:

- a call `GET /repos/<path>?<query>` is sent as `gh api repos/<path>`, without the query; a call that is refused,
  prints nothing or prints no JSON is a read that failed, and its stderr is dropped;
- the pull request's answer gets `base.ref` from its `baseRefName` and `head.ref` from its `headRefName`;
- the commits read is made as `gh api repos/<slug>/compare/<base>...<head>`, and that answer's `commits` are
  handed on;
- the run-list read is made as `gh run list --repo <slug> --branch <branch> --json databaseId`; it fails when it
  prints nothing or is refused, and any other answer is an error of this adapter (no fixture causes one);
- the recorded answer to the old launcher's read of a ConfigMap's owner and age, `<owner>|<creationTimestamp>`,
  is put in the shape of the island's `-o json` (an empty answer stays empty).
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from launch.bundle import read_bundle
from launch.bundle_run import BundleRun
from launch.directive import Deferral
from launch.pod_gate import Kubectl

PULL = re.compile(r"repos/[^/]+/[^/]+/pulls/\d+")
COMMITS = re.compile(r"(repos/[^/]+/[^/]+)/pulls/\d+/commits")
RUNS = re.compile(r"repos/([^/]+/[^/]+)/actions/runs")


class Gh:
    def __init__(self) -> None:
        self.names: tuple[str, str] | None = None  # (base, head) of the last pull request answer

    def _printed(self, *args: str) -> str:
        proc = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not proc.stdout.strip():
            raise RuntimeError("the read failed")
        return proc.stdout

    def read_text(self, call: str) -> str:
        return self._printed("api", urlsplit(call.removeprefix("GET /")).path)

    def read(self, call: str):
        url = urlsplit(call.removeprefix("GET /"))
        if m := RUNS.fullmatch(url.path):
            branch = parse_qs(url.query)["branch"][0]
            answer = self._printed("run", "list", "--repo", m[1], "--branch", branch, "--json", "databaseId")
            # not an Exception: the component must not take this for a failed read
            raise SystemExit(f"bundle-run-adapter: a run list answered, which no translation covers: {answer}")
        if m := COMMITS.fullmatch(url.path):
            base, head = self.names
            return json.loads(self._printed("api", f"{m[1]}/compare/{base}...{head}"))["commits"]
        answer = json.loads(self._printed("api", url.path))
        if PULL.fullmatch(url.path):
            self.names = (answer["baseRefName"], answer["headRefName"])
            answer["base"] = {**answer.get("base", {}), "ref": self.names[0]}
            answer["head"] = {**answer.get("head", {}), "ref": self.names[1]}
        return answer


def kubectl(argv, stdin) -> Kubectl:
    proc = subprocess.run(list(argv), input=stdin, capture_output=True, text=True, check=False)
    out = proc.stdout
    if proc.returncode == 0 and "configmap" in argv and "get" in argv and out.strip():
        owner, _, born = out.strip().partition("|")
        meta: dict = {"creationTimestamp": born}
        if owner:
            meta["ownerReferences"] = [{"kind": "Pod", "name": owner}]
        out = json.dumps({"metadata": meta})
    return Kubectl(proc.returncode, out, proc.stderr)


def main(argv: list[str]) -> int:
    out, namespace, pod, slug, issue, work_branch, pr = argv
    gh = Gh()
    bundle = read_bundle(slug, int(issue), work_branch, int(pr) if pr else None, gh.read, gh.read_text)
    if isinstance(bundle, Deferral):
        print(bundle.line, file=sys.stderr, flush=True)
        values = {"BC_DEFER": str(bundle.rc)}
    else:
        run = BundleRun(kubectl, time.time)
        created = run.create(namespace, pod, bundle)
        for line in (*created.lines, *run.settle(namespace, pod, created, "never tried")):
            print(line, flush=True)
        files = dict(bundle.files)
        values = {
            "PF_CONTEXT_PRELUDE": created.command_text,
            "PF_ISSUE_MD": files.get("issue.md", ""),
            "PF_REVIEWS_MD": files.get("reviews.md", ""),
            "PF_ARB_MD": files.get("arbitration.md", ""),
        }
    Path(out).write_text("".join(f"{k}={shlex.quote(v)}\n" for k, v in values.items()), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
