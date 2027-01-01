"""LAUNCH-SWITCH-RIDE-SHADOW: the rows of "What does a ride's shadow say?" — one case per row.

The old and the planned manifest start from `P` (or `S`, `ride_support`) and are changed only as the row's `old` and
`plan` cells say; a cell the tables do not know fails the case."""

from __future__ import annotations

import json

import allure
import pytest
from ride_support import (
    ARGV,
    BASE_LINE,
    EPOCH,
    GW,
    PR_OPEN,
    RECIPE,
    Case,
    agent,
    command,
    ended,
    planned,
    pod,
    pod_s,
    rows,
    with_command,
)

from card_switch.card_support import Server
from conftest import rule
from launch.gateway_admit import PULL_PRELUDE

ROWS = {r.id: r for r in rows("What does a ride's shadow say?")}
SIGNAL = "launch-shadow: ride "


def _set(manifest, path: str, value):
    *head, last = path.split(".")
    node = manifest
    for key in head:
        node = node[int(key)] if isinstance(node, list) else node[key]
    node[last] = value
    return manifest


def _variables(*names: str):
    manifest = pod()
    agent(manifest)["env"] += [{"name": n, "value": "1"} for n in names]
    return manifest


def _label(name: str, value: str, manifest=None):
    manifest = manifest or pod()
    manifest["metadata"]["labels"][name] = value
    return manifest


def _volume(name: str, image: str):
    manifest = pod()
    manifest["spec"]["volumes"] = [{"name": name, "image": {"reference": image, "pullPolicy": "IfNotPresent"}}]
    agent(manifest)["volumeMounts"] = [{"name": name, "mountPath": "/mnt/snippets", "readOnly": True}]
    return manifest


def _docker_run(*volumes: str) -> dict:
    """`S` with `agent`'s `/docker-run` and `dind`'s `/run` on the named volumes: one name is one volume."""
    manifest = pod_s()
    agent_volume, dind_volume = volumes[0], volumes[-1]
    manifest["spec"]["volumes"] = [{"name": n, "emptyDir": {}} for n in dict.fromkeys(volumes)]
    agent(manifest)["volumeMounts"] = [{"name": agent_volume, "mountPath": "/docker-run"}]
    manifest["spec"]["initContainers"][0]["volumeMounts"] = [{"name": dind_volume, "mountPath": "/run"}]
    return manifest


def _script(change) -> dict:
    manifest = pod_s()
    container = manifest["spec"]["initContainers"][0]
    container["args"][0] = change(container["args"][0])
    return manifest


def _recipe(extra: str) -> dict:
    return with_command(pod(), recipe=RECIPE + extra)


def _without_namespace() -> dict:
    manifest = pod()
    del manifest["metadata"]["namespace"]
    return manifest


def _named(name: str) -> dict:
    return _set(pod(), "metadata.name", name)


AVX2 = {"key": "homelab.io/cpu-avx2", "operator": "In", "values": ["true"]}
AVOIDED = {"key": "kubernetes.io/hostname", "operator": "NotIn", "values": ["wk-04"]}
NEEDS_AVX2 = "homelab.io/cpu-avx2 in true"
KEEPS_OFF = "kubernetes.io/hostname not in wk-04"


def _requires(*expressions: dict) -> dict:
    term = {"matchExpressions": list(expressions)}
    return _set(pod(), "spec.affinity", {"nodeAffinity": {"requiredDuringSchedulingIgnoredDuringExecution": {
        "nodeSelectorTerms": [term]}}})


