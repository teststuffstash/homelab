"""What a ride's pod is given beside its model access and git — LAUNCH-SETUP-TOOLS, -REPORT and -DISK (specs/pod-setup.md).

`pod_setup(inputs, uv_claim, manifest, clock)` answers a `PodSetup`:

- `tools` — the variables that stop a tool calling home, point it at a copy inside the network or lift a limit,
  the four of a python-profile ride, and `UV_CACHE_DIR` with the uv cache's claim;
- `report` — what `agent-finalize` reads: who the ride is, what it runs on, where its record goes (the two
  transcript keys are references to the Secret `agent-transcripts-s3`, never values), `telemetry` — Claude Code's
  seven variables on a `claude` ride — and the pod's `annotations`;
- `volumes`, `mounts`, `clones` and `lines` — the caches, the claim's image volumes, the spec process, the bundle,
  and the context repos cloned before the harness.

Nothing here reads the environment, makes a call of its own or ends a process. The three calls are injected:

- `uv_claim(namespace) -> bool` — whether the namespace has the claim `agent-uv-cache` (a read that raises is a claim
  that is not there);
- `manifest(image) -> str | None` — the registry question (`card_reads.registry_manifest`): the digest, or `None`
  when no anonymously served manifest exists;
- `clock() -> datetime` — the launcher's clock, read once: the dispatch epoch and an ad hoc task's stamp.

The old OpenRouter values (`AGENT_REPORT_URL`, `AGENT_SESSION_KEY`, `OPENROUTER_KEY_HASH`) are not given.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from launch.argv import Refusal, parse_argv, task
from launch.pod_command import quote

DEFAULT_TURNS = "200"
NPM_CACHE = "http://npm-cache.teststuff.net/"
PYPI_CACHE = "http://192.168.40.34/simple/"
DEVBOX_SEARCH = "http://192.168.40.27"
NIX_CONFIG = "experimental-features = nix-command flakes\nflake-registry ="
PUSHGATEWAY = "http://prometheus-pushgateway.monitoring.svc.cluster.local:9091"
TS_ENDPOINT = "http://garage.garage.svc.cluster.local:3900"
TS_BUCKET = "agent-transcripts"
TS_SECRET = "agent-transcripts-s3"
OTEL_ENDPOINT = "http://otel-collector.monitoring.svc.cluster.local:4318"
STRUCK_MODEL = "agent.teststuff.net/struck-model"
SNIPPETS = "/mnt/snippets"
STACK_CACHE_ABSENT = (
    "→ stack devbox-cache absent for {repo} (no public :latest at ghcr) — cold bring-up "
    "(FU-096: publish via devbox-cache.reusable.yml + make the package public)"
)
STACK_CACHE_MOUNT = "→ stack devbox-cache: mounting {image} (FU-096)"
PROCESS_COLLISION = "WARN: spec process NOT mounted — /mnt/snippets collides with the claim's image volume {name}"
RAILS = {"opencode": "opencode-go", "anthropic": "subscription"}

_WHOLE = re.compile(r"[0-9]+")
_SCHEME = re.compile(r"^[a-z][a-z]*://")

EnvValue = str | dict[str, Any]


@dataclass(frozen=True)
class SetupInputs:
    repo: str
    stack: str
    namespace: str
    pod: str
    base: str
    rail: str
    harness: str
    model: str
    flags: Sequence[str] = ()
    knobs: Mapping[str, str] = field(default_factory=dict)
    no_arm: bool = False
    egress_profile: str | None = None
    images: Sequence[tuple[str, str, str, str]] = ()  # image_volumes.image_volume_outcomes
    process_image: str | None = None  # specs_process: the image by digest when mounted
    bundle: str = "none"  # delivery.Delivery.mode
    task: str | None = None  # the task the caller has taken; None = from the argv and the clock


@dataclass(frozen=True)
class PodSetup:
    tools: dict[str, str]
    report: dict[str, EnvValue]
    telemetry: dict[str, str]
    annotations: dict[str, str]
    volumes: list[dict[str, Any]]
    mounts: list[dict[str, Any]]
    clones: str
    lines: list[str]

    def env(self) -> dict[str, EnvValue]:
        """Every variable of the pod this component answers, in the order: tools, report, telemetry."""
        return {**self.tools, **self.report, **self.telemetry}

    def env_entries(self) -> list[dict[str, Any]]:
        """`env` as the manifest's entries: `{name, value}` or `{name, valueFrom}`."""
        return [{"name": k, **({"value": v} if isinstance(v, str) else v)} for k, v in self.env().items()]

    def schema_answer(self) -> dict[str, Any]:
        """The answer in the shape of `pod-setup.schema.json`."""
        return {
            "tools": dict(self.tools), "report": dict(self.report), "telemetry": dict(self.telemetry),
            "annotations": dict(self.annotations), "volumes": list(self.volumes), "mounts": list(self.mounts),
            "clones": self.clones, "lines": list(self.lines),
        }


