"""RETRO-REPORT-FLOOR (specs/cell.md) — world ride-logs. One case per row of the page's table: the recorded
ride log of `platform-r12-claude` as it is, or with the ONE change the row's `input` cell names."""

import allure
import pytest
from conftest import rule

from retro_island import reports, worlds
from retro_island.report_floor import BEGIN, END, is_reason, report_floor

pytestmark = rule("RETRO-REPORT-FLOOR")

AS_RECORDED = "as recorded"
CUT_BEFORE_BEGIN = "cut before the `BEGIN-RETRO-REPORT` line (10 lines stay)"
SKELETON = "the block cut to its 10 lines that start with `#`"
MULTI = "three empty marker pairs inserted before the `BEGIN-RETRO-REPORT` line"
NO_MARKERS = "the two marker lines removed (191 lines stay)"
NO_END = "the `END-RETRO-REPORT` line removed"
EMPTY_BLOCK = "every line of the block removed"
BLOCK_ALONE = "the block alone: the two marker lines and every line outside them removed"
CUT_AT_19 = "the block cut after its 19th content line (its first 22 lines stay)"

ROWS = [
    pytest.param("ride-logs", AS_RECORDED, "log", "the block", "—", 0, id="present"),
    pytest.param("ride-logs", CUT_BEFORE_BEGIN, "log", "—", "no-markers", 1, id="missing"),
    pytest.param("ride-logs", SKELETON, "log", "—", "under-floor: 0 content lines < 20", 1, id="⚖ skeleton"),
    pytest.param("ride-logs", MULTI, "log", "the block", "—", 0, id="multi-block"),
    pytest.param("ride-logs", NO_MARKERS, "log", "—", "no-markers", 1, id="⚖ longlog"),
    pytest.param("ride-logs", NO_END, "log", "—", "no-markers", 1, id="one marker only"),
    pytest.param("ride-logs", EMPTY_BLOCK, "log", "—", "empty", 1, id="an empty block"),
    pytest.param("ride-logs", BLOCK_ALONE, "report", "the input", "—", 0, id="⚖ a report declared as a report"),
    pytest.param("ride-logs", CUT_AT_19, "log", "—", "under-floor: 19 content lines < 20", 1, id="one content line under the floor"),
]


def recorded() -> str:
    return worlds.load("ride-logs", "platform-r12-claude").body


def parts(text: str) -> tuple[list[str], int, int]:
    """(lines, index of the BEGIN line, index of the END line) of the recorded log."""
    lines = text.splitlines()
    (b,) = [i for i, ln in enumerate(lines) if BEGIN in ln]
    (e,) = [i for i, ln in enumerate(lines) if END in ln]
    return lines, b, e


def block_of(text: str) -> str:
    lines, b, e = parts(text)
    return "".join(ln + "\n" for ln in lines[b + 1 : e])


def make_text(change: str) -> str:
    """The recorded body with the ONE change the `input` cell names."""
    text = recorded()
    lines, b, e = parts(text)
    nl = [ln + "\n" for ln in lines]
    block = nl[b + 1 : e]
    if change == AS_RECORDED:
        return text
    if change == CUT_BEFORE_BEGIN:
        return "".join(nl[:b])
    if change == SKELETON:
        return "".join(nl[: b + 1] + [ln for ln in block if ln.startswith("#")][:10] + nl[e:])
    if change == MULTI:
        return "".join(nl[:b] + [f"{BEGIN}\n{END}\n"] * 3 + nl[b:])
    if change == NO_MARKERS:
        return "".join(nl[:b] + block + nl[e + 1 :])
    if change == NO_END:
        return "".join(nl[:e] + nl[e + 1 :])
    if change == EMPTY_BLOCK:
        return "".join(nl[: b + 1] + nl[e:])
    if change == BLOCK_ALONE:
        return "".join(block)
    if change == CUT_AT_19:
        n = 0
        for i, ln in enumerate(block):
            if ln.strip() and not ln.startswith("#"):
                n += 1
                if n == 19:
                    return "".join(nl[: b + 1] + block[: i + 1] + nl[e:])
    raise AssertionError(change)


@pytest.mark.parametrize("world, input, kind, expected_report, expected_reason, expected_rc", ROWS)
def test_report_floor(world, input, kind, expected_report, expected_reason, expected_rc):
    allure.dynamic.parameter("world", world)
    text = make_text(input)
    result = report_floor(text, kind)
    if expected_report == "the block":
        assert result == block_of(recorded()) == reports.load()[0].text
    elif expected_report == "the input":
        assert result == text
    else:
        assert result == expected_reason and is_reason(result)
    assert (0 if not is_reason(result) else 1) == expected_rc
