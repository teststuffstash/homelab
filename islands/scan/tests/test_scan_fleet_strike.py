"""SCAN-CLAUSE-FLEET, the latch side (specs/scan-decision.md): `#### Whose fault is this strike pattern?`, one case per row.

The row's world is a family world of `agents/replay/fixtures/fleet-reader-rekey/worlds/` (read-only; tests/fleet.py copies it), the row's
`gateway cells / env` cell is answered by a stand-in Prometheus, and the component's writes are read from the harness `gh` stub's call log.
"""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

import pytest

from .fleet import FAMILY, FILING, NOW, SLUG, Prometheus, Stateful, run_component
from .page import params, tables
from .rules import SPECS, rule

PAGE = SPECS / "scan-decision.md"
QUESTION = "Whose fault is this strike pattern?"
NAMES, ROWS = params(tables(PAGE), QUESTION)
MODULE = "scan_island.scan.fleet.strike"
DECOY = ("openrouter", "decoy/model", "decoy-provider")


def strikes(world: Path) -> list[dict]:
    out = []
    for f in sorted((world / "gh").glob("api-*-comments-per-page-100.json")):
        for c in json.loads(f.read_text("utf-8")):
            out.append({k: (m[1] if (m := re.search(rf"(?:^|\s){k}=(\S+)", c["body"])) else "") for k in ("model", "provider", "error_class")})
    return out


def samples_for(cell: str, world: Path) -> tuple[list[tuple[str, str, str, float]], bool]:
    """The Prometheus samples a `gateway cells / env` cell states, and whether the read fails."""
    carrying = [s for s in strikes(world) if s["provider"]]
    after, before = NOW + 4400, NOW - 100
    if cell == "the Prometheus read fails":
        return [], True
    if cell.startswith("read, no cooled-cell sample for a struck pair"):
        return [("openrouter", *DECOY[1:], after)], False  # a cooled cell none of the strikes names
    if cell.startswith("a cooled-cell sample for that pair, ending after the read"):
        return [("openrouter", carrying[0]["model"], carrying[0]["provider"], after), ("openrouter", *DECOY[1:], after)], False
    if cell.startswith("a cooled-cell sample for that pair, ending before the read"):
        return [("openrouter", carrying[0]["model"], carrying[0]["provider"], before)], False
    if cell.startswith("a cooled-cell sample for the token-carrying strike's pair, ending after the read"):
        return [("openrouter", carrying[0]["model"], carrying[0]["provider"], after)], False
    if cell.startswith("a cooled-cell sample for that model with provider `none`, ending after the read"):
        return [("claude", strikes(world)[0]["model"], "none", after)], False
    raise AssertionError(f"a cell this test does not decode: {cell}")


def run_row(cell: str, world_name: str):
    world = FAMILY / "worlds" / world_name
    samples, fails = samples_for(cell.split(";")[0], world)
    prom = Prometheus()
    prom.samples, prom.fails = samples, fails
    env = {"PROMETHEUS_URL": prom.url}
    if "STUB_GH_GRAPHQL=drained" in cell:
        env["STUB_GH_GRAPHQL"] = "drained"
    try:
        out = run_component(world, MODULE, [SLUG, "--open-issues", "{world}/gh/issue-list-openall.json", "--now", str(NOW)], env=env)
    finally:
        prom.close()
    return world, out, prom


def label_writes(out):
    return [c for c in out.writes if c.endswith("/labels -f labels[]=agent/error")]


