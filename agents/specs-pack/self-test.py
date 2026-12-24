#!/usr/bin/env python3
"""Cases of reduce.py over a locally built git repo and a pack in the producer's format. Offline.

    self-test.py                  run the cases
    self-test.py --fixture DIR    only build DIR/repo + DIR/pack (the launcher's fallback cases)

Run by `agents/specs-reviewer-session.sh --self-test`.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
import reduce as rd  # noqa: E402

PAGE = "specs/decide.md"
ID_RE = r"[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+"
# one rule per case of the listing decision; R-SAME and R-MOVED are the two that get listed
RULES = ["R-FINDING", "R-INDEX", "R-MOVED", "R-PRIOR", "R-SAME", "R-SCHEMA", "R-SECTION"]
LISTED = ["R-MOVED", "R-SAME"]
SOURCES = {"R-SCHEMA": ["page-preamble", "schema"], "R-MOVED": ["glossary"]}
MARK = {"R-SAME": "🚧 WIP → #1"}


def section(rule: str, n: int, prose: str, first: str | None = None) -> str:
    first = first or f"row of {rule}"
    return f"### {rule}\n\n{prose}\n\n| description | in | out? |\n|---|---|---|\n| {first} | {n} | ok |"


def page(preamble: str, status: dict[str, str], sections: dict[str, str]) -> str:
    index = "".join(f"| [{r}](#{r.lower()}) | x | {status.get(r, 'built')} |\n" for r in RULES)
    return (f"# Decide\n\n{preamble}\n\n| Requirement | governs | Status |\n|---|---|---|\n{index}\n"
            + "\n\n".join(sections[r] for r in RULES) + "\n")


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@invalid",
                           "-c", "commit.gpgsign=false", *args],
                          check=True, capture_output=True, text=True, encoding="utf-8").stdout


def commit(repo: Path, files: dict[str, str | None], msg: str) -> str:
    for name, text in files.items():
        path = repo / name
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD").strip()


def fixture(out: Path) -> tuple[Path, Path, dict[str, str]]:
    repo, pack = out / "repo", out / "pack"
    repo.mkdir(parents=True)
    pack.mkdir()
    git(repo, "init", "-q", "-b", "master")
    old = {r: section(r, i, "same prose") for i, r in enumerate(RULES)}
    new = dict(old, **{"R-SECTION": section("R-SECTION", 6, "changed prose")})
    world = json.dumps({"body": "old-world-body"}) + "\n"
    fork = commit(repo, {PAGE: page("Preamble.", MARK, old), "specs/worlds/a/old.json": world,
                         "specs/worlds/a/x.schema.json": '{"title": "one"}\n'}, "fork")
    git(repo, "checkout", "-q", "-b", "pr")
    head = commit(repo, {PAGE: page("Preamble, edited.", dict(MARK, **{"R-INDEX": "claimed"}), new),
                         "specs/worlds/a/old.json": None,
                         "specs/worlds/a/new.json": '{"body": "new-world-body"}\n',
                         "specs/worlds/a/x.schema.json": '{"title": "two"}\n'}, "pr")
    git(repo, "checkout", "-q", "master")
    # the base branch moves past the merge base and changes a rule there
    moved = dict(old, **{"R-MOVED": section("R-MOVED", 2, "moved on the base")})
    base = commit(repo, {PAGE: page("Preamble.", MARK, moved)}, "base moves")
    assert git(repo, "merge-base", base, head).strip() == fork

    rows = [{"rule": r, "page": "decide", "path": PAGE, "sources": SOURCES.get(r, ["page-preamble"])}
            for r in RULES]
    diff = git(repo, "diff", f"{base}...{head}", "--", "specs")
    printed, masked, digest = [], [], ["# Evidence digest", "", f"Rules: {', '.join(RULES)}", ""]
    for i, row in enumerate(rows):
        rule = row["rule"]
        printed += [rd.header_of(row), new[rule], ""]
        masked += [rd.header_of(row),
                   new[rule].replace("| description |", "| row |").replace(f"| row of {rule} |", f"| r{i + 1}.1 |"), ""]
        codes = [f"- NO_EVIDENCE {rule} —: none", f"- ROW_UNPROVEN {rule} row of {rule}: none"]
        if rule == "R-FINDING":
            codes.append(f"- HEADER_UNTHREADED {rule} `in`: none")
        block = [f"## {rule}", "", "_no evidence rows for this rule_", "", "**Findings:**", "", *codes,
                 "", "**Cases:** none", ""]
        digest += block
        for name in (f"{rule}.md", f"{rule}.masked.md"):
            (pack / name).write_text(f"table of {rule}\n", encoding="utf-8")
    printed += ["# Spec diff", "", "```diff", diff.rstrip("\n"), "```", ""]
    masked += ["<!-- spec diff: not in the masked surface (its rows carry descriptions) — "
               "spec-sections.md holds it -->", ""]
    names = [f"{r}.md" for r in RULES]
    masked_names = [f"{r}.masked.md" for r in RULES]
    files = {
        "spec-sections.md": "\n".join(printed), "spec-sections-masked.md": "\n".join(masked),
        "digest.md": "\n".join(digest), "digest.masked.md": "\n".join(digest),
        "prior-review.md": "Findings:\n- R1/decide#R-PRIOR — still open\n",
        "touched-rules.txt": "".join(f"{r}\n" for r in RULES),
        "touched-rules.json": json.dumps(rows),
        "row-keys.tsv": "# specs/decide.md\nr5.1\trow of R-SAME\n",
        "pass1-prior.tsv": "key\truling\tround\trule\nr5.1\tsurvives\t1\tR-SAME\nr2.1\tnoted\t1\tR-INDEX\n",
        "tree/specs/decide.md": "tree\n", "evidence/R-SAME.json": "{}\n",
        "manifest.json": json.dumps({
            "base": base, "head": head, "layout": {"specs_root": "specs", "id_regex": ID_RE},
            "files": sorted(names + ["digest.md", "spec-sections.md"]),
            "masked": {"files": sorted(masked_names + ["digest.masked.md", "pass1-prior.tsv",
                                                       "spec-sections-masked.md"])}}),
    }
    for name, text in files.items():
        (pack / name).parent.mkdir(parents=True, exist_ok=True)
        (pack / name).write_text(text, encoding="utf-8")
    return repo, pack, new


def cases(tmp: Path) -> int:
    fails = 0

    def check(name: str, ok: bool) -> None:
        nonlocal fails
        print(f"  {'ok  ' if ok else 'FAIL'} reduce: {name}")
        fails += not ok

    repo, pack, new = fixture(tmp)
    kept = ["touched-rules.txt", "touched-rules.json", "row-keys.tsv", "tree/specs/decide.md",
            "evidence/R-SAME.json"]
    before = {n: (pack / n).read_bytes() for n in kept}
    listed = rd.reduce(pack, str(repo))

    def read(name: str) -> str:
        return (pack / name).read_text(encoding="utf-8")

    got = [i["rule"] for i in listed["rules"]]
    check("listed = the unchanged rule + the one only the moved base changed", got == LISTED)
    for rule, why in [("R-SECTION", "a changed section"), ("R-INDEX", "a changed index row"),
                      ("R-SCHEMA", "a source beyond preamble/glossary"),
                      ("R-FINDING", "another mechanical finding"),
                      ("R-PRIOR", "a prior finding naming it")]:
        check(f"{why} prints the rule whole", rule not in got and new[rule] in read("spec-sections.md")
              and f"## {rule}\n" in read("digest.md") and f"## {rule}\n" in read("digest.masked.md")
              and (pack / f"{rule}.md").is_file() and (pack / f"{rule}.masked.md").is_file()
              and f"### {rule}\n" in read("spec-sections-masked.md"))
    manifest = json.loads(read("manifest.json"))
    check("printed + listed = the touched rules, none in both",
          sorted(got + manifest["listed"]["printed_rules"]) == RULES
          and [i["rule"] for i in manifest["listed"]["rules"]] == got)
    for surface in ("spec-sections.md", "spec-sections-masked.md"):
        text = read(surface)
        for rule in RULES:  # left out and not named = a failure
            named = sum(ln.startswith(f"_LISTED {rule} ") for ln in text.split("\n"))
            check(f"{surface}: {rule} is printed or named, once",
                  named + (f"### {rule}\n" in text.split("\n# Spec diff")[0]) == 1
                  and named == (rule in LISTED))
    same = next(ln for ln in read("spec-sections.md").split("\n") if ln.startswith("_LISTED R-SAME "))
    check("the line: page, size, sources, finding counts, mark",
          all(s in same for s in (f"tree/{PAGE}", f"section {len(new['R-SAME'].encode())} bytes",
                                  "touched by page-preamble", "NO_EVIDENCE 1, ROW_UNPROVEN 1",
                                  "index row mark: 🚧 WIP")))
    check("an unmarked rule's line says so", "index row mark: none" in next(
        ln for ln in read("spec-sections.md").split("\n") if ln.startswith("_LISTED R-MOVED ")))
    for rule in LISTED:
        check(f"{rule}: no digest block, no per-rule file, in either surface",
              f"## {rule}\n" not in read("digest.md") + read("digest.masked.md")
              and not (pack / f"{rule}.md").exists() and not (pack / f"{rule}.masked.md").exists())
    on_disk = all((pack / f).is_file() for f in manifest["files"] + manifest["masked"]["files"])
    check("the manifest's file lists name only files the pack holds", on_disk)
    check("pass1-prior.tsv drops a listed rule's key, keeps a printed one's",
          "R-SAME" not in read("pass1-prior.tsv") and "R-INDEX" in read("pass1-prior.tsv"))
    text = read("spec-sections.md")
    diff = text[text.index("\n# Spec diff"):]
    worlds = {w["path"]: w["status"] for w in manifest["listed"]["worlds"]}
    check("an added and a deleted world are named in the manifest",
          worlds == {"specs/worlds/a/new.json": "added", "specs/worlds/a/old.json": "deleted"})
    for path, word, counts in [("specs/worlds/a/new.json", "added", "+1 -0"),
                               ("specs/worlds/a/old.json", "deleted", "+0 -1")]:
        check(f"a {word} world is one line in the spec diff",
              sum(ln.startswith(f"- WORLD {path} — {word}, ") and ln.endswith(f"{counts} lines")
                  for ln in diff.split("\n")) == 1 and f"diff --git a/{path}" not in diff)
    check("world contents are not printed", "world-body" not in diff)
    check("every other changed file keeps its full diff",
          "diff --git a/specs/worlds/a/x.schema.json" in diff and '+{"title": "two"}' in diff
          and f"diff --git a/{PAGE}" in diff)
    check("touched-rules.*, row-keys.tsv, tree/ and evidence/ are unchanged",
          before == {n: (pack / n).read_bytes() for n in kept})
    return fails


def main() -> int:
    if sys.argv[1:2] == ["--fixture"]:
        fixture(Path(sys.argv[2]))
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        return 1 if cases(Path(tmp)) else 0


if __name__ == "__main__":
    raise SystemExit(main())
