"""The kind of a decision, on each side (SCAN-SWITCH-SHADOW's second table), and the lines each side prints."""

from __future__ import annotations

import re

ITEM = re.compile(r"(issue|PR) #([0-9]+)")
SPAWN = re.compile(r"spawn (\S+) (\S+)(?: (?:bump-class|assembly|assembly-ci-red|work-branch)=\S+)?$")
PASS_LINE = re.compile(r"(hold|report) (.*)")

# An old line is recognised by its start (never by a text inside an item's title): (start pattern, kind).
OLD_LINES: tuple[tuple[str, str], ...] = (
    (r"⛔ BODY-BLOCK MALFORMED", "body-block-malformed"),
    (r"⏳ queued-blocked \(", "queued-blocked"),
    (r"⏳ queued-held-by-ghost —", "queued-held-by-ghost"),
    (r"⛔ GUARDED-SET PROBE-FAILED —", "guarded-set-unreadable"),
    (r"⛔ pin-only GUARDED path —", "pin-only-guarded"),
    (r"⛔ operator-lane path —", "operator-lane"),
    (r"⛔ GOVERNANCE-SET PROBE-FAILED —", "governance-set-unreadable"),
    (r"⛔ GOVERNANCE path —", "governance"),
    (r"⏳ footprint held \(", "footprint"),
    (r"⏳ footprint NOT holding siblings —", "footprint-released"),
    (r"⏳ project WIP at ceiling \(", "wip-ceiling"),
    (r"⏳ held \(item session in flight\) —", "item-session-in-flight"),
    (r"⏳ PR budget \(", "pr-cap-per-base"),
    (r"⛔ issue #[0-9]+ — machine block MALFORMED", "c4c5-block-malformed"),
    (r"⛔ goal child in an undecidable state —", "c4c5-undecidable"),
    (r"⏳ changes-requested held — a worker is already riding issue", "changes-requested-worker-live"),
    (r"⏳ changes-requested held \(item session in flight\) —", "changes-requested-session-in-flight"),
    (r"⏳ changes-requested held — source issue", "changes-requested-source-blocked"),
    (r"⏳ changes-requested BLOCKED-ON —", "changes-requested-blocked-on"),
    (r"⏳ changes-requested held \(re-review pending —", "changes-requested-rereview-pending"),
    (r"⚠ changes-requested NO-OP round → agent/arbitrate:", "changes-requested-escalated"),
    (r"⚠ changes-requested no-op arbitrate FAILED to label", "changes-requested-escalated"),
    (r"changes-requested no-op on PR #[0-9]+ is not a re-run case", "changes-requested-escalated"),
    (r"⏳ merge-conflict held — a worker is already riding issue", "merge-conflict-worker-live"),
    (r"⏳ merge-conflict held — source issue", "merge-conflict-source-blocked"),
    (r"⏳ merge-conflict held — PR #[0-9]+ is blocked-on:", "merge-conflict-blocked-on"),
    (r"⏳ merge-conflict DEBOUNCED —", "merge-conflict-debounced"),
    (r"⚠ merge-conflict PR #[0-9]+ is seat-authored", "merge-conflict-seat-authored"),
    (r"⚠ merge-conflict PR #[0-9]+ has a NULL author", "merge-conflict-null-author"),
    (r"⏳ merge-conflict Renovate PR #[0-9]+ carries a non-Renovate commit", "renovate-rebase-adapted"),
    (r"⏳ merge-conflict Renovate PR #[0-9]+: rebase already requested", "renovate-rebase-requested"),
    (r"⚠ merge-conflict Renovate PR #[0-9]+ has no rebase checkbox", "renovate-rebase-no-checkbox"),
    (r"✓ merge-conflict Renovate PR #[0-9]+: rebase requested", "renovate-rebase-tick"),
    (r"⚠ merge-conflict Renovate PR #[0-9]+: could not tick", "renovate-rebase-tick"),
    (r"⏳ unarmed-major held — PR #[0-9]+ is blocked-on:", "unarmed-major-blocked-on"),
    (r"⏳ unarmed-major SETTLING —", "unarmed-major-settling"),
    (r"⏳ unarmed-major DEBOUNCED —", "unarmed-major-debounced"),
    (r"⚠ unarmed-major RIDES EXHAUSTED → agent/arbitrate:", "unarmed-major-escalated"),
    (r"⚠ unarmed-major rides exhausted on PR #", "unarmed-major-escalated"),
    (r"⚠ unarmed-major RIDE CHANGED NOTHING → agent/arbitrate:", "unarmed-major-escalated"),
    (r"⚠ unarmed-major ride changed nothing on PR #", "unarmed-major-escalated"),
)
OLD_COMPILED = tuple((re.compile(p), k) for p, k in OLD_LINES)