# an `old` cell → (the old answer, the old manifest)
OLD = {
    "pod P": lambda: pod(),
    f"pod P whose affinity requires {NEEDS_AVX2}": lambda: _requires(AVX2),
    f"pod P whose affinity requires {KEEPS_OFF}": lambda: _requires(AVOIDED),
    "3": None,
    "0": None,
    "1": None,
    "pod P without its namespace": _without_namespace,
    "pod P named agent-homelab-issue-42-r2": lambda: _named("agent-homelab-issue-42-r2"),
    "pod P with the label homelab.teststuff.net/subscription-session: claude":
        lambda: _label("homelab.teststuff.net/subscription-session", "claude"),
    "pod P with the label x: y": lambda: _label("x", "y"),
    "pod P with the variables AGENT_REPORT_URL and AGENT_SESSION_KEY":
        lambda: _variables("AGENT_REPORT_URL", "AGENT_SESSION_KEY"),
    "pod P with another AGENT_DISPATCH_EPOCH": lambda: _set(pod(), "spec.containers.0.env", [{"name": EPOCH, "value": "99"}]),
    "pod P with the variable X=1 and AGENT_REPORT_URL": lambda: _variables("X", "AGENT_REPORT_URL"),
    "pod S whose script has # b for # a and /docker-run/buildkitd.toml for /run/buildkitd.toml":
        lambda: _script(lambda s: s.replace("# a", "# b").replace("/run/buildkitd.toml", "/docker-run/buildkitd.toml")),
    "pod S whose script has echo y for echo x": lambda: _script(lambda s: s.replace("echo x", "echo y")),
    "pod P whose agent has the image r/base:1": lambda: pod(),
    "pod P with a volume iv-process at /mnt/snippets of the image r/p@sha256:1": lambda: _volume("iv-process", "r/p@sha256:1"),
    "pod P with a volume v at /mnt/snippets of the image r/p@sha256:1": lambda: _volume("v", "r/p@sha256:1"),
    "pod P whose command has PR_OPEN_BASE=master": lambda: with_command(pod(), base="master"),
    "pod S whose agent at /docker-run and dind at /run mount one emptyDir": lambda: _docker_run("run"),
    "pod P whose command has PR_OPEN_BASE=$PATH": lambda: with_command(pod(), base="$PATH"),
    "pod P whose command starts with true ; ": lambda: with_command(pod(), head="true ; "),
    "pod P whose command has mkdir -p /work/context; before its first file":
        lambda: with_command(pod(), before_files="mkdir -p /work/context; "),
    "pod P whose command has PR_OPEN_BASE='goal/1-x'": lambda: with_command(pod(), base="'goal/1-x'"),
    "pod P whose recipe has one more line     >": lambda: _recipe("    >\n"),
    "pod P whose recipe has the line - **Base branch: b, NOT master.** for its base line":
        lambda: with_command(pod(), recipe=RECIPE.replace(BASE_LINE, BASE_LINE.replace("a,", "b,"))),
    "pod P whose command starts with old-pull; , which is the caller's GW_PULL_PRELUDE":
        lambda: with_command(pod(), head="old-pull; "),
    "pod P whose /work/bin/pr-open has one more line   > ": lambda: with_command(pod(), pr_open=PR_OPEN + "  > \n"),
    "pod P with the variable AGENT_REPORT_URL and the label x: y":
        lambda: _label("x", "y", _variables("AGENT_REPORT_URL")),
    "pod P with activeDeadlineSeconds: 60": lambda: _set(pod(), "spec.activeDeadlineSeconds", 60),
    "pod, and kubectl exits 1 on the file": lambda: pod(),
    "1, and GW_SESSION_ID is empty": None,
    "pod P, and AGENT_GATEWAY_FALLBACK_EXIT=75": lambda: pod(),
    "pod P with the label x: y; LAUNCH_ISLAND_RIDE_SHADOW=0": lambda: _label("x", "y"),
}

# a `plan` cell → what the plan run leaves (None = no answer file)
PLAN = {
    "P": lambda: planned(pod()),
    f"P whose affinity requires {KEEPS_OFF}": lambda: planned(_requires(AVOIDED)),
    f"P whose affinity requires {NEEDS_AVX2} and {KEEPS_OFF}": lambda: planned(_requires(AVX2, AVOIDED)),
    "S": lambda: planned(pod_s()),
    "refused 3": lambda: ended("refused", 3),
    "deferred 0": lambda: ended("deferred", 0),
    "nothing": lambda: None,
    "S where they mount two emptyDirs": lambda: planned(_docker_run("docker-run", "run")),
    "P whose command has PR_OPEN_BASE='$PATH'": lambda: planned(with_command(pod(), base="'$PATH'")),
    "P whose command starts with true ';' ": lambda: planned(with_command(pod(), head="true ';' ")),
    "P with the variable AGENT_REPORT_URL": lambda: planned(_variables("AGENT_REPORT_URL")),
    "P with the image r/base:latest": lambda: planned(_set(pod(), "spec.containers.0.image", "r/base:latest")),
    "P with a volume specs-process at /mnt/snippets of the image r/p:v1@sha256:1":
        lambda: planned(_volume("specs-process", "r/p:v1@sha256:1")),
    "P with a volume v at /mnt/snippets of the image r/p@sha256:2": lambda: planned(_volume("v", "r/p@sha256:2")),
    "P whose recipe has one more line, which is empty": lambda: planned(_recipe("\n")),
    "P whose recipe has two more lines     > ": lambda: planned(_recipe("    > \n    > \n")),
    "P whose command starts with the island's own pull text": lambda: planned(with_command(pod(), head=PULL_PRELUDE)),
    "P whose recipe has one more line x": lambda: planned(_recipe("x\n")),
    "P with activeDeadlineSeconds: 14400": lambda: planned(_set(pod(), "spec.activeDeadlineSeconds", 14400)),
}