@rule("SCAN-CLAUSE-FLEET")
@pytest.mark.parametrize(", ".join(NAMES), [p for p in ROWS])
def test_whose_fault(world, strikes, gateway_cells_env, expected_expect):
    w, out, _ = run_row(gateway_cells_env, world)
    assert out.rc == 0, out.stderr
    struck = sorted({int(m[1]) for c in out.calls for m in [re.search(r"issues/([0-9]+)/comments", c)] if m and "?per_page=100" in c})
    text = "\n".join(out.lines)
    if expected_expect.startswith("provider-latch"):
        assert out.writes == [] and "(provider)" in text and "agent/error" not in " ".join(out.calls)
    elif expected_expect.startswith("model-nomination"):
        assert label_writes(out) == [] and "(model)" in text
        assert not any("fleet-fault" in c for c in out.writes)
    elif expected_expect.startswith("`agent/error` + fleet-fault marker"):
        issues = sorted(int(n) for n in json.dumps(json.loads((w / "gh" / "issue-list-openall.json").read_text("utf-8"))) and
                        [e["number"] for e in json.loads((w / "gh" / "issue-list-openall.json").read_text("utf-8"))])
        assert [int(re.search(r"issues/([0-9]+)/labels", c)[1]) for c in label_writes(out)] == issues
        assert "(us)" in text
        creates = [c for c in out.writes if c.endswith(f"repos/{SLUG}/issues") or f"repos/{SLUG}/issues -f title=" in c]
        assert len(creates) == 1 and "fleet-strike: error_class=" in creates[0]
        marker = f"<!-- fleet-fault cause={SLUG}#{FILING} prs={','.join(map(str, issues))} -->"
        for n in issues:
            [comment] = [c for c in out.writes if f"issues/{n}/comments" in c and "AGENT_ERROR:" in c]
            assert marker in comment
        if "written over REST" in expected_expect:
            assert out.writes and all(c.startswith("CALL gh api ") for c in out.writes)
    elif expected_expect.startswith("no label, no marker; one `⛔` report line"):
        assert out.writes == [] and len(out.lines) == 1 and "⛔" in out.lines[0]
    else:
        assert expected_expect == "no label, no marker, no filing"
        assert out.writes == [] and out.lines == [], struck


def _cell(description: str) -> str:
    return next(p.values[2] for p in ROWS if p.id == description)


def test_every_row_world_is_a_family_world_and_every_state_cell_decodes():
    for p in ROWS:
        world, cell = FAMILY / "worlds" / p.values[0], p.values[2]
        assert (world / "gh" / "issue-list-openall.json").is_file(), p.id
        samples_for(cell.split(";")[0], world)


def test_the_component_never_reads_the_old_proxy():
    import subprocess

    src = Path(__file__).resolve().parent.parent / "src"
    assert subprocess.run(["grep", "-rn", "router-status", str(src)], capture_output=True, text=True).stdout == ""


def test_the_query_names_the_gateways_series():
    w, out, prom = run_row(_cell("provider-latch"), "pair")
    assert prom.queries and "gateway_cell_cooled_until_seconds" in prom.queries[0]


def test_a_status_other_than_success_is_an_unreadable_read():
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class H(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"error","errorType":"bad_data","error":"x"}')

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        out = run_component(FAMILY / "worlds" / "pair", MODULE, [SLUG, "--open-issues", "{world}/gh/issue-list-openall.json", "--now", str(NOW)],
                            env={"PROMETHEUS_URL": f"http://127.0.0.1:{srv.server_port}"})
    finally:
        srv.shutdown()
    assert out.writes == [] and len(out.lines) == 1 and "⛔" in out.lines[0]


@pytest.mark.parametrize("serving", ["auth-storm", "timeout", "provider-5xx", "tool-loop", "harness-gave-up", "stream-incomplete", "refused"])
def test_the_serving_classes_are_the_gateways_cell_scope(serving):
    from scan_island.scan.fleet import strike as fleet_strike

    assert serving in fleet_strike.serving_classes()
    assert not fleet_strike.serving_classes() & {"unknown", "no-pr", "turn-cap", "clean", "harness-death", "harness-fault"}


@pytest.mark.parametrize("description,world", [("us-case-labels", "spread"), ("model-nomination", "across"), ("us-case-unknown", "unknown")])
def test_a_second_run_over_the_same_world_writes_nothing(description, world):
    """Acceptance 4: the same strikes, the same cooled-cell read, the pass's open list read afresh — no second label, marker or filing."""
    w = FAMILY / "worlds" / world
    prom = Prometheus()
    prom.samples = [("openrouter", *DECOY[1:], NOW + 4400)]
    try:
        with tempfile.TemporaryDirectory() as t:
            gh = Stateful(Path(t), w)
            first = gh.run(MODULE, [SLUG, "--open-issues", str(gh.open_list()), "--now", str(NOW)], {"PROMETHEUS_URL": prom.url})
            second = gh.run(MODULE, [SLUG, "--open-issues", str(gh.open_list()), "--now", str(NOW)], {"PROMETHEUS_URL": prom.url})
    finally:
        prom.close()
    assert first, "the first run writes"
    assert second == [], second
    if description != "model-nomination":
        assert any("/labels" in c for c in first) and any("fleet-fault cause=" in c for c in first)
    else:
        assert not any("/labels" in c for c in first)
