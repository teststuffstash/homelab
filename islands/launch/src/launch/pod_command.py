"""The worker pod's command per harness — LAUNCH-POD-HARNESS-CMD (specs/pod.md, "Command").

`pod_command(dispatch, recipe, issue, base, mcp, caller_text, max_turns, run=None, agent_pr_open=None)` answers a `PodCommand` (the
one `bash -c` string and its parts, in the page's order) or a `Refusal` (exit code 3, one line: no checkout
`pr-open.sh`). It ends no process and prints nothing.

The inputs are the dispatch (its harness, `GW_WIRE_MODEL` and declared window), the recipe's text, the
issue number, the ride's base, the stack's MCP address (`None` = none), the text the caller hands in (put
in as it is — it brings its own separator) and `CLAUDE_MAX_TURNS` (`None` = not set). The claim's egress and
`--harness` are not inputs: the harness is the dispatch's. `pr-open` is read in place from
the checkout's `pr-open.sh` script (or the path handed in), never copied here. The pull is the admission's
(`gateway_admit.PULL_PRELUDE`), built there and put first here.

A command ride passes `run`, the text of `--run`, and no recipe (`recipe` = `None`; `issue` and `max_turns` are not
read): the text stands as it is, in braces with standard input closed. It gets `pr-open` only when `agent_pr_open`
(`AGENT_PR_OPEN`) is a text that is not empty.
"""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from pathlib import Path

from launch.gateway_admit import PULL_PRELUDE

PR_OPEN_REL = "/".join(("agents", "pr-open.sh"))  # the file's one home, in the checkout
PR_OPEN = Path(__file__).resolve().parents[4].joinpath(*PR_OPEN_REL.split("/"))
REFUSAL = f"PREFLIGHT REFUSED: {PR_OPEN_REL} is missing or empty — a ride that opens a pull request needs it"
DEFAULT_TURNS = "200"
RECIPE_PATH = "/tmp/fix-recipe.yaml"
MCP_CONFIG_PATH = "/tmp/mcp-config.json"
OPENCODE_CONFIG_PATH = "/tmp/opencode-session.json"
FINALIZE = (
    "HARNESS_EXIT=${PIPESTATUS[0]} PATH=/opt/agent/.devbox/nix/profile/default/bin:$PATH agent-finalize /tmp/run.log"
)
HARNESSES = ("claude", "goose", "opencode", "codex")

CLAUDE_PROMPT = (
    "The appended system prompt is this repo's recipe (goose format) with the platform environment card at the "
    "top — TRUST the card over any assumption. Follow the recipe exactly; your task is its prompt with "
    "issue={n}. End your final message with the JSON object its response schema describes (single line, all "
    "required keys)."
)
RECIPE_PROMPT = "Read /tmp/fix-recipe.yaml (goose-format recipe) and follow its instructions exactly. Issue: {n}."

_TURNS = re.compile(r"[0-9]+")
_ISSUE = re.compile(r"[0-9]+")


@dataclass(frozen=True)
class Dispatch:
    harness: str  # claude | goose | opencode | codex
    wire_model: str  # the dispatch's GW_WIRE_MODEL
    context_tokens: int | None = None  # the declared window; None = not declared


@dataclass(frozen=True)
class Refusal:
    rc: int
    stderr: str


@dataclass(frozen=True)
class PodCommand:
    """The command and its parts. `command` is the whole string; the parts are its pieces in order. A command ride
    has no `recipe_write`, its `harness_cmd` is the caller's command, and its `pr_open` is "" unless asked for."""

    pull: str
    pr_open: str  # the install, ending in the export of PR_OPEN_BASE
    caller: str
    config_path: str | None
    config: str | None  # the config file's content; None = the harness has none
    config_write: str  # the write of that file ("" = none)
    recipe_write: str
    harness_cmd: str

    @property
    def group(self) -> str:
        return f"{self.pr_open}{self.caller}{self.config_write}{self.recipe_write}{self.harness_cmd}"

    @property
    def command(self) -> str:
        return f"{self.pull}set +e; {{ {self.group} ; }} 2>&1 | tee /tmp/run.log; {FINALIZE}"


def quote(value: str) -> str:
    """One single-quoted shell word; a `'` in it is `'\\''`."""
    return "'" + value.replace("'", "'\\''") + "'"


def file_write(content: str | bytes, path: str) -> str:
    raw = content if isinstance(content, bytes) else content.encode("utf-8")
    b64 = base64.b64encode(raw).decode("ascii")
    return f"printf '%s' '{b64}' | base64 -d > {path}; "


