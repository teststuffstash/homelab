#!/usr/bin/env bash
# broker-first-sites suite (fixture.yaml has the condition).
set -u
cd "$(git rev-parse --show-toplevel)" || exit 1
exec python3 -I - <<'PY'
import re, sys
NEW = "http://git-broker.agent-egress.svc.cluster.local:8080/loop-git-token?"
SITES = {  # file -> the role of each fetch it holds, in file order (nine sites)
    "agents/coordinator-session.sh": ["coordinator", "intake"],
    "agents/coordinator/coordinate-argo.yaml": ["coordinator"],
    "agents/reviewer-session.sh": ["reviewer"],
    "agents/coordinator/review-argo.yaml": ["coordinator"],
    "argocd/resources/agentstack/composition.yaml": ["coordinator"] * 4,
}
FLAGS = "--retry 3 --retry-delay 2 --retry-connrefused"
rc = 0
def ok(m): print("✓ " + m)
def bad(m):
    global rc; rc = 1; print("✗ " + m)
# Every token URL, whatever its host: a literal one or one built from a variable.
URL = re.compile(r"""(?:https?://|\$)[^\s"'\\]*/loop-git-token\?""")
for path, roles in SITES.items():
    text = open(path, encoding="utf-8").read()
    if re.search(r"""openrouter-proxy[^\s"']*/(?:loop-)?git-token""", text):
        bad(f"{path}: an old-proxy git-token fetch is back")
    got = []
    for m in URL.finditer(text):
        line = text.count("\n", 0, m.start()) + 1
        if m.group(0) != NEW:
            bad(f"{path}:{line}: a second token server: {m.group(0)}")
            continue
        role = re.match(r'[^"\\;]*', text[m.end():]).group(0).rsplit("role=", 1)[-1]
        got.append(role)
        i = text.rfind("curl ", 0, m.start())
        cmd = "" if i < 0 else text[i:m.start()]
        if FLAGS not in cmd or "Authorization: Bearer " not in cmd:
            bad(f"{path}:{line}: the broker's fetch lost its retry flags or its bearer")
    (ok if got == roles else bad)(f"{path}: broker fetches for roles {got}, expected {roles}")
sys.exit(rc)
PY
