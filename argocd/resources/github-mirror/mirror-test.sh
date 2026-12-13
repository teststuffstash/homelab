#!/usr/bin/env bash
# mirror-test — drives mirror.sh against local bare repos (file:// git URLs) and a stub HTTP server
# standing in for the GitHub listing, the Forgejo API and the Pushgateway. Offline, no credentials.
#
#   bash argocd/resources/github-mirror/mirror-test.sh
#
# The stub is the ENVIRONMENT, not the logic under test: it serves the two listings from fixture
# JSON, records the pushed metrics, and answers the wiki-init call the way Forgejo 15 does (creates
# the wiki git repo with one placeholder commit on the repo's wiki branch — observed against a
# local forgejo-lts 15.0.12, 2026-12-11). The Forgejo listing's `empty` and `default_branch` are
# read from the target repos on disk, and a hook in each target applies Forgejo's default-branch
# rule (the first branch pushed into an empty repo becomes the default; an empty repo lists
# `main` — both observed on the live 15.0.12 with throwaway repos, 2026-12-11) and logs which refs
# each push carried. Every expected value below is derived from the fixture
# inputs and the contract in mirror.sh's header (no prune, no repo creation, report-only drift).
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
T="$(mktemp -d)"
STUB_PID=""
cleanup() { [ -n "$STUB_PID" ] && kill "$STUB_PID" 2>/dev/null; rm -rf "$T"; }
trap cleanup EXIT
fails=0; passes=0
check() { # check <name> <command…>
  local name="$1"; shift
  if "$@"; then passes=$((passes + 1)); echo "  ok   $name"; else fails=$((fails + 1)); echo "  FAIL $name"; fi
}
has_ref() { git -C "$1" rev-parse -q --verify "$2" >/dev/null; }
ref_of() { git -C "$1" rev-parse -q --verify "$2" 2>/dev/null; }
metric_is() { # metric_is <file> <series> <value> — exactly one sample line, with that value
  [ "$(awk -v s="$2" '$1 == s { print $2 }' "$1" 2>/dev/null)" = "$3" ]
}
metric_absent() { [ -z "$(awk -v s="$2" 'index($1, s) == 1' "$1" 2>/dev/null)" ]; }
not() { ! "$@"; }

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
O=teststuffstash           # the GitHub org
F=teststuffstash-mirror    # the Forgejo org holding the copies (a different name on purpose)
mkdir -p "$T/gh/$O" "$T/fj/$F" "$T/work" "$T/cache" "$T/creds"
printf 'ghs_fake\n' > "$T/creds/gh"; printf 'fj_fake\n' > "$T/creds/fj"

# ── the "GitHub" side ──
# alpha: main + feat + tag v1, and a wiki on master. gamma: has_wiki but no wiki repo.
# empty: no refs at all. broken: listed but its git repo does not exist (fetch fails).
# beta: listed, no Forgejo target. archived-one: archived, has a target.
mk_src() { # mk_src <name> <branch>… — commits one file per branch
  local w="$T/work/$1"; shift
  git init -q -b main "$w"
  git -C "$w" commit -q --allow-empty -m base
  for b in "$@"; do git -C "$w" checkout -q -B "$b" main; git -C "$w" commit -q --allow-empty -m "$b"; done
  git -C "$w" checkout -q main
}
mk_src alpha feat; git -C "$T/work/alpha" tag v1 feat
git clone -q --bare "$T/work/alpha" "$T/gh/$O/alpha.git"
git init -q -b master "$T/work/alpha-wiki"; git -C "$T/work/alpha-wiki" commit -q --allow-empty -m wiki-home
git clone -q --bare "$T/work/alpha-wiki" "$T/gh/$O/alpha.wiki.git"
for r in gamma beta archived-one delta; do mk_src "$r"; git clone -q --bare "$T/work/$r" "$T/gh/$O/$r.git"; done
# delta: a GitHub wiki, but its Forgejo target has the wiki unit OFF (tofu/forgejo/'s default)
git clone -q --bare "$T/work/alpha-wiki" "$T/gh/$O/delta.wiki.git"
git init -q --bare "$T/gh/$O/empty.git"

