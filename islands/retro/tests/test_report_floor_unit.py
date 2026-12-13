"""The component alone (unlabelled): a `kind` the page does not define."""

import pytest

from retro_island.report_floor import report_floor


def test_bad_kind():
    with pytest.raises(ValueError):
        report_floor("x", "bogus")
