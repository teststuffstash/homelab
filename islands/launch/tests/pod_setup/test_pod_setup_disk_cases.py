"""The rows of LAUNCH-SETUP-DISK — "What the pod mounts" (7) and "Which repos are cloned beside the ride's own" (2):
one case per row, id = the row's description. Every cell is read from specs/pod-setup.md at collection; what the
component answers validates against `volumes`, `mounts`, `clones` and `lines` of `pod-setup.schema.json`. The cluster
read and the registry question are the case's own."""

from __future__ import annotations

import allure
import jsonschema
import pytest
from pod_setup_rows import CLONE_ROWS, MOUNT_ROWS, NOW, PROCESS_IMAGE, SCHEMA, inputs, optional, run

from conftest import rule
from launch.pod_setup import PodSetup, SetupInputs, pod_setup

BUNDLE = {"ConfigMap": "configmap", "command": "argv-fallback", "none": "none"}


def _images(cell: str) -> tuple[list[tuple[str, str, str, str]], str | None]:
    entries: list[tuple[str, str, str, str]] = []
    process = None
    for part in ([] if cell == "—" else cell.split(", ")):
        if part == "process mounted":
            process = PROCESS_IMAGE
            continue
        name, path, outcome = part.split(" ", 2)
        entries.append((name, path, f"ghcr.io/teststuffstash/{name}@sha256:" + "c" * 64, outcome))
    return entries, process


def _mounts(setup: PodSetup) -> str:
    return ", ".join(f"{m['name']} {m['mountPath']}" + (" ro" if m.get("readOnly") else "") for m in setup.mounts) or "none"


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SETUP-DISK"), id=i) for i in MOUNT_ROWS])
def test_what_the_pod_mounts(case_id: str) -> None:
    row = MOUNT_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    images, process = _images(row["images"])
    knobs = {"AGENT_STACK_CACHE": "0"} if row["stack cache"] == "off" else {}
    asked: list[str] = []

    def manifest(image: str) -> str | None:
        asked.append(image)
        return "sha256:" + "b" * 64 if row["stack cache"] == "served" else None

    def uv_claim(_ns: str) -> bool:
        if row["uv claim"] == "fails":
            raise OSError("the cluster read failed")
        return row["uv claim"] == "there"

    with allure.step(f"given the claim {row['uv claim']}, the stack cache {row['stack cache']}, the images {row['images']}"):
        i: SetupInputs = inputs(knobs=knobs, images=images, process_image=process, bundle=BUNDLE[row["bundle"]])
        setup: PodSetup = pod_setup(i, uv_claim, manifest, lambda: NOW)
    with allure.step(f"then it mounts {row['mounts?']}"):
        assert _mounts(setup) == row["mounts?"]
    with allure.step(f"then UV_CACHE_DIR is {row['UV_CACHE_DIR?']}"):
        assert setup.tools.get("UV_CACHE_DIR") == optional(row["UV_CACHE_DIR?"])
    with allure.step(f"then the lines are {row['lines?']}"):
        assert setup.lines == ([] if row["lines?"] == "—" else [row["lines?"]])
    if row["stack cache"] == "off":
        with allure.step("then the registry was not asked"):
            assert asked == []
    with allure.step("then the answer validates against pod-setup.schema.json"):
        jsonschema.validate({k: setup.schema_answer()[k] for k in ("volumes", "mounts", "lines")}, SCHEMA)


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-SETUP-DISK"), id=i) for i in CLONE_ROWS])
def test_which_repos_are_cloned(case_id: str) -> None:
    row = CLONE_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    flags: list[str] = []
    for url in ([] if row["flags"] == "—" else row["flags"].split(", ")):
        flags += ["--context-repo", url]
    with allure.step(f"given a ride of {row['repo']} with the context repos {row['flags']}"):
        setup = run(inputs(repo=row["repo"], flags=[*inputs().flags, *flags]))
    expected = "" if row["clones?"] == "—" else row["clones?"].replace("\\|", "|")
    with allure.step("then the commands before the harness are the row's"):
        assert setup.clones == expected
    with allure.step("then the answer validates against pod-setup.schema.json"):
        jsonschema.validate({"clones": setup.clones}, SCHEMA)