cat > "$T/gh-api.json" <<EOF
{"total_count": 7, "repositories": [
 {"name": "alpha", "owner": {"login": "$O"}, "archived": false, "has_wiki": true, "default_branch": "main"},
 {"name": "gamma", "owner": {"login": "$O"}, "archived": false, "has_wiki": true, "default_branch": "main"},
 {"name": "empty", "owner": {"login": "$O"}, "archived": false, "has_wiki": false, "default_branch": "trunk"},
 {"name": "broken", "owner": {"login": "$O"}, "archived": false, "has_wiki": false, "default_branch": "main"},
 {"name": "beta", "owner": {"login": "$O"}, "archived": false, "has_wiki": false, "default_branch": "main"},
 {"name": "archived-one", "owner": {"login": "$O"}, "archived": true, "has_wiki": false, "default_branch": "main"},
 {"name": "delta", "owner": {"login": "$O"}, "archived": false, "has_wiki": true, "default_branch": "main"}
]}
EOF
# ── the "Forgejo" side: empty targets for all but beta, plus orphan (no GitHub repo) and a repo
# of ANOTHER owner the bot might see (must be ignored) ──
for r in alpha gamma empty broken archived-one orphan delta; do git init -q --bare "$T/fj/$F/$r.git"; done
git -C "$T/fj/$F/orphan.git" fetch -q "$T/gh/$O/gamma.git" '+refs/heads/main:refs/heads/keep'
# Default branches (GitHub's is `main` for every repo with content; `empty` lists `trunk`, a
# branch that does not exist — GitHub names a default for an empty repo too).
# gamma: its target already holds content (agent/x only, so this run still has main and zeta to
# push) and has the WRONG default branch — the state a push of every head at once left behind
# (agent/x sorts before main).
git -C "$T/gh/$O/gamma.git" branch agent/x main
git -C "$T/gh/$O/gamma.git" branch zeta main
git -C "$T/fj/$F/gamma.git" fetch -q "$T/gh/$O/gamma.git" '+refs/heads/agent/x:refs/heads/agent/x'
git -C "$T/fj/$F/gamma.git" symbolic-ref HEAD refs/heads/agent/x
# The targets' hooks: push-log gets one line per push (the branch and tag refs it CHANGED, in the
# order git sent them — a ref already at the pushed commit is not sent); a push into a repo with no refs makes its first branch the default (HEAD).
for r in alpha gamma empty broken archived-one delta; do
  cat > "$T/fj/$F/$r.git/hooks/pre-receive" <<'HOOK'
#!/bin/sh
cut -d' ' -f3 > "$GIT_DIR/this-push"
[ -n "$(git for-each-ref --count=1)" ] || awk '/^refs\/heads\// { print; exit }' "$GIT_DIR/this-push" > "$GIT_DIR/was-empty"
paste -sd' ' "$GIT_DIR/this-push" >> "$GIT_DIR/push-log"
HOOK
  cat > "$T/fj/$F/$r.git/hooks/post-receive" <<'HOOK'
#!/bin/sh
[ -s "$GIT_DIR/was-empty" ] && git symbolic-ref HEAD "$(cat "$GIT_DIR/was-empty")"
rm -f "$GIT_DIR/was-empty"
HOOK
  chmod +x "$T/fj/$F/$r.git/hooks/pre-receive" "$T/fj/$F/$r.git/hooks/post-receive"
done
head_of() { git -C "$1" symbolic-ref HEAD; }
cat > "$T/fj-api.json" <<EOF
{"ok": true, "data": [
 {"name": "alpha", "owner": {"login": "$F"}, "wiki_branch": "main", "has_wiki": true},
 {"name": "gamma", "owner": {"login": "$F"}, "wiki_branch": "main", "has_wiki": true},
 {"name": "delta", "owner": {"login": "$F"}, "wiki_branch": "main", "has_wiki": false},
 {"name": "empty", "owner": {"login": "$F"}, "wiki_branch": "main"},
 {"name": "broken", "owner": {"login": "$F"}, "wiki_branch": "main"},
 {"name": "archived-one", "owner": {"login": "$F"}, "wiki_branch": "main"},
 {"name": "orphan", "owner": {"login": "$F"}, "wiki_branch": "main"},
 {"name": "beta", "owner": {"login": "someone-else"}, "wiki_branch": "main"}
]}
EOF

