"""The acid test of Goal #5211 — carries no rule() label, being no row of a page: the manifest of the ride in UC-1,
built through the island's own components with nothing of it written by hand, held against
`use-cases/uc-1/pod.json` for every field that file has.

What UC-1 leaves open (`«id»`) is this case's own, as are the answers of the calls the components take (the gateway,
GitHub, the cluster) and the claim the walk-through states in words: no docker, monitor-mode egress, no MCP, no
`specs` field. `command.order`, which that file gives in words, is compared as the order of the command's parts.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

import allure

from conftest import REPO, SPECS
from launch.argv import parse_launch
from launch.bundle import read_bundle
from launch.bundle_run import BundleRun
from launch.gateway_admit import PULL_PRELUDE, Reply, Request
from launch.launcher_admission import LauncherAdmission
from launch.pod_command import Dispatch, pod_command
from launch.pod_env import pod_env
from launch.pod_gate import Kubectl
from launch.pod_identity import pod_identity
from launch.pod_manifest import Manifest, pod_manifest
from launch.pod_place import pod_place
from launch.pod_setup import SetupInputs, pod_setup
from launch.recipe import choose_recipe

UC1 = SPECS / "use-cases" / "uc-1"
OPEN = {"«id»": "s-uc1", "«created_at + 14400 s»": "2026-12-24T04:00:00Z"}
NOW = datetime(2026, 12, 24, tzinfo=UTC)
FIXER = {"egress": {"enforce": False}}


def _data(name: str) -> dict:
    text = (UC1 / name).read_text(encoding="utf-8")
    for placeholder, value in OPEN.items():
        text = text.replace(placeholder, value)
    data = json.loads(text)
    data.pop("_comment", None)
    return data


def _ride() -> Manifest:
    """UC-1's steps ① to ⑤."""
    call = _data("argv.json")
    launch = parse_launch(call["argv"])
    params, repo, issue = launch.params, launch.repo, launch.params.task.removeprefix("issue-")
    row = json.loads((SPECS / "worlds" / "stacks" / "stack-platform.json").read_text(encoding="utf-8"))["row"]

    sent: list[Request] = []
    response = _data("admit-response.json")

    def gateway(request: Request) -> Reply:
        sent.append(request)
        return Reply(200, response)

    asked = LauncherAdmission(gateway, lambda _path: "the-case's-caller", lambda _sa: "unused").ask(
        {}, row, repo, params.task, round=params.round, recipe=params.recipe)
    assert asked.exit == 0, asked.admission.stderr
    assert [r.body for r in sent] == [_data("admit-request.json")]
    gw = asked.admission.outputs
    name = asked.admitted.bind.split("/")[2]

    comment = {"author_association": "COLLABORATOR", "user": {"login": "a-collaborator"}, "created_at": "2026-12-23T00:00:00Z"}
    answers = {
        f"GET /repos/teststuffstash/{repo}/issues/{issue}": {"title": "the case's issue", "body": "", "labels": []},
        f"GET /repos/teststuffstash/{repo}/issues/{issue}/comments?per_page=100":
            [comment | {"body": "first"}, comment | {"body": "second"}],
    }
    bundle = read_bundle(f"teststuffstash/{repo}", int(issue), "", None, answers.__getitem__, answers.__getitem__)
    assert "".join(f"{line}\n" for line in bundle.index) == (UC1 / "index.txt").read_text(encoding="utf-8")
    created = BundleRun(lambda _argv, _stdin: Kubectl(0), NOW.timestamp).create(repo, name, bundle)

    recipe = choose_recipe(params.recipe, [], "the case's card", lambda _path: False,
                           lambda path: (REPO / path).read_text(encoding="utf-8"), lambda _text: (0, ""), "lint")

    setup = pod_setup(
        SetupInputs(repo=repo, stack=row["name"], namespace=repo, pod=name, base="master", rail=gw["GW_RAIL"],
                    harness=gw["GW_HARNESS"], model=gw["GW_MODEL"], flags=call["argv"][1:], bundle=created.mode),
        lambda _ns: False, lambda _image: None, lambda: NOW,
    )
    dispatch = Dispatch(gw["GW_HARNESS"], gw["GW_WIRE_MODEL"], int(gw["GW_CONTEXT_TOKENS"]))
    return pod_manifest(
        lambda size: pod_identity(asked.admitted, gw["GW_SESSION_ID"], size),
        pod_env(asked.admitted, gw["GW_PULL_URL"], gw["GW_ENV_KEYS"].split(",")),
        pod_command(dispatch, recipe.text, issue, "master", None, "", None),
        pod_place(params.size, FIXER, gw["GW_HARNESS"], False),
        setup,
        created,
        {},
    )


