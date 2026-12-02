"""A comment naming the key is not the pin line — no rule() label."""

from __future__ import annotations

from launch.specs_process import specs_process


def test_a_key_only_in_a_comment_is_unmounted_and_asks_no_manifest() -> None:
    def manifest(image: str) -> str | None:
        raise AssertionError(f"manifest called with {image}")

    pin = "# SNIPPETS_WHEEL=https://x/releases/download/v1.2.3/w.whl\nSNIPPETS_WHEEL_LOCAL=\n"
    result = specs_process({"root": "gateway/specs", "tests": "gateway/tests"}, "t",
                           lambda _t, _r: True, lambda _p: pin, manifest)
    assert (result.state, result.image) == ("unmounted", None)