cat > "$T/stub.py" <<'PY'
import http.server, json, os, subprocess, sys, urllib.parse
T, O = sys.argv[1], sys.argv[2]
def git(repo, *a):
    return subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True).stdout.strip()
def log(s):
    with open(os.path.join(T, "calls"), "a") as f: f.write(s + "\n")
class H(http.server.BaseHTTPRequestHandler):
    def _send(self, code, body=b"{}"):
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
        page = int(q.get("page", ["1"])[0]); auth = self.headers.get("Authorization", "")
        log(f"GET {u.path} page={page}")
        if u.path == "/installation/repositories":
            if auth != "Bearer ghs_fake": return self._send(401)
            d = json.load(open(os.path.join(T, "gh-api.json")))
            if page > 1: d["repositories"] = []
            return self._send(200, json.dumps(d).encode())
        if u.path == "/api/v1/repos/search":
            if auth != "token fj_fake": return self._send(401)
            d = json.load(open(os.path.join(T, "fj-api.json")))
            if page > 1: d["data"] = []
            for r in d["data"]:  # empty + default_branch as Forgejo would list them: from the repo itself
                g = os.path.join(T, "fj", r["owner"]["login"], r["name"] + ".git")
                if not os.path.isdir(g): continue
                r["empty"] = git(g, "for-each-ref", "--count=1") == ""
                r["default_branch"] = "main" if r["empty"] else git(g, "symbolic-ref", "--short", "HEAD")
            return self._send(200, json.dumps(d).encode())
        self._send(404)
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0)); self.rfile.read(n)
        parts = self.path.split("/")  # /api/v1/repos/<org>/<name>/wiki/new
        log(f"POST {self.path}")
        if self.headers.get("Authorization", "") != "token fj_fake": return self._send(401)
        if len(parts) == 8 and parts[7] == "new" and parts[6] == "wiki":
            w = os.path.join(T, "fj", parts[4], parts[5] + ".wiki.git")
            tmp = os.path.join(T, "wiki-init-" + parts[5])
            subprocess.run(["git", "init", "-q", "-b", "main", tmp], check=True)
            subprocess.run(["git", "-C", tmp, "commit", "-q", "--allow-empty", "-m", "placeholder"], check=True)
            subprocess.run(["git", "clone", "-q", "--bare", tmp, w], check=True)
            return self._send(201)
        self._send(404)
    def do_PATCH(self):  # a repo-settings write: the bot has no admin right, and must never try
        log(f"PATCH {self.path}"); self._send(403)
    def do_PUT(self):
        n = int(self.headers.get("Content-Length", 0)); body = self.rfile.read(n)
        log(f"PUT {self.path}")
        with open(os.path.join(T, "pushed"), "wb") as f: f.write(body)
        self._send(200)
    def log_message(self, *a): pass
s = http.server.HTTPServer(("127.0.0.1", 0), H)
open(os.path.join(T, "port"), "w").write(str(s.server_address[1]))
s.serve_forever()
PY
python3 "$T/stub.py" "$T" "$O" & STUB_PID=$!
for _ in $(seq 1 50); do [ -s "$T/port" ] && break; sleep 0.1; done
P="http://127.0.0.1:$(cat "$T/port")"

run() { # run <NOW> [extra env…] — one mirror.sh run; exit status in $RC
  local now="$1"; shift
  rm -f "$T/pushed"
  env GITHUB_API="$P" GITHUB_GIT="file://$T/gh" GITHUB_TOKEN_FILE="$T/creds/gh" \
      FORGEJO_API="$P/api/v1" FORGEJO_GIT="file://$T/fj" FORGEJO_TOKEN_FILE="$T/creds/fj" \
      CACHE_DIR="$T/cache" PUSHGATEWAY_URL="$P" NOW="$now" "$@" \
      bash "$HERE/mirror.sh" 2> "$T/log.$now"
  RC=$?
}

