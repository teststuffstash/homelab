"""The review reflex's tables on `specs/review-reflex.md` are well formed (goal #3878, child 1): unlabelled.

No component exists yet; the rows are read here only to hold the shape the later children's `rule()` cases decode:
the first header cell is `description` and every row runs over the recorded world `pr-board`.
"""

from .page import tables
from .world import ISLAND

PAGE = ISLAND / "specs" / "review-reflex.md"
QUESTIONS = [
    "Which PR does the lane review next?",
    "What does the dispatch carry?",
    "Does a picked PR trip a breaker?",
    "Is an un-armed worker PR armed?",
]


def test_the_reflex_tables_name_their_world_in_every_row():
    found = {q: (h, rows) for q, h, rows in tables(PAGE) if q in QUESTIONS}
    assert sorted(found) == sorted(QUESTIONS)
    for question, (header, rows) in found.items():
        assert header[0] == "description", question
        assert "world" in header and rows, question
        at = header.index("world")
        assert {r[at] for r in rows} == {"pr-board"}, question
