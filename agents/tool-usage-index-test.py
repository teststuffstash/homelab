#!/usr/bin/env python3
"""tool-usage-index-test — self-test of agents/tool_usage_index.py (homelab#4428)."""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "tool_usage_index.py")
FAILS = []


def check(cond, what):
    if not cond:
        FAILS.append(what)
        print("FAIL: " + what)


def bash(c):
    return {"type": "tool_use", "name": "Bash", "input": {"command": c}}


def tool(n):
    return {"type": "tool_use", "name": n, "input": {}}


def jl(item):
    return json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [item]}})


W = "homelab/issue-1/worker-r1-20261201T000000Z/claude-sessions/-work-repo/a.jsonl"
R = "homelab/pr-2/reviewer-r1-20261202T000000Z/b.jsonl"
FILES = {
    W: [jl(bash("cd /x && grep -n 'ghp_\\|sk-' f | head -3")),
        jl(bash("python3 - <<'EOF'\nimport os\nprint('x | y')\nEOF\nFOO=1 /usr/bin/jq . x")),
        jl(tool("Read")), "not json", jl(bash("echo 'unbalanced"))],
    R: [jl(bash('gh pr review 2 --body "The fix\nis fine; grep it" && echo ok')),
        jl(bash("for f in a b; do grep -c x $f; done")), jl(tool("WebFetch"))],
    "homelab/issue-1/coordinator-r1-20261201T000000Z/c.jsonl": [jl(bash("rg x"))],
    "homelab/issue-1/worker-r1-20261201T000000Z/d.jsonl": [jl(bash("rg x"))],
    "homelab/issue-3/worker-r1-20261001T000000Z/claude-sessions/-work-repo/e.jsonl": [jl(bash("rg x"))],
}

EXPECTED = """# TYPE agent_tool_usage_binary_calls gauge
agent_tool_usage_binary_calls{binary="cd"} 1
agent_tool_usage_binary_calls{binary="echo"} 1
agent_tool_usage_binary_calls{binary="gh"} 1
agent_tool_usage_binary_calls{binary="grep"} 2
agent_tool_usage_binary_calls{binary="head"} 1
agent_tool_usage_binary_calls{binary="jq"} 1
agent_tool_usage_binary_calls{binary="python3"} 1
agent_tool_usage_binary_calls{binary="rg"} 0
# TYPE agent_tool_usage_shell_calls gauge
agent_tool_usage_shell_calls{binary="cd",repo="homelab",role="worker",harness="claude-code"} 1
agent_tool_usage_shell_calls{binary="echo",repo="homelab",role="reviewer",harness="claude-code"} 1
agent_tool_usage_shell_calls{binary="gh",repo="homelab",role="reviewer",harness="claude-code"} 1
agent_tool_usage_shell_calls{binary="grep",repo="homelab",role="reviewer",harness="claude-code"} 1
agent_tool_usage_shell_calls{binary="grep",repo="homelab",role="worker",harness="claude-code"} 1
agent_tool_usage_shell_calls{binary="head",repo="homelab",role="worker",harness="claude-code"} 1
agent_tool_usage_shell_calls{binary="jq",repo="homelab",role="worker",harness="claude-code"} 1
agent_tool_usage_shell_calls{binary="python3",repo="homelab",role="worker",harness="claude-code"} 1
# TYPE agent_tool_usage_shell_sessions gauge
agent_tool_usage_shell_sessions{binary="cd",repo="homelab",role="worker",harness="claude-code"} 1
agent_tool_usage_shell_sessions{binary="echo",repo="homelab",role="reviewer",harness="claude-code"} 1
agent_tool_usage_shell_sessions{binary="gh",repo="homelab",role="reviewer",harness="claude-code"} 1
agent_tool_usage_shell_sessions{binary="grep",repo="homelab",role="reviewer",harness="claude-code"} 1
agent_tool_usage_shell_sessions{binary="grep",repo="homelab",role="worker",harness="claude-code"} 1
agent_tool_usage_shell_sessions{binary="head",repo="homelab",role="worker",harness="claude-code"} 1
agent_tool_usage_shell_sessions{binary="jq",repo="homelab",role="worker",harness="claude-code"} 1
agent_tool_usage_shell_sessions{binary="python3",repo="homelab",role="worker",harness="claude-code"} 1
# TYPE agent_tool_usage_builtin_calls gauge
agent_tool_usage_builtin_calls{tool="Bash",repo="homelab",role="reviewer",harness="claude-code"} 2
agent_tool_usage_builtin_calls{tool="Bash",repo="homelab",role="worker",harness="claude-code"} 3
agent_tool_usage_builtin_calls{tool="Read",repo="homelab",role="worker",harness="claude-code"} 1
agent_tool_usage_builtin_calls{tool="WebFetch",repo="homelab",role="reviewer",harness="claude-code"} 1
# TYPE agent_tool_usage_sessions gauge
agent_tool_usage_sessions{repo="homelab",role="reviewer",harness="claude-code"} 1
agent_tool_usage_sessions{repo="homelab",role="worker",harness="claude-code"} 1
# TYPE agent_tool_usage_shell_commands gauge
agent_tool_usage_shell_commands{repo="homelab",role="reviewer",harness="claude-code"} 2
agent_tool_usage_shell_commands{repo="homelab",role="worker",harness="claude-code"} 3
# TYPE agent_tool_usage_unlisted_words gauge
agent_tool_usage_unlisted_words 2
# TYPE agent_tool_usage_unparsed_commands gauge
agent_tool_usage_unparsed_commands 1
"""