def _turns(flag: str | None, knobs: Mapping[str, str]) -> str:
    if flag is not None:
        return flag
    value = knobs.get("GOOSE_MAX_TURNS")
    if value is not None and _WHOLE.fullmatch(value) and int(value) >= 1:
        return str(int(value))
    return DEFAULT_TURNS


def _address(knobs: Mapping[str, str], name: str, default: str) -> str:
    return knobs[name] if name in knobs else default


def _tools(i: SetupInputs, turns_flag: str | None) -> dict[str, str]:
    knobs = i.knobs
    tools = {
        "BASH_DEFAULT_TIMEOUT_MS": "3600000",
        "BASH_MAX_TIMEOUT_MS": "3600000",
        "DEVBOX_NO_UPDATE_CHECK": "1",
        "VERSION_CACHE_TTL": "31536000",
        "DEVBOX_DISABLE_TELEMETRY": "1",
        "DO_NOT_TRACK": "1",
        "ALLURE_NO_ANALYTICS": "1",
        "DENO_NO_UPDATE_CHECK": "1",
        "FORCE_AUTOUPDATE_PLUGINS": "0",
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
        "UV_PYTHON_PREFERENCE": "only-system",
        "DEVBOX_SEARCH_HOST": _address(knobs, "AGENT_DEVBOX_SEARCH_HOST", DEVBOX_SEARCH),
        "NIX_CONFIG": NIX_CONFIG,
        "NPM_CONFIG_REGISTRY": _address(knobs, "AGENT_NPM_CACHE_URL", NPM_CACHE),
        "GOOSE_MODE": "auto",
        "GOOSE_MAX_TURNS": _turns(turns_flag, knobs),
    }
    if i.egress_profile == "python":
        index = _address(knobs, "AGENT_PYPI_CACHE_URL", PYPI_CACHE)
        host = _SCHEME.sub("", index)
        for stop in ":/":
            host = host.split(stop, 1)[0]
        tools |= {"UV_DEFAULT_INDEX": index, "PIP_INDEX_URL": index, "PIP_TRUSTED_HOST": host, "UV_FROZEN": "1"}
    return tools


def _secret_ref(key: str) -> dict[str, Any]:
    return {"valueFrom": {"secretKeyRef": {"name": TS_SECRET, "key": key, "optional": True}}}


def _telemetry(i: SetupInputs) -> dict[str, str]:
    if i.harness != "claude":
        return {}
    return {
        "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
        "OTEL_METRICS_EXPORTER": "otlp",
        "OTEL_LOGS_EXPORTER": "otlp",
        "OTEL_EXPORTER_OTLP_PROTOCOL": "http/protobuf",
        "OTEL_EXPORTER_OTLP_ENDPOINT": OTEL_ENDPOINT,
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "OTEL_RESOURCE_ATTRIBUTES": f"service.name=claude-code,role=worker,stack={i.stack or 'none'},project={i.repo}",
    }


def _report(i: SetupInputs, task_name: str, round_: str, work_branch: str | None, epoch: int) -> dict[str, EnvValue]:
    report: dict[str, EnvValue] = {
        "PROJECT": i.repo,
        "REPO_URL": f"https://github.com/teststuffstash/{i.repo}.git",
        "AGENT_STACK": i.stack,
        "AGENT_TASK": task_name,
        "AGENT_ROUND": round_,
        "BASE_REF": i.base,
        "AGENT_RAIL": RAILS.get(i.rail, i.rail),
        "HARNESS": i.harness,
        "MODEL": i.model,
        "AGENT_DISPATCH_EPOCH": str(epoch),
        "AGENT_PUSHGATEWAY_URL": i.knobs.get("AGENT_PUSHGATEWAY_URL") or PUSHGATEWAY,
        "AGENT_TS_ENDPOINT": TS_ENDPOINT,
        "AGENT_TS_BUCKET": TS_BUCKET,
        "NODE_NAME": {"valueFrom": {"fieldRef": {"fieldPath": "spec.nodeName"}}},
        "AGENT_TS_ACCESS_KEY_ID": _secret_ref("writer_access_key_id"),
        "AGENT_TS_SECRET_ACCESS_KEY": _secret_ref("writer_secret_access_key"),
    }
    if work_branch:
        report["WORK_BRANCH"] = work_branch
    if i.no_arm:
        report["AGENT_ARM_PR"] = "0"
    return report


