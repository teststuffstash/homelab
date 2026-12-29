"""The rows of LAUNCH-MANIFEST-WHOLE — "What a ride's pod holds" (4), "Which image" (4), "How long a command may be"
(4) and "A name given twice" (3): one case per row, id = the row's description, every cell read from
specs/pod-manifest.md at collection. Every part of a ride is made by its own component."""

from __future__ import annotations

from dataclasses import replace

import allure
import jsonschema
import pytest
from pod_manifest_rows import (
    IMAGE_ROWS,
    LENGTH_ROWS,
    POD,
    RIDE_ROWS,
    SCHEMA,
    TWICE_ROWS,
    of_length,
    parts,
    ride,
    variable,
)

from conftest import rule
from launch.pod_manifest import NameTwice


def _cases(rows):
    return [pytest.param(i, marks=rule("LAUNCH-MANIFEST-WHOLE"), id=i) for i in rows]


@pytest.mark.parametrize("case_id", _cases(RIDE_ROWS))
def test_what_a_rides_pod_holds(case_id: str) -> None:
    row = RIDE_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given a ride with {row['ride']}, docker {row['docker']}"):
        p = ride(row["ride"], row["docker"] == "yes")
    with allure.step("when the parts are joined"):
        answer = p.join()
    spec = answer.manifest["spec"]
    containers = [c["name"] for c in [*spec.get("initContainers", []), *spec["containers"]]]
    volumes = [v["name"] for v in spec["volumes"]]
    (agent,) = spec["containers"]
    with allure.step(f"then the containers are {row['containers?']}"):
        assert ", ".join(containers) == row["containers?"]
    with allure.step(f"then the volumes are {row['volumes?']}"):
        assert sorted(volumes) == sorted(row["volumes?"].split(", "))
    with allure.step(f"then telemetry is {row['telemetry?']}"):
        has = any(e["name"] == "CLAUDE_CODE_ENABLE_TELEMETRY" for e in agent["env"])
        assert ("yes" if has else "no") == row["telemetry?"]
    with allure.step("then every mount of the agent names a volume of the pod"):
        assert {m["name"] for m in agent["volumeMounts"]} <= set(volumes)
    with allure.step("then the launch goes on and the answer validates against pod-manifest.schema.json"):
        assert (answer.rc, answer.lines) == (0, ())
        jsonschema.validate({"manifest": answer.manifest, "rc": answer.rc, "lines": list(answer.lines)}, SCHEMA)


@pytest.mark.parametrize("case_id", _cases(IMAGE_ROWS))
def test_which_image(case_id: str) -> None:
    row = IMAGE_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    knobs = {name: variable(row[name]) for name in ("HARNESS_IMAGE", "AGENT_BASE_IMAGE") if variable(row[name]) is not None}
    with allure.step(f"given the launcher variables {knobs}"):
        p = parts()
    with allure.step("when the parts are joined"):
        answer = p.join(knobs=knobs)
    with allure.step(f"then the image is {row['image?']}"):
        assert answer.manifest["spec"]["containers"][0]["image"] == row["image?"]


@pytest.mark.parametrize("case_id", _cases(LENGTH_ROWS))
def test_how_long_a_command_may_be(case_id: str) -> None:
    row = LENGTH_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    length, rc = int(row["bytes"]), int(row["rc?"])
    with allure.step(f"given a command of {length} bytes for the pod {POD}"):
        p = of_length(parts(), length)
    with allure.step("when the parts are joined"):
        answer = p.join()
    with allure.step(f"then the exit is {rc}"):
        assert answer.rc == rc
    with allure.step(f"then the line is {row['line?']}"):
        assert answer.lines == (() if row["line?"] == "—" else (row["line?"],))
    with allure.step("then a manifest is answered exactly when the launch goes on, with a command of that length"):
        if rc == 0:
            assert len(answer.manifest["spec"]["containers"][0]["args"][2].encode("utf-8")) == length
        else:
            assert answer.manifest is None
    with allure.step("then the answer validates against pod-manifest.schema.json"):
        jsonschema.validate({"manifest": answer.manifest, "rc": answer.rc, "lines": list(answer.lines)}, SCHEMA)


def _given_twice(cell: str):
    """A ride whose node part gives again what another part gives already."""
    p = parts()
    kind, name = cell.removeprefix("the ").split(" ", 1)
    extra = {
        "variable": {"env": [{"name": name, "value": "again"}]},
        "volume": {"volumes": [{"name": name, "emptyDir": {}}]},
        "path": {"volume_mounts": [{"name": "gateway-token", "mountPath": name}]},
    }[kind]
    return p, replace(p.place, **extra), name


@pytest.mark.parametrize("case_id", _cases(TWICE_ROWS))
def test_a_name_given_twice(case_id: str) -> None:
    row = TWICE_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given two parts that both give {row['twice']}"):
        p, place, name = _given_twice(row["twice"])
    with allure.step("when the parts are joined"):
        with pytest.raises(NameTwice) as error:
            p.join(place=place)
    with allure.step(f"then the answer is {row['answer?']}"):
        assert row["answer?"] == f"an error that names {name}"
        assert name in str(error.value)
        jsonschema.validate({"error": {"kind": error.value.kind, "name": error.value.name}}, SCHEMA)
