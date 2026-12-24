#!/usr/bin/env bash
# broker-first-sites suite (fixture.yaml has the condition).
set -u
cd "$(git rev-parse --show-toplevel)" || exit 1
exec python3 -I - <<'PY'
import re, sys
OLD = "openrouter-proxy.agent-egress.svc.cluster.local:8080/loop-git-token?"
NEW = "git-broker.agent-egress.svc.cluster.local:8080/loop-git-token?"
SITES = {  # file -> how many old-proxy fetches it holds (#5325: the coordinator's three are gone)
    "agents/coordinator-session.sh": 0,
    "agents/reviewer-session.sh": 1,
    "agents/coordinator/review-argo.yaml": 1,
    "agents/coordinator/coordinate-argo.yaml": 0,
    "argocd/resources/agentstack/composition.yaml": 4,
}
rc = 0
def ok(m): print("✓ " + m)
def bad(m):
    global rc; rc = 1; print("✗ " + m)
def norm(t):  # one logical command: drop shell escapes and line continuations
    t = t.replace('\\"', '"').replace("\\$", "$").replace("\\\n", " ")
    return re.sub(r"\s+", " ", t).strip()
def cmd_before(text, pos):  # the curl command text ending at pos (flags + bearer, up to the URL quote)
    i = text.rfind("curl ", 0, pos)
    return None if i < 0 else norm(text[i:pos]).rstrip('"').strip()
def query(text, pos):  # the query string after the URL, up to its closing quote/escape
    m = re.match(r'[^"\\;]+', text[pos:])
    return m.group(0) if m else ""
total = 0
for path, want in SITES.items():
    text = open(path, encoding="utf-8").read()
    olds = [m.start() for m in re.finditer(re.escape(OLD), text)]
    total += len(olds)
    if len(olds) != want:
        bad(f"{path}: {len(olds)} old-proxy loop-git-token fetches, expected {want}")
    for o in olds:
        line = text.count("\n", 0, o) + 1
        q = query(text, o + len(OLD))
        # the broker call must be the fetch immediately before: nearest NEW occurrence, same query
        n = text.rfind(NEW, 0, o)
        if n < 0 or o - n > 1500 or query(text, n + len(NEW)) != q:
            bad(f"{path}:{line}: the old proxy's ?{q} is not preceded by the broker's URL with that query")
            continue
        # no other old-proxy fetch between them (the broker belongs to THIS fetch)
        if OLD in text[n:o]:
            bad(f"{path}:{line}: another old-proxy fetch sits between this one and its broker call")
            continue
        cb, co = cmd_before(text, n), cmd_before(text, o)
        # the broker's curl line is `curl FLAGS -H "Authorization: Bearer X" "<url>`; compare all but the quote
        if cb is None or co is None or cb != co:
            bad(f"{path}:{line}: the broker call's curl flags/bearer differ from the old proxy's ({cb!r} vs {co!r})")
            continue
        ok(f"{path}:{line}: the broker is asked first with ?{q}, same flags and bearer")
if total != 6:
    bad(f"{total} old-proxy fetches found across the sites, expected 6")
# The broker-only sites: the fetch is still there, one per role.
BROKER_ONLY = {
    "agents/coordinator-session.sh": ["coordinator", "intake"],
    "agents/coordinator/coordinate-argo.yaml": ["coordinator"],
}
for path, roles in BROKER_ONLY.items():
    text = open(path, encoding="utf-8").read()
    got = [query(text, m.end()).rsplit("role=", 1)[-1] for m in re.finditer(re.escape(NEW), text)]
    (ok if got == roles else bad)(f"{path}: broker-only fetches for roles {got}, expected {roles}")
sys.exit(rc)
PY
