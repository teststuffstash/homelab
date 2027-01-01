"""The 4 rows of LAUNCH-PLACE-DOCKER "What a Docker ride adds" and the 2 of "What the kernel log reader copies" — one
case per row, id = the row's description. No case starts a daemon: the reader's rows run the sidecar's own function
over the log the row gives."""

from __future__ import annotations

import json
import shutil
import subprocess

import allure
import jsonschema
import pytest
from pod_place_rows import DOCKER_ROWS, KMSG_ROWS, claim, pairs, parts, yes

from conftest import SPECS, rule
from launch.pod_place import dind_script, pod_place

SCHEMA = json.loads((SPECS / "pod-place.schema.json").read_text(encoding="utf-8"))
ADDRESSES = ("NIX_CACHE_URL", "REGISTRY_MIRROR_DOCKER_IO", "REGISTRY_MIRROR_GHCR", "REGISTRY_MIRROR_MCR")


@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PLACE-DOCKER"), id=i) for i in DOCKER_ROWS])
def test_what_a_docker_ride_adds(case_id: str) -> None:
    row = DOCKER_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    with allure.step(f"given docker {row['docker']}, variables {row['variables']}"):
        place = pod_place(None, claim("—", ride_memory=row["rideMemory"]), "claude", yes(row["docker"]),
                          pairs(row["variables"]))
    answer = place.schema()
    with allure.step(f"then the runtime class is {row['runtime?']}"):
        assert answer["spec"].get("runtimeClassName", "—") == row["runtime?"]
    with allure.step(f"then the init container dind has the image {row['image?']}"):
        inits = answer["spec"].get("initContainers", [])
        assert [c["image"] for c in inits] == ([] if row["image?"] == "—" else [row["image?"]])
        assert all(c["name"] == "dind" and c["restartPolicy"] == "Always" and c["securityContext"] == {"privileged": True} for c in inits)
    with allure.step(f"then the volumes are {row['volumes?']}"):
        assert [v["name"] for v in answer["spec"].get("volumes", [])] == ([] if row["volumes?"] == "—" else parts(row["volumes?"]))
    with allure.step(f"then the agent's addresses are {row['addresses?']}"):
        env = {e["name"]: e["value"] for e in answer["container"].get("env", [])}
        if row["addresses?"] == "—":
            assert env == {}
        else:
            assert tuple(env) == ("DOCKER_HOST", "BUILDKITD_TOML", *ADDRESSES)
            assert [env[n] for n in ADDRESSES] == parts(row["addresses?"])
    with allure.step("then the answer validates against pod-place.schema.json"):
        jsonschema.validate(answer, SCHEMA)


def _read_log(lines: list[str], tmp_path) -> tuple[list[str], list[str]]:
    """Run the sidecar's own reader function (extracted from `dind_script`) over `lines`: (its stdout, the file's lines)."""
    script = dind_script("", "", "").splitlines()
    start = next(i for i, ln in enumerate(script) if ln.startswith("guest_kmsg_reader()"))
    function = "\n".join(script[start:next(i for i in range(start, len(script)) if script[i] == "}") + 1])
    out = tmp_path / "guest-kmsg.log"
    proc = subprocess.run(["bash", "-c", f'{function}\nguest_kmsg_reader "$1"', "bash", str(out)],
                          input="".join(f"{ln}\n" for ln in lines), capture_output=True, text=True, check=True)
    return proc.stdout.splitlines(), out.read_text(encoding="utf-8").splitlines() if out.exists() else []


@pytest.mark.skipif(shutil.which("awk") is None, reason="the sidecar's reader is awk")
@pytest.mark.parametrize("case_id", [pytest.param(i, marks=rule("LAUNCH-PLACE-DOCKER"), id=i) for i in KMSG_ROWS])
def test_what_the_kernel_log_reader_copies(case_id: str, tmp_path) -> None:
    row = KMSG_ROWS[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    log, copied = row["log"].split(" ⏎ "), row["copied?"].split(" ⏎ ")
    with allure.step(f"given a log of {len(log)} lines"):
        stdout, file = _read_log(log, tmp_path)
    with allure.step(f"then the file holds {len(copied)} records"):
        assert file == copied
    with allure.step("then the output holds the same records, each after `guest-kmsg: `"):
        assert stdout == [f"guest-kmsg: {r}" for r in copied]
