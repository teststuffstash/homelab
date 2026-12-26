"""RETRO-HARVEST-RUN comparison (unlabelled): each row of the replay families `retro-harvest-push`, `retro-harvest-publish` and
`retro-push-belt`, read-only, run through the command with its stand-ins set from the row's `env`, beside what `expected/<row>.txt`
records of the old clause. The temporary checkout and bundle file are written `<checkout>` and `<bundle>`. The families are also
required to be green at HEAD. A difference needs a rulings.json entry."""

import json
import re

import pytest
from conftest import FIXTURES, family_rows
from harvest_run_world import MERGED_AT, REPORT_TEXT, Repo, World, dead_log, isolate_git, pull, reporting_log, values
from rulings import check, check_known

REQ = "RETRO-HARVEST-RUN"
FAMILIES = {
    "retro-harvest-push": ("new-pr", "open-pr", "merged-identical", "series-repo"),
    "retro-harvest-publish": ("two-cells", "series-repo", "refused"),
    "retro-push-belt": ("push-ok", "push-retry-ok", "push-fails"),
}
ROWS = [(family, row) for family, rows_of in FAMILIES.items() for row in rows_of]
_DEFAULT = re.compile(r'\b([A-Z_0-9]+)="\$\{\1:?-([^}]*)\}"')
_CREATE = re.compile(r"^CALL gh pr create --repo \S+ --base (\S+) --head (\S+) --title (.*?) --body (.*?)\nOUT ", re.MULTILINE | re.DOTALL)


@pytest.fixture(autouse=True)
def _own_git(monkeypatch):
    isolate_git(monkeypatch)


def row_env(family: str, row_id: str) -> dict[str, str]:
    """`bridge.sh`'s defaults, `fixture.yaml`'s `env:` list over them, the row's `env` cell over both."""
    directory = FIXTURES / family
    env = dict(_DEFAULT.findall((directory / "bridge.sh").read_text(encoding="utf-8")))
    lines = (directory / "fixture.yaml").read_text(encoding="utf-8").splitlines()
    for line in lines[lines.index("env:") + 1 :]:
        if line.startswith("  - "):
            key, value = line.removeprefix("  - ").split("=", 1)
            env[key] = value
        elif not line.startswith("  #"):
            break
    (row,) = [ln for ln in (directory / "rows.psv").read_text(encoding="utf-8").splitlines() if ln.split("|")[0].strip() == row_id]
    return env | dict(e.split("=", 1) for e in row.split("|")[3].split())


def recorded_text(family: str, row_id: str) -> str:
    return (FIXTURES / family / "expected" / f"{row_id}.txt").read_text(encoding="utf-8")


def run(tmp, env, *, day, series, slugs, repo_name, report_dir, base="master", harness_b=True, base_files=None, **github):
    """One harvest whose staged reports have `slugs` (leg A, then leg B); returns (exit code, world, repo, checkout, branch)."""
    repo = Repo(tmp, base=base, files=base_files)
    for key in ("open_prs", "closed_prs"):
        for item in github.get(key, ()):
            repo.pull_head(item["number"], {"earlier.md": "earlier\n"})
    checkout = repo.clone()
    (tmp / "bundle.json").write_text(json.dumps({"prepared_at": f"{day}T05:00:00Z", "run_id": env["RUN"]}))
    logs = {"log-a": reporting_log("claude", f"m/{slugs[0]}")}
    logs["log-b"] = reporting_log("goose", f"m/{slugs[1]}") if len(slugs) > 1 else dead_log("goose", "m/none")
    for name, text in logs.items():
        (tmp / name).write_text(text)
    argv = ["--stack", env.get("STACK", series), "--series", series, "--harness-a", "claude", "--bundle", str(tmp / "bundle.json"),
            "--log-a", str(tmp / "log-a"), "--log-b", str(tmp / "log-b"), "--report-repo", repo_name, "--report-dir", report_dir,
            "--checkout", str(checkout)]
    if harness_b and len(slugs) > 1:
        argv += ["--harness-b", "goose"]
    world = World(created=pull(repo_name, 9), **github)
    rc = world.run(argv)
    return rc, world, repo, checkout, f"retro/{day}-{series}-{env['RUN']}"


def pr_at(url: str, merged_at: str | None = None) -> dict:
    repo, number = re.fullmatch(r"https://github\.com/(.+)/pull/(\d+)", url).groups()
    return pull(repo, int(number), merged_at)


