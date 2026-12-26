"""The kube recorder (`scripts/record_kube_world.py`) run as a process: refusals and the success path, unlabelled.

No test here runs the real `kubectl`: the island's fake serves a stand-in world built in a temp dir.
"""

import copy
import json
import shutil
import sys
from pathlib import Path

import pytest

from .kube_world import KubeWorld
from .world import WORLDS, UnrecordedCall, parse_provenance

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
    assert [w["op"] for w in parse_provenance(prov)["writes"]] == ["create-pod", "delete-pod", "wait-ready"]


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


# ---- kube-workflows: one list read, blanked for a public repository, proven on a stand-in ----

WF_FILE = "get.workflows.platform-agents.json"
WF_ARGV = ["-n", "platform-agents", "get", "workflows.argoproj.io", "-o", "json"]
WF_BLANKED = json.dumps([
    "env[].value", "args[]", "command[]", f"metadata.annotations[{LAST_APPLIED}]", "script.source", "podSpecPatch",
    "resource.manifest", "templates.inputs/outputs.parameters[].value|default",
    "status.storedWorkflowTemplateSpec.arguments.parameters[].value", "status.message", "status.nodes.*.message",
    "status.nodes.*.outputs.result", "status.nodes.*.inputs/outputs.parameters[].value|default",
])


def _container_template() -> dict:
    return {"container": {"env": [{"name": "A", "value": "v"}], "args": ["x"], "command": ["x"]}}


def _script_template() -> dict:
    return {"script": {"source": "s", "env": [{"name": "A", "value": "v"}]},
            "inputs": {"parameters": [{"name": "p", "value": "v", "default": "d"}]}}


def wf_item(name: str, label: str) -> dict:
    return {
        "metadata": {"name": name, "creationTimestamp": "2026-11-30T00:00:00Z", "labels": {label: "x"},
                     "annotations": {LAST_APPLIED: "{}"}},
        "spec": {"arguments": {"parameters": [{"name": "unit", "value": "-"}]}, "podSpecPatch": "p",
                 "templates": [_container_template(), _script_template()]},
        "status": {
            "message": "m",
            "storedTemplates": {"k": _container_template()},
            "storedWorkflowTemplateSpec": {"templates": [_script_template()],
                                           "arguments": {"parameters": [{"name": "unit", "value": "v"}]}},
            "nodes": {"n": {"message": "m",
                            "outputs": {"exitCode": "0", "result": "r", "parameters": [{"name": "o", "value": "v"}]},
                            "inputs": {"parameters": [{"name": "i", "value": "v"}]}}},
        },
    }


def wf_answer() -> dict:
    return {"kind": "List", "apiVersion": "v1", "items": [
        wf_item("a", "events.argoproj.io/sensor"), wf_item("b", "workflows.argoproj.io/cron-workflow")]}


def build_wf(root: Path, doc=None) -> KubeWorld:
    d = root / "workflows-standin"
    d.mkdir()
    prov = ["world: \"workflows-standin\"", "reads:",
            f"  - argv: {json.dumps(['kubectl', *WF_ARGV])}", f"    file: {json.dumps(WF_FILE)}"]
    (d / "provenance.yaml").write_text("\n".join(prov) + "\n")
    (d / WF_FILE).write_text(json.dumps(doc or wf_answer()))
    return KubeWorld("workflows-standin", root=root)


def record_wf(w: KubeWorld, out: Path, *extra: str):
    return w.run([sys.executable, RECORDER, "kube-workflows", "--out", str(out), *extra])


def _blank_places(item: dict) -> list:
    spec, status = item["spec"], item["status"]
    tmpls = [*spec["templates"], *status["storedTemplates"].values(), *status["storedWorkflowTemplateSpec"]["templates"]]
    vals = [item["metadata"]["annotations"][LAST_APPLIED], spec["podSpecPatch"], status["message"],
            status["storedWorkflowTemplateSpec"]["arguments"]["parameters"][0]["value"]]
    for t in tmpls:
        for k in ("container", "script"):
            if k in t:
                vals += [e["value"] for e in t[k]["env"]] + t[k].get("args", []) + t[k].get("command", [])
        if "script" in t:
            vals.append(t["script"]["source"])
        for p in t.get("inputs", {}).get("parameters", []):
            vals += [p["value"], p["default"]]
    n = status["nodes"]["n"]
    vals += [n["message"], n["outputs"]["result"], n["outputs"]["parameters"][0]["value"], n["inputs"]["parameters"][0]["value"]]
    return vals


