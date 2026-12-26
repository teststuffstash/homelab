"""RETRO-FINDINGS-IDENTITY (specs/findings.md): candidates → the finding state, by finding id.

Pure: standard library only, calls nothing, writes nothing. Same outcomes as the old member
`agents/retro_findings.py` `identity` / `combine`.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re


def finding_id(mechanism: str, surface: str) -> str:
    normalized = [re.sub(r"\s+", " ", x.strip().lower()) for x in (mechanism, surface)]
    return "rf-" + hashlib.sha256(json.dumps(normalized).encode()).hexdigest()[:16]


def add_reports(previous: dict | None, cells: list[tuple[str, str, list[dict]]], now: str) -> dict:
    state = copy.deepcopy(previous) if previous is not None else {"schema_version": 1, "findings": []}
    if state.get("schema_version") != 1:
        raise ValueError("unsupported previous state schema")
    by_id = {f["id"]: f for f in state["findings"]}
    for model, report, candidates in cells:
        for candidate in candidates:
            key = finding_id(candidate["mechanism"], candidate["surface"])
            if key not in by_id:
                by_id[key] = dict(copy.deepcopy(candidate), id=key, first_seen_at=now, occurrences=[], related_work=[])
            finding = by_id[key]
            occurrence = {"model": model, "report": report, "summary": candidate["summary"], "evidence": candidate["evidence"]}
            if occurrence not in finding["occurrences"]:
                finding["occurrences"].append(copy.deepcopy(occurrence))
            finding["related_work"] = sorted(set(finding["related_work"]) | set(candidate.get("related_work", [])))
    state["findings"] = sorted(by_id.values(), key=lambda f: f["id"])
    state["checked_at"] = now
    return state