def _volume_field(manifest: dict, name: str, field: str) -> object:
    spec = manifest["spec"]
    (volume,) = [v for v in spec["volumes"] if v["name"] == name]
    (mount,) = [m for m in spec["containers"][0]["volumeMounts"] if m["name"] == name]
    if field == "mountPath":
        return mount["mountPath"]
    if field == "configMap":
        return volume["configMap"]["name"]
    (source,) = volume["projected"]["sources"]
    return source["serviceAccountToken"][field]


def _part_patterns(order: list[str]) -> list[str]:
    """Each entry of `command.order`, as the pattern that finds that part in the command."""
    named = {
        "env pull prelude (exit 97 on failure)": "^" + re.escape(PULL_PRELUDE),
        "set +e": re.escape("set +e; { "),
        "pr-open install": re.escape("> /work/bin/pr-open; "),
        "opencode config (/tmp/opencode-session.json)": re.escape("> /tmp/opencode-session.json; "),
        "recipe write": re.escape("> /tmp/fix-recipe.yaml; "),
        "agent-finalize": re.escape("agent-finalize /tmp/run.log") + "$",
    }
    patterns = []
    for entry in order:
        if entry in named:
            patterns.append(named[entry])
        else:  # the harness's command, its prompt elided in the file
            head, tail = entry.split("'… ")
            patterns.append(re.escape(head) + "'[^']*" + re.escape(tail))
    return patterns


def test_the_manifest_of_uc_1_agrees_with_pod_json_in_every_field() -> None:
    with allure.step("given UC-1's dispatch, its admission and its bundle"):
        expected = _data("pod.json")
    with allure.step("when the island's components write the pod"):
        answer = _ride()
        allure.attach(answer.text, name="manifest", attachment_type=allure.attachment_type.JSON)
    manifest = answer.manifest
    assert set(expected) == {"metadata", "spec", "env", "volumes", "command"}, "a field of pod.json this case does not read"
    for part in ("metadata", "spec"):
        with allure.step(f"then {part} agrees"):
            assert {k: manifest[part][k] for k in expected[part]} == expected[part]
    with allure.step("then env agrees"):
        env = {e["name"]: e.get("value") for e in manifest["spec"]["containers"][0]["env"]}
        assert {k: env[k] for k in expected["env"]} == expected["env"]
    with allure.step("then volumes agree"):
        got = {name: {f: _volume_field(manifest, name, f) for f in fields} for name, fields in expected["volumes"].items()}
        assert got == expected["volumes"]
    with allure.step("then the command's parts stand in the order of command.order"):
        assert set(expected["command"]) == {"order"}
        command = manifest["spec"]["containers"][0]["args"][2]
        found = [re.search(p, command) for p in _part_patterns(expected["command"]["order"])]
        assert all(found), [e for e, m in zip(expected["command"]["order"], found, strict=True) if not m]
        starts = [m.start() for m in found]
        assert starts == sorted(starts) and len(set(starts)) == len(starts), starts
    with allure.step("then nothing was refused"):
        assert (answer.rc, answer.lines) == (0, ())
