"""Unlabelled (no table row names these): the report's text is written byte for byte, and no file leaves the directory."""

import pytest

from retro_island.harvest_name import Leg
from retro_island.harvest_stage import stage_reports

REPORT = "a\r\nb\fc \udcff\n" * 20
LOG = f"BEGIN-RETRO-REPORT\n{REPORT}END-RETRO-REPORT\n"


def test_the_report_is_written_byte_for_byte(tmp_path):
    staged = stage_reports(Leg("claude", LOG), None, prepared_at="2026-12-21T05:00:41Z", series="platform", run_id="r17", directory=tmp_path)
    (name,) = staged.files
    assert (tmp_path / name).read_bytes() == REPORT.encode("utf-8", "surrogateescape")


def test_a_file_name_holding_a_path_is_refused(tmp_path):
    directory = tmp_path / "staged"
    directory.mkdir()
    with pytest.raises(ValueError, match="must not hold a path"):
        stage_reports(Leg("claude", LOG), None, prepared_at="2026-12-21T05:00:41Z", series="../platform", run_id="r17", directory=directory)
    assert list(tmp_path.rglob("*")) == [directory]
