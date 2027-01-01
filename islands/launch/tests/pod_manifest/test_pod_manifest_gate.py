"""Gate checks of LAUNCH-MANIFEST-WHOLE — carry no rule() label: every row has a case and every case a row; the parts
reach the manifest unchanged; no value of its environment is a credential; the schema's paths carry the requirement;
the component imports the standard library and the island only, parses at Python 3.11's grammar, reads no environment
variable, makes no call and ends no process."""

from __future__ import annotations

import ast
import importlib
import json
import re
import sys
from types import SimpleNamespace

import pytest
from pod_manifest_rows import (
    IMAGE_ROWS,
    LENGTH_ROWS,
    RIDE_ROWS,
    SCHEMA,
    TWICE_ROWS,
    missing_and_extra,
    of_length,
    parts,
)

from conftest import ISLAND, SPECS
from launch.pod_command import Dispatch, pod_command
from launch.pod_gate import Kubectl, PodGate
from launch.pod_manifest import command_length
from launch.pod_place import pod_place

COMPONENT = ISLAND / "src" / "launch" / "pod_manifest.py"
BROKER = json.loads((SPECS / "pod.schema.json").read_text(encoding="utf-8"))["properties"]["env"]["properties"]["GIT_CRED_BROKER_URL"]
IMAGE_REF = "ghcr.io/teststuffstash/a@sha256:" + "c" * 64


def _case_ids(test) -> set[str]:
    marks = [m for m in test.pytestmark if m.name == "parametrize"]
    return {p.id for p in marks[0].args[1]}


def test_every_row_has_a_case_and_every_case_a_row() -> None:
    import test_pod_manifest_cases as cases

    assert (len(RIDE_ROWS), len(IMAGE_ROWS), len(LENGTH_ROWS), len(TWICE_ROWS)) == (4, 4, 4, 3)
    for rows, test in ((RIDE_ROWS, cases.test_what_a_rides_pod_holds), (IMAGE_ROWS, cases.test_which_image),
                       (LENGTH_ROWS, cases.test_how_long_a_command_may_be), (TWICE_ROWS, cases.test_a_name_given_twice)):
        assert missing_and_extra(rows, _case_ids(test)) == (set(), set())


def test_a_row_without_a_case_and_a_case_without_a_row_are_found() -> None:
    row = next(iter(IMAGE_ROWS.values()))
    assert missing_and_extra({**IMAGE_ROWS, "nobody wrote a case": row}, set(IMAGE_ROWS)) == ({"nobody wrote a case"}, set())
    assert missing_and_extra(IMAGE_ROWS, {*IMAGE_ROWS, "no such row"}) == (set(), {"no such row"})


def _everything():
    """A ride with every part that varies: a daemon, large, enforced python egress, both caches, a claim's volume."""
    fixer = {"egress": {"enforce": True, "profile": "python"}}
    return parts(harness="opencode", docker=True, size="large", fixer=fixer, egress_profile="python", uv=True,
                 served=True, images=[("a", "/corpus/a", IMAGE_REF, "mounted")])


def test_every_part_reaches_the_manifest_unchanged() -> None:
    p = _everything()
    manifest = p.join().manifest
    spec, (agent,) = manifest["spec"], manifest["spec"]["containers"]
    who = p.identity("large")
    assert manifest["metadata"] == {**who.metadata(), "annotations": p.setup.annotations}
    assert manifest["metadata"]["labels"]["ride-size"] == p.place.size == "large"
    assert {k: spec[k] for k in who.spec()} == who.spec()
    assert agent["resources"] == p.place.resources["agent"]
    assert agent["securityContext"] == p.place.container_security_context
    assert (spec["affinity"], spec["hostAliases"], spec["runtimeClassName"], spec["initContainers"]) == (
        p.place.affinity, p.place.host_aliases, "kata", p.place.init_containers)
    assert (spec["tolerations"], spec["securityContext"], spec["terminationGracePeriodSeconds"]) == (
        p.place.tolerations, p.place.security_context, 5)
    env = {e["name"]: e for e in agent["env"]}
    given = [*p.setup.env_entries(), *p.place.env, *({"name": k, "value": v} for k, v in p.access.env().items())]
    assert env == {e["name"]: e for e in given} and len(agent["env"]) == len(given)
    assert [v for v in spec["volumes"] if v["name"] != "gateway-token"] == [*p.place.volumes, *p.setup.volumes]
    assert [m for m in agent["volumeMounts"] if m["name"] != "gateway-token"] == [*p.place.volume_mounts, *p.setup.mounts]
    assert agent["args"][:2] == ["bash", "-c"] and "command" not in agent


