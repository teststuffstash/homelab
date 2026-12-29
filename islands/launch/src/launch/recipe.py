"""The recipe choice and the card splice — LAUNCH-DISPATCH-RECIPE (specs/dispatch.md).

`choose_recipe(recipe, labels, card, exists, read, lint, reproduce)` answers a `Recipe` or a `Refusal`.
It ends no process and prints nothing. `recipe` is the path the dispatcher passed and is taken to exist
(a missing one is refused earlier, LAUNCH-DISPATCH-EXIT); an exception from `read` propagates.

The class is the first `task/<class>` label; its sibling `<dir of recipe>/<class>.yaml` rides when
`exists`, else the default does. The chosen text must pass `lint` (rc, first stderr line). The card is
spliced at the first line holding the marker alone, else after the `instructions:` block key, else not
at all; a splice that breaks the YAML falls back to the un-carded text.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable
from dataclasses import dataclass, field

MARKER = "{{PLATFORM_ENV_CARD}}"
_INSTRUCTIONS = re.compile(r"^instructions:[ \t]*[|>][+\-0-9]*[ \t]*(#.*)?$")

Exists = Callable[[str], bool]
Read = Callable[[str], str]
Lint = Callable[[str], tuple[int, str]]


@dataclass(frozen=True)
class Recipe:
    path: str
    text: str
    card: str  # "marker" | "instructions" | "none"
    lines: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Refusal:
    rc: int
    stderr: str


def _splice(text: str, card: str) -> tuple[str, str] | None:
    lines = text.split("\n")
    card_lines = card.split("\n")
    for i, ln in enumerate(lines):
        if ln.strip() == MARKER:
            pad = ln[: len(ln) - len(ln.lstrip())]
            added = [pad + c if c else "" for c in card_lines]
            return "\n".join(lines[:i] + added + lines[i + 1:]), "marker"
    for i, ln in enumerate(lines):
        if _INSTRUCTIONS.match(ln):
            nxt = next((x for x in lines[i + 1:] if x.strip()), None)
            pad = "  " if nxt is None else nxt[: len(nxt) - len(nxt.lstrip())]
            added = [pad + c if c else "" for c in card_lines] + [""]
            return "\n".join(lines[: i + 1] + added + lines[i + 1:]), "instructions"
    return None


def pick_recipe(recipe: str, labels: list[str], exists: Exists, read: Read, lint: Lint,
                reproduce: str) -> Recipe | Refusal:
    """The choice alone: the class's file or the default, which must parse; no card in it yet."""
    out: list[str] = []
    path = recipe
    cls = next((lb[len("task/"):] for lb in labels if lb.startswith("task/")), None)
    if cls is not None:
        sibling = posixpath.join(posixpath.dirname(recipe), f"{cls}.yaml")
        if exists(sibling):
            path = sibling
        else:
            out.append(f"→ task/{cls}: no {sibling} — riding the default {recipe}")
    text = read(path)
    rc, first = lint(text)
    if rc != 0:
        return Refusal(2, f"FATAL: {path} is not parseable YAML — {first} (reproduce: {reproduce} {path})")
    return Recipe(path, text, "none", out)


def splice_recipe(picked: Recipe, card: str, lint: Lint) -> Recipe:
    """The picked recipe with the card in it, or as it was with the `WARN` that says why; `lines` are this step's."""
    path, text = picked.path, picked.text
    spliced = _splice(text, card)
    if spliced is None:
        return Recipe(path, text, "none", [f"WARN: {path} has no {MARKER} marker and no instructions: key — "
                                           "this ride goes without the environment card"])
    new_text, kind = spliced
    if lint(new_text)[0] != 0:
        return Recipe(path, text, "none", [f"WARN: the environment-card splice broke {path}'s YAML — riding the "
                                           "un-carded recipe (launcher bug, not repo content)"])
    return Recipe(path, new_text, kind, [])


def choose_recipe(recipe: str, labels: list[str], card: str, exists: Exists, read: Read, lint: Lint,
                  reproduce: str) -> Recipe | Refusal:
    picked = pick_recipe(recipe, labels, exists, read, lint, reproduce)
    if isinstance(picked, Refusal):
        return picked
    done = splice_recipe(picked, card, lint)
    return Recipe(done.path, done.text, done.card, [*picked.lines, *done.lines])
