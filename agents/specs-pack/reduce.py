#!/usr/bin/env python3
"""Reduce a specs-reviewer context pack IN PLACE: name what did not change (FU-334, homelab#5329).

    reduce.py PACK_DIR GIT_DIR

Runs after the pinned `evidence-pack` (docs/agents/specs-reviewer.md §The pack is reduced). A
touched rule whose own text the PR did not change is LISTED (one line, no section, no digest block,
no per-rule file); a changed `worlds/**/*.json` is one line in the spec diff. Every changed rule
stays whole.

The caller hands this a COPY of the pack and keeps the original on any non-zero exit, so this code
never has to leave a consistent pack behind after a failure: anything it does not recognise raises.
Stdlib only and no import of the producer's wheel: the section reader below is checked against the
text the producer printed, and a disagreement is a failure.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

UNCHANGED_SOURCES = {"page-preamble", "glossary"}
COUNTED = ("NO_EVIDENCE", "ROW_UNPROVEN")
MARKS = ("🚧 WIP", "⚑ gap")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
HEAD_RE = re.compile(r"^(#{1,6})\s+\S")
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
ROW_KEY_RE = re.compile(r"^\|\s*(r\d+\.\d+)\s*\|")


class ReduceError(Exception):
    pass


def git(repo: str, *args: str) -> str:
    return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout


def show(repo: str, rev: str, path: str) -> str | None:
    if not git(repo, "ls-tree", "--name-only", rev, "--", path).strip():
        return None
    return git(repo, "show", f"{rev}:{path}")


def rule_spans(lines: list[str], id_regex: str) -> tuple[list[tuple[str, int, int]], bool]:
    """([(rule, heading line, end line exclusive)], a code fence is left open), 1-based. The
    producer's reading (touched_rules._rule_sections): a section runs from its heading to the next
    heading of its level or above; fenced lines are never headings."""
    rule_head = re.compile(rf"^(#{{2,6}})\s+({id_regex})(?:\s|$)")
    heads: list[tuple[int, str]] = []
    fence: tuple[str, int] | None = None
    for n, line in enumerate(lines, 1):
        m = FENCE_RE.match(line)
        if fence is None:
            if m and not (m.group(1)[0] == "`" and "`" in line[m.end():]):
                fence = (m.group(1)[0], len(m.group(1)))
                continue
            heads.append((n, line))
        elif m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not line[m.end():].strip():
            fence = None
    if fence is not None:
        heads = list(enumerate(lines, 1))
    spans: list[tuple[str, int, int]] = []
    open_rule: tuple[str, int, int] | None = None
    for n, line in heads:
        head = HEAD_RE.match(line)
        if not head:
            continue
        level = len(head.group(1))
        if open_rule is not None and level <= open_rule[1]:
            spans.append((open_rule[0], open_rule[2], n))
            open_rule = None
        m = rule_head.match(line)
        if m and open_rule is None:
            open_rule = (m.group(2), level, n)
    if open_rule is not None:
        spans.append((open_rule[0], open_rule[2], len(lines) + 1))
    return spans, fence is not None


def section(text: str, rule: str, id_regex: str) -> str | None:
    """The rule's section as the producer prints it; None when absent or the parse is uncertain."""
    lines = text.splitlines()
    spans, unclosed = rule_spans(lines, id_regex)
    for rid, start, end in spans:
        if rid == rule and not unclosed:
            return "\n".join(lines[start - 1:end - 1]).rstrip("\n")
    return None


def index_rows(text: str, rule: str, id_regex: str) -> dict[int, str]:
    """{line number: row} — table rows above the page's first rule heading whose first cell names
    the rule. Lines are split on \\n only, so the numbers are git's."""
    lines = text.split("\n")
    spans, _ = rule_spans(lines, id_regex)
    first = spans[0][1] if spans else len(lines) + 1
    name = re.compile(rf"(?<![\w-]){re.escape(rule)}(?![\w-])")
    out = {}
    for n, line in enumerate(lines[:first - 1], 1):
        s = line.strip()
        if s.startswith("|") and name.search(re.split(r"(?<!\\)\|", s[1:])[0]):
            out[n] = line
    return out


def changed_lines(repo: str, base: str, head: str, path: str) -> tuple[set[int], set[int]]:
    """(removed line numbers at base, added line numbers at head) of one file."""
    removed: set[int] = set()
    added: set[int] = set()
    diff = git(repo, "diff", "--no-renames", "--no-ext-diff", "--unified=0", base, head, "--", path)
    for line in diff.split("\n"):
        m = HUNK_RE.match(line)
        if m:
            old, old_n, new, new_n = m.groups()
            removed.update(range(int(old), int(old) + int(1 if old_n is None else old_n)))
            added.update(range(int(new), int(new) + int(1 if new_n is None else new_n)))
    return removed, added


def digest_blocks(text: str, ids: list[str]) -> dict[str, tuple[int, int]]:
    """{rule: (start, end) offsets} of each `## RULE` block of a digest."""
    starts = []
    for rid in ids:
        found = [m.start() for m in re.finditer(rf"^## {re.escape(rid)}$", text, re.M)]
        if len(found) != 1:
            raise ReduceError(f"digest: {len(found)} blocks for {rid}")
        starts.append((found[0], rid))
    starts.sort()
    ends = [s for s, _ in starts[1:]] + [len(text)]
    return {rid: (start, end) for (start, rid), end in zip(starts, ends)}


