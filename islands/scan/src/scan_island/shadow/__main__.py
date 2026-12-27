"""`python -m scan_island.shadow <owner/repo> <dir>` — the shadow run (SCAN-SWITCH-SHADOW, specs/switch-over.md).

Runs the island's pass, the old member's report mode and the pass again on one live board, every member behind the write
guard (guard.py), and prints `match` or a line per item the two decide differently. Exit 0 match, 3 differences,
4 unreadable, 2 usage. Standard library only.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from .clauses import CLAUSES
from .kinds import old_decisions, pass_decisions

ROOT = Path(__file__).resolve().parents[5]
SRC = ROOT / "islands" / "scan" / "src"
OLD = ROOT / "agents" / "coordinator-scan.sh"
KUBE_IN_CHECKOUT = ROOT / ".devbox" / "nix" / "profile" / "default" / "bin" / "kubectl"
RESTORE = ("HOME", "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GH_CONFIG_DIR", "XDG_CONFIG_HOME")
ACTIONABLE = "stack {}: ACTIONABLE —"

# Sourced by the old member's bash (BASH_ENV) when $0 ends in /coordinator-scan.sh: at its exit, the unit lists with their bases.
DUMP = r"""
__scan_island_shadow_dump() {
  [ -n "${SCAN_ISLAND_SHADOW_DUMP:-}" ] || return 0
  local line r i
  {
    printf '%b' "${punits:-}${units:-}" | while IFS= read -r line; do
      [ -n "$line" ] || continue
      r="$(printf '%s' "$line" | cut -d'|' -f2)"; i="$(printf '%s' "$line" | cut -d'|' -f3)"
      printf 'U\t%s\t%s\n' "$line" "$(unit_lane_of "$r" "$i" 2>/dev/null)"
    done
    printf '%b' "${noop_units:-}" | while IFS= read -r line; do [ -n "$line" ] && printf 'N\t%s\n' "$line"; done
  } > "$SCAN_ISLAND_SHADOW_DUMP" 2>/dev/null
}
case "$0" in */coordinator-scan.sh) trap __scan_island_shadow_dump EXIT;; esac
"""


class Unreadable(Exception):
    def __init__(self, who: str, code: int, err: str) -> None:
        super().__init__(f"unreadable {who} exit={code} {err}".rstrip())


def first_line(text: str) -> str:
    return next((ln for ln in text.splitlines() if ln.strip()), "")


def stack_of(repo: str) -> str | None:
    name = repo.split("/", 1)[1]
    try:
        stacks = json.loads((ROOT / "agents" / "stacks.json").read_text("utf-8"))["stacks"]
    except (OSError, ValueError, KeyError):
        return None
    return next((s["name"] for s in stacks if name in s.get("repos", [])), None)


def find_tools() -> dict[str, str]:
    tools = {"gh": shutil.which("gh"), "kubectl": shutil.which("kubectl"), "curl": shutil.which("curl")}
    if not tools["kubectl"] and KUBE_IN_CHECKOUT.is_file() and os.access(KUBE_IN_CHECKOUT, os.X_OK):
        tools["kubectl"] = str(KUBE_IN_CHECKOUT)
    return {k: v for k, v in tools.items() if v}


class Shadow:
    def __init__(self, repo: str, out: Path, stack: str, tools: dict[str, str], private: Path) -> None:
        self.repo, self.name, self.out, self.stack, self.tools, self.private = repo, repo.split("/", 1)[1], out, stack, tools, private
        self.bash = shutil.which("bash") or "/bin/bash"
        self.home = private / "home"
        self.home.mkdir()
        guard_dir = private / "guard"
        guard_dir.mkdir()
        kubeconfig = ROOT / "tofu" / "kubeconfig"
        cfg = {
            "tools": tools,
            "restore": {k: os.environ[k] for k in RESTORE if k in os.environ},
            "kubeconfig": str(kubeconfig) if kubeconfig.is_file() else "",
            "would_write": str(private / "would-write"),
        }
        cfg_path = private / "guard.json"
        cfg_path.write_text(json.dumps(cfg), "utf-8")
        cfg_path.chmod(0o600)
        script = Path(__file__).resolve().parent / "guard.py"
        for tool in ("gh", "kubectl", "curl"):
            wrapper = guard_dir / tool
            wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{script}" "{cfg_path}" {tool} "$@"\n', "utf-8")
            wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
        (private / "dump.sh").write_text(DUMP, "utf-8")
        self.guard_dir = guard_dir

    def env(self, who: str) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k not in RESTORE and k != "BASH_ENV"}
        env["HOME"] = str(self.home)
        env["PATH"] = f"{self.guard_dir}{os.pathsep}{os.environ.get('PATH', '')}"
        env["AGENT_PUSHGATEWAY_URL"] = ""
        env["SCAN_ISLAND_SHADOW_WHO"] = who
        return env

    def would_writes(self) -> list[str]:
        try:
            lines = (self.private / "would-write").read_text("utf-8").splitlines()
        except OSError:
            return []
        return list(dict.fromkeys(lines))

    def run(self, argv: list[str], env: dict[str, str]) -> subprocess.CompletedProcess:
        return subprocess.run(argv, env=env, cwd=ROOT, capture_output=True, text=True, check=False)

    def pass_run(self, branch: str, nth: int) -> str:
        env = self.env("new")
        env["PYTHONPATH"] = str(SRC)
        env["LOOP_NS"] = f"{self.stack}-agents"
        facts = self.run([sys.executable, "-m", "scan_island.scan.facts", self.repo], env)
        if facts.returncode:
            raise Unreadable("new", facts.returncode, first_line(facts.stderr))
        facts_file = self.private / f"facts-{nth}.json"
        facts_file.write_text(facts.stdout, "utf-8")
        p = self.run([sys.executable, "-m", "scan_island.scan.run", self.repo, "--default-branch", branch, "--facts", str(facts_file)], env)
        if p.returncode:
            raise Unreadable("new", p.returncode, first_line(p.stderr))
        return p.stdout

    def old_run(self) -> tuple[str, list[tuple[str, str]], list[str]]:
        env = self.env("old")
        env.update(SCAN_STACK=self.stack, LOOP_NS=f"{self.stack}-agents", BASH_ENV=str(self.private / "dump.sh"),
                   SCAN_ISLAND_SHADOW_DUMP=str(self.private / "dump"))
        p = self.run([self.bash, str(OLD)], env)
        if p.returncode:
            raise Unreadable("old", p.returncode, first_line(p.stderr))
        units, noop = [], []
        try:
            dumped = (self.private / "dump").read_text("utf-8")
        except OSError:
            dumped = ""
        for line in dumped.splitlines():
            tag, _, rest = line.partition("\t")
            if tag == "U":
                unit, _, base = rest.rpartition("\t")
                units.append((unit, base or "-"))
            elif tag == "N":
                noop.append(rest)
        return p.stdout, list(dict.fromkeys(units)), noop

    def walk(self, units: list[tuple[str, str]], branch: str) -> list[str]:
        """The old units of the carried clauses, through the island's own walk: the unit of each lane's winner, with its base."""
        mine = []
        for unit, base in units:
            parts = unit.split("|")
            if len(parts) >= 3 and parts[0] in CLAUSES and parts[1] == self.name:
                mine.append((unit, parts, base))
        if not mine:
            return []
        env = self.env("new")
        env["PYTHONPATH"] = str(SRC)
        stdin = "".join(f"{p[0]} {p[2]} {base}\n" for _, p, base in mine)
        w = subprocess.run([sys.executable, "-m", "scan_island.scan.walk", self.repo, "--default-branch", branch], input=stdin,
                           env=env, cwd=ROOT, capture_output=True, text=True, check=False)
        if w.returncode:
            raise Unreadable("new", w.returncode, first_line(w.stderr))
        by_item = {(p[0], p[2].split("-", 1)[1]): p for _, p, _ in mine}
        out = []
        for line in w.stdout.splitlines():
            parts = line.split()
            if len(parts) == 4 and parts[0] == "spawn" and "#" in parts[2] and parts[3].startswith("base="):
                p = by_item.get((parts[1], parts[2].split("#")[1]))
                if p:
                    klass = f"|{p[3]}" if len(p) > 3 and p[3] else ""
                    out.append(f"spawn {p[0]}{klass} {parts[3][5:]}\t{p[2]}")
        return out


def render(lines: list[str], result: str, compared: int, differences: int) -> int:
    for ln in lines:
        print(ln)
    print(f"result {result} compared={compared} differences={differences}")
    return {"match": 0, "differences": 3, "unreadable": 4}[result]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0].count("/") != 1 or not all(args[0].split("/")):
        print("usage: shadow.sh <owner/repo> <dir>", file=sys.stderr)
        return 2
    repo, out = args[0], Path(args[1])
    stack = stack_of(repo)
    if stack is None:
        print(f"shadow: {repo} is in no stack of agents/stacks.json", file=sys.stderr)
        return 2
    tools = find_tools()
    for need in ("gh", "kubectl"):
        if need not in tools:
            print(f"shadow: no {need} to be found", file=sys.stderr)
            return 2
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="scan-shadow-") as tmp:
        sh = Shadow(repo, out, stack, tools, Path(tmp))
        lines: list[str] = []
        try:
            return run(sh, lines)
        except Unreadable as e:
            return render([*sh.would_writes(), str(e)], "unreadable", 0, 0)


def run(sh: Shadow, lines: list[str]) -> int:
    name = sh.name
    # the default branch is read by the shadow itself, through the real gh: a read
    p = subprocess.run([sh.tools["gh"], "api", f"repos/{sh.repo}", "--jq", ".default_branch"], cwd=ROOT, capture_output=True, text=True, check=False)
    branch = p.stdout.strip()
    if p.returncode or not branch:
        raise Unreadable("new", p.returncode or 1, first_line(p.stderr) or f"no default_branch of {sh.repo}")
    before = sh.pass_run(branch, 1)
    (sh.out / "new-before.txt").write_text(before, "utf-8")
    old_out, old_units, noop = sh.old_run()
    (sh.out / "old.txt").write_text(old_out, "utf-8")
    (sh.out / "old-units.txt").write_text("".join(f"{u} {b}\n" for u, b in old_units), "utf-8")
    after = sh.pass_run(branch, 2)
    (sh.out / "new-after.txt").write_text(after, "utf-8")
    report = old_out.split(ACTIONABLE.format(sh.stack))[0] if ACTIONABLE.format(sh.stack) in old_out else old_out
    new_kinds, new_only = pass_decisions(before, name)
    after_kinds, _ = pass_decisions(after, name)
    old_kinds, unknown = old_decisions(report, name)
    not_built = []
    for unit, _base in old_units:
        parts = unit.split("|")
        if len(parts) >= 3 and parts[1] == name and parts[0] not in CLAUSES:
            not_built.append(f"not-built {parts[0]} {parts[2]}")
    not_built += [f'not-built report "{ln[:120]}"' for ln in unknown]
    for ent in noop:
        parts = ent.split("|")
        if len(parts) >= 3 and parts[1] == name:
            old_kinds.setdefault(parts[2], set()).add("changes-requested-noop-rerun")
    for w in sh.walk(old_units, branch):
        kind, item = w.split("\t")
        old_kinds.setdefault(item, set()).add(kind)
    items = set(new_kinds) | set(old_kinds) | set(after_kinds)
    moved = sorted((i for i in items if new_kinds.get(i, set()) != after_kinds.get(i, set())), key=item_order)
    compared = [i for i in sorted(set(new_kinds) | set(old_kinds), key=item_order) if i not in moved]
    differences = [i for i in compared if new_kinds.get(i, set()) != old_kinds.get(i, set())]
    lines += sh.would_writes()
    lines += list(dict.fromkeys(not_built))
    lines += [f"moved {i}" for i in moved]
    lines += [f"new-only {i} {w}" for i, w in dict.fromkeys(new_only)]
    for i in differences:
        lines.append(f"difference {i} new={','.join(sorted(new_kinds.get(i, set()))) or 'none'} old={','.join(sorted(old_kinds.get(i, set()))) or 'none'}")
    return render(lines, "differences" if differences else "match", len(compared), len(differences))


def item_order(item: str) -> tuple[int, str]:
    kind, _, n = item.partition("-")
    return (int(n) if n.isdigit() else 0, kind)


if __name__ == "__main__":
    sys.exit(main())
