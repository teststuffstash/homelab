"""The kube recorder (`scripts/record_kube_world.py`) run as a process: refusals and the success path, unlabelled.

No test here runs the real `kubectl`: the island's fake serves a stand-in world built in a temp dir.
"""

import copy
import json
import sys
from pathlib import Path

import pytest

from .kube_world import KubeWorld
from .world import WORLDS, UnrecordedCall

RECORDER = str(Path(__file__).resolve().parent.parent / "scripts" / "record_kube_world.py")
SELECTOR = "--field-selector=status.phase!=Succeeded,status.phase!=Failed"
BASE = ["-n", "platform-agents", "get", "pods", "-l", "app=agent-coordinator"]
READS = [
    ("get.pods.platform-agents.agent-coordinator.json", [*BASE, "-o", "json"]),
    ("get.pods.platform-agents.agent-coordinator.live.json", [*BASE, SELECTOR, "-o", "json"]),
]
LAST_APPLIED = "kubectl.kubernetes.io/last-applied-configuration"
BLANKED = json.dumps(["env[].value", "args[]", "command[]", f"metadata.annotations[{LAST_APPLIED}]"])


def containers(doc):
    for pod in doc["items"]:
        for key in ("containers", "initContainers", "ephemeralContainers"):
            yield from pod["spec"].get(key, [])


def standin_answer() -> dict:
    doc = json.loads((WORLDS / "kube-workers" / "get.pods.homelab.agent-session.json").read_text())
    for c in containers(doc):
        for e in c.get("env", []):
            if "value" in e:
                e["value"] = "v"
        for f in ("args", "command"):
            if f in c:
                c[f] = ["x"]
    return doc


def build(root: Path, first=None, second=None) -> KubeWorld:
    d = root / "sessions-standin"
    d.mkdir()
    prov = ["world: \"sessions-standin\"", "reads:"]
    for file, argv in READS:
        prov += [f"  - argv: {json.dumps(['kubectl', *argv])}", f"    file: {json.dumps(file)}"]
    (d / "provenance.yaml").write_text("\n".join(prov) + "\n")
    base = standin_answer()
    for (file, _), doc in zip(READS, (first or base, second or copy.deepcopy(base)), strict=True):
        (d / file).write_text(json.dumps(doc))
    return KubeWorld("sessions-standin", root=root)


def record(w: KubeWorld, out: Path):
    return w.run([sys.executable, RECORDER, "kube-sessions", "--out", str(out)])


@pytest.fixture
def dirs(tmp_path):
    (tmp_path / "w").mkdir()
    (tmp_path / "out").mkdir()
    return tmp_path / "w", tmp_path / "out"


@pytest.mark.parametrize("args,env", [(["nope"], None), ([], None), (["kube-workers"], {"HOSTNAME": ""}),
                                      (["kube-workers", "kube-sessions"], None), (["kube-sessions", "x"], None)])
def test_refusals_exit_2_before_any_call(args, env):
    run = KubeWorld("kube-workers").run([sys.executable, RECORDER, *args], env=env)
    assert run.rc == 2 and run.calls == []


def test_kube_sessions_without_a_world_is_an_unrecorded_call():
    with pytest.raises(UnrecordedCall, match=r"kubectl -n platform-agents get pods -l app=agent-coordinator -o json"):
        KubeWorld("kube-workers").run([sys.executable, RECORDER, "kube-sessions"])


def test_success_writes_the_blanked_world(dirs):
    root, out = dirs
    run = record(build(root), out)
    assert run.rc == 0, run.stderr
    assert run.argvs == [argv for _, argv in READS]
    world = out / "kube-sessions"
    assert sorted(p.name for p in world.iterdir()) == sorted([f for f, _ in READS] + ["provenance.yaml"])
    src = standin_answer()
    for file, _ in READS:
        doc = json.loads((world / file).read_text())
        assert len(doc["items"]) == len(src["items"])
        for c, o in zip(containers(doc), containers(src), strict=True):
            assert [e["name"] for e in c["env"]] == [e["name"] for e in o["env"]]
            assert all(e["value"] == "" for e in c["env"] if "value" in e)
            for f in ("args", "command"):
                assert c.get(f, []) == [""] * len(o.get(f, []))
    prov = (world / "provenance.yaml").read_text()
    assert 'namespace: "platform-agents"' in prov
    assert f"blanked: {BLANKED}" in prov
    assert "recorded_by_pod" not in prov
    for file, argv in READS:
        assert f"  - argv: {json.dumps(['kubectl', *argv])}\n    file: {json.dumps(file)}\n" in prov


def test_a_last_applied_annotation_is_blanked_and_kept(dirs):
    """The annotation repeats the pod's manifest, env values and command included: its value is blanked, its key kept."""
    root, out = dirs
    first = standin_answer()
    first["items"][0]["metadata"].setdefault("annotations", {})[LAST_APPLIED] = json.dumps(
        {"spec": {"containers": [{"env": [{"name": "A", "value": "v"}], "command": ["x"]}]}}
    )
    run = record(build(root, first=first), out)
    assert run.rc == 0, run.stderr
    text = (out / "kube-sessions" / READS[0][0]).read_text()
    assert json.loads(text)["items"][0]["metadata"]["annotations"][LAST_APPLIED] == ""
    assert '\\"value\\"' not in text


def test_empty_live_list_exits_3(dirs):
    root, out = dirs
    second = standin_answer()
    second["items"] = []
    run = record(build(root, second=second), out)
    assert run.rc == 3 and len(run.stderr.strip().splitlines()) == 1
    assert list(out.iterdir()) == []


def test_failed_second_read_writes_nothing(dirs):
    root, out = dirs
    run = record(build(root).fault(READS[1][0], "fail"), out)
    assert run.rc != 0
    assert list(out.iterdir()) == []


def test_unblanked_value_under_an_unnamed_key_exits_4(dirs):
    root, out = dirs
    first = standin_answer()
    first["items"][0]["spec"]["sidecarContainers"] = [{"name": "s", "env": [{"name": "A", "value": "v"}]}]
    run = record(build(root, first=first), out)
    assert run.rc == 4 and len(run.stderr.strip().splitlines()) == 1
    assert list(out.iterdir()) == []