def finding_codes(block: str, rule: str) -> list[str]:
    m = re.search(r"^\*\*Findings:\*\*\n\n(.*?)\n\n\*\*Cases:\*\*", block, re.M | re.S)
    if not m:
        raise ReduceError(f"digest: no findings list for {rule}")
    lines = [ln for ln in m.group(1).split("\n") if ln.strip() and ln != "- none"]
    # a line that is not a finding line reads as an unknown code, which prints the rule
    return [ln[2:].split(" ")[0] if ln.startswith("- ") else "?" for ln in lines]


def header_of(row: dict) -> str:
    srcs = ", ".join(row["sources"])
    if row["path"] is None:
        return f"<!-- {row['rule']} (sources: {srcs}) -->"
    return f"<!-- {row['path']} § {row['rule']} (sources: {srcs}) -->"


def masked_block(text: str, rows: dict[str, dict], rule: str) -> tuple[int, int]:
    """(start, end) of a rule's block in the masked sections: its header up to the next one."""
    marks = []
    for rid, row in rows.items():
        found = [m.start() for m in re.finditer(rf"^{re.escape(header_of(row))}$", text, re.M)]
        if len(found) != 1:
            raise ReduceError(f"masked sections: {len(found)} headers for {rid}")
        marks.append((found[0], rid))
    tail = re.search(r"^<!-- spec diff: not in the masked surface", text, re.M)
    if not tail:
        raise ReduceError("masked sections: no tail line")
    start = next(s for s, rid in marks if rid == rule)
    return start, min([s for s, _ in marks if s > start] + [tail.start()])


def is_world(path: str, root: str) -> bool:
    prefix = "worlds/" if root == "." else f"{root}/worlds/"
    return path.startswith(prefix) and path.endswith(".json") and not path.endswith(".schema.json")


def world_diff(repo: str, base: str, head: str, mb: str, root: str) -> tuple[str, str, list[dict]]:
    """(the producer's spec diff, the reduced one, the listed worlds)."""
    scope = [] if root == "." else [root]
    original = git(repo, "diff", f"{base}...{head}", *(["--", root] if scope else []))
    fields = git(repo, "diff", "--no-renames", "--name-status", "-z", f"{base}...{head}", "--",
                 *scope).split("\0")
    changed = {p: s for s, p in zip(fields[::2], fields[1::2]) if is_world(p, root)}
    if not changed:
        return original, original, []
    counts = {}
    specs = [f":(literal){p}" for p in changed]
    for item in git(repo, "diff", "--no-renames", "--numstat", "-z", f"{base}...{head}", "--",
                    *specs).split("\0"):
        if item:
            added, removed, path = item.split("\t", 2)
            counts[path] = (added, removed)
    worlds = []
    for path, status in sorted(changed.items()):
        word = {"A": "added", "D": "deleted"}.get(status, "changed")
        size = int(git(repo, "cat-file", "-s", f"{mb if status == 'D' else head}:{path}"))
        added, removed = (int(n) if n.isdigit() else n for n in counts[path])
        worlds.append({"path": path, "status": word, "bytes": size, "added": added, "removed": removed})
    reduced = git(repo, "diff", f"{base}...{head}", "--", *(scope or ["."]),
                  *[f":(exclude,literal){p}" for p in changed])
    return original, reduced, worlds


def diff_tail(diff: str, worlds: list[dict]) -> str:
    lines = []
    if worlds:
        lines = ["Changed world files, one line each, contents not printed (open them under tree/):", ""]
        lines += [f"- WORLD {w['path']} — {w['status']}, {w['bytes']} bytes, "
                  f"+{w['added']} -{w['removed']} lines" for w in worlds] + [""]
    return "\n".join(["# Spec diff", "", *lines, "```diff", diff.rstrip("\n"), "```", ""])


