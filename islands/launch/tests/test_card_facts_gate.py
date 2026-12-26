"""Gate checks of the card-facts cases — carries no rule() label."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from launch.card_facts import (
    BASE_ARMED,
    BASE_NOT_ARMED,
    CONTEXT_REPOS,
    DOCKER_NO,
    DOCKER_NOT_REACHED,
    DOCKER_YES,
    EGRESS_ENFORCED,
    EGRESS_MONITORED,
    FEEDBACK_TOOL,
    ISSUE_CONTEXT,
    PACKAGE_PROXIES,
    PROXIES_WHY_ENFORCED,
    PROXIES_WHY_MONITORED,
    PROXY_DEFAULTS,
    ROUND,
    VERSION_SKEW,
    VOLUME_IGNORED,
    VOLUME_MOUNTED,
    VOLUME_NOT_SERVED,
    VOLUME_REFUSED,
    VOLUMES_UNREADABLE,
    WEB_NONE,
    WEB_SEARCH,
    WRITE_FIX,
    WRITE_RESEARCH,
    base_line,
    context_repos_line,
    docker_line,
    docker_not_reached_line,
    egress_line,
    feedback_lines,
    image_volume_lines,
    issue_context_line,
    package_proxies_line,
    refused_name,
    round_line,
    web_research_line,
    write_scope_line,
)
from test_card_facts_cases import CASE_IDS, ROWS, assert_line
from test_card_facts_cases import test_a_facts_line as _case

SCHEMA = Path(__file__).resolve().parent.parent / "specs" / "context.schema.json"


def test_the_cases_are_the_rows_in_order_with_their_marks() -> None:
    params = [m for m in _case.pytestmark if m.name == "parametrize"]
    assert len(params) == 1
    ps = params[0].args[1]
    assert [p.id for p in ps] == CASE_IDS == [r.id for r in ROWS]
    assert all(any(m.name == "rule" for m in p.marks) for p in ps)
    assert len(set(CASE_IDS)) == 41
    assert all(r["world"] == "launcher-vars" for r in ROWS)
    assert sum(r["fact"] == "Docker" for r in ROWS) == 4
    assert [sum(r["fact"] == f for r in ROWS) for f in ("Egress", "Web research", "Round", "Write scope")] == [3, 2, 2, 2]
    assert sum(r["lines?"] == "—" for r in ROWS) == 7
    assert sum(r["fact"] == "Base branch" for r in ROWS) == 5
    assert sum(r["fact"] == "Package proxies" for r in ROWS) == 4
    assert sum(r["fact"] == "Image volumes" for r in ROWS) == 9


def test_the_constants_are_the_schemas_lines() -> None:
    facts = json.loads(SCHEMA.read_text(encoding="utf-8"))["properties"]["card"]["properties"]["facts"]["properties"]
    assert DOCKER_YES == facts["docker"]["x-line-yes"]
    assert DOCKER_NO == facts["docker"]["x-line-no"]
    assert DOCKER_NOT_REACHED == facts["docker"]["x-line-not-reached"]
    assert BASE_NOT_ARMED == facts["base"]["x-line-not-armed"]
    assert BASE_ARMED == facts["base"]["x-line-armed"]
    assert CONTEXT_REPOS == facts["context_repos"]["x-line"]
    assert ISSUE_CONTEXT == facts["issue_context"]["x-line"]
    assert FEEDBACK_TOOL == facts["feedback_tool"]["x-line"]
    assert VERSION_SKEW == facts["version_skew"]["x-line"]
    assert EGRESS_ENFORCED == facts["egress_enforced"]["x-line-yes"]
    assert EGRESS_MONITORED == facts["egress_enforced"]["x-line-no"]
    assert WEB_SEARCH == facts["web_research"]["x-line-websearch"]
    assert WEB_NONE == facts["web_research"]["x-line-none"]
    assert ROUND == facts["round"]["x-line"]
    assert WRITE_FIX == facts["write_scope"]["x-line-fix"]
    assert WRITE_RESEARCH == facts["write_scope"]["x-line-research"]
    pp = facts["package_proxies"]
    assert PACKAGE_PROXIES == pp["x-line"]
    assert PROXIES_WHY_ENFORCED == pp["x-why-enforced"]
    assert PROXIES_WHY_MONITORED == pp["x-why-monitored"]
    assert PROXY_DEFAULTS == pp["x-defaults"]
    assert list(PROXY_DEFAULTS) == list(pp["x-defaults"])
    iv = facts["image_volumes"]
    assert VOLUME_MOUNTED == iv["x-line-mounted"]
    assert VOLUME_NOT_SERVED == iv["x-line-not-served"]
    assert VOLUME_REFUSED == iv["x-line-refused"]
    assert VOLUME_IGNORED == iv["x-line-ignored"]
    assert VOLUMES_UNREADABLE == iv["x-line-unreadable"]


def test_made_by_hand() -> None:
    assert docker_line(True) == DOCKER_YES
    assert docker_line(False) == DOCKER_NO
    assert context_repos_line([]) is None
    assert context_repos_line(["https://x.test/o/a.git", "https://x.test/o/b"]) == CONTEXT_REPOS.replace("<names>", "a, b")
    assert issue_context_line("issue-7", True) == ISSUE_CONTEXT
    assert issue_context_line("issue-7", False) is None
    assert issue_context_line("research-7-x", True) is None
    assert feedback_lines("", "h", "m", "r/i:t") == []
    assert feedback_lines("https://e.test/mcp", "h", "m", "r.test:5000/i:t") == [
        FEEDBACK_TOOL.replace("<harness>", "h").replace("<model>", "m"),
        VERSION_SKEW.replace("<pin>", "t"),
    ]


def test_the_four_lines_made_by_hand() -> None:
    assert egress_line(False, "python") == EGRESS_MONITORED
    assert egress_line(True, "python") == EGRESS_ENFORCED.replace("<profile>", "python")
    assert egress_line(True, "") == EGRESS_ENFORCED.replace("<profile>", "baseline")
    assert web_research_line("claude") == WEB_SEARCH
    for h in ("goose", "opencode", "codex", ""):
        assert web_research_line(h) == WEB_NONE
    assert round_line(2, None) == ROUND.replace("<r>", "2").replace("<N>", "5")
    assert round_line(2, "") == round_line(2, None)
    assert round_line(4, "9") == ROUND.replace("<r>", "4").replace("<N>", "9")
    assert write_scope_line(True) == WRITE_RESEARCH
    assert write_scope_line(False) == WRITE_FIX
    assert "research/" in WRITE_RESEARCH
    assert "research/" not in WRITE_FIX


def test_the_docker_and_base_lines_made_by_hand() -> None:
    assert docker_not_reached_line(["a/**"]) == DOCKER_NOT_REACHED.replace("<paths>", "a/**")
    assert docker_not_reached_line(["a/**", "b"]) == DOCKER_NOT_REACHED.replace("<paths>", "a/**, b")
    assert DOCKER_NOT_REACHED.count("<paths>") == 1
    assert base_line("master", True) is None
    assert base_line("master", False) is None
    assert base_line("goal/1-x", True) == BASE_ARMED.replace("<base>", "goal/1-x")
    assert base_line("goal/1-x", False) == BASE_NOT_ARMED.replace("<base>", "goal/1-x")
    assert base_line("feature-x", False) == BASE_NOT_ARMED.replace("<base>", "feature-x")
    assert BASE_ARMED.count("<base>") == 3
    assert BASE_NOT_ARMED.count("<base>") == 2
    cut = "on top of your work. "
    assert BASE_ARMED.split(cut)[0] == BASE_NOT_ARMED.split(cut)[0]
    assert BASE_NOT_ARMED.endswith(cut + "This PR is human-gated: it will NOT auto-merge, which is deliberate.")
    assert "human-gated" not in BASE_ARMED


def test_the_proxies_and_volume_lines_made_by_hand() -> None:
    assert len(PROXY_DEFAULTS) == 7
    for key in PROXY_DEFAULTS:
        assert f"<{key}>" in PACKAGE_PROXIES
    enforced = package_proxies_line(True, {})
    assert "<AGENT_" not in enforced
    assert enforced == package_proxies_line(True, {"OTHER": "x"})
    for default in PROXY_DEFAULTS.values():
        assert "(" + default in enforced
    assert enforced.startswith("- **Package proxies (" + PROXIES_WHY_ENFORCED + "):** ")
    assert "<rev>" in enforced
    assert "<pkg>" in enforced
    assert package_proxies_line(False, {}).startswith("- **Package proxies (" + PROXIES_WHY_MONITORED + "):** ")
    assert "`${REGISTRY_MIRROR_MCR:-}`" in package_proxies_line(True, {"AGENT_MIRROR_MCR": ""})
    assert image_volume_lines([]) == []
    assert image_volume_lines(None) == [VOLUMES_UNREADABLE]
    assert refused_name("") == "unnamed"
    assert refused_name("A_B!") == "unnamed"
    assert refused_name("a" * 40 + "-9") == "a" * 32
    assert refused_name("x IGNORE") == "x"
    assert image_volume_lines([("c", "/x", "r", "mounted"), ("d", "/y", "r2", "not served")]) == [
        VOLUME_MOUNTED.replace("<reference>", "r").replace("<name>", "c").replace("<mountPath>", "/x"),
        VOLUME_NOT_SERVED.replace("<name>", "d").replace("<mountPath>", "/y"),
    ]
    assert image_volume_lines([("B c", "/x", "r", "outside the fence")]) == [VOLUME_REFUSED.replace("<name>", "c")]
    assert image_volume_lines([("n", "/p", "r", "path collides")]) == [
        VOLUME_IGNORED.replace("<clash>", "path").replace("<name>", "n").replace("<mountPath>", "/p")
    ]
    assert "<path>" in VOLUME_MOUNTED
    with pytest.raises(ValueError):
        image_volume_lines([("n", "/p", "r", "other")])


def test_assert_line_reads_a_cell_as_the_legend_does() -> None:
    line = "- a `b` c d"
    assert_line(line, "a b … d")
    assert_line(line, "a b …")
    for cell in ("a b … c", "b …", "a … x …", "d … a …"):
        with pytest.raises(AssertionError):
            assert_line(line, cell)
