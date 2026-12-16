"""RETRO-ACCEPT-QUEUE (specs/findings.md): the read side of the acceptance act's port — `read`, `marked` and
`children` as GitHub GETs. Standard library only; the module sends no request itself and writes nothing: the
caller gives `get(path, query) -> (status, body)`, one GET, `(None, None)` when GitHub gave no answer."""

from __future__ import annotations

import json
import re

from retro_island.findings_reconcile import ReconcileRefused, api_path, read_answer

_MARKER = re.compile(r"<!-- retro-finding:(rf-[0-9a-f]{16}) -->")
_ISSUE_PATH = re.compile(r"/repos/[^/]+/[^/]+/issues/[0-9]+")


class Unread(RuntimeError):
    """A list read gave no usable answer."""


def _json(status, body):
    if status != 200 or body is None:
        raise Unread("no usable answer")
    try:
        return json.loads(body)
    except ValueError as e:
        raise Unread("answer is not JSON") from e


class GitHubReads:
    def __init__(self, get):
        self._get = get

    def read(self, url: str) -> dict:
        status, body = self._get(api_path(url), {})
        answer = read_answer(status, body)
        if "error" not in answer:
            data = json.loads(body)
            answer["title"] = data.get("title") or ""
            answer["body"] = data.get("body") or ""
        return answer

    def marked(self, repo: str, marker: str) -> list[str]:
        m = _MARKER.fullmatch(marker) if isinstance(marker, str) else None
        if m is None:
            raise Unread("not a finding marker")
        query = {"q": f'repo:{repo} is:issue in:body "retro-finding:{m.group(1)}"', "per_page": "100"}
        data = _json(*self._get("/search/issues", query))
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise Unread("no items")
        items = data["items"]
        if data.get("incomplete_results") is not False or data.get("total_count") != len(items):
            raise Unread("incomplete search answer")
        return [i["html_url"] for i in items if marker in (i.get("body") or "")]

    def children(self, parent: str) -> list[str]:
        try:
            path = api_path(parent)
        except ReconcileRefused as e:
            raise Unread("parent is not an issue URL") from e
        if _ISSUE_PATH.fullmatch(path) is None:
            raise Unread("parent is not an issue URL")
        data = _json(*self._get(path + "/sub_issues", {"per_page": "100"}))
        if not isinstance(data, list) or len(data) >= 100:
            raise Unread("no complete list")
        return [i["html_url"] for i in data]
