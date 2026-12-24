"""Edges of the harvest's PR decision that no row holds (unlabelled)."""

import pytest

from retro_island.harvest_pr import decide


def test_a_merged_pr_alone_needs_the_third_fact():
    with pytest.raises(ValueError, match="must be read"):
        decide(None, "https://github.com/o/r/pull/1")


def test_an_open_pr_does_not_read_the_merged_one():
    assert decide("https://github.com/o/r/pull/2", "https://github.com/o/r/pull/1") == decide("https://github.com/o/r/pull/2", None)
