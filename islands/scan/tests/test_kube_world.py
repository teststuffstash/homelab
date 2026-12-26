"""The island's fake `kubectl` and `KubeWorld` over the recorded world `kube-workers`: unlabelled — it proves no row.

The process is a stand-in written here: it issues the `kubectl` call it is given and prints what it saw.
"""

import json
import sys

import pytest

from .kube_world import KubeWorld
from .world import WORLDS, OverrideRefused, UnrecordedCall, World

WORLD = "kube-workers"
FILE = "get.pods.homelab.agent-session.json"
STANDIN = (
    "import json, subprocess, sys\n"
    "p = subprocess.run(['kubectl', *sys.argv[1:]], capture_output=True, text=True)\n"
    "print(json.dumps({'rc': p.returncode, 'out': p.stdout, 'err': p.stderr}))\n"
)
PODS = ["items"]


def recorded_argv() -> list[str]:
    return KubeWorld(WORLD).provenance["reads"][0]["argv"][1:]


def standin(w: KubeWorld, args: list[str], **kw):
    """Run the stand-in; it tolerates a failing kubectl and reports it. Returns (run, seen)."""
    run = w.run([sys.executable, "-c", STANDIN, *args], **kw)
    return run, json.loads(run.stdout)


def names(out: str) -> list[str]:
    return [i["metadata"]["name"] for i in json.loads(out)["items"]]


def test_recorded_argv_answers_the_recorded_bytes():
    _, seen = standin(KubeWorld(WORLD), recorded_argv())
    assert seen["rc"] == 0, seen["err"]
    assert seen["out"].encode() == (WORLDS / WORLD / FILE).read_bytes()


def test_same_flags_in_another_order_answer_the_same_bytes():
    ns, sel, fs, out = (
        "homelab",
        "app=agent-session,project=homelab",
        "status.phase!=Succeeded,status.phase!=Failed",
        "json",
    )
    for args in (
        ["--field-selector", fs, "-o", out, "-l", sel, "get", "pods", "-n", ns],
        ["get", "pods", "-n", ns, "--selector", sel, "--field-selector=" + fs, "--output", out],
        ["--namespace", ns, "get", "pods", "-l", sel, "--field-selector", fs, "-o", out, "--kubeconfig", "/x", "--context", "c"],
    ):
        _, seen = standin(KubeWorld(WORLD), args)
        assert seen["rc"] == 0, (args, seen["err"])
        assert seen["out"].encode() == (WORLDS / WORLD / FILE).read_bytes(), args


@pytest.mark.parametrize("drop", ["-l", "-n", "--field-selector", "-o"])
def test_a_call_without_a_recorded_flag_exits_2_and_names_the_read(drop):
    argv = recorded_argv()
    i = argv.index(drop) if drop in argv else next(n for n, a in enumerate(argv) if a.startswith(drop))
    args = argv[:i] + argv[i + (2 if drop in argv else 1):]
    with pytest.raises(UnrecordedCall, match=r"kubectl .*get pods"):
        KubeWorld(WORLD).run(["kubectl", *args])


def test_the_fake_exits_2_for_an_unrecorded_read():
    w = KubeWorld(WORLD)
    other = [a if a != "homelab" else "kube-system" for a in recorded_argv()]
    with pytest.raises(UnrecordedCall) as e:
        w.run([sys.executable, "-c", "import subprocess,sys; sys.exit(subprocess.run(['kubectl', *sys.argv[1:]]).returncode)", *other])
    assert "kube-system" in str(e.value)


def test_an_override_shows_in_the_answer():
    w = KubeWorld(WORLD)
    w.set(FILE, ("items", 0, "status", "phase"), "Pending")
    run, seen = standin(w, recorded_argv())
    assert json.loads(seen["out"])["items"][0]["status"]["phase"] == "Pending"
    assert (WORLDS / WORLD / FILE).read_bytes() != seen["out"].encode()  # the world on disk is untouched
    assert json.loads((WORLDS / WORLD / FILE).read_text())["items"][0]["status"]["phase"] == "Running"
    assert len(run.calls) == 1


def test_an_added_pod_shows_in_the_list():
    w = KubeWorld(WORLD)
    before = names((WORLDS / WORLD / FILE).read_text())
    w.add(FILE, ("items",), copy_of=0, changes={("metadata", "name"): "agent-homelab-issue-1-r1", ("status", "phase"): "Pending"})
    _, seen = standin(w, recorded_argv())
    after = json.loads(seen["out"])["items"]
    assert names(seen["out"]) == [*before, "agent-homelab-issue-1-r1"]
    assert after[-1]["status"]["phase"] == "Pending"