def test_workflows_success_writes_the_blanked_world(dirs):
    root, out = dirs
    run = record_wf(build_wf(root), out)
    assert run.rc == 0, run.stderr
    assert run.argvs == [WF_ARGV]
    world = out / "kube-workflows"
    assert sorted(p.name for p in world.iterdir()) == [WF_FILE, "provenance.yaml"]
    doc = json.loads((world / WF_FILE).read_text())
    src = wf_answer()
    assert len(doc["items"]) == 2
    for item, orig in zip(doc["items"], src["items"], strict=True):
        vals = _blank_places(item)
        assert len(vals) == len(_blank_places(orig)) and all(v == "" for v in vals)
        assert LAST_APPLIED in item["metadata"]["annotations"]
        assert item["metadata"]["labels"] == orig["metadata"]["labels"]
        assert item["metadata"]["creationTimestamp"] == orig["metadata"]["creationTimestamp"]
        assert item["spec"]["arguments"]["parameters"] == [{"name": "unit", "value": "-"}]
        assert item["status"]["nodes"]["n"]["outputs"]["exitCode"] == "0"
        assert [e["name"] for e in item["spec"]["templates"][0]["container"]["env"]] == ["A"]
    prov = (world / "provenance.yaml").read_text()
    assert 'namespace: "platform-agents"' in prov
    assert f"blanked: {WF_BLANKED}" in prov
    assert "recorded_by_pod" not in prov
    assert f"  - argv: {json.dumps(['kubectl', *WF_ARGV])}\n    file: {json.dumps(WF_FILE)}\n" in prov


@pytest.mark.parametrize("keep", [0, 1])
def test_workflows_without_a_label_to_copy_exits_3(dirs, keep):
    root, out = dirs
    doc = wf_answer()
    doc["items"] = [doc["items"][keep]]
    run = record_wf(build_wf(root, doc), out)
    assert run.rc == 3 and len(run.stderr.strip().splitlines()) == 1
    assert list(out.iterdir()) == []


def test_workflows_failed_read_writes_nothing(dirs):
    root, out = dirs
    run = record_wf(build_wf(root).fault(WF_FILE, "fail"), out)
    assert run.rc != 0
    assert list(out.iterdir()) == []


@pytest.mark.parametrize("where,extra", [
    ("spec", ("extra", {"container": {"env": [{"name": "A", "value": "v"}]}})),
    ("spec", ("extra", {"script": {"source": "s"}})),
    ("spec", ("extra", {"arguments": {"parameters": [{"name": "a", "value": "v"}]}})),
    ("status", ("conditions", [{"type": "X", "message": "m"}])),
])
def test_workflows_guard_refuses_what_blanking_missed(dirs, where, extra):
    root, out = dirs
    doc = wf_answer()
    doc["items"][0][where][extra[0]] = extra[1]
    run = record_wf(build_wf(root, doc), out)
    assert run.rc == 4 and len(run.stderr.strip().splitlines()) == 1
    assert list(out.iterdir()) == []


def test_workflows_refusal_of_a_misspelt_world():
    run = KubeWorld("kube-workers").run([sys.executable, RECORDER, "kube-workflow"])
    assert run.rc == 2 and run.calls == []


def _add(out: Path, *args: str):
    return KubeWorld("kube-workers").run([sys.executable, RECORDER, *args, "--out", str(out)])


def test_add_writes_appends_the_block_once(tmp_path):
    committed = (WORLDS / "kube-sessions" / "provenance.yaml").read_text()
    head, sep, block = committed.partition("writes:\n")
    assert sep
    shutil.copytree(WORLDS / "kube-sessions", tmp_path / "kube-sessions")
    prov = tmp_path / "kube-sessions" / "provenance.yaml"
    prov.write_text(head)
    run = _add(tmp_path, "kube-sessions", "--add", "writes")
    assert run.rc == 0 and run.calls == []
    assert prov.read_text() == committed and prov.read_text().startswith(head)
    before = prov.read_bytes()
    assert _add(tmp_path, "kube-sessions", "--add", "writes").rc == 0
    assert prov.read_bytes() == before


def test_add_writes_replaces_a_block_it_finds(tmp_path):
    committed = (WORLDS / "kube-sessions" / "provenance.yaml").read_text()
    head, sep, _ = committed.partition("writes:\n")
    assert sep
    shutil.copytree(WORLDS / "kube-sessions", tmp_path / "kube-sessions")
    prov = tmp_path / "kube-sessions" / "provenance.yaml"
    old = committed.split("  - op: \"wait-ready\"")[0]
    assert "wait-ready" not in old and "delete-pod" in old
    prov.write_text(old)
    run = _add(tmp_path, "kube-sessions", "--add", "writes")
    assert run.rc == 0 and run.calls == []
    assert prov.read_text() == committed