def push_family(tmp, row_id: str) -> tuple[dict[str, str], dict[str, str]]:
    env = row_env("retro-harvest-push", row_id)
    text = recorded_text("retro-harvest-push", row_id)
    (day,) = re.findall(r"^retro/(\d{4}-\d{2}-\d{2})-", env["BR"])
    harness_b = bool(env["HARNESS_B"])
    slugs = ["opus", "kimi"][: int(env["N"])]
    github = {}
    if env.get("OPEN_PR"):
        github["open_prs"] = [pr_at(env["OPEN_PR"])]
    if env.get("MERGED_PR"):
        github["closed_prs"] = [pr_at(env["MERGED_PR"], MERGED_AT)]
    base_files = None
    if env["GIT_DIFF_RC"] == "0":
        base_files = {f"{env['REPORT_DIR']}/{day}-{env['SERIES']}-{env['RUN']}-{slug}.md": REPORT_TEXT for slug in slugs}
    rc, world, repo, _checkout, branch = run(
        tmp, env, day=day, series=env["SERIES"], slugs=slugs, repo_name=env["REPORT_REPO"], report_dir=env["REPORT_DIR"],
        base=env["REPORT_BASE"], harness_b=harness_b, base_files=base_files, **github,
    )
    assert rc == 0

    pushes = re.findall(r"^CALL git push origin HEAD:(\S+)$", text, re.MULTILINE)
    create = _CREATE.search(text)
    (reused,) = re.findall(r"^OUT REPORT_PR: (.*)$", text, re.MULTILINE)
    old = {"push": " ".join(pushes) or "none", "published under": reused}
    new = {"push": branch if repo.tip(branch) else "none", "published under": values(world.publish_args(), "--pr")[0]}
    for case, value in zip(("--base", "--head", "--title", "--body"), create.groups() if create else ["—"] * 4, strict=True):
        old[case] = value
        new[case] = world.posts[0][1][case.removeprefix("--")] if world.posts else "—"
    return old, new


def publish_options(args: list[str]) -> dict[str, str]:
    """The arguments after `publish`: the options' order, and each option's values."""
    options = args[::2]
    return {"options": " ".join(options)} | {option: " ".join(values(args, option)) for option in dict.fromkeys(options)}


def publish_family(tmp, row_id: str) -> tuple[dict[str, str], dict[str, str]]:
    env = row_env("retro-harvest-publish", row_id)
    env.setdefault("REPORT_DIR", "docs/agents/retros")
    env.setdefault("REPORT_PR", "https://github.com/teststuffstash/homelab/pull/4720")
    text = recorded_text("retro-harvest-publish", row_id)
    repo_name = env["REPORT_PR"].removeprefix("https://github.com/").split("/pull/")[0]
    # an older run's report stands in the same directory
    older = {f"{env['REPORT_DIR']}/2026-12-14-{env['SERIES']}-r1-opus.md": "older\n"}
    rc, world, _repo, checkout, _branch = run(
        tmp, env, day=env["DATE"], series=env["SERIES"], slugs=env["CELLS"].split(","), repo_name=repo_name,
        report_dir=env["REPORT_DIR"], base_files=older, open_prs=[pr_at(env["REPORT_PR"])],
        publish_exit=int(env.get("PUBLISH_RC", "0")),
    )
    (line,) = re.findall(r"^CALL bash \S+ publish (.*)$", text, re.MULTILINE)
    (old_rc,) = re.findall(r"^RC (\d+)$", text, re.MULTILINE)
    args = [a.replace(str(checkout), "<checkout>").replace(str(tmp / "bundle.json"), "<bundle>") for a in world.publish_args()]
    return publish_options(line.split()) | {"RC": old_rc}, publish_options(args) | {"RC": str(rc)}


def belt_family(tmp, row_id: str) -> tuple[dict[str, str], dict[str, str]]:
    env = row_env("retro-push-belt", row_id)
    text = recorded_text("retro-push-belt", row_id)
    answers = [{"0": 200, "1": None}[env[k]] for k in ("CURL_RC_1", "CURL_RC_2") if k in env]
    rc, world, _repo, _checkout, _branch = run(
        tmp, env, day=env["DATE"], series=env["SERIES"], slugs=["opus"], repo_name="teststuffstash/homelab",
        report_dir="docs/agents/retros", pushes=answers,
    )
    (old_rc,) = re.findall(r"^RC (\d+)$", text, re.MULTILINE)
    old = {
        "curl calls": str(len(re.findall(r"^CALL curl ", text, re.MULTILINE))),
        "pr edit": str(bool(re.search(r"^CALL gh pr edit ", text, re.MULTILINE))),
        "RC": old_rc,
    }
    new = {"curl calls": str(len(world.pushed)), "pr edit": str(bool(world.patches)), "RC": str(rc)}
    return old, new


RUNNERS = {"retro-harvest-push": push_family, "retro-harvest-publish": publish_family, "retro-push-belt": belt_family}
CASES = {
    "retro-harvest-push": ("push", "published under", "--base", "--head", "--title", "--body"),
    "retro-harvest-publish": ("options", "--series", "--bundle", "--pr", "--report", "RC"),
    "retro-push-belt": ("curl calls", "pr edit", "RC"),
}


def test_the_rulings_name_known_cases():
    check_known(REQ, {f"{family}/{row} {case}" for family, row in ROWS for case in CASES[family]})


@pytest.mark.parametrize("family", FAMILIES)
def test_the_family_is_green_at_head(family):
    assert family_rows(family) == {f"{family}/{row}": True for row in FAMILIES[family]}


@pytest.mark.parametrize(("family", "row"), ROWS, ids=[f"{family}/{row}" for family, row in ROWS])
def test_old_vs_new(family, row, tmp_path):
    old, new = RUNNERS[family](tmp_path, row)
    assert set(old) == set(new) == set(CASES[family])
    for case in CASES[family]:
        check(REQ, f"{family}/{row} {case}", old[case], new[case])
