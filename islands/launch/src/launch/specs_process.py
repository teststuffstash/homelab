"""The spec-process switch of the environment card — LAUNCH-CARD-SPECS-PROCESS (specs/context.md).

`specs_process(specs, touches, reaches, read_pin, manifest, extra_specs=())` answers `mounted` (with the image by
digest), `unmounted` or `""`. It ends no process and prints nothing. The three calls are injected:

- `reaches(touches, roots) -> bool` — the scan's footprint predicate (`fp_conflict`);
- `read_pin(path) -> str` — reads one file at the ride's base: the pin file, or a further root's
  `README.md`; raises `OSError` when it cannot be read;
- `manifest(image) -> str | None` — the digest, or `None` when no anonymously served manifest exists.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

IMAGE = "ghcr.io/teststuffstash/allure-behavior-snippets-process"
_KEY = "SNIPPETS_WHEEL="
_MARK = "/releases/download/v"
_LINK = re.compile(
    r"allure-behavior-snippets/blob/v([0-9][0-9A-Za-z.-]*)/allure_behavior_snippets/process/RULES\.md")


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


def _readme_version(read_pin: Callable[[str], str], root: str) -> str | None:
    try:
        found = _LINK.search(read_pin(f"{root}/README.md"))
    except OSError:
        return None
    return found.group(1) if found else None


def _pin_version(specs: Mapping[str, str], read_pin: Callable[[str], str]) -> str | None:
    try:
        return _version(read_pin(_pin_path(specs)))
    except OSError:
        return None


def _mount(version: str | None, manifest: Callable[[str], str | None]) -> SpecsProcess:
    if version is None:
        return SpecsProcess("unmounted")
    image = f"{IMAGE}:v{version}"
    digest = manifest(image)
    if digest is None:
        return SpecsProcess("unmounted")
    return SpecsProcess("mounted", f"{image}@{digest}")


def specs_process(
    specs: Mapping[str, str] | None,
    touches: str,
    reaches: Callable[[str, str], bool],
    read_pin: Callable[[str], str],
    manifest: Callable[[str], str | None],
    extra_specs: Sequence[Mapping[str, str]] = (),
) -> SpecsProcess:
    if specs is not None and reaches(touches, f"{specs['root']}/**, {specs['tests']}/**"):
        return _mount(_pin_version(specs, read_pin), manifest)
    for entry in extra_specs:
        roots = f"{entry['root']}/**"
        if "tests" in entry:
            roots += f", {entry['tests']}/**"
        if reaches(touches, roots):
            version = _readme_version(read_pin, entry["root"])
            if version is None and specs is not None:
                version = _pin_version(specs, read_pin)
            return _mount(version, manifest)
    return SpecsProcess("")