# The command rides: `C` is the old launcher's run of a caller's text, `F` the island's
BARE = "set +e; { echo x ; } 2>&1 | tee /tmp/run.log"
FRAMED = "set +e; { { echo x ; } </dev/null ; } 2>&1 | tee /tmp/run.log"
CONFIG = "/tmp/opencode-session.json"
EXPORT = f"export OPENCODE_CONFIG={CONFIG}; "
CANARY_ARGV = ["homelab", "--task", "canary-m", "--run", "echo x"]
RECIPE_LAUNCH = ", and the launch is homelab --task issue-42 --recipe .agents/fix.yaml"
NO_TASK = ", and the launch has no --task"


def _pod_of(script: str, **variables: str) -> dict:
    manifest = pod()
    agent(manifest)["args"][2] = script
    agent(manifest)["env"] += [{"name": n, "value": v} for n, v in variables.items()]
    return manifest


OLD.update({
    "pod C": lambda: _pod_of(BARE),
    "pod F": lambda: _pod_of(FRAMED),
    f"pod C with the variable OPENCODE_CONFIG={CONFIG}": lambda: _pod_of(BARE, OPENCODE_CONFIG=CONFIG),
    f"pod C{RECIPE_LAUNCH}": lambda: _pod_of(BARE),
    f"pod C with the variable AGENT_TASK=adhoc-20261225T085018Z{NO_TASK}":
        lambda: _pod_of(BARE, AGENT_TASK="adhoc-20261225T085018Z"),
    "pod C with the variable AGENT_TASK=canary-m": lambda: _pod_of(BARE, AGENT_TASK="canary-m"),
})
PLAN.update({
    "F": lambda: planned(_pod_of(FRAMED)),
    "C": lambda: planned(_pod_of(BARE)),
    "F whose command has echo y for echo x": lambda: planned(_pod_of(FRAMED.replace("echo x", "echo y"))),
    f"F whose command has {EXPORT} right before {{ echo x ; }}":
        lambda: planned(_pod_of(FRAMED.replace("{ echo x ; }", EXPORT + "{ echo x ; }"))),
    f"C whose command has {EXPORT} right before echo x":
        lambda: planned(_pod_of(BARE.replace("echo x", EXPORT + "echo x"))),
    "F with the variable AGENT_TASK=adhoc-20261225T085019Z":
        lambda: planned(_pod_of(FRAMED, AGENT_TASK="adhoc-20261225T085019Z")),
    "F with the variable AGENT_TASK=canary-n": lambda: planned(_pod_of(FRAMED, AGENT_TASK="canary-n")),
})


def _launch(row) -> list[str]:
    """The launcher argv of a row: a row with `C` or `F` is the canary's launch, except as `old` says."""
    cell = row["old"]
    if not cell.startswith(("pod C", "pod F")) or cell.endswith(RECIPE_LAUNCH):
        return ARGV
    return [w for w in CANARY_ARGV if w not in ("--task", "canary-m")] if cell.endswith(NO_TASK) else CANARY_ARGV


def build(case: Case, row) -> list[str]:
    """Sets the case up and answers the shadow's argv."""
    cell = row["old"]
    case.preset = dict(GW)
    case.plan_records = PLAN[row["plan"]]()
    manifest = case.tmp / "old.yaml"
    if OLD[cell] is None:
        answer = cell.split(",")[0]
        manifest_arg = ""
    else:
        answer = "pod"
        manifest.write_text(json.dumps(OLD[cell]()), encoding="utf-8")
        manifest_arg = str(manifest)
    if "kubectl exits 1" in cell:
        case.env["STUB_KUBECTL_EXIT"] = "1"
    if "GW_SESSION_ID is empty" in cell:
        case.preset["GW_SESSION_ID"] = ""
    if "AGENT_GATEWAY_FALLBACK_EXIT=75" in cell:
        case.env["AGENT_GATEWAY_FALLBACK_EXIT"] = "75"
    if "LAUNCH_ISLAND_RIDE_SHADOW=0" in cell:
        case.env["LAUNCH_ISLAND_RIDE_SHADOW"] = "0"
    argv = _launch(row)
    if "--run" in argv:
        case.env["AGENT_GATEWAY_CANARY"] = "m@p"
    return [answer, manifest_arg, *argv]


