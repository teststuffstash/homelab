"""RETRO-ACCEPT-QUEUE (specs/findings.md): the acceptance act's port — `read`, `marked` and `children` as GitHub
GETs (`GitHubReads`), `create`, `bind` and `label` as GitHub POSTs (`GitHubPort`). Standard library only; the
module sends no request itself: the caller gives `get(path, query) -> (status, body)`, one GET, and
`send(path, payload) -> (status, body)`, one POST with a JSON payload, each `(None, None)` when GitHub gave no
answer."""

from __future__ import annotations

import json
import re

from retro_island.findings_reconcile import ReconcileRefused, api_path, read_answer

_MARKER = re.compile(r"<!-- retro-finding:(rf-[0-9a-f]{16}) -->")
_ISSUE_PATH = re.compile(r"/repos/[^/]+/[^/]+/issues/[0-9]+")


_REPO = re.compile(r"[\w.-]+/[\w.-]+")


class Unread(RuntimeError):
    """A list read gave no usable answer."""


class Unsent(RuntimeError):
    """A write gave no usable answer."""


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


def _issue_path(url):
    try:
        path = api_path(url)
    except ReconcileRefused as e:
        raise Unsent("not an issue URL") from e
    if _ISSUE_PATH.fullmatch(path) is None:
        raise Unsent("not an issue URL")
    return path


class GitHubPort(GitHubReads):
    def __init__(self, get, send):
        super().__init__(get)
        self._send = send

    def _post(self, path, payload):
        status, body = self._send(path, payload)
        if type(status) is not int or not 200 <= status <= 299:
            raise Unsent("write not sent")
        return body

    def create(self, repo: str, title: str, body: str, labels) -> str:
        if not isinstance(repo, str) or _REPO.fullmatch(repo) is None:
            raise Unsent("not a repo")
        answer = self._post(f"/repos/{repo}/issues", {"title": title, "body": body, "labels": list(labels)})
        try:
            data = json.loads(answer) if answer is not None else None
        except ValueError:
            data = None
        url = data.get("html_url") if isinstance(data, dict) else None
        if not isinstance(url, str) or re.fullmatch(re.escape(f"https://github.com/{repo}/issues/") + "[0-9]+", url) is None:
            raise Unsent("answer names no issue of the repo")
        return url

    def bind(self, parent: str, url: str) -> bool:
        """True: the bind was sent. False: the issue has a parent already, and nothing was sent."""
        parent_path = _issue_path(parent)
        path = _issue_path(url)
        status, body = self._get(path, {})
        try:
            data = json.loads(body) if status == 200 and body is not None else None
        except ValueError:
            data = None
        ident = data.get("id") if isinstance(data, dict) else None
        if type(ident) is not int:
            raise Unread("no id")
        if data.get("parent_issue_url") is not None:
            return False
        self._post(parent_path + "/sub_issues", {"sub_issue_id": ident})
        return True

    def label(self, url: str, labels) -> None:
        self._post(_issue_path(url) + "/labels", {"labels": list(labels)})