echo "run 1 (NOW=1000): first sync"
run 1000
M="$T/pushed"
check "run 1 exits 0 (run completed; broken is a per-repo failure)" [ "$RC" = 0 ]
# the exposition must parse (every family contiguous under one TYPE line); promtool rides devbox
if command -v promtool >/dev/null; then
  check "pushed metrics parse (promtool check metrics)" promtool check metrics < "$M"
else echo "  skip promtool check metrics (not on PATH; run under devbox)"; fi
check "metrics PUT to the job/org group" grep -qx "PUT /metrics/job/github_mirror/org/$O" "$T/calls"
check "run_success 1" metric_is "$M" github_mirror_run_success 1
check "last_run_success = NOW" metric_is "$M" github_mirror_last_run_success_timestamp_seconds 1000
# alpha: every head and tag arrives, at the source's commits
check "alpha main pushed" [ "$(ref_of "$T/fj/$F/alpha.git" refs/heads/main)" = "$(ref_of "$T/gh/$O/alpha.git" refs/heads/main)" ]
check "alpha feat pushed" [ "$(ref_of "$T/fj/$F/alpha.git" refs/heads/feat)" = "$(ref_of "$T/gh/$O/alpha.git" refs/heads/feat)" ]
check "alpha tag v1 pushed" has_ref "$T/fj/$F/alpha.git" refs/tags/v1
check "alpha sync_success 1" metric_is "$M" 'github_mirror_repo_sync_success{repo="alpha"}' 1
check "alpha last_success = NOW" metric_is "$M" 'github_mirror_repo_last_success_timestamp_seconds{repo="alpha"}' 1000
# alpha's wiki: Forgejo wiki was never initialized → the init call ran, then the push replaced the
# placeholder: source master lands as master AND on the target wiki branch (main)
check "wiki init call made once for alpha" [ "$(grep -c "POST /api/v1/repos/$F/alpha/wiki/new" "$T/calls")" = 1 ]
check "alpha wiki master = source master" [ "$(ref_of "$T/fj/$F/alpha.wiki.git" refs/heads/master)" = "$(ref_of "$T/gh/$O/alpha.wiki.git" refs/heads/master)" ]
check "alpha wiki main (Forgejo wiki branch) = source master" [ "$(ref_of "$T/fj/$F/alpha.wiki.git" refs/heads/main)" = "$(ref_of "$T/gh/$O/alpha.wiki.git" refs/heads/master)" ]
check "alpha repo_wiki 1" metric_is "$M" 'github_mirror_repo_wiki{repo="alpha"}' 1
# gamma: has_wiki but no GitHub wiki → quietly no wiki, no init call, still a success
check "gamma: no wiki init" not grep -q "gamma/wiki/new" "$T/calls"
check "gamma: no Forgejo wiki repo created" [ ! -e "$T/fj/$F/gamma.wiki.git" ]
check "gamma sync_success 1, repo_wiki 0" metric_is "$M" 'github_mirror_repo_sync_success{repo="gamma"}' 1
check "gamma repo_wiki 0" metric_is "$M" 'github_mirror_repo_wiki{repo="gamma"}' 0
# empty source: nothing to push is a success
check "empty sync_success 1" metric_is "$M" 'github_mirror_repo_sync_success{repo="empty"}' 1
# broken: fetch fails → 0; never succeeded → timestamp = first seen (NOW of this first run)
check "broken sync_success 0" metric_is "$M" 'github_mirror_repo_sync_success{repo="broken"}' 0
check "broken timestamp = first seen" metric_is "$M" 'github_mirror_repo_last_success_timestamp_seconds{repo="broken"}' 1000
# beta: on GitHub, no target (the someone-else/beta Forgejo repo is another owner's) → reported, NOT created
check "beta reported without target" metric_is "$M" 'github_mirror_repo_without_target{repo="beta"}' 1
check "repos_without_target = 1" metric_is "$M" github_mirror_repos_without_target 1
check "beta target NOT created" [ ! -e "$T/fj/$F/beta.git" ]
check "beta gets no sync series" metric_absent "$M" 'github_mirror_repo_sync_success{repo="beta"}'
# orphan: target without GitHub repo → reported, left alone
check "orphan reported" metric_is "$M" 'github_mirror_target_without_source{repo="orphan"}' 1
check "orphan untouched" [ "$(git -C "$T/fj/$F/orphan.git" for-each-ref --format='%(refname)')" = refs/heads/keep ]
check "archived-one synced, archived=1" metric_is "$M" 'github_mirror_repo_archived{repo="archived-one"}' 1
check "counts: 7 GitHub repos, 7 own-org targets" metric_is "$M" github_mirror_github_repos 7
check "forgejo_targets 7" metric_is "$M" github_mirror_forgejo_targets 7
# delta: GitHub wiki exists, target wiki unit off → wiki skipped and reported, code sync still ok
check "delta code synced (sync_success 1)" metric_is "$M" 'github_mirror_repo_sync_success{repo="delta"}' 1
check "delta main pushed" [ "$(ref_of "$T/fj/$F/delta.git" refs/heads/main)" = "$(ref_of "$T/gh/$O/delta.git" refs/heads/main)" ]
check "delta wiki_skipped 1" metric_is "$M" 'github_mirror_repo_wiki_skipped{repo="delta"}' 1
check "delta repo_wiki 0" metric_is "$M" 'github_mirror_repo_wiki{repo="delta"}' 0
check "delta: no wiki init call" not grep -q "delta/wiki/new" "$T/calls"
check "alpha wiki_skipped 0" metric_is "$M" 'github_mirror_repo_wiki_skipped{repo="alpha"}' 0
# default branch. alpha's target was EMPTY: the first push carries GitHub's default branch (main)
# alone, the second everything (feat sorts before main — pushed together, feat would have become
# the default), so the target's default is main and nothing is reported.
check "alpha: the first push carried only the default branch" [ "$(sed -n 1p "$T/fj/$F/alpha.git/push-log")" = refs/heads/main ]
check "alpha: the second push carried the other head and the tag" [ "$(sed -n 2p "$T/fj/$F/alpha.git/push-log")" = "refs/heads/feat refs/tags/v1" ]
check "alpha: exactly two pushes" [ "$(wc -l < "$T/fj/$F/alpha.git/push-log")" = 2 ]
check "alpha: target default branch = GitHub's (main)" [ "$(head_of "$T/fj/$F/alpha.git")" = refs/heads/main ]
check "alpha: no default-branch mismatch series" metric_absent "$M" 'github_mirror_repo_default_branch_mismatch{repo="alpha"'
# gamma's target held content with default agent/x while GitHub's is main: reported (metric with
# both branch names + a DRIFT log line), synced as usual in ONE push, and the setting left alone.
check "gamma: default-branch mismatch reported" metric_is "$M" 'github_mirror_repo_default_branch_mismatch{repo="gamma",github_default="main",forgejo_default="agent/x"}' 1
check "gamma: DRIFT log line names both branches" grep -q "DRIFT: $F/gamma default branch is agent/x, GitHub's is main" "$T/log.1000"
check "gamma: target default branch NOT changed" [ "$(head_of "$T/fj/$F/gamma.git")" = refs/heads/agent/x ]
check "gamma: ONE push with both missing heads (no default-first into a non-empty target)" [ "$(cat "$T/fj/$F/gamma.git/push-log")" = "refs/heads/main refs/heads/zeta" ]
check "no repo-settings write (no PATCH call)" not grep -q '^PATCH' "$T/calls"
check "the only API write of the run is alpha's wiki init" [ "$(grep -c '^POST' "$T/calls")" = 1 ]
# empty source: GitHub lists default `trunk`, the empty target lists `main` — nothing to compare,
# nothing pushed, nothing reported
check "empty: no default-branch mismatch series" metric_absent "$M" 'github_mirror_repo_default_branch_mismatch{repo="empty"'
check "empty: nothing pushed" [ ! -e "$T/fj/$F/empty.git/push-log" ]

