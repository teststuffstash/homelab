"""The card's reads of GitHub and of the registries — LAUNCH-CARD-SPECS-PROCESS, "The two reads", and
LAUNCH-CARD-FACTS, "How an entry's registry is asked" (specs/context.md).

`pin_reader(get, repo, base)` answers the `read_pin(path) -> str` of `specs_process()`: one GitHub
contents read, `GET /repos/<repo>/contents/<path>?ref=<base>`, whose JSON answer is `get(call)`
(the caller's; it raises when the read fails). The text is the answer's `content` decoded from base64;
every other answer is a file that cannot be read, and the read raises `OSError`.

`registry_manifest(base_url)` answers the `manifest(image) -> str | None` of `specs_process()`: an
anonymous token, then a HEAD of the image's manifest; the digest when the answer is `200` with a
`Docker-Content-Digest` of the form `sha256:` and 64 lowercase hex digits, else `None`. A redirect is
not followed. Each request waits at most `TIMEOUT` seconds.

A registry request fails when it gets no answer or is answered `429` or `500`-`599`; a failed one is sent
again after each of `WAITS`, so 3 times at most. Every other answer is taken as it comes.

`registry_served(ghcr_url, lan_url)` answers the `served(reference) -> bool` of
`image_volume_outcomes()` for the two forms of reference the fence leaves: a HEAD of the manifest by its
digest, with no token at the LAN registry and with an anonymous one at `ghcr.io`; served when that
request answers `200`, whatever its headers. Nothing here prints, ends a process or is called by a live
launcher.

Standard library only; it parses at Python 3.11's grammar (the launcher pods' `python3`).
"""

from __future__ import annotations

import base64
import binascii
import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

REGISTRY = "https://ghcr.io"
LAN_REGISTRY = "https://registry.teststuff.net"
TIMEOUT = 5
WAITS = (1, 2)  # seconds before the second and the third sending of a failed request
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


Send = Callable[[str, str, dict[str, str]], tuple[int, Any, "str | None"]]


def _sender(timeout: float) -> Send:
    """One request, sent again while it fails, no redirect followed: the last sending's status, body and
    `Docker-Content-Digest`; raises when the last sending got no answer."""
    opener = urllib.request.build_opener(_NoRedirect)

    def send_once(url: str, method: str, headers: dict[str, str]) -> tuple[int, Any, str | None]:
        wire = urllib.request.Request(url, headers=headers, method=method)
        try:
            with opener.open(wire, timeout=timeout) as resp:
                body = resp.read(1_000_000)
                if resp.length:  # a bounded read answers a body cut short without raising
                    raise http.client.IncompleteRead(body, resp.length)
                return resp.status, body, resp.headers.get("Docker-Content-Digest")
        except urllib.error.HTTPError as err:
            return err.code, b"", err.headers.get("Docker-Content-Digest")

    def send(url: str, method: str, headers: dict[str, str]) -> tuple[int, Any, str | None]:
        for wait in WAITS:
            try:
                answer = send_once(url, method, headers)
            except (OSError, http.client.HTTPException):
                pass
            else:
                if answer[0] != 429 and not 500 <= answer[0] <= 599:
                    return answer
            time.sleep(wait)
        return send_once(url, method, headers)

    return send


def _bearer(send: Send, root: str, name: str) -> str | None:
    """The anonymous pull token of the repository `name`, or `None`."""
    status, body, _ = send(root + "/token?scope=" + urllib.parse.quote("repository:" + name + ":pull", safe=":/"),
                           "GET", {})
    token = json.loads(body).get("token") if status == 200 else None
    return token if isinstance(token, str) and token else None


_NO_ANSWER = (OSError, http.client.HTTPException, ValueError, AttributeError)


def registry_manifest(base_url: str = REGISTRY, timeout: float = TIMEOUT) -> Callable[[str], str | None]:
    send = _sender(timeout)
    root = base_url.rstrip("/")

    def manifest(image: str) -> str | None:
        name, _, tag = image.partition("/")[2].rpartition(":")
        if not name or not tag:
            return None
        try:
            token = _bearer(send, root, name)
            if token is None:
                return None
            status, _, digest = send(root + "/v2/" + name + "/manifests/" + tag, "HEAD",
                                     {"Authorization": "Bearer " + token, "Accept": ACCEPT})
        except _NO_ANSWER:
            return None
        if status == 200 and digest is not None and _DIGEST.fullmatch(digest):
            return digest
        return None

    return manifest


def registry_served(ghcr_url: str = REGISTRY, lan_url: str = LAN_REGISTRY,
                    timeout: float = TIMEOUT) -> Callable[[str], bool]:
    send = _sender(timeout)
    ghcr, lan = ghcr_url.rstrip("/"), lan_url.rstrip("/")

    def served(reference: str) -> bool:
        host, _, rest = reference.partition("/")
        name, _, digest = rest.rpartition("@")
        if host not in ("ghcr.io", "registry.teststuff.net") or not name or not digest:
            return False
        headers = {"Accept": ACCEPT}
        try:
            if host == "ghcr.io":
                token = _bearer(send, ghcr, name)
                if token is None:
                    return False
                headers["Authorization"] = "Bearer " + token
            root = ghcr if host == "ghcr.io" else lan
            status, _, _ = send(root + "/v2/" + name + "/manifests/" + digest, "HEAD", headers)
        except _NO_ANSWER:
            return False
        return status == 200

    return served