def test_a_refused_override_is_refused():
    w = KubeWorld(WORLD)
    with pytest.raises(OverrideRefused):
        w.set(FILE, ("items", 0, "status", "nope"), "x")  # a field the answer lacks
    with pytest.raises(OverrideRefused):
        w.set(FILE, ("items", 0, "status"), {})  # would remove fields
    with pytest.raises(OverrideRefused):
        w.set(FILE, (), {})  # the whole answer
    with pytest.raises(OverrideRefused):
        w.add(FILE, ("kind",), copy_of=0)  # not a list


@pytest.mark.parametrize("verb", ["create", "apply", "delete", "patch", "label", "wait"])
def test_a_write_verb_exits_2(verb):
    with pytest.raises(UnrecordedCall, match=verb):
        KubeWorld(WORLD).run([sys.executable, "-c", STANDIN, verb, "pod", "x", "-n", "homelab"])


def test_a_fault_replaces_the_answer():
    w = KubeWorld(WORLD).fault(FILE, "fail")
    _, seen = standin(w, recorded_argv())
    assert seen["rc"] == 1 and seen["out"] == ""
    w = KubeWorld(WORLD).fault(FILE, "non-json")
    _, seen = standin(w, recorded_argv())
    assert seen["rc"] == 0
    with pytest.raises(ValueError):
        json.loads(seen["out"])


def test_one_process_reads_both_worlds():
    gh = World("pr-handoff")
    read = gh.provenance["reads"][0]
    script = (
        "import subprocess, sys\n"
        f"a = subprocess.run(['gh', *{read['argv']!r}], capture_output=True, text=True)\n"
        f"b = subprocess.run(['kubectl', *{recorded_argv()!r}], capture_output=True, text=True)\n"
        "print(a.returncode, b.returncode)\n"
    )
    run = KubeWorld(WORLD).run([sys.executable, "-c", script], gh=gh)
    assert run.stdout.strip() == "0 0"
    assert len(run.calls) == 1 and len(run.gh_run.calls) == 1  # type: ignore[attr-defined]


def test_the_kube_environment_is_scrubbed_with_and_without_a_gh_world(monkeypatch):
    names = ["KUBECONFIG", "KUBERNETES_SERVICE_HOST", "KUBERNETES_SERVICE_PORT"]
    for n in names:
        monkeypatch.setenv(n, "leak")
    script = "import json, os; print(json.dumps([n for n in " + repr(names) + " if n in os.environ]))"
    assert json.loads(KubeWorld(WORLD).run([sys.executable, "-c", script]).stdout) == []
    assert json.loads(KubeWorld(WORLD).run([sys.executable, "-c", script], gh=World("pr-handoff")).stdout) == []


def test_the_recorded_world_holds_this_recorders_own_pod():
    w = KubeWorld(WORLD)
    doc = json.loads((WORLDS / WORLD / FILE).read_text())
    me = [i for i in doc["items"] if i["metadata"]["name"] == w.provenance["recorded_by_pod"]]
    assert len(me) == 1
    assert me[0]["status"]["phase"] == "Running"
    assert me[0]["metadata"]["labels"]["app"] == "agent-session"
    assert me[0]["metadata"]["labels"]["project"] == "homelab"


def test_no_env_value_args_or_command_string_is_recorded():
    doc = json.loads((WORLDS / WORLD / FILE).read_text())
    seen = 0
    for pod in doc["items"]:
        for key in ("containers", "initContainers", "ephemeralContainers"):
            for c in pod["spec"].get(key, []):
                for e in c.get("env", []):
                    assert e.get("value", "") == ""
                    seen += 1
                for field in ("args", "command"):
                    assert all(s == "" for s in c.get(field, []))
    assert seen, "the world records no env entry at all"
    assert w_blanked() == ["env[].value", "args[]", "command[]"]


def w_blanked() -> list[str]:
    return KubeWorld(WORLD).provenance["blanked"]


# --- declared writes (kube-sessions) ---------------------------------------------------------------------
SESS = "kube-sessions"
STDIN_STANDIN = (
    "import json, subprocess, sys\n"
    "p = subprocess.run(['kubectl', *sys.argv[1:]], input='{\"kind\":\"Pod\"}', capture_output=True, text=True)\n"
    "print(json.dumps({'rc': p.returncode, 'out': p.stdout, 'err': p.stderr}))\n"
)
POD = "coordinator-homelab-issue-3296"
LIST = ["-n", "platform-agents", "get", "pods", "-l", "app=agent-coordinator", "-o", "json"]


def sess(w: KubeWorld, args: list[str], script: str = STDIN_STANDIN):
    run = w.run([sys.executable, "-c", script, *args])
    return run, json.loads(run.stdout)