def test_a_ride_without_node_rules_has_none_of_their_keys() -> None:
    lifted = pod_place(None, None, "claude", False, {"AGENT_RIDE_AVOID_NODES": ""})
    spec = parts().join(place=lifted).manifest["spec"]
    assert not {"affinity", "hostAliases", "runtimeClassName", "initContainers"} & set(spec)


def test_the_callers_text_is_the_bundles_and_then_the_clones() -> None:
    url = "https://github.com/teststuffstash/circles-iac.git"
    p = parts(mode="argv-fallback", flags=["--task", "issue-42", "--context-repo", url])
    command = p.join().manifest["spec"]["containers"][0]["args"][2]
    assert p.bundle.command_text and p.setup.clones
    assert f"export PATH=/work/bin:$PATH PR_OPEN_BASE='master'; {p.bundle.command_text}{p.setup.clones}printf " in command


def test_a_ride_with_no_bundle_adds_no_text() -> None:
    assert parts().join(bundle=None).rc == 0


def test_a_command_that_already_holds_a_callers_text_is_an_error() -> None:
    command = pod_command(Dispatch("claude", "m"), "title: x\n", "42", "master", None, "true; ", None)
    with pytest.raises(ValueError, match="caller's text"):
        parts().join(command=command)


def test_a_refused_launch_has_no_text_for_the_create_gate() -> None:
    answer = of_length(parts(), 131072).join()
    with pytest.raises(ValueError, match="no manifest"):
        _ = answer.text


def test_the_length_is_counted_in_bytes_not_characters() -> None:
    assert command_length("p", "x" * 100 + "→" * 140, 512)[0] == 2  # 240 characters, 520 bytes


def test_the_create_gate_takes_the_manifest_as_it_is() -> None:
    sent: list[str | None] = []

    def kubectl(argv, stdin):
        sent.append(stdin)
        return Kubectl(0)

    text = parts().join().text
    assert PodGate(kubectl).create("homelab", "agent-homelab-120000", "adhoc", text).rc == 0
    assert sent == [text] and json.loads(text)["kind"] == "Pod"


def _setup_gate(monkeypatch):
    """The setup page's gate module, whose credential check is run here over the whole environment."""
    monkeypatch.syspath_prepend(str(ISLAND / "tests" / "pod_setup"))
    return importlib.import_module("test_pod_setup_gate")


@pytest.mark.parametrize("p", [parts(), _everything(), parts(mode="argv-fallback")], ids=["plain", "everything", "fallback"])
def test_no_value_of_the_environment_is_a_credential(p, monkeypatch) -> None:
    """The setup page's check over every variable of every container. The one address whose PATH says `git-token`
    (LAUNCH-POD-CRED) is held against pod.schema.json's pattern instead, with no user part in it."""
    spec = p.join().manifest["spec"]
    containers = [*spec.get("initContainers", []), *spec["containers"]]
    env = {e["name"]: e["value"] if "value" in e else {"valueFrom": e["valueFrom"]} for c in containers for e in c.get("env", [])}
    broker = env.pop("GIT_CRED_BROKER_URL")
    assert re.fullmatch(BROKER["pattern"], broker) and "@" not in broker
    whole = SimpleNamespace(env=lambda: env, volumes=spec["volumes"], annotations=p.setup.annotations, clones=p.setup.clones)
    _setup_gate(monkeypatch).test_no_value_is_a_credential(whole)


def test_the_schema_declares_each_path_under_its_requirement() -> None:
    table = re.findall(r"^\| \[(LAUNCH-MANIFEST-WHOLE)\]\(#[a-z-]+\) \| (`[^|]+`) \|", (SPECS / "pod-manifest.md").read_text(encoding="utf-8"), re.M)
    ((requirement, cell),) = table
    paths = re.findall(r"`([^`]+)`", cell)
    assert paths == ["manifest", "rc", "lines", "error"]
    for path in paths:
        assert requirement in SCHEMA["properties"][path]["x-requirements"], path


def test_the_component_imports_the_standard_library_and_the_island_only() -> None:
    tree = ast.parse(COMPONENT.read_text(encoding="utf-8"), feature_version=(3, 11))
    modules = {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    modules |= {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert modules <= set(sys.stdlib_module_names) | {"launch"}, modules
    assert not modules & {"os", "subprocess", "socket", "urllib", "shutil"}


def test_the_component_reads_no_variable_makes_no_call_and_ends_no_process() -> None:
    tree = ast.parse(COMPONENT.read_text(encoding="utf-8"), feature_version=(3, 11))
    named = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not named & {"environ", "getenv", "exit", "_exit", "print", "open", "run", "Popen", "system", "input"}, named
