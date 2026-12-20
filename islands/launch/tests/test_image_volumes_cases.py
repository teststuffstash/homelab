"""The 25 labelled LAUNCH-CARD-FACTS cases of "Which outcome an image-volume entry has".

id = the row's description cell; every input cell is read from the page at collection. The
registry is the row's `not_served` cell, and each reference it is asked about is recorded.
"""

from __future__ import annotations

import json
from pathlib import Path

import allure
import pytest

from conftest import rule
from launch.image_volumes import image_volume_outcomes
from page import table_under

CONTEXT = Path(__file__).resolve().parent.parent / "specs" / "context.md"
ROWS = table_under("Which outcome an image-volume entry has", page=CONTEXT)
CASES = {row.id: row for row in ROWS}
DIGEST_D = "sha256:d0e86892e2ded179be6588904a20ed0131ce89669e536f4fddcd6fe990bea3f0"
DIGEST_Z = "sha256:" + "0" * 64


def _cell(text: str) -> str:
    return text.replace("sha256:D", DIGEST_D).replace("sha256:Z", DIGEST_Z)


def _refs(text: str) -> list[str]:
    return [] if text == "—" else _cell(text).split(", ")


@pytest.mark.parametrize("case_id", [pytest.param(row.id, marks=rule("LAUNCH-CARD-FACTS"), id=row.id)
                                      for row in ROWS])
def test_image_volume_outcomes(case_id: str) -> None:
    row = CASES[case_id]
    allure.dynamic.title(case_id)
    allure.dynamic.parameter("world", row["world"])
    if row["claim_read"] == "fails":
        fixer = None
    else:
        assert row["claim_read"] == "answers"
        fixer = {} if row["image_volumes"] == "(not declared)" else {
            "imageVolumes": json.loads(_cell(row["image_volumes"]))}
    not_served = _refs(row["not_served"])
    asked: list[str] = []

    def served(reference: str) -> bool:
        asked.append(reference)
        return reference not in not_served

    with allure.step(f"when the claim gives {row['image_volumes']} and the registry does not serve "
                     f"{row['not_served']}"):
        result = image_volume_outcomes(fixer, served)

    with allure.step(f"then the registry is asked about {row['asked?']}"):
        assert asked == _refs(row["asked?"])

    expected = row["outcomes?"]
    with allure.step(f"then outcomes? is {expected}"):
        if expected == "(unreadable)":
            assert result is None
        elif expected == "(none)":
            assert result == []
        else:
            assert result is not None
            assert [o for *_, o in result] == expected.split(", ")
            entries = fixer["imageVolumes"]  # type: ignore[index]
            for (name, path, reference, _), entry in zip(result, entries, strict=True):
                for got, key in ((name, "name"), (path, "mountPath"), (reference, "reference")):
                    value = entry.get(key) if isinstance(entry, dict) else None
                    assert got == (value if isinstance(value, str) else "")