def test_add_writes_without_the_world_exits_1_and_writes_nothing(tmp_path):
    run = _add(tmp_path, "kube-sessions", "--add", "writes")
    assert run.rc == 1 and run.stderr.strip() and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("args", [["kube-workers", "--add", "writes"], ["kube-sessions", "--add", "reads"],
                                  ["kube-reviewers", "--add", "reads"]])
def test_add_refusals_exit_2_before_any_read(tmp_path, args):
    run = _add(tmp_path, *args)
    assert run.rc == 2 and run.calls == []


# ---- kube-reviewers: one live read, one declared write ----
REVIEWER_READ = (
    "get.pods.platform-agents.agent-reviewer.live.json",
    ["-n", "platform-agents", "get", "pods", "-l", "app=agent-reviewer", SELECTOR, "-o", "json"],
)
REAP = ["kubectl", "-n", "platform-agents", "delete", "pod", "-l", "app=agent-reviewer",
        "--field-selector", "status.phase==Succeeded", "--ignore-not-found"]


def build_reviewers(root: Path, doc=None) -> KubeWorld:
    d = root / "reviewers-standin"
    d.mkdir()
    file, argv = REVIEWER_READ
    (d / "provenance.yaml").write_text(
        "\n".join(["world: \"reviewers-standin\"", "reads:", f"  - argv: {json.dumps(['kubectl', *argv])}",
                   f"    file: {json.dumps(file)}"]) + "\n")
    (d / file).write_text(json.dumps(doc or standin_answer()))
    return KubeWorld("reviewers-standin", root=root)


def record_reviewers(w: KubeWorld, out: Path, *extra: str):
    return w.run([sys.executable, RECORDER, "kube-reviewers", "--out", str(out), *extra])


def test_reviewers_success_writes_the_blanked_world(dirs):
    root, out = dirs
    run = record_reviewers(build_reviewers(root), out)
    assert run.rc == 0, run.stderr
    assert run.argvs == [REVIEWER_READ[1]]
    world = out / "kube-reviewers"
    assert sorted(p.name for p in world.iterdir()) == sorted([REVIEWER_READ[0], "provenance.yaml"])
    doc = json.loads((world / REVIEWER_READ[0]).read_text())
    for c in containers(doc):
        assert all(e["value"] == "" for e in c.get("env", []) if "value" in e)
    prov = (world / "provenance.yaml").read_text()
    assert f"blanked: {BLANKED}" in prov and "recorded_by_pod" not in prov
    assert f"  - argv: {json.dumps(['kubectl', *REVIEWER_READ[1]])}\n    file: {json.dumps(REVIEWER_READ[0])}\n" in prov
    assert [w["argv"] for w in parse_provenance(prov)["writes"]] == [REAP]


def test_reviewers_empty_live_list_exits_3(dirs):
    root, out = dirs
    doc = standin_answer()
    doc["items"] = []
    run = record_reviewers(build_reviewers(root, doc), out)
    assert run.rc == 3 and len(run.stderr.strip().splitlines()) == 1
    assert list(out.iterdir()) == []


def test_reviewers_unblanked_value_exits_4(dirs):
    root, out = dirs
    doc = standin_answer()
    doc["items"][0]["spec"]["sidecarContainers"] = [{"name": "s", "env": [{"name": "A", "value": "v"}]}]
    run = record_reviewers(build_reviewers(root, doc), out)
    assert run.rc == 4 and list(out.iterdir()) == []


def test_reviewers_add_writes_appends_the_block_once(dirs):
    root, out = dirs
    assert record_reviewers(build_reviewers(root), out).rc == 0
    prov = out / "kube-reviewers" / "provenance.yaml"
    recorded = prov.read_text()
    head = recorded.partition("writes:\n")[0]
    prov.write_text(head)
    run = _add(out, "kube-reviewers", "--add", "writes")
    assert run.rc == 0 and run.calls == []
    assert prov.read_text() == recorded
    assert recorded.count("reap-finished") == 1
    assert [w["op"] for w in parse_provenance(recorded)["writes"]] == ["reap-finished"]
    assert _add(out, "kube-reviewers", "--add", "writes").rc == 0
    assert prov.read_text() == recorded