def _shadow(case: Case, args: list[str]):
    push = Server()
    try:
        return case.run("launch_island_ride_shadow", args, push)
    finally:
        push.close()


def _holds_for_every_shadow(run) -> None:
    assert run.reached and run.rc == 0, "the caller's shell went on"
    assert run.same, "no variable, option or trap of the caller changed"
    for call in run.kubectl:
        assert call == ["-n", "homelab", "create", "--dry-run=client", "-o", "json", "-f", "-"]
    assert run.left == [], "none of the glue's files is left"


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SWITCH-RIDE-SHADOW"), id=i) for i in ROWS])
def test_what_a_shadow_says(case_id: str, tmp_path) -> None:
    row = ROWS[case_id]
    case = Case(tmp_path)
    args = build(case, row)
    with allure.step(f"when launch_island_ride_shadow; old: {row['old']}; plan: {row['plan']}"):
        run = _shadow(case, args)
    _holds_for_every_shadow(run)
    want = row["result?"]
    with allure.step(f"then {want}"):
        lines = [ln for ln in run.stderr.splitlines() if ln.startswith(SIGNAL)]
        assert "a line of the plan run" not in run.stderr
        if want == "no line":
            assert lines == [] and run.stderr == ""
            return
        argv = _launch(row)
        task = argv[argv.index("--task") + 1] if "--task" in argv else "none"
        assert lines == [f"{SIGNAL}repo=homelab task={task} {want}"], run.stderr
        differences = [ln for ln in run.stderr.splitlines() if ln.startswith("launch-shadow: difference ")]
        facts = want.split("facts=")[1].split(" ")[0].split(",") if "facts=" in want else []
        assert [ln.split(" ")[2] for ln in differences] == facts
        assert all(" old=" in ln and " new=" in ln for ln in differences)


# Below: cases of no row of this page.


def test_the_admission_file_holds_the_outputs_and_the_bind_and_no_token(tmp_path) -> None:
    case = Case(tmp_path)
    run = _shadow(case, build(case, ROWS["same-pod"]))
    _holds_for_every_shadow(run)
    assert run.admission is not None and run.admission_mode == "600"
    assert run.admission["BIND"] == "homelab/agentstack-worker/agent-homelab-issue-42-r1"
    assert run.admission["GW_SESSION_ID"] == "s-1" and run.admission["GW_PULL_PRELUDE"] == "old-pull; "
    assert "GW_SESSION_TOKEN" not in run.admission and "secret" not in run.admission.values()
    assert run.plan_args[-len(ARGV) - 1:] == ["--", *ARGV]


def test_a_command_the_old_side_alone_has_is_cut_and_one_line(tmp_path) -> None:
    case = Case(tmp_path)
    args = build(case, ROWS["same-pod"])
    manifest = pod()
    agent(manifest)["args"][2] = command() + "\n" + "y" * 1000
    (tmp_path / "old.yaml").write_text(json.dumps(manifest), encoding="utf-8")
    run = _shadow(case, args)
    (line,) = [ln for ln in run.stderr.splitlines() if ln.startswith("launch-shadow: difference command ")]
    old = line.split(" old=", 1)[1].split(" new=", 1)[0]
    assert len(old) <= 300


@pytest.mark.parametrize("manifest, namespace", [(["-n", "homelab"], "homelab"), ([], "default")], ids=["-n", "no -n"])
def test_the_stand_in_kubectl_writes_the_namespace_as_the_real_one_does(manifest, namespace, tmp_path) -> None:
    import os
    import subprocess

    from ride_support import kubectl_stub

    stub = kubectl_stub(tmp_path / "stubs")
    done = subprocess.run([str(stub), *manifest, "create", "--dry-run=client", "-o", "json", "-f", "-"],
                          input='{"metadata": {"name": "p"}}', env={**os.environ, "STUB_DIR": str(tmp_path)},
                          capture_output=True, text=True, check=True)
    assert json.loads(done.stdout)["metadata"]["namespace"] == namespace
