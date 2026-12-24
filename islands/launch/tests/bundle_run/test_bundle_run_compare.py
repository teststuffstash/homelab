"""The `context-prefetch` and `context-prefetch-nolabels` replay fixtures as a COMPARISON — the old launcher's
`REPLAY:context-prefetch` clause vs `read_bundle` (`bundle.py`) with `bundle_run.py` (rule 4 of
`islands/README.md`). No case here carries a `rule()` label.

Each fixture runs through `agents/replay/run.sh` from a throwaway copy of the harness, once with
`agents/agent-session.sh` unmodified and once with the test-side adapter (`compare/bundle-run-adapter.sh`)
standing at that path. The old side is checked first: a case fails when `run.sh` does not report that a fixture
holds.

The ConfigMap's document is YAML on one side and JSON on the other, so before the streams are compared each
create call's document is taken apart (`comparable`): what is left of its form stays where it stood, as `STDIN`
lines, and the files follow the stream by name, one `FILE <create> <name> | <line>` line for each line of a
text, the line break at a text's end left out. One ledger per fixture, `compare/<fixture>.rulings.tsv` (the `/`
of a fixture's path written `-`), rules every differing line; an unruled difference and a ruling with no
difference both fail.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import allure
import pytest

from compare.harness import COMPARE, REPO, action_streams, fixture_dirs, holds
from test_compare import check_rulings, ledger

MEMBER = "agents/agent-session.sh"
FIXTURES = [*fixture_dirs("context-prefetch"), *fixture_dirs("context-prefetch-nolabels")]
OPEN, CLOSE = "# >>>REPLAY:context-prefetch>>>", "# <<<REPLAY:context-prefetch<<<"
BUNDLE_FILES = ("index.txt", "issue.md", "pr.md", "reviews.md", "arbitration.md")
# The old document has no final line break, so what the stream has next (a call, a printed line) stands on the
# end of its last line.
GLUED = re.compile(r"(?=CALL (?:kubectl|gh) |OUT → |ERR → )")
INDENT = "STDIN     "  # a line of a block scalar


def _document(doc: list[str]) -> tuple[list[str], dict[str, list[str]]]:
    """A create's `STDIN` lines → (what is left of its form, file name → the lines of its text)."""
    if doc[0].startswith("STDIN {"):
        assert len(doc) == 1, doc
        obj = json.loads(doc[0].removeprefix("STDIN "))
        data = obj.pop("data")
        return ["STDIN " + json.dumps(obj)], {name: text.removesuffix("\n").split("\n") for name, text in data.items()}
    form: list[str] = []
    files: dict[str, list[str]] = {}
    current: list[str] | None = None
    in_data = False
    for line in doc:
        key = re.fullmatch(r"STDIN   (\S+): \|", line)
        if in_data and key:
            current = files.setdefault(key[1], [])
            form.append(line)
        elif current is not None:
            assert line.startswith(INDENT), f"not a line of a block scalar: {line!r}"
            current.append(line.removeprefix(INDENT))
        else:
            form.append(line)
            in_data = in_data or line == "STDIN data:"
    return form, files


def comparable(stream: list[str]) -> list[str]:
    lines: list[str] = []
    for line in stream:
        lines += [p for p in GLUED.split(line) if p] if line.startswith(INDENT) else [line]
    out: list[str] = []
    texts: list[str] = []
    doc: list[str] = []
    creates = 0
    for line in [*lines, ""]:
        if line.startswith("STDIN "):
            doc.append(line)
            continue
        if doc:
            creates += 1
            form, files = _document(doc)
            out += form
            for name in sorted(files):
                texts.append(f"FILE {creates} {name}")
                texts += [f"FILE {creates} {name} | {ln}" for ln in files[name]]
            doc = []
        if line:
            out.append(line)
    return out + texts


def _streams(target: Path) -> dict[str, list[str]]:
    got = action_streams(target, FIXTURES, member=MEMBER)
    return {fx: stream for fx, (_rc, stream) in got.items()}


def _ledger_path(fixture: str) -> Path:
    return COMPARE / f"{fixture.replace('/', '-')}.rulings.tsv"


def _check(fixture: str, old: list[str], new: list[str]) -> tuple[list[str], list[str]]:
    path = _ledger_path(fixture)
    rulings = ledger(path) if path.exists() else {}
    assert set(rulings) <= {fixture}, f"{path.name} rules a row that is not {fixture}"
    return check_rulings({fixture: (comparable(old), comparable(new))}, rulings)