LEAKS = ["ghp_", "sk-", "The", "import", "unbalanced", "for", "done"]


def write_fixture(root):
    for key, lines in FILES.items():
        p = os.path.join(root, key)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write("\n".join(lines) + "\n")


class Handler(http.server.BaseHTTPRequestHandler):
    def do_PUT(self):
        n = int(self.headers.get("Content-Length", 0))
        self.server.requests.append((self.command, self.path, self.rfile.read(n).decode()))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        pass


def run_publish(tmp, ls_ok):
    bindir = os.path.join(tmp, "bin" if ls_ok else "bin-empty")
    os.makedirs(bindir)
    stub = os.path.join(bindir, "s5cmd")
    with open(stub, "w") as f:
        f.write("#!%s\n" % sys.executable)
        if ls_ok:
            f.write("import sys, os\n"
                    "root = os.environ['FIXTURE_ROOT']\n"
                    "keys = %r\n"
                    "a = sys.argv\n"
                    "if 'ls' in a:\n"
                    "    for k in keys:\n"
                    "        print('2026/12/01 00:00:00 100 ' + k)\n"
                    "elif 'cat' in a:\n"
                    "    for arg in a:\n"
                    "        if arg.startswith('s3://x/'):\n"
                    "            sys.stdout.write(open(os.path.join(root, arg[len('s3://x/'):])).read())\n" % list(FILES))
        else:
            f.write("import sys\nsys.exit(0)\n")
    os.chmod(stub, 0o755)
    for n in ("grep", "jq"):
        p = os.path.join(bindir, n)
        with open(p, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(p, 0o755)
    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    srv.requests = []
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    env = {"PATH": bindir, "FIXTURE_ROOT": os.path.join(tmp, "root"),
           "AGENT_TS_ENDPOINT": "x", "AGENT_TS_BUCKET": "x", "AGENT_TS_READER_ID": "x",
           "AGENT_TS_READER_SECRET": "x", "PUSHGATEWAY": "http://127.0.0.1:%d" % srv.server_port}
    r = subprocess.run([sys.executable, TOOL, "publish", "--days", "36500"], env=env,
                       capture_output=True, text=True)
    srv.shutdown()
    return r, srv.requests


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = os.path.join(tmp, "root")
        write_fixture(root)
        names = os.path.join(tmp, "names.txt")
        with open(names, "w") as f:
            f.write("\n".join(["cd", "grep", "head", "jq", "python3", "gh", "echo", "rg"]) + "\n")
        r = subprocess.run([sys.executable, TOOL, "aggregate", "--root", root, "--names", names,
                            "--since", "20261115T000000Z", "--until", "20261213T000000Z"],
                           capture_output=True, text=True)
        check(r.returncode == 0, "A: aggregate exits 0 (%s)" % r.stderr.strip())
        check(r.stdout == EXPECTED, "A: aggregate output matches the reference")
        if r.stdout != EXPECTED:
            import difflib
            sys.stdout.writelines(difflib.unified_diff(EXPECTED.splitlines(True), r.stdout.splitlines(True)))
        for s in LEAKS:
            check(s not in r.stdout, "B: aggregate output holds no %r" % s)

        r, reqs = run_publish(tmp, True)
        check(r.returncode == 0, "C: publish exits 0 (%s)" % r.stderr.strip())
        check(len(reqs) == 1, "C: exactly one request")
        if reqs:
            cmd, path, body = reqs[0]
            lines = body.splitlines()
            check(cmd == "PUT" and path == "/metrics/job/agent_tool_usage", "C: PUT on /metrics/job/agent_tool_usage")
            check('agent_tool_usage_shell_calls{binary="grep",repo="homelab",role="worker",harness="claude-code"} 1' in lines,
                  "C: the grep worker line")
            for p in ("window_start", "window_end", "last_success"):
                check(any(ln.startswith("agent_tool_usage_%s_timestamp_seconds " % p) for ln in lines), "C: " + p)
            bins = sorted(ln.split('binary="')[1].split('"')[0] for ln in lines
                          if ln.startswith("agent_tool_usage_binary_calls{"))
            check(bins == ["cd", "export", "grep", "jq", "pr-open", "rg", "s5cmd", "source"], "C: names list %r" % bins)
            for s in LEAKS:
                check(s not in body, "C: body holds no %r" % s)
        check(r.stdout.strip().splitlines()[-1:] != [] and r.stdout.strip().splitlines()[-1].startswith("tool-usage-index: pushed "),
              "C: last stdout line")

        r, reqs = run_publish(tmp, False)
        check(r.returncode == 1 and not reqs, "D: empty listing exits 1, no request")

    if FAILS:
        print("tool-usage-index-test: %d FAILED" % len(FAILS))
        return 1
    print("tool-usage-index-test: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