@pytest.mark.parametrize("args", [["-n", "platform-agents", "create", "-f", "-"], ["create", "-f", "-", "-n", "platform-agents"]])
def test_a_declared_create_is_answered_and_records_its_stdin(args):
    run, seen = sess(KubeWorld(SESS), args)
    assert seen["rc"] == 0 and seen["out"] == ""
    assert run.calls[-1]["op"] == "create-pod" and run.calls[-1]["stdin"] == '{"kind":"Pod"}'


def test_a_declared_delete_is_answered_and_records_the_name():
    run, seen = sess(KubeWorld(SESS), ["-n", "platform-agents", "delete", "pod", POD, "--ignore-not-found"])
    assert seen["rc"] == 0 and seen["out"] == ""
    assert run.calls[-1]["op"] == "delete-pod" and run.calls[-1]["name"] == POD


def test_a_failed_create_prints_the_stderr_and_is_recorded():
    w = KubeWorld(SESS).fault("create-pod", "fail", stderr="boom\n")
    run, seen = sess(w, ["-n", "platform-agents", "create", "-f", "-"])
    assert seen["rc"] == 1 and seen["err"] == "boom\n"
    assert run.calls[-1]["op"] == "create-pod"


def test_a_fault_on_the_second_delete_leaves_the_first_alone():
    script = (
        "import subprocess\n"
        "a = [subprocess.run(['kubectl', '-n', 'platform-agents', 'delete', 'pod', n]).returncode for n in ('a', 'b')]\n"
        "print(__import__('json').dumps(a))\n"
    )
    w = KubeWorld(SESS).fault("delete-pod", "fail", occurrence=2)
    run = w.run([sys.executable, "-c", script])
    assert json.loads(run.stdout) == [0, 1]


def test_a_read_after_a_delete_still_lists_the_pod():
    script = (
        "import subprocess\n"
        f"subprocess.run(['kubectl', '-n', 'platform-agents', 'delete', 'pod', '{POD}'])\n"
        f"print(subprocess.run(['kubectl', *{LIST!r}], capture_output=True, text=True).stdout)\n"
    )
    run = KubeWorld(SESS).run([sys.executable, "-c", script])
    assert POD in names(run.stdout)


WAIT = ["--for=condition=Ready", "--timeout=180s"]
POD_WAIT = "pod/coordinator-homelab-issue-4242"


@pytest.mark.parametrize("args", [
    ["-n", "platform-agents", "wait", WAIT[0], POD_WAIT, WAIT[1]],
    ["wait", POD_WAIT, WAIT[0], "-n", "platform-agents", WAIT[1]],
])
def test_a_declared_wait_is_answered_and_records_the_name(args):
    run, seen = sess(KubeWorld(SESS), args)
    assert seen["rc"] == 0 and seen["out"] == ""
    last = run.calls[-1]
    assert last["kind"] == "write" and last["op"] == "wait-ready" and last["name"] == "coordinator-homelab-issue-4242"


def test_a_failed_wait_prints_the_stderr_and_is_recorded():
    w = KubeWorld(SESS).fault("wait-ready", "fail", stderr="timed out\n")
    run, seen = sess(w, ["-n", "platform-agents", "wait", WAIT[0], POD_WAIT, WAIT[1]])
    assert seen["rc"] == 1 and seen["err"] == "timed out\n"
    assert run.calls[-1]["op"] == "wait-ready"


@pytest.mark.parametrize("args", [
    ["-n", "platform-agents", "wait", WAIT[0], "pods/x", WAIT[1]],
    ["-n", "platform-agents", "wait", WAIT[0], "pod/", WAIT[1]],
    ["-n", "homelab", "wait", WAIT[0], "pod/x", WAIT[1]],
    ["-n", "platform-agents", "wait", WAIT[0], "pod/a", "pod/b", WAIT[1]],
])
def test_a_wait_the_world_does_not_declare_fails_the_run(args):
    with pytest.raises(UnrecordedCall):
        KubeWorld(SESS).run([sys.executable, "-c", STDIN_STANDIN, *args])


@pytest.mark.parametrize("args", [
    ["-n", "platform-agents", "apply", "-f", "-"],
    ["-n", "platform-agents", "create", "-f", "pod.json"],
    ["-n", "homelab", "delete", "pod", "x"],
    ["-n", "platform-agents", "delete", "pod"],
    ["-n", "platform-agents", "delete", "pod", "a", "b"],
])
def test_a_write_the_world_does_not_declare_fails_the_run(args):
    with pytest.raises(UnrecordedCall):
        KubeWorld(SESS).run([sys.executable, "-c", STDIN_STANDIN, *args])


def test_a_write_fault_takes_only_fail():
    with pytest.raises(ValueError):
        KubeWorld(SESS).fault("create-pod", "non-json")