@pytest.fixture(scope="module")
def old() -> dict[str, list[str]]:
    held = holds(REPO / MEMBER, FIXTURES)
    assert held == dict.fromkeys(FIXTURES, True), [fx for fx, ok in held.items() if not ok]
    return _streams(REPO / MEMBER)


@pytest.fixture(scope="module")
def new() -> dict[str, list[str]]:
    return _streams(COMPARE / "bundle-run-adapter.sh")


def test_the_comparison_runs_all_18_fixtures() -> None:
    assert len(FIXTURES) == 18, FIXTURES


def test_the_old_launchers_streams_are_the_recorded_ones(old) -> None:
    assert any(ln.startswith("CALL kubectl create -f -") for ln in old["context-prefetch/fix-round"])
    stale = old["context-prefetch/fix-round-cm-stale-no-pod"]
    assert "CALL kubectl -n agent-runs delete configmap agent-test-project-issue-1175-r1-context --ignore-not-found" in stale
    assert any("falling back to argv delivery: Error from server (Forbidden)" in ln for ln in old["context-prefetch/fix-round-cm-forbidden"])


@pytest.mark.parametrize("fixture", FIXTURES)
def test_every_difference_is_ruled_and_every_ruling_has_a_difference(fixture: str, old, new) -> None:
    assert new[fixture], "a fixture with no action stream on the island's side"
    o, n = comparable(old[fixture]), comparable(new[fixture])
    report = f"{fixture}: {'same' if o == n else 'DIFFERENT'}\n--- old\n" + "\n".join(o) + "\n--- new\n" + "\n".join(n)
    allure.attach(report, name=f"comparison {fixture}", attachment_type=allure.attachment_type.TEXT)
    path = _ledger_path(fixture)
    unruled, stale = _check(fixture, old[fixture], new[fixture])
    assert not unruled, f"differences with no ruling in {path.name}:\n" + "\n".join(unruled) + f"\n{report}"
    assert not stale, f"{path.name} lines with no difference:\n" + "\n".join(stale)


def test_control_target_differs_from_the_old_launcher_on_every_fixture(tmp_path: Path, old) -> None:
    control = tmp_path / "agent-session.sh"
    control.write_text(f"{OPEN}\n:\n{CLOSE}\n", encoding="utf-8")
    stub = _streams(control)
    for fx in FIXTURES:
        assert comparable(stub[fx]) != comparable(old[fx]), fx


def _one_word_changed(stream: list[str], name: str) -> list[str]:
    """The island's stream with the first word of each non-empty line of `name` changed, one line at a time."""
    changed = []
    for i, line in enumerate(stream):
        if not line.startswith("STDIN {"):
            continue
        obj = json.loads(line.removeprefix("STDIN "))
        rows = obj["data"].get(name, "").split("\n")
        for k, row in enumerate(rows):
            if row.strip():
                other = [*rows[:k], re.sub(r"\S+", "CHANGED", row, count=1), *rows[k + 1 :]]
                doc = {**obj, "data": {**obj["data"], name: "\n".join(other)}}
                changed.append([*stream[:i], "STDIN " + json.dumps(doc), *stream[i + 1 :]])
    return changed


@pytest.mark.parametrize("name", BUNDLE_FILES)
def test_one_changed_word_in_a_file_is_a_difference_without_a_ruling(name: str, old, new) -> None:
    tried = 0
    for fx in FIXTURES:
        for stream in _one_word_changed(new[fx], name):
            tried += 1
            unruled, _stale = _check(fx, old[fx], stream)
            assert unruled, f"{fx}: a changed word in {name} passes"
    assert tried, f"no fixture sends a {name}"


def test_adapter_translates_only() -> None:
    text = "".join(ln for f in ("bundle-run-adapter.sh", "bundle-run-adapter.py")
                   for ln in (COMPARE / f).read_text(encoding="utf-8").splitlines(True) if not ln.lstrip().startswith("#"))
    for word in ("AlreadyExists", "Forbidden", "falling back", "stale bundle", "ownerReference patch", "900",
                 "materialized", "MISSING", "dispatch deferred", "## ", "argv fallback"):
        assert word not in text, word