# A pass `report <word>` line's kind, where it is not the word itself (the rest of the second table's words are their own kind).
REPORT_ALIASES = {
    "changes-requested-arbitrated": "changes-requested-escalated",
    "changes-requested-arbitrate-failed": "changes-requested-escalated",
    "changes-requested-noop-round": "changes-requested-escalated",
    "renovate-rebase-ticked": "renovate-rebase-tick",
    "renovate-rebase-tick-failed": "renovate-rebase-tick",
    "unarmed-major-arbitrated": "unarmed-major-escalated",
    "unarmed-major-rides-exhausted": "unarmed-major-escalated",
    "unarmed-major-arbitrate-failed": "unarmed-major-escalated",
    "unarmed-major-noop-ride": "unarmed-major-escalated",
}
REPORT_OWN = {
    "footprint-released", "c4c5-block-malformed", "c4c5-undecidable",
    "changes-requested-worker-live", "changes-requested-session-in-flight", "changes-requested-source-blocked",
    "changes-requested-blocked-on", "changes-requested-rereview-pending", "changes-requested-noop-rerun",
    "merge-conflict-worker-live", "merge-conflict-source-blocked", "merge-conflict-blocked-on", "merge-conflict-debounced",
    "merge-conflict-seat-authored", "merge-conflict-null-author",
    "renovate-rebase-adapted", "renovate-rebase-requested", "renovate-rebase-no-checkbox",
    "unarmed-major-blocked-on", "unarmed-major-settling", "unarmed-major-debounced",
}
PR_WORDS = ("changes-requested", "merge-conflict", "renovate", "unarmed-major")
HOLD_KINDS = {
    "body-block-malformed", "queued-blocked", "queued-held-by-ghost", "guarded-set-unreadable", "pin-only-guarded", "operator-lane",
    "governance-set-unreadable", "governance", "footprint", "wip-ceiling", "item-session-in-flight", "pr-cap-per-base",
}


def old_kind(line: str) -> str | None:
    for pattern, kind in OLD_COMPILED:
        if pattern.match(line):
            return kind
    return None


def old_decisions(stdout: str, name: str) -> tuple[dict[str, set[str]], list[str]]:
    """(item → kinds, the unrecognised decision lines) of the old member's report lines for the repository `name`."""
    kinds: dict[str, set[str]] = {}
    unknown: list[str] = []
    lead = f"[{name}] "
    current: tuple[str | None, list[str], str] | None = None  # (kind, item lines, the decision line)

    def close() -> None:
        if current is None:
            return
        kind, item_lines, line = current
        if kind is None:
            unknown.append(line)
            return
        found = [m for ln in item_lines for m in ITEM.finditer(ln)] or list(ITEM.finditer(line))[:1]
        for m in found:
            kinds.setdefault(f"{m[1].lower()}-{m[2]}", set()).add(kind)

    for line in stdout.splitlines():
        if line.startswith(lead):
            close()
            current = (old_kind(line[len(lead):]), [], line)
        elif line.startswith("  ") and current is not None:
            current[1].append(line)
        else:
            close()
            current = None
    close()
    return kinds, unknown


def item_of(kind: str, number: str) -> str:
    return f"{'pr' if kind.startswith(PR_WORDS) else 'issue'}-{number}"


def pass_decisions(stdout: str, name: str) -> tuple[dict[str, set[str]], list[tuple[str, str]]]:
    """(item → kinds, the (item, word) of each line no row names) of the pass's stdout for the repository `name`."""
    kinds: dict[str, set[str]] = {}
    new_only: list[tuple[str, str]] = []
    for line in stdout.splitlines():
        if line.startswith("spawn "):
            m = SPAWN.fullmatch(line)
            if not m:
                continue
            parts = m[1].split("|")
            if len(parts) < 3 or parts[1] != name:
                continue
            kind = f"spawn {parts[0]}{'|' + parts[3] if len(parts) > 3 and parts[3] else ''} {m[2]}"
            kinds.setdefault(parts[2], set()).add(kind)
            continue
        m = PASS_LINE.fullmatch(line)
        if not m:
            continue
        words = m[2].split()
        if m[1] == "hold":
            word = words[1] if len(words) > 1 else ""
            at = words[2] if len(words) > 2 else ""
            known = word in HOLD_KINDS
            kind = word
        else:
            word = words[0] if words else ""
            at = words[1] if len(words) > 1 else ""
            kind = REPORT_ALIASES.get(word, word)
            known = word in REPORT_ALIASES or word in REPORT_OWN
        slug, _, number = at.partition("#")
        if not number.isdigit() or slug.split("/")[-1] != name:
            continue
        item = item_of(word, number)
        if known:
            kinds.setdefault(item, set()).add(kind)
        else:
            new_only.append((item, word))
    return kinds, new_only
