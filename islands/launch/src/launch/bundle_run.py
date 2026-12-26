"""The bundle's ConfigMap — made, given to the pod, removed — LAUNCH-BUNDLE-RUN (specs/bundle-run.md).

`BundleRun(kubectl, now)` takes the injected `kubectl` call (`pod_gate.KubectlRun`) and the clock (seconds
since the epoch). `create(namespace, pod, bundle)` makes the bundle's ConfigMap (clearing a stale one of the
same name, once), answers how the bundle arrives through `delivery.deliver` and the text the fallback puts in
the pod's command, and the lines the launcher prints. `settle(namespace, pod, created, pod_state)` is what
follows: the pod takes the ConfigMap over once it exists, a launch that ends without a pod removes it.

Nothing here reads the environment, prints or ends a process; the exit code of a launch is the caller's.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from launch.bundle import Bundle
from launch.delivery import deliver
from launch.pod_gate import Kubectl, KubectlRun

ORPHAN_AGE_S = 900
_FINISHED = ("Succeeded", "Failed")
_P = "→ context pre-fetch:"


@dataclass(frozen=True)
class Created:
    mode: str  # "configmap" | "argv-fallback"
    command_text: str  # the text in front of the pod's command; "" when the bundle is a ConfigMap
    lines: tuple[str, ...]  # the lines printed, in order
    configmap: dict[str, Any]  # the object that was sent
    made: bool  # this launch made the ConfigMap (the fallback leaves the one it met)
    index: tuple[str, ...]  # delivery's index lines


def configmap_name(pod: str) -> str:
    return f"{pod}-context"


def _manifest(namespace: str, pod: str, bundle: Bundle) -> dict[str, Any]:
    return {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"name": configmap_name(pod), "namespace": namespace},
        "data": dict(bundle.files),
    }


def _b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def _first_line(text: str) -> str:
    lines = text.splitlines()
    return lines[0] if lines else ""


class BundleRun:
    def __init__(self, kubectl: KubectlRun, now: Callable[[], float]) -> None:
        self.kubectl = kubectl
        self.now = now

    def _n(self, namespace: str, *args: str) -> list[str]:
        return ["kubectl", "-n", namespace, *args]

    def _create(self, namespace: str, manifest: str) -> Kubectl:
        return self.kubectl(self._n(namespace, "create", "-f", "-"), manifest)

    def _delete(self, namespace: str, name: str) -> None:
        self.kubectl(self._n(namespace, "delete", "configmap", name, "--ignore-not-found"), None)

    def _stale(self, namespace: str, pod: str, name: str) -> tuple[str, str] | None:
        """(the pod's phase or "absent", why) when the existing ConfigMap is stale; None = leave it."""
        read = self.kubectl(
            self._n(namespace, "get", "pod", pod, "--ignore-not-found", "-o", "jsonpath={.status.phase}"), None
        )
        if read.rc != 0:
            return None
        phase = read.stdout.strip()
        if phase and phase not in _FINISHED:
            return None
        cm = self.kubectl(self._n(namespace, "get", "configmap", name, "--ignore-not-found", "-o", "json"), None)
        if cm.rc != 0 or not cm.stdout.strip():
            return None
        try:
            meta = json.loads(cm.stdout)["metadata"]
            owners = [o["name"] for o in meta.get("ownerReferences") or [] if o.get("kind") == "Pod"]
            born = meta.get("creationTimestamp")
        except (ValueError, KeyError, TypeError):
            return None
        shown = phase or "absent"
        if owners and owners[0] == pod:
            return shown, "bundle owned by it"
        if not owners and isinstance(born, str):
            try:
                age = self.now() - datetime.fromisoformat(born).replace(tzinfo=UTC).timestamp()
            except ValueError:
                return None
            if age >= ORPHAN_AGE_S:
                return shown, f"bundle has no Pod owner, created {born}, older than {ORPHAN_AGE_S}s"
        return None

    def create(self, namespace: str, pod: str, bundle: Bundle) -> Created:
        name = configmap_name(pod)
        configmap = _manifest(namespace, pod, bundle)
        manifest = json.dumps(configmap) + "\n"
        lines: list[str] = []
        state = {"made": False, "error": ""}

        def create_configmap() -> bool:
            answer = self._create(namespace, manifest)
            if answer.rc == 0:
                state["made"] = True
                return True
            error = answer.stderr or answer.stdout
            if "AlreadyExists" in error:
                stale = self._stale(namespace, pod, name)
                if stale is not None:
                    phase, why = stale
                    lines.append(
                        f"{_P} ConfigMap {name} already exists (same-key pod {pod} {phase}, {why})"
                        " — a stale bundle; deleting it and recreating once"
                    )
                    self._delete(namespace, name)
                    answer = self._create(namespace, manifest)
                    if answer.rc == 0:
                        state["made"] = True
                        return True
                    error = answer.stderr or answer.stdout
            state["error"] = _first_line(error)
            return False

        delivery = deliver("bundle", list(bundle.index), create_configmap)
        if delivery.mode == "configmap":
            lines.append(f"{_P} bundle written to ConfigMap {name} in ns {namespace} (off argv)")
            return Created("configmap", "", tuple(lines), configmap, True, delivery.index)
        suffix = f": {state['error']}" if state["error"] else ""
        lines.append(f"{_P} ConfigMap creation failed — falling back to argv delivery{suffix}")
        texts = dict(bundle.files)
        texts["index.txt"] = "".join(f"{ln}\n" for ln in delivery.index)
        text = "mkdir -p /work/context; " + "".join(
            f"printf '%s' '{_b64(texts[f])}' | base64 -d > /work/context/{f}; " for f in delivery.argv_files
        )
        return Created("argv-fallback", text, tuple(lines), configmap, False, delivery.index)

    def settle(self, namespace: str, pod: str, created: Created, pod_state: str) -> tuple[str, ...]:
        """After the launch: `pod_state` = `created`, `never tried`, `stays` or `removed`. Answers the lines printed."""
        name = configmap_name(pod)
        if pod_state == "created":
            if created.mode != "configmap":
                return ()
            uid = self.kubectl(self._n(namespace, "get", "pod", pod, "-o", "jsonpath={.metadata.uid}"), None)
            failed = f"{_P} ownerReference patch failed — {name} stays until a later launch of the same key finds it stale"
            if uid.rc != 0 or not uid.stdout.strip():
                return (failed,)
            owner = {"apiVersion": "v1", "kind": "Pod", "name": pod, "uid": uid.stdout.strip(), "blockOwnerDeletion": False}
            patch = json.dumps({"metadata": {"ownerReferences": [owner]}})
            done = self.kubectl(self._n(namespace, "patch", "configmap", name, "--type=merge", "-p", patch), None)
            return () if done.rc == 0 else (failed,)
        if pod_state in ("never tried", "removed") and created.made:
            self._delete(namespace, name)
        return ()
