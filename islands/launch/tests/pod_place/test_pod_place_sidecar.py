"""The dind sidecar's script, read out of `agents/agent-session.sh` and held against the island's (Acceptance 4 of
#5213). The file is read, never edited. No case carries a `rule()` label: the page says no row holds these steps.

The old text is the lines between `args:` / `- |` and `volumeMounts:` of the heredoc that starts at
`DIND_CONTAINER="$(cat <<'DIND'`. Its placeholders are resolved the way the launcher resolves them for the default
addresses; comments, blank lines and leading white space are dropped on both sides. What remains must be the same
commands in the same order — except the path of `buildkitd.toml`, which is the page's (`/run/buildkitd.toml`, where the
old text writes `/docker-run/buildkitd.toml`, a path the sidecar does not mount).
"""

from __future__ import annotations

import re

import allure
import pytest

from conftest import REPO
from launch.pod_place import (
    DEFAULT_MIRROR_DOCKER_IO,
    DEFAULT_MIRROR_GHCR,
    DEFAULT_MIRROR_MCR,
    dind_script,
    pod_place,
)

OLD = REPO / "agents" / "agent-session.sh"
TOML_OLD, TOML_NEW = "> /docker-run/buildkitd.toml", "> /run/buildkitd.toml"


def old_script() -> str:
    src = OLD.read_text(encoding="utf-8")
    heredoc = src.split("DIND_CONTAINER=\"$(cat <<'DIND'\n", 1)[1].split("\nDIND\n", 1)[0]
    body = heredoc.split("        - |\n", 1)[1].split("      volumeMounts:", 1)[0]
    return body


def commands(text: str) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]


def resolved(text: str, hub: str, ghcr: str, mcr: str) -> str:
    for placeholder, value in (("__MIRROR_DOCKER_IO__", hub), ("__MIRROR_HOST__", hub.removeprefix("http://")),
                               ("__MIRROR_GHCR_HOST__", ghcr.removeprefix("http://")), ("__MIRROR_MCR_HOST__", mcr.removeprefix("http://"))):
        text = text.replace(placeholder, value)
    return text


def test_the_old_text_is_found_and_has_its_placeholders() -> None:
    old = old_script()
    assert "dockerd-entrypoint.sh" in old and old.count(TOML_OLD) == 1
    assert {"__MIRROR_DOCKER_IO__", "__MIRROR_HOST__", "__MIRROR_GHCR_HOST__", "__MIRROR_MCR_HOST__"} <= set(re.findall(r"__[A-Z_]+__", old))


@pytest.mark.parametrize("addresses", [
    (DEFAULT_MIRROR_DOCKER_IO, DEFAULT_MIRROR_GHCR, DEFAULT_MIRROR_MCR),
    ("http://hub.invalid:5000", "http://ghcr.invalid", "http://mcr.invalid"),
    ("", "", ""),
], ids=["the default addresses", "other addresses", "empty addresses"])
def test_the_island_runs_the_same_commands_in_the_same_order(addresses) -> None:
    old = resolved(old_script().replace(TOML_OLD, TOML_NEW), *addresses)
    new = dind_script(*addresses)
    allure.attach("\n".join(commands(new)), name="the island's commands", attachment_type=allure.attachment_type.TEXT)
    assert commands(new) == commands(old)
    assert not re.findall(r"__[A-Z_]+__", new)


def test_the_one_difference_is_the_path_of_buildkitd_toml() -> None:
    old = resolved(old_script(), DEFAULT_MIRROR_DOCKER_IO, DEFAULT_MIRROR_GHCR, DEFAULT_MIRROR_MCR)
    new = dind_script(DEFAULT_MIRROR_DOCKER_IO, DEFAULT_MIRROR_GHCR, DEFAULT_MIRROR_MCR)
    diff = [(a, b) for a, b in zip(commands(old), commands(new), strict=True) if a != b]
    assert diff == [("> /docker-run/buildkitd.toml", "> /run/buildkitd.toml")]


def test_the_script_is_the_pods_and_its_volumes_are_the_ones_it_names() -> None:
    sidecar = pod_place(None, {}, "claude", True).init_containers[0]
    assert sidecar["args"] == [dind_script(DEFAULT_MIRROR_DOCKER_IO, DEFAULT_MIRROR_GHCR, DEFAULT_MIRROR_MCR)] and sidecar["command"] == ["sh", "-c"]
    assert sidecar["volumeMounts"] == [{"name": "docker-run", "mountPath": "/run"}]
    assert sidecar["volumeDevices"] == [{"name": "docker-lib", "devicePath": "/dev/docker-scratch"}]
    assert "/dev/docker-scratch" in sidecar["args"][0] and "/run/guest-kmsg.log" in sidecar["args"][0]


def test_the_socket_volume_is_in_memory() -> None:
    volumes = pod_place(None, {}, "claude", True).volumes
    assert {"name": "docker-run", "emptyDir": {"medium": "Memory"}} in volumes


def test_a_changed_command_would_be_found() -> None:
    old = resolved(old_script().replace(TOML_OLD, TOML_NEW), DEFAULT_MIRROR_DOCKER_IO, DEFAULT_MIRROR_GHCR, DEFAULT_MIRROR_MCR)
    changed = old.replace("mkfs.ext4 -q", "mkfs.ext4")
    assert changed != old and commands(changed) != commands(dind_script(DEFAULT_MIRROR_DOCKER_IO, DEFAULT_MIRROR_GHCR, DEFAULT_MIRROR_MCR))
