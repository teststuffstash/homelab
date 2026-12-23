"""The card's two reads — LAUNCH-CARD-SPECS-PROCESS, "The two reads" (specs/context.md).

`pin_reader(get, repo, base)` answers the `read_pin(path) -> str` of `specs_process()`: one GitHub
contents read, `GET /repos/<repo>/contents/<path>?ref=<base>`, whose JSON answer is `get(call)`
(the caller's; it raises when the read fails). The text is the answer's `content` decoded from base64;
every other answer is a file that cannot be read, and the read raises `OSError`.

`registry_manifest(base_url)` answers the `manifest(image) -> str | None` of `specs_process()`: an
anonymous token, then a HEAD of the image's manifest; the digest when the answer is `200` with a
`Docker-Content-Digest` of the form `sha256:` and 64 lowercase hex digits, else `None`. A redirect is
not followed. Each request waits at most `TIMEOUT` seconds. Nothing here prints, ends a process or
is called by a live launcher.

Standard library only; it parses at Python 3.11's grammar (the launcher pods' `python3`).
"""

from __future__ import annotations

import base64
import binascii
import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

REGISTRY = "https://ghcr.io"
TIMEOUT = 5
ACCEPT = ", ".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
))
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def pin_reader(get: Callable[[str], Any], repo: str, base: str) -> Callable[[str], str]:
    def read(path: str) -> str:
        call = "GET /repos/" + repo + "/contents/" + path + "?ref=" + base
        try:
            answer = get(call)
        except OSError:
            raise
        except Exception as exc:
            raise OSError("the contents read failed: " + call) from exc
        if (not isinstance(answer, dict) or answer.get("type") != "file"
                or answer.get("encoding") != "base64" or not isinstance(answer.get("content"), str)):
            raise OSError("not a file: " + path)
        try:
            return base64.b64decode(answer["content"]).decode("utf-8")
        except (binascii.Error, ValueError) as exc:
            raise OSError("the content does not decode: " + path) from exc
    return read


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def registry_manifest(base_url: str = REGISTRY, timeout: float = TIMEOUT) -> Callable[[str], str | None]:
    opener = urllib.request.build_opener(_NoRedirect)
    root = base_url.rstrip("/")

    def send(url: str, method: str, headers: dict[str, str]) -> tuple[int, Any, str | None]:
        wire = urllib.request.Request(url, headers=headers, method=method)
        try:
            with opener.open(wire, timeout=timeout) as resp:
                return resp.status, resp.read(1_000_000), resp.headers.get("Docker-Content-Digest")
        except urllib.error.HTTPError as err:
            return err.code, b"", err.headers.get("Docker-Content-Digest")

    def manifest(image: str) -> str | None:
        name, _, tag = image.partition("/")[2].rpartition(":")
        if not name or not tag:
            return None
        try:
            status, body, _ = send(root + "/token?scope=" + urllib.parse.quote("repository:" + name + ":pull", safe=":/"),
                                   "GET", {})
            token = json.loads(body).get("token") if status == 200 else None
            if not isinstance(token, str) or not token:
                return None
            status, _, digest = send(root + "/v2/" + name + "/manifests/" + tag, "HEAD",
                                     {"Authorization": "Bearer " + token, "Accept": ACCEPT})
        except (OSError, http.client.HTTPException, ValueError, AttributeError):
            return None
        if status == 200 and digest is not None and _DIGEST.fullmatch(digest):
            return digest
        return None

    return manifest