echo "run 2 (NOW=2000): a branch deleted on GitHub survives; main moves forward"
# gamma's default branch is repaired outside the job (what the tofu apply does) before this run
git -C "$T/fj/$F/gamma.git" symbolic-ref HEAD refs/heads/main
git -C "$T/gh/$O/alpha.git" update-ref -d refs/heads/feat
git -C "$T/work/alpha" commit -q --allow-empty -m next
git -C "$T/work/alpha" push -q "$T/gh/$O/alpha.git" main
feat_before="$(ref_of "$T/fj/$F/alpha.git" refs/heads/feat)"
run 2000
M="$T/pushed"
check "run 2 exits 0" [ "$RC" = 0 ]
check "alpha feat still on Forgejo (no prune)" [ "$(ref_of "$T/fj/$F/alpha.git" refs/heads/feat)" = "$feat_before" ]
check "alpha main = the new source main" [ "$(ref_of "$T/fj/$F/alpha.git" refs/heads/main)" = "$(ref_of "$T/gh/$O/alpha.git" refs/heads/main)" ]
check "no second wiki init (wiki now exists)" [ "$(grep -c "alpha/wiki/new" "$T/calls")" = 1 ]
check "alpha last_success = 2000" metric_is "$M" 'github_mirror_repo_last_success_timestamp_seconds{repo="alpha"}' 2000
check "broken keeps first-seen 1000 across runs" metric_is "$M" 'github_mirror_repo_last_success_timestamp_seconds{repo="broken"}' 1000
# default branch: alpha's target is no longer empty and matches GitHub → one ordinary push (the
# third line of its push-log), no series; gamma matches after the repair → its series is gone
check "alpha: a non-empty target gets one push per run" [ "$(wc -l < "$T/fj/$F/alpha.git/push-log")" = 3 ]
check "alpha: matching default branch → no mismatch series" metric_absent "$M" 'github_mirror_repo_default_branch_mismatch{repo="alpha"'
check "gamma: repaired default branch → no mismatch series" metric_absent "$M" github_mirror_repo_default_branch_mismatch
check "run 2 makes no repo-settings write" not grep -q '^PATCH' "$T/calls"

