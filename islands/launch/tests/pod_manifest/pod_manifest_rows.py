"""The rows of LAUNCH-MANIFEST-WHOLE, read from specs/pod-manifest.md at collection (rule 1), and the parts of a ride
made by the island's own components, which a row's cells then vary."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from conftest import SPECS
from launch.bundle import assemble
from launch.bundle_run import BundleRun, Created
from launch.directive import Directive
from launch.launcher_admission import Admitted
from launch.pod_command import Dispatch, PodCommand, pod_command
from launch.pod_env import PodEnv, pod_env
from launch.pod_gate import Kubectl
from launch.pod_identity import PodIdentity, pod_identity
from launch.pod_manifest import Manifest, pod_manifest
from launch.pod_place import Place, pod_place
from launch.pod_setup import PodSetup, SetupInputs, pod_setup
from page import Row, table_under

PAGE = SPECS / "pod-manifest.md"
SCHEMA = json.loads((SPECS / "pod-manifest.schema.json").read_text(encoding="utf-8"))
RIDE_ROWS = {r.id: r for r in table_under("What a ride's pod holds", PAGE)}
IMAGE_ROWS = {r.id: r for r in table_under("Which image", PAGE)}
LENGTH_ROWS = {r.id: r for r in table_under("How long a command may be", PAGE)}
TWICE_ROWS = {r.id: r for r in table_under("A name given twice", PAGE)}

NOW = datetime(2026, 12, 24, 0, 0, 0, tzinfo=UTC)
POD = "agent-homelab-issue-42-r1"
ADMITTED = Admitted({}, f"homelab/agentstack-worker/{POD}", "unused")
FLAGS = ["--task", "issue-42", "--round", "1", "--recipe", ".agents/fix.yaml"]
RAILS = {"claude": "anthropic", "opencode": "opencode", "goose": "openrouter"}
RECIPE = "title: the case's own recipe\n"
PULL_URL = "http://agent-gateway.agent-egress.svc.cluster.local:8080/sessions/s-1/env"


@dataclass
class Parts:
    """What `pod_manifest` takes, each made by its own component."""

    identity: Callable[[str], PodIdentity]
    access: PodEnv
    command: PodCommand
    place: Place
    setup: PodSetup
    bundle: Created | None
    knobs: dict[str, str]

    def join(self, **changes: Any) -> Manifest:
        p = replace(self, **changes)
        return pod_manifest(p.identity, p.access, p.command, p.place, p.setup, p.bundle, p.knobs)


def bundle_of(mode: str) -> Created:
    """The bundle's ConfigMap made (`configmap`), or refused, so the bundle travels in the command."""
    answer = Kubectl(0) if mode == "configmap" else Kubectl(1, "", "Error from server (Forbidden): configmaps is forbidden")
    bundle = assemble(Directive("# Issue #42\n"), None, None)
    return BundleRun(lambda _argv, _stdin: answer, NOW.timestamp).create("homelab", POD, bundle)


def parts(harness: str = "claude", docker: bool = False, uv: bool = False, served: bool = False,
          mode: str = "configmap", size: str | None = None, flags: list[str] | None = None,
          fixer: dict | None = None, egress_profile: str | None = None, images: tuple = (),
          process_image: str | None = None) -> Parts:
    created = bundle_of(mode)
    setup = pod_setup(
        SetupInputs(repo="homelab", stack="platform", namespace="homelab", pod=POD, base="master", rail=RAILS[harness],
                    harness=harness, model="the-model", flags=flags or FLAGS, egress_profile=egress_profile,
                    images=images, process_image=process_image, bundle=created.mode),
        lambda _ns: uv, lambda _image: "sha256:" + "b" * 64 if served else None, lambda: NOW,
    )
    return Parts(
        identity=lambda cls: pod_identity(ADMITTED, "s-1", cls),
        access=pod_env(ADMITTED, PULL_URL, ["ANTHROPIC_MODEL"]),
        command=pod_command(Dispatch(harness, "the-model"), RECIPE, "42", "master", None, "", None),
        place=pod_place(size, fixer, harness, docker),
        setup=setup,
        bundle=created,
        knobs={},
    )


def ride(cell: str, docker: bool) -> Parts:
    """The `ride` cell: `harness <name>`, then what differs from the legend's ride."""
    head, *rest = cell.split(", ")
    known = {"uv cache there", "stack devbox cache served", "bundle in the command"}
    assert head.startswith("harness ") and set(rest) <= known, cell
    return parts(harness=head.removeprefix("harness "), docker=docker, uv="uv cache there" in rest,
                 served="stack devbox cache served" in rest,
                 mode="argv-fallback" if "bundle in the command" in rest else "configmap")


def command_of(manifest: dict) -> str:
    return manifest["spec"]["containers"][0]["args"][2]


def of_length(p: Parts, length: int) -> Parts:
    """The same ride with the bundle's text padded until the command is `length` bytes."""
    short = len(command_of(p.join().manifest).encode("utf-8"))
    return replace(p, bundle=replace(p.bundle, command_text=p.bundle.command_text + "x" * (length - short)))


def variable(cell: str) -> str | None:
    """A launcher variable's cell: `—` = not set, `''` = set and empty."""
    return None if cell == "—" else "" if cell == "''" else cell


def missing_and_extra(rows: dict[str, Row], cases: set[str]) -> tuple[set[str], set[str]]:
    """(rows without a case, cases without a row)."""
    return set(rows) - cases, cases - set(rows)