def process_clash(images: Sequence[tuple[str, str, str, str]]) -> str | None:
    """The name of the first `mounted` image-volume entry whose path is the spec process's mount, holds it or lies
    below it; `None` when there is none. The pod and the environment card (`ride_card.py`) both ask here."""
    return next((name for name, path, _, outcome in images if outcome == "mounted" and (
        path == SNIPPETS or path.startswith(SNIPPETS + "/") or SNIPPETS.startswith(path + "/"))), None)


def _read(uv_claim: Callable[[str], bool], namespace: str) -> bool:
    try:
        return bool(uv_claim(namespace))
    except Exception:
        return False


def _disk(i: SetupInputs, uv_claim: Callable[[str], bool], manifest: Callable[[str], str | None],
          tools: dict[str, str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    volumes: list[dict[str, Any]] = []
    mounts: list[dict[str, Any]] = []
    lines: list[str] = []
    if _read(uv_claim, i.namespace):
        volumes.append({"name": "uv-cache", "persistentVolumeClaim": {"claimName": "agent-uv-cache"}})
        mounts.append({"name": "uv-cache", "mountPath": "/uv-cache"})
        tools["UV_CACHE_DIR"] = "/uv-cache"
    if (i.knobs.get("AGENT_STACK_CACHE") or "1") == "1":
        image = f"ghcr.io/teststuffstash/{i.repo}/devbox-cache:latest"
        if manifest(image) is not None:
            lines.append(STACK_CACHE_MOUNT.format(image=image))
            volumes.append({"name": "stack-cache", "image": {"reference": image, "pullPolicy": "Always"}})
            mounts.append({"name": "stack-cache", "mountPath": "/stack-cache", "readOnly": True})
        else:
            lines.append(STACK_CACHE_ABSENT.format(repo=i.repo))
    held = [(name, path, reference) for name, path, reference, outcome in i.images if outcome == "mounted"]
    for name, path, reference in held:
        volumes.append({"name": f"iv-{name}", "image": {"reference": reference, "pullPolicy": "IfNotPresent"}})
        mounts.append({"name": f"iv-{name}", "mountPath": path, "readOnly": True})
    if i.process_image is not None:
        clash = process_clash(i.images)
        if clash is None:
            volumes.append({"name": "specs-process", "image": {"reference": i.process_image, "pullPolicy": "IfNotPresent"}})
            mounts.append({"name": "specs-process", "mountPath": SNIPPETS, "readOnly": True})
        else:
            lines.append(PROCESS_COLLISION.format(name=clash))
    if i.bundle == "configmap":
        volumes.append({"name": "context-bundle", "configMap": {"name": f"{i.pod}-context"}})
        mounts.append({"name": "context-bundle", "mountPath": "/work/context"})
    return volumes, mounts, lines


def clone_commands(urls: Sequence[str]) -> str:
    """The commands put before the harness: one depth-1 anonymous clone per address, each a warning when it fails."""
    if not urls:
        return ""
    text = "mkdir -p /work/context-repos; "
    for url in urls:
        name = url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")
        text += (f"git clone --depth 1 --quiet {quote(url)} {quote('/work/context-repos/' + name)}"
                 f" || echo {quote('WARN: context clone failed: ' + url)}; ")
    return text


def pod_setup(i: SetupInputs, uv_claim: Callable[[str], bool], manifest: Callable[[str], str | None],
              clock: Callable[[], datetime]) -> PodSetup:
    params = parse_argv(list(i.flags))
    if isinstance(params, Refusal):
        raise ValueError(params.stderr)
    now = clock()
    tools = _tools(i, params.goose_max_turns)
    volumes, mounts, lines = _disk(i, uv_claim, manifest, tools)
    return PodSetup(
        tools=tools,
        report=_report(i, i.task or task(params, now), params.round, params.work_branch, int(now.timestamp())),
        telemetry=_telemetry(i),
        annotations={STRUCK_MODEL: i.model},
        volumes=volumes,
        mounts=mounts,
        clones=clone_commands(params.context_repo),
        lines=lines,
    )
