"""The spec-process switch of the environment card — LAUNCH-CARD-SPECS-PROCESS (specs/context.md).

`specs_process(specs, touches, reaches, read_pin, manifest)` answers `mounted` (with the image by
digest), `unmounted` or `""`. It ends no process and prints nothing. The three calls are injected:

- `reaches(touches, roots) -> bool` — the scan's footprint predicate (`fp_conflict`);
- `read_pin(path) -> str` — raises `OSError` when the pin cannot be read at the ride's base;
- `manifest(image) -> str | None` — the digest, or `None` when no anonymously served manifest exists.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

IMAGE = "ghcr.io/teststuffstash/allure-behavior-snippets-process"
_KEY = "SNIPPETS_WHEEL="
_MARK = "/releases/download/v"


@dataclass(frozen=True)
class SpecsProcess:
    state: str  # "", "mounted" or "unmounted"
    image: str | None = None


def _pin_path(specs: Mapping[str, str]) -> str:
    if specs.get("pin"):
        return specs["pin"]
    parent = specs["root"].rpartition("/")[0]
    return f"{parent}/scripts/lib/snippets.sh" if parent else "scripts/lib/snippets.sh"


def _version(pin: str) -> str | None:
    """The version of the FIRST column-0 `SNIPPETS_WHEEL=` line, or None."""
    for line in pin.splitlines():
        if line.startswith(_KEY):
            _, mark, rest = line.partition(_MARK)
            version = rest.split("/", 1)[0] if mark and "/" in rest else ""
            return version or None
    return None


def specs_process(
    specs: Mapping[str, str] | None,
    touches: str,
    reaches: Callable[[str, str], bool],
    read_pin: Callable[[str], str],
    manifest: Callable[[str], str | None],
) -> SpecsProcess:
    if specs is None:
        return SpecsProcess("")
    if not reaches(touches, f"{specs['root']}/**, {specs['tests']}/**"):
        return SpecsProcess("")
    try:
        pin = read_pin(_pin_path(specs))
    except OSError:
        return SpecsProcess("unmounted")
    version = _version(pin)
    if version is None:
        return SpecsProcess("unmounted")
    image = f"{IMAGE}:v{version}"
    digest = manifest(image)
    if digest is None:
        return SpecsProcess("unmounted")
    return SpecsProcess("mounted", f"{image}@{digest}")
