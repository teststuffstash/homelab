#!/usr/bin/env python3
"""tool_usage_index — the weekly tool-usage index (homelab#4428).

Which commands and built-in tools worker and reviewer Claude Code sessions invoked, as NAMES and
COUNTS only (Prometheus gauges). A shell word is published only when it is the name of an
executable (the job's PATH plus a few fixed names); no command text, prompt or tool output is
ever printed, pushed or logged.

  aggregate --root <dir> --names <file> --since <stamp> --until <stamp>   # prints the families
  publish [--days N]                                                      # reads the bucket, PUTs to the Pushgateway

Python 3.11, standard library only. Self-test: agents/tool-usage-index-test.py.
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

HARNESS = "claude-code"
NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.+-]{0,39}$")
RUN_RE = re.compile(r"^(worker|reviewer)-r[0-9]+-([0-9]{8}T[0-9]{6}Z)$")
ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
SKIP_WORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "time", "{"}
SEP_CHARS = set(";|&()\n")
FIXED_NAMES = ("cd", "export", "source", "pr-open", "rg")
STAMP_FMT = "%Y%m%dT%H%M%SZ"

HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n.*?^[ \t]*\2[ \t]*$", re.S | re.M)


def classify_key(key, since, until):
    """-> (repo, role) when the key counts, else None."""
    parts = key.split("/")
    if len(parts) < 4 or not parts[-1].endswith(".jsonl"):
        return None
    m = RUN_RE.match(parts[2])
    if not m:
        return None
    role, stamp = m.group(1), m.group(2)
    if not (since <= stamp <= until):
        return None
    if role == "worker" and "/claude-sessions/" not in key:
        return None
    return parts[0], role


def shell_words(command):
    """The command-position words of one shell command; None when shlex refuses it."""
    command = HEREDOC.sub(lambda m: m.group(0).split("\n", 1)[0] + "\n", command)
    lex = shlex.shlex(command, posix=True, punctuation_chars=";|&()\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = "#"
    try:
        tokens = list(lex)
    except ValueError:
        return None
    words = []
    cmdpos = True
    for tok in tokens:
        if tok and set(tok) <= SEP_CHARS:
            cmdpos = True
            continue
        if not cmdpos:
            continue
        if ASSIGN_RE.match(tok) or tok in SKIP_WORDS:
            continue
        words.append(tok.rsplit("/", 1)[-1])
        cmdpos = False
    return words


class Index:
    def __init__(self, names):
        self.names = {n for n in names if NAME_RE.match(n)}
        self.binary = Counter()
        self.shell_calls = Counter()
        self.shell_sessions = Counter()
        self.builtin = Counter()
        self.sessions = Counter()
        self.commands = Counter()
        self.unlisted = 0
        self.unparsed = 0
        self.files = 0

    def add_file(self, repo, role, lines):
        self.files += 1
        self.sessions[(repo, role)] += 1
        seen = Counter()
        for line in lines:
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            msg = obj.get("message")
            content = msg.get("content") if isinstance(msg, dict) else None
            if not isinstance(content, list):
                continue
            for item in content:
                if not isinstance(item, dict) or item.get("type") != "tool_use":
                    continue
                name = item.get("name")
                if isinstance(name, str) and re.fullmatch(NAME_RE.pattern, name):
                    self.builtin[(name, repo, role)] += 1
                if name != "Bash":
                    continue
                inp = item.get("input")
                command = inp.get("command") if isinstance(inp, dict) else None
                if not isinstance(command, str):
                    continue
                self.commands[(repo, role)] += 1
                words = shell_words(command)
                if words is None:
                    self.unparsed += 1
                    continue
                for w in words:
                    if w in self.names:
                        seen[w] += 1
                    else:
                        self.unlisted += 1
        for w, n in seen.items():
            self.binary[w] += n
            self.shell_calls[(w, repo, role)] += n
            self.shell_sessions[(w, repo, role)] += 1

    def render(self):
        def esc(v):
            return v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")

        def lab(**kw):
            return "{" + ",".join('%s="%s"' % (k, esc(v)) for k, v in kw.items()) + "}"

        def fam(name, samples):
            return ["# TYPE %s gauge" % name] + sorted(samples)

        out = []
        out += fam("agent_tool_usage_binary_calls",
                   ["agent_tool_usage_binary_calls%s %d" % (lab(binary=n), self.binary.get(n, 0)) for n in self.names])
        for fname, ctr in (("shell_calls", self.shell_calls), ("shell_sessions", self.shell_sessions)):
            out += fam("agent_tool_usage_" + fname,
                       ["agent_tool_usage_%s%s %d" % (fname, lab(binary=b, repo=r, role=ro, harness=HARNESS), v)
                        for (b, r, ro), v in ctr.items() if v > 0])
        out += fam("agent_tool_usage_builtin_calls",
                   ["agent_tool_usage_builtin_calls%s %d" % (lab(tool=t, repo=r, role=ro, harness=HARNESS), v)
                    for (t, r, ro), v in self.builtin.items()])
        out += fam("agent_tool_usage_sessions",
                   ["agent_tool_usage_sessions%s %d" % (lab(repo=r, role=ro, harness=HARNESS), v)
                    for (r, ro), v in self.sessions.items()])
        out += fam("agent_tool_usage_shell_commands",
                   ["agent_tool_usage_shell_commands%s %d" % (lab(repo=r, role=ro, harness=HARNESS), v)
                    for (r, ro), v in self.commands.items()])
        out += fam("agent_tool_usage_unlisted_words", ["agent_tool_usage_unlisted_words %d" % self.unlisted])
        out += fam("agent_tool_usage_unparsed_commands", ["agent_tool_usage_unparsed_commands %d" % self.unparsed])
        return out


def read_names(path):
    with open(path, encoding="utf-8") as f:
        return [ln.strip() for ln in f if ln.strip()]


def cmd_aggregate(args):
    idx = Index(read_names(args.names))
    root = os.path.abspath(args.root)
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            full = os.path.join(dirpath, fn)
            key = os.path.relpath(full, root).replace(os.sep, "/")
            c = classify_key(key, args.since, args.until)
            if not c:
                continue
            with open(full, encoding="utf-8", errors="replace") as f:
                idx.add_file(c[0], c[1], f)
    print("\n".join(idx.render()))
    return 0


def path_names():
    names = set(FIXED_NAMES)
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if not d:
            continue
        try:
            entries = os.listdir(d)
        except OSError:
            continue
        for e in entries:
            p = os.path.join(d, e)
            if os.path.isfile(p) and os.access(p, os.X_OK):
                names.add(e)
    return sorted(n for n in names if NAME_RE.match(n))


def epoch(stamp):
    return int(datetime.strptime(stamp, STAMP_FMT).replace(tzinfo=timezone.utc).timestamp())


def cmd_publish(args):
    env_in = os.environ
    try:
        endpoint = env_in["AGENT_TS_ENDPOINT"]
        bucket = env_in["AGENT_TS_BUCKET"]
        rid = env_in["AGENT_TS_READER_ID"]
        rsecret = env_in["AGENT_TS_READER_SECRET"]
        gateway = env_in["PUSHGATEWAY"].rstrip("/")
    except KeyError as e:
        print("tool-usage-index: missing environment variable %s" % e.args[0], file=sys.stderr)
        return 1
    now = datetime.now(timezone.utc).replace(microsecond=0)
    until = now.strftime(STAMP_FMT)
    since = (now - timedelta(days=args.days)).strftime(STAMP_FMT)
    env = dict(env_in, AWS_ACCESS_KEY_ID=rid, AWS_SECRET_ACCESS_KEY=rsecret, AWS_REGION="garage")
    base = ["s5cmd", "--endpoint-url", endpoint]
    try:
        ls = subprocess.run(base + ["ls", "s3://%s/*/*/*/*.jsonl" % bucket], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")
    except OSError:
        print("tool-usage-index: s5cmd could not run", file=sys.stderr)
        return 1
    if ls.returncode != 0:
        print("tool-usage-index: s5cmd ls failed", file=sys.stderr)
        return 1
    keys = []
    for line in ls.stdout.splitlines():
        cols = line.split(None, 3)
        if len(cols) == 4:
            c = classify_key(cols[3], since, until)
            if c:
                keys.append((cols[3], c))
    if not keys:
        print("tool-usage-index: no session file in the window", file=sys.stderr)
        return 1
    idx = Index(path_names())
    for key, (repo, role) in keys:
        try:
            p = subprocess.Popen(base + ["cat", "s3://%s/%s" % (bucket, key)], env=env,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")
        except OSError:
            print("tool-usage-index: s5cmd could not run", file=sys.stderr)
            return 1
        idx.add_file(repo, role, p.stdout)
        p.stdout.close()
        if p.wait() != 0:
            print("tool-usage-index: s5cmd cat failed", file=sys.stderr)
            return 1
    lines = idx.render()
    for name, val in (("agent_tool_usage_window_start_timestamp_seconds", epoch(since)),
                      ("agent_tool_usage_window_end_timestamp_seconds", epoch(until)),
                      ("agent_tool_usage_last_success_timestamp_seconds", int(time.time()))):
        lines += ["# TYPE %s gauge" % name, "%s %d" % (name, val)]
    body = "\n".join(lines) + "\n"
    nseries = sum(1 for ln in lines if not ln.startswith("#"))
    req = urllib.request.Request(gateway + "/metrics/job/agent_tool_usage", data=body.encode("utf-8"),
                                 method="PUT", headers={"Content-Type": "text/plain; version=0.0.4"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            ok = 200 <= resp.status < 300
    except urllib.error.HTTPError:
        ok = False
    except (urllib.error.URLError, OSError):
        print("tool-usage-index: the Pushgateway is unreachable", file=sys.stderr)
        return 1
    if not ok:
        print("tool-usage-index: the Pushgateway refused the push", file=sys.stderr)
        return 1
    print("tool-usage-index: pushed %d series from %d session files" % (nseries, idx.files))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("aggregate")
    a.add_argument("--root", required=True)
    a.add_argument("--names", required=True)
    a.add_argument("--since", required=True)
    a.add_argument("--until", required=True)
    a.set_defaults(fn=cmd_aggregate)
    p = sub.add_parser("publish")
    p.add_argument("--days", type=int, default=28)
    p.set_defaults(fn=cmd_publish)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