echo "run 3 (NOW=3000): the GitHub credential is missing"
mv "$T/creds/gh" "$T/creds/gh.off"
run 3000
M="$T/pushed"
check "run 3 exits 1" [ "$RC" = 1 ]
check "credential_present github 0" metric_is "$M" 'github_mirror_credential_present{credential="github"}' 0
check "credential_present forgejo 1" metric_is "$M" 'github_mirror_credential_present{credential="forgejo"}' 1
check "run_success 0" metric_is "$M" github_mirror_run_success 0
check "last_run_success stays 2000" metric_is "$M" github_mirror_last_run_success_timestamp_seconds 2000
check "no per-repo series on an aborted run" metric_absent "$M" github_mirror_repo_sync_success
check "the log names the missing credential" grep -q "no github credential" "$T/log.3000"
mv "$T/creds/gh.off" "$T/creds/gh"

echo "run 4 (NOW=4000): the Forgejo listing refuses the token"
printf 'wrong\n' > "$T/creds/fj"
run 4000
check "run 4 exits 1" [ "$RC" = 1 ]
check "run_success 0 on a failed listing" metric_is "$T/pushed" github_mirror_run_success 0
printf 'fj_fake\n' > "$T/creds/fj"

echo "run 5 (NOW=5000): the Pushgateway is unreachable"
run 5000 PUSHGATEWAY_URL="http://127.0.0.1:9"
check "run 5 exits 2" [ "$RC" = 2 ]

echo "mirror-test: $passes passed, $fails failed"
[ "$fails" = 0 ]
