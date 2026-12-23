"""The `fleet-reader-rekey` and `fleet-fault-unlatch` families, old member against the fleet clause's components (`scan_island.scan.fleet.strike`, `fleet_unlatch`).

No case here carries a `rule()` label: a comparison is not evidence (islands/README.md §Built from the specs, never copied, rule 4). A case counts as
compared only when both sides decided; a differing case passes only with a ruling in `comparison/fleet-clause.rulings`. Mechanism: tests/compare_scan_fleet.py.
"""

import allure
import pytest

from .compare_scan_fleet import RULINGS, cases, compare, load_rulings, verdict
from .fleet import FAMILY
from .replay import FIXTURES, load_family, load_rows

CASES = cases()


def test_the_case_set_is_every_row_of_the_rekey_family_and_every_unlatch_fixture():
    ids = [c.name for c in CASES]
    assert [r.id for r in load_rows(load_family(FAMILY))] == [c.name for c in CASES if c.kind == "strike"]
    assert [c.name for c in CASES if c.kind == "release"] == sorted(d.name for d in FIXTURES.glob("fleet-fault-unlatch-*") if d.is_dir())
    assert len(ids) == len(set(ids)) == 20


@pytest.mark.parametrize("case", CASES, ids=[c.name for c in CASES])
def test_old_and_new_agree_or_the_rulings_file_rules_the_difference(case):
    result = compare(case)
    with allure.step(f"old: {result.old}; new: {result.new}"):
        assert verdict(result, load_rulings().get(case.name)) is None, verdict(result, load_rulings().get(case.name))


def test_every_ruling_names_a_case():
    assert set(load_rulings()) <= {c.name for c in CASES}, RULINGS
