"""The rows of LAUNCH-BUNDLE-RUN — one case per row of the page's three tables, id = the row's description.
Every cell is read from the page at collection; the `kubectl` is the row's world and a call the row does not
list shows as a difference in the calls."""

from __future__ import annotations

import allure
import pytest
from bundle_run_rows import (
    AFTER_ROWS,
    BUNDLE,
    COMMAND_ROWS,
    CREATE_ROWS,
    DASH,
    ERRORS,
    NAME,
    NAMESPACE,
    NOW,
    POD,
    World,
    listed,
    mode_word,
    stamp,
)

from conftest import rule
from launch.bundle_run import BundleRun, Created


def _make(world: World) -> Created:
    return BundleRun(world, lambda: NOW).create(NAMESPACE, POD, BUNDLE)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-BUNDLE-RUN"), id=i) for i in CREATE_ROWS])
def test_what_the_create_meets(case_id: str) -> None:
    row = CREATE_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    creates = [row["create"]] + ([row["second create"]] if row["second create"] != DASH else [])
    world = World(creates, row["pod"], row["bundle"])
    with allure.step(f"when the create answers {row['create']}, the pod {row['pod']}, the bundle {row['bundle']}"):
        created = _make(world)
    with allure.step(f"then the calls are {row['calls?']}"):
        assert world.names() == listed(row["calls?"])
    with allure.step(f"then the bundle arrives as {row['mode?']}"):
        assert created.mode == mode_word(row["mode?"])
    with allure.step(f"then the stale line says {row['stale?']}"):
        stale = [ln for ln in created.lines if "a stale bundle" in ln]
        if row["stale?"] == DASH:
            assert stale == []
        else:
            phase = "absent" if row["pod"] == "none" else row["pod"]
            why = row["stale?"].replace("<t>", stamp(int(row["bundle"].rsplit(", ", 1)[1])))
            assert stale == [
                f"→ context pre-fetch: ConfigMap {NAME} already exists (same-key pod {POD} {phase}, {why})"
                " — a stale bundle; deleting it and recreating once"
            ]
    with allure.step(f"then the last line is {row['last?']}"):
        last = row["last?"]
        if last == "written":
            want = f"→ context pre-fetch: bundle written to ConfigMap {NAME} in ns {NAMESPACE} (off argv)"
        else:
            kind = last.split(": ", 1)[1]
            want = f"→ context pre-fetch: ConfigMap creation failed — falling back to argv delivery: {ERRORS[kind]}"
        assert created.lines[-1] == want
    with allure.step("then the create is sent with the ConfigMap on standard input"):
        creates_sent = [(a, s) for a, s in world.calls if "create" in a]
        assert all(a == ["kubectl", "-n", NAMESPACE, "create", "-f", "-"] for a, _ in creates_sent)
        import json
        for _, stdin in creates_sent:
            sent = json.loads(stdin)
            assert sent["metadata"] == {"name": NAME, "namespace": NAMESPACE}
            assert sent["data"] == dict(BUNDLE.files)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-BUNDLE-RUN"), id=i) for i in COMMAND_ROWS])
def test_what_the_command_writes(case_id: str) -> None:
    row = COMMAND_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    world = World(["ok" if row["mode"] == "ConfigMap" else "forbidden"])
    with allure.step(f"given a bundle that arrives as {row['mode']}"):
        created = _make(world)
    with allure.step(f"then the text for the command is {row['text?']}"):
        want = "" if row["text?"] == DASH else row["text?"].replace("\\|", "|")
        assert created.command_text == want


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-BUNDLE-RUN"), id=i) for i in AFTER_ROWS])
def test_what_becomes_of_the_configmap(case_id: str) -> None:
    row = AFTER_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    made = _make(World(["ok" if row["mode"] == "ConfigMap" else "forbidden"]))
    world = World([], uid=row["uid read"], patch=row["patch"])
    with allure.step(f"when the launch goes on as {row['pod']}"):
        lines = BundleRun(world, lambda: NOW).settle(NAMESPACE, POD, made, row["pod"])
    with allure.step(f"then the calls are {row['calls?']}"):
        assert world.names() == listed(row["calls?"])
    with allure.step(f"then the line is {row['line?']}"):
        if row["line?"] == DASH:
            assert lines == ()
        else:
            assert row["line?"] == "patch failed"
            assert lines == (
                f"→ context pre-fetch: ownerReference patch failed — {NAME} stays until a later launch of the same key finds it stale",
            )
    with allure.step("then each call is the page's"):
        for argv, _ in world.calls:
            if "delete" in argv:
                assert argv == ["kubectl", "-n", NAMESPACE, "delete", "configmap", NAME, "--ignore-not-found"]
            if "patch" in argv:
                assert argv[:8] == ["kubectl", "-n", NAMESPACE, "patch", "configmap", NAME, "--type=merge", "-p"]
                import json
                ref = json.loads(argv[8])["metadata"]["ownerReferences"]
                assert ref == [{"apiVersion": "v1", "kind": "Pod", "name": POD, "uid": "0f1e2d3c", "blockOwnerDeletion": False}]