def reduce(pack: Path, repo: str) -> dict:
    def read(name: str) -> str:
        return (pack / name).read_text(encoding="utf-8")

    def write(name: str, text: str) -> None:
        (pack / name).write_text(text, encoding="utf-8")

    manifest = json.loads(read("manifest.json"))
    base, head = manifest["base"], manifest["head"]
    root, id_regex = manifest["layout"]["specs_root"], manifest["layout"]["id_regex"]
    mb = git(repo, "merge-base", base, head).strip()
    ids = read("touched-rules.txt").split()
    rows: dict[str, dict] = {}
    for row in json.loads(read("touched-rules.json")):
        rows.setdefault(row["rule"], row)
    if set(rows) != set(ids):
        raise ReduceError("touched-rules.json and touched-rules.txt name different rules")
    rows = {rid: rows[rid] for rid in ids}
    sections, digest, prior = read("spec-sections.md"), read("digest.md"), read("prior-review.md")
    blocks = digest_blocks(digest, ids) if ids else {}

    listed: list[dict] = []
    for rid, row in rows.items():
        path, sources = row["path"], set(row["sources"])
        if path is None or not sources or not sources <= UNCHANGED_SOURCES:
            continue
        if re.search(rf"#{re.escape(rid)}(?![\w-])", prior):
            continue
        codes = finding_codes(digest[slice(*blocks[rid])], rid)
        if any(c not in COUNTED for c in codes):
            continue
        at_head, at_mb = show(repo, head, path), show(repo, mb, path)
        if at_head is None or at_mb is None:
            continue
        text = section(at_head, rid, id_regex)
        if text is None or text != section(at_mb, rid, id_regex):
            continue
        now, before = index_rows(at_head, rid, id_regex), index_rows(at_mb, rid, id_regex)
        removed, added = changed_lines(repo, mb, head, path)
        if added & set(now) or removed & set(before):
            continue
        marks = [m for m in MARKS if any(m in line for line in now.values())]
        listed.append({
            "rule": rid, "page": f"tree/{path}", "bytes": len(text.encode("utf-8")),
            "sources": row["sources"], "no_evidence": codes.count("NO_EVIDENCE"),
            "row_unproven": codes.count("ROW_UNPROVEN"),
            "mark": ", ".join(marks) or ("none" if now else "none (no index row)"),
            "_block": f"{header_of(row)}\n{text}\n\n",
        })

    def line(item: dict) -> str:
        return (f"_LISTED {item['rule']} — unchanged, not printed: {item['page']}, section "
                f"{item['bytes']} bytes; touched by {', '.join(item['sources'])}; digest findings "
                f"NO_EVIDENCE {item['no_evidence']}, ROW_UNPROVEN {item['row_unproven']}; "
                f"index row mark: {item['mark']}_\n\n")

    masked = manifest.get("masked")
    masked_sections = read("spec-sections-masked.md") if masked else None
    listed_keys: set[tuple[str, str]] = set()  # (rule's page, row key)
    removed_files: list[str] = []
    for item in listed:
        rid, block = item["rule"], item.pop("_block")
        if sections.count(block) != 1:
            raise ReduceError(f"spec-sections.md does not print {rid} as read from the head")
        sections = sections.replace(block, line(item))
        start, end = digest_blocks(digest, [r for r in ids if f"\n## {r}\n" in digest])[rid]
        digest = digest[:start] + digest[end:]
        removed_files.append(f"{rid}.md")
        if masked:
            start, end = masked_block(masked_sections, {
                r: rows[r] for r in ids
                if re.search(rf"^{re.escape(header_of(rows[r]))}$", masked_sections, re.M)}, rid)
            for ln in masked_sections[start:end].split("\n"):
                key = ROW_KEY_RE.match(ln)
                if key:
                    listed_keys.add((rows[rid]["path"], key.group(1)))
            masked_sections = masked_sections[:start] + line(item) + masked_sections[end:]
            removed_files.append(f"{rid}.masked.md")

    original, reduced, worlds = world_diff(repo, base, head, mb, root)
    tail = diff_tail(original, [])
    if not sections.endswith(tail):
        raise ReduceError("spec-sections.md does not end in the spec diff as read from the repo")
    sections = sections[:-len(tail)] + diff_tail(reduced, worlds)

    write("spec-sections.md", sections)
    write("digest.md", digest)
    if masked:
        write("spec-sections-masked.md", masked_sections)
        names = [i["rule"] for i in listed]
        twin = read("digest.masked.md")
        for rid in names:
            start, end = digest_blocks(twin, [r for r in ids if f"\n## {r}\n" in twin])[rid]
            twin = twin[:start] + twin[end:]
        write("digest.masked.md", twin)
        if (pack / "pass1-prior.tsv").is_file():
            header, *records = read("pass1-prior.tsv").splitlines()
            kept = []
            for record in records:
                key, _, _, rule = record.split("\t")
                page = rows.get(rule, {}).get("path")
                if rule not in names and not any(
                        p == page and (k == key or k.startswith(key + ".")) for p, k in listed_keys):
                    kept.append(record)
            write("pass1-prior.tsv", "".join(f"{r}\n" for r in [header, *kept]))

    for name in removed_files:
        (pack / name).unlink()
    manifest["files"] = [f for f in manifest["files"] if f not in removed_files]
    if masked:
        masked["files"] = [f for f in masked["files"] if f not in removed_files]
    names = {i["rule"] for i in listed}
    manifest["listed"] = {"rules": listed, "printed_rules": [r for r in ids if r not in names],
                          "worlds": worlds}
    write("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    return manifest["listed"]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: reduce.py PACK_DIR GIT_DIR", file=sys.stderr)
        return 64
    try:
        out = reduce(Path(argv[0]), argv[1])
    except subprocess.CalledProcessError as exc:
        print(f"reduce: git failed: {(exc.stderr or '').strip()}", file=sys.stderr)
        return 1
    except (ReduceError, OSError, ValueError, KeyError, StopIteration) as exc:
        print(f"reduce: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"listed {len(out['rules'])} rule(s) and {len(out['worlds'])} world(s); printed "
          f"{len(out['printed_rules'])} rule(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