def _json(value: object) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _config(harness: str, mcp: str | None) -> tuple[str, str] | None:
    """(path, content) of the harness's config file, or None."""
    if harness == "claude" and mcp:
        return MCP_CONFIG_PATH, _json({"mcpServers": {"stack-mcp": {"type": "http", "url": mcp}}})
    if harness == "opencode":
        config: dict[str, object] = {"$schema": "https://opencode.ai/config.json", "permission": {"*": "allow"}}
        if mcp:
            config["mcp"] = {"stack-mcp": {"type": "remote", "url": mcp}}
        return OPENCODE_CONFIG_PATH, _json(config)
    return None


def _turns(value: str | None) -> str:
    if value is not None and _TURNS.fullmatch(value) and int(value) >= 1:
        return value
    return DEFAULT_TURNS


def _harness_cmd(d: Dispatch, issue: str, mcp: str | None, max_turns: str | None) -> str:
    if d.harness == "claude":
        window = f"CLAUDE_CODE_MAX_CONTEXT_TOKENS={d.context_tokens} " if d.context_tokens is not None else ""
        attach = f" --mcp-config {MCP_CONFIG_PATH}" if mcp else ""
        return (
            f'{window}claude -p --model "$ANTHROPIC_MODEL"{attach} --dangerously-skip-permissions '
            f"--max-turns {_turns(max_turns)} --append-system-prompt-file {RECIPE_PATH} "
            f"{quote(CLAUDE_PROMPT.format(n=issue))}"
        )
    if d.harness == "goose":
        attach = f" --with-streamable-http-extension {quote(mcp)}" if mcp else ""
        return f"GOOSE_MAX_TOKENS=16384 goose run --recipe {RECIPE_PATH} --params issue={issue}{attach}"
    prompt = quote(RECIPE_PROMPT.format(n=issue))
    if d.harness == "opencode":
        return (
            f"OPENCODE_CONFIG={OPENCODE_CONFIG_PATH} opencode run -m {quote('gateway/' + d.wire_model)} "
            f"{prompt} </dev/null"
        )
    assert d.harness == "codex", d.harness
    env = f"CODEX_MCP_URL={quote(mcp)} " if mcp else ""
    return f"{env}agent-codex -c allow_login_shell=false --dangerously-bypass-approvals-and-sandbox {prompt} </dev/null"


def pod_command(dispatch: Dispatch, recipe: str | None, issue: str | None, base: str, mcp: str | None,
                caller_text: str, max_turns: str | None, pr_open: Path = PR_OPEN, run: str | None = None,
                agent_pr_open: str | None = None) -> PodCommand | Refusal:
    if dispatch.harness not in HARNESSES:
        raise ValueError(f"no such harness: {dispatch.harness!r}")
    if run is None:
        if recipe is None or issue is None or not _ISSUE.fullmatch(issue):
            raise ValueError(f"a recipe ride has a recipe and an issue number of digits: {issue!r}")
    elif recipe is not None:
        raise ValueError("a command ride has no recipe")
    install = ""
    if run is None or agent_pr_open:
        if not pr_open.is_file() or pr_open.stat().st_size == 0:
            return Refusal(3, REFUSAL)
        install = (
            "mkdir -p /work/bin; "
            + file_write(pr_open.read_bytes(), "/work/bin/pr-open")
            + f"chmod +x /work/bin/pr-open; export PATH=/work/bin:$PATH PR_OPEN_BASE={quote(base)}; "
        )
    # a command ride's text names no config file but opencode's, which it finds by the exported variable
    config = _config(dispatch.harness, mcp or None) if run is None or dispatch.harness == "opencode" else None
    config_write = file_write(config[1], config[0]) if config else ""
    if run is not None and config:
        config_write += f"export OPENCODE_CONFIG={config[0]}; "
    if run is None:
        recipe_write = file_write(recipe, RECIPE_PATH)
        harness_cmd = _harness_cmd(dispatch, issue, mcp or None, max_turns)
    else:
        recipe_write, harness_cmd = "", f"{{ {run} ; }} </dev/null"
    return PodCommand(
        pull=PULL_PRELUDE,
        pr_open=install,
        caller=caller_text,
        config_path=config[0] if config else None,
        config=config[1] if config else None,
        config_write=config_write,
        recipe_write=recipe_write,
        harness_cmd=harness_cmd,
    )
