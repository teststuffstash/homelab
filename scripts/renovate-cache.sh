#!/usr/bin/env bash
# renovate-cache.sh — keep Renovate's PACKAGE cache between runs of .github/workflows/renovate.yaml
# (docs/renovate.md §The package cache).
#
#   bash scripts/renovate-cache.sh restore <dir>/renovate-cache-v1   # before Renovate
#   bash scripts/renovate-cache.sh save    <dir>/renovate-cache-v1   # after it, `if: always()`
#   bash scripts/renovate-cache.sh --self-test                       # no network, no credential
#
# WHY. Renovate keeps datasource lookups in a file cache and, for the lookups its source marks
# `fallback: true`, answers from an entry up to cacheHardTtlMinutes old (7 days) when the registry
# errors. Our run is a `docker run --rm` on an ephemeral runner, so that cache was born empty every
# time and one registry 503 ended the whole repository's run ("External host error causing abort").
# This script carries the one directory across runs as ONE object in our own S3 (Garage).
#
# WHAT IS STORED. `<cacheDir>/renovate/renovate-cache-v1` only — a cacache tree of datasource
# results: version lists, digests, release timestamps of PUBLIC packages. Renovate does not write a
# lookup it knows to be private unless `cachePrivatePackages` is set (lib/util/cache/package/
# with-cache.ts `canUseCache`; the HTTP cache: package-http-cache-provider.ts `cacheAllowed`), and we
# do not set it. No token, no repository content, no tool install: the rest of cacheDir (repository
# cache, containerbase) is never mounted from the runner, so it cannot reach the archive.
#
# WHO CAN WRITE IT. The `renovate-cache` bucket has one key (argocd/resources/renovate-cache/
# garage-workspace.yaml), copied into the homelab repo's master-only `release` ENVIRONMENT
# (scripts/github-secrets-sync.sh) — the scope that holds the homelab-renovate App key. A workflow
# run from a pull-request branch cannot read it. Keep it out of repo-level secrets and out of the
# Renovate step's env (the action forwards every RENOVATE_* variable into the container).
# The directory itself is also written by whatever Renovate runs in its container while it is
# mounted (postUpgradeTasks' three allowedCommands scripts, binarySource=install tooling) — all of
# it master's content.
#
# WHAT A POISONED CACHE COULD DO. An entry is trusted as if the registry had said it: a forged one
# is served without asking the registry until its soft TTL passes, so whoever can write the object
# can make Renovate PROPOSE a version or digest of their choosing, with a release date old enough
# to pass the cooldown. What still stands behind any proposal: the image clock (its own tag
# listing, a positive list), lock-intake-lint (its own registry reads), pin-only-lint (an action
# SHA is checked against the upstream tag), CI, and the review lanes. The write credential is
# therefore held like the App key, and dropping the cache is one command (docs/renovate.md).
#
# FAILS OPEN. Every path ends in "Renovate runs as it did without a cache": no credential, no
# object, an S3 error, a damaged or oversized archive all log one line and exit 0. `restore` exits
# non-zero only when it cannot create the directory the workflow mounts. `save` never fails.
#
# NEVER A WORSE OBJECT OVER A GOOD ONE. `save` uploads only when (a) `restore` in this job read the
# store to a definite answer — restored, absent, or present-but-unusable; after a failed read it
# leaves the store alone, because a cache built from nothing would replace seven days of fallback
# data with one run's — (b) the directory holds entries, (c) the archive it just wrote passes the
# same checks `restore` applies, and (d) it is under the size cap. A PutObject replaces the object
# only when it completes (a multipart upload that dies is never visible), and the stored size is
# read back and compared.
#
# ENV (the two cache steps only):
#   RENOVATE_CACHE_S3_ENDPOINT / _ACCESS_KEY_ID / _SECRET_ACCESS_KEY   all three, or the script idles
#   RENOVATE_CACHE_BUCKET      default renovate-cache
#   RENOVATE_CACHE_KEY         default package-cache-v1.tar.gz
#   RENOVATE_CACHE_MAX_BYTES   default 268435456 (256 MiB): larger is neither restored nor uploaded
#   RENOVATE_CACHE_MODE        use (default) · reset · off — the workflow's `packageCache` input.
#                              reset: `restore` DELETES the stored object and restores nothing, and
#                              this run's cache becomes the new one — how a suspect cache is dropped.
#                              off: neither verb touches the store.
#   RENOVATE_CACHE_STORE_DIR   a local directory instead of S3 (the self-test, a rehearsal)
#
# gzip, not zstd: entries are brotli-compressed by Renovate already, and gzip needs no new package
# in the root devbox.json. Tools: tar, gzip, coreutils, and `aws` (devbox) for the S3 backend.
set -uo pipefail

ROOT_NAME=renovate-cache-v1 # the archive's one top-level directory == Renovate's directory name
BUCKET="${RENOVATE_CACHE_BUCKET:-renovate-cache}"
KEY="${RENOVATE_CACHE_KEY:-package-cache-v1.tar.gz}"
MAX_BYTES="${RENOVATE_CACHE_MAX_BYTES:-268435456}"
MODE="${RENOVATE_CACHE_MODE:-use}"
case "$MODE" in use | reset | off) ;; *) MODE=use ;; esac # an unknown value is the default, not a failure
# Unpacked cap: entries are already compressed, so a real archive unpacks to about its own size.
MAX_UNPACKED=$((MAX_BYTES * 4))
S3_TIMEOUT="${RENOVATE_CACHE_S3_TIMEOUT:-300}" # seconds, per S3 call — a hung store never holds the job

log() { echo "renovate-cache: $*"; }
# One line a reader of the run page sees without opening the log (an annotation), plus step outputs.
notice() {
  log "$*"
  [ -z "${GITHUB_ACTIONS:-}" ] || echo "::notice title=Renovate package cache::$*"
}
warn() {
  log "WARNING: $*" >&2
  [ -z "${GITHUB_ACTIONS:-}" ] || echo "::warning title=Renovate package cache::$*"
}
output() { [ -z "${GITHUB_OUTPUT:-}" ] || echo "$1=$2" >> "$GITHUB_OUTPUT" || true; }
mib() { awk -v b="$1" 'BEGIN { printf "%.1f MiB", b / 1048576 }'; }

# ── the store: stat / get / put, on S3 or on a local directory ───────────────────────────────
store_mode() {
  if [ -n "${RENOVATE_CACHE_STORE_DIR:-}" ]; then
    echo dir
  elif [ -n "${RENOVATE_CACHE_S3_ENDPOINT:-}" ] && [ -n "${RENOVATE_CACHE_S3_ACCESS_KEY_ID:-}" ] \
    && [ -n "${RENOVATE_CACHE_S3_SECRET_ACCESS_KEY:-}" ]; then
    echo s3
  else
    echo none
  fi
}

# The AWS CLI against Garage: path-style addressing (a bucket is not a DNS name there), no profile
# or instance metadata, two attempts, and no CRC trailers the store was not asked to support. The
# credentials travel in the environment of this one process, never on a command line.
_aws() {
  local cfg rc=0
  cfg=$(mktemp -t renovate-cache-aws.XXXXXX) || return 2
  printf '[default]\ns3 =\n    addressing_style = path\n' > "$cfg"
  AWS_ACCESS_KEY_ID="$RENOVATE_CACHE_S3_ACCESS_KEY_ID" \
    AWS_SECRET_ACCESS_KEY="$RENOVATE_CACHE_S3_SECRET_ACCESS_KEY" \
    AWS_CONFIG_FILE="$cfg" AWS_SHARED_CREDENTIALS_FILE=/dev/null \
    AWS_DEFAULT_REGION=garage AWS_REGION=garage AWS_EC2_METADATA_DISABLED=true AWS_MAX_ATTEMPTS=2 \
    AWS_REQUEST_CHECKSUM_CALCULATION=when_required AWS_RESPONSE_CHECKSUM_VALIDATION=when_required \
    timeout "$S3_TIMEOUT" aws --endpoint-url "$RENOVATE_CACHE_S3_ENDPOINT" \
    --cli-connect-timeout 10 --cli-read-timeout 60 "$@" || rc=$?
  rm -f "$cfg"
  return "$rc"
}

# store_stat → prints "<bytes> <mtime epoch>"; 0 present · 1 absent · 2 could not tell.
# S3: a missing key (and a missing bucket) answers HeadObject with 404, anything else — 403, a
# timeout, a refused connection — is "could not tell". Observed with aws-cli 2.36.31 on Garage,
# 2026-12-27: `aws: [ERROR]: An error occurred (404) when calling the HeadObject operation: Not
# Found` (exit 254) for both, `(403) … Forbidden` for a bucket the key has no grant on.
store_stat() {
  local out err rc=0 bytes when
  case "$(store_mode)" in
    dir)
      [ "${RENOVATE_CACHE_TEST_FAIL:-}" != stat ] || return 2
      [ -d "$RENOVATE_CACHE_STORE_DIR" ] || return 2
      [ -f "$RENOVATE_CACHE_STORE_DIR/$KEY" ] || return 1
      stat -c '%s %Y' "$RENOVATE_CACHE_STORE_DIR/$KEY" || return 2
      ;;
    s3)
      err=$(mktemp -t renovate-cache-err.XXXXXX) || return 2
      out=$(_aws s3api head-object --bucket "$BUCKET" --key "$KEY" \
        --query '[ContentLength,LastModified]' --output text 2> "$err") || rc=$?
      if [ "$rc" -ne 0 ]; then
        if grep -q '(404)' "$err"; then
          rm -f "$err"
          return 1
        fi
        log "store: HeadObject failed (exit $rc): $(sed -n 1,2p "$err" | tr '\n' ' ')" >&2
        rm -f "$err"
        return 2
      fi
      rm -f "$err"
      bytes=$(printf '%s\n' "$out" | awk '{print $1}')
      when=$(date -u -d "$(printf '%s\n' "$out" | awk '{print $2}')" +%s 2> /dev/null) || when=0
      case "$bytes" in '' | *[!0-9]*) return 2 ;; esac
      echo "$bytes $when"
      ;;
    *) return 2 ;;
  esac
}

store_get() { # <dest-file>
  case "$(store_mode)" in
    dir)
      [ "${RENOVATE_CACHE_TEST_FAIL:-}" != get ] || return 2
      cp -- "$RENOVATE_CACHE_STORE_DIR/$KEY" "$1" || return 2
      ;;
    s3) _aws s3 cp "s3://$BUCKET/$KEY" "$1" --only-show-errors >&2 || return 2 ;;
    *) return 2 ;;
  esac
}

store_put() { # <src-file>
  case "$(store_mode)" in
    dir)
      [ "${RENOVATE_CACHE_TEST_FAIL:-}" != put ] || return 2
      cp -- "$1" "$RENOVATE_CACHE_STORE_DIR/$KEY.upload" || return 2
      mv -f -- "$RENOVATE_CACHE_STORE_DIR/$KEY.upload" "$RENOVATE_CACHE_STORE_DIR/$KEY" || return 2
      ;;
    s3) _aws s3 cp "$1" "s3://$BUCKET/$KEY" --only-show-errors >&2 || return 2 ;;
    *) return 2 ;;
  esac
}

store_rm() { # deleting a key that is not there succeeds on S3; here too
  case "$(store_mode)" in
    dir)
      [ "${RENOVATE_CACHE_TEST_FAIL:-}" != rm ] || return 2
      rm -f -- "$RENOVATE_CACHE_STORE_DIR/$KEY" || return 2
      ;;
    s3) _aws s3 rm "s3://$BUCKET/$KEY" --only-show-errors >&2 || return 2 ;;
    *) return 2 ;;
  esac
}

# ── the archive ──────────────────────────────────────────────────────────────────────────────
# archive_check <file> → 0 when the file is a complete gzip tar holding ONLY regular files and
# directories under renovate-cache-v1/, with at least one cache entry, unpacking to no more than
# the cap. Run on what `restore` downloaded (the store is not trusted to hand back what we put)
# and on what `save` is about to upload. Prints the reason on refusal.
archive_check() {
  local f="$1" names long rc=0 bad unpacked entries
  names=$(mktemp -t renovate-cache-names.XXXXXX) || return 1
  long=$(mktemp -t renovate-cache-long.XXXXXX) || { rm -f "$names"; return 1; }
  tar -tzf "$f" > "$names" 2> /dev/null || rc=1
  [ "$rc" -ne 0 ] || tar -tzvf "$f" > "$long" 2> /dev/null || rc=1
  if [ "$rc" -ne 0 ]; then
    echo "not a complete gzip tar (truncated or damaged)"
  elif bad=$(grep -v -E "^$ROOT_NAME(/|\$)" "$names" | sed -n 1p) && [ -n "$bad" ]; then
    echo "a member outside $ROOT_NAME/: $bad"
    rc=1
  elif grep -q -E '(^|/)\.\.(/|$)' "$names"; then
    echo "a member path with a .. component"
    rc=1
  elif bad=$(grep -v -E '^[-d]' "$long" | sed -n 1p) && [ -n "$bad" ]; then
    echo "a member that is neither a file nor a directory (links are refused): ${bad:0:120}"
    rc=1
  else
    unpacked=$(awk '{ s += $3 } END { printf "%d", s }' "$long")
    entries=$(grep -c -E "^$ROOT_NAME/content-v2/.*[^/]\$" "$names" || true)
    if [ "$unpacked" -gt "$MAX_UNPACKED" ]; then
      echo "unpacks to $(mib "$unpacked"), over the $(mib "$MAX_UNPACKED") cap"
      rc=1
    elif [ "$entries" -eq 0 ]; then
      echo "no cache entry under $ROOT_NAME/content-v2/"
      rc=1
    else
      echo "$entries"
    fi
  fi
  rm -f "$names" "$long"
  return "$rc"
}

# ── verbs ────────────────────────────────────────────────────────────────────────────────────
# The directory argument is the host side of the bind mount onto Renovate's package cache
# directory; its parent holds this script's scratch files and the restore state `save` reads.
resolve_dir() {
  DIR="${1%/}"
  [ "$(basename -- "$DIR")" = "$ROOT_NAME" ] || { echo "renovate-cache: the directory must be named $ROOT_NAME (got '$DIR')" >&2; exit 2; }
  PARENT=$(dirname -- "$DIR")
  STATE="$PARENT/restore-state"
}

set_state() { echo "$*" > "$STATE"; output state "$1"; }

cmd_restore() {
  resolve_dir "$1"
  # The mount target must exist and be writable by the container's user (uid 12021, not the
  # runner's): without it docker creates the path root-owned and Renovate cannot write its cache.
  # This is the one failure that fails the step — the same class as the image clock's mkdir.
  rm -rf -- "$DIR" && mkdir -p -- "$DIR" && chmod 0777 "$DIR" \
    || { echo "renovate-cache: cannot prepare $DIR" >&2; exit 1; }
  output restored no

  local mode stat rc=0 bytes when age tmp why entries
  if [ "$MODE" = off ]; then
    set_state off
    notice "restored: no — packageCache=off; Renovate starts with an empty cache and the stored archive is not touched"
    return 0
  fi
  mode=$(store_mode)
  if [ "$mode" = none ]; then
    set_state nocred
    notice "restored: no — no store credential in this job (RENOVATE_CACHE_S3_*); Renovate starts with an empty cache"
    return 0
  fi
  if [ "$MODE" = reset ]; then
    # Deleted NOW, not replaced at the end: a reset run that dies must not leave the suspect
    # archive for the next scheduled run to restore.
    if store_rm; then
      set_state absent
      notice "restored: no — packageCache=reset: the stored archive is deleted; Renovate starts with an empty cache"
    else
      set_state error
      warn "restored: no — packageCache=reset could NOT delete the stored archive (s3://$BUCKET/$KEY): it is still there and the next run will restore it"
    fi
    return 0
  fi
  stat=$(store_stat) || rc=$?
  if [ "$rc" -eq 1 ]; then
    set_state absent
    notice "restored: no — nothing stored yet (s3://$BUCKET/$KEY); Renovate starts with an empty cache"
    return 0
  elif [ "$rc" -ne 0 ]; then
    set_state error
    warn "restored: no — the store could not be read; Renovate starts with an empty cache and this run will not replace the stored archive"
    return 0
  fi
  bytes=${stat%% *}
  when=${stat##* }
  if [ "$bytes" -gt "$MAX_BYTES" ]; then
    set_state invalid
    warn "restored: no — the stored archive is $(mib "$bytes"), over the $(mib "$MAX_BYTES") cap; Renovate starts with an empty cache and this run replaces it"
    return 0
  fi
  tmp="$PARENT/restore.tar.gz"
  if ! store_get "$tmp"; then
    rm -f -- "$tmp"
    set_state error
    warn "restored: no — the download failed; Renovate starts with an empty cache and this run will not replace the stored archive"
    return 0
  fi
  if ! why=$(archive_check "$tmp"); then
    rm -f -- "$tmp"
    set_state invalid
    warn "restored: no — the stored archive is unusable ($why); Renovate starts with an empty cache and this run replaces it"
    return 0
  fi
  entries=$why
  if ! tar -xzf "$tmp" -C "$PARENT" --no-same-owner --no-same-permissions || ! chmod -R a+rwX -- "$DIR"; then
    rm -rf -- "$DIR"
    rm -f -- "$tmp"
    mkdir -p -- "$DIR" && chmod 0777 "$DIR" || { echo "renovate-cache: cannot prepare $DIR" >&2; exit 1; }
    set_state invalid
    warn "restored: no — the archive did not unpack; Renovate starts with an empty cache and this run replaces it"
    return 0
  fi
  rm -f -- "$tmp"
  chmod 0777 "$DIR"
  age=$(awk -v n="$(date -u +%s)" -v w="$when" 'BEGIN { printf "%.1f", (w > 0 ? (n - w) / 3600 : -1) }')
  set_state restored "$bytes"
  output restored yes
  output bytes "$bytes"
  output age_hours "$age"
  notice "restored: yes — $(mib "$bytes"), $entries entries, saved $age h ago"
}

cmd_save() {
  resolve_dir "$1"
  output saved no
  local mode state prev tmp why bytes stat entries
  mode=$(store_mode)
  if [ "$mode" = none ]; then
    log "saved: no — no store credential in this job"
    return 0
  fi
  state=$(cat "$STATE" 2> /dev/null) || state=""
  prev=""
  case "$state" in
    restored\ *) prev=" (restored $(mib "${state#restored }"))" ;;
    absent | invalid) ;;
    off)
      log "saved: no — packageCache=off"
      return 0
      ;;
    *)
      # error, nocred, or no state at all (the restore step did not run to its end): whether a
      # good archive is stored is unknown, so it is not replaced.
      warn "saved: no — the restore step did not read the store (state '${state:-none}'); the stored archive is left as it is"
      return 0
      ;;
  esac
  if [ ! -d "$DIR/content-v2" ] || [ -z "$(find "$DIR/content-v2" -type f -print -quit 2> /dev/null)" ]; then
    warn "saved: no — Renovate left no package cache in $DIR (a run that died early, or its cache directory is no longer /tmp/renovate/cache); the stored archive is left as it is"
    return 0
  fi
  tmp="$PARENT/save.tar.gz"
  # cacache's tmp/ holds half-written files of a killed run; nothing reads them back.
  if ! tar -czf "$tmp" -C "$PARENT" --exclude="$ROOT_NAME/tmp" "$ROOT_NAME"; then
    rm -f -- "$tmp"
    warn "saved: no — tar could not read $DIR; the stored archive is left as it is"
    return 0
  fi
  if ! why=$(archive_check "$tmp"); then
    rm -f -- "$tmp"
    warn "saved: no — the new archive fails its own check ($why); the stored archive is left as it is"
    return 0
  fi
  entries=$why
  bytes=$(stat -c %s "$tmp")
  if [ "$bytes" -gt "$MAX_BYTES" ]; then
    rm -f -- "$tmp"
    warn "saved: no — the new archive is $(mib "$bytes"), over the $(mib "$MAX_BYTES") cap; the stored archive is left as it is (docs/renovate.md §The package cache)"
    return 0
  fi
  if ! store_put "$tmp"; then
    rm -f -- "$tmp"
    warn "saved: no — the upload failed; the stored archive is left as it was"
    return 0
  fi
  rm -f -- "$tmp"
  stat=$(store_stat) || stat=""
  if [ "${stat%% *}" != "$bytes" ]; then
    warn "saved: UNVERIFIED — uploaded $bytes bytes but the store reports '${stat%% *}'"
    return 0
  fi
  output saved yes
  output bytes "$bytes"
  notice "saved: yes — $(mib "$bytes"), $entries entries$prev"
}

# ── self-test ────────────────────────────────────────────────────────────────────────────────
# Drives the two verbs as the workflow does — a child process per step — against the directory
# store, and the S3 branch against a stub `aws` that answers with the lines the real CLI printed on
# Garage (store_stat's comment). Every expected value below is derived from the contract in the
# header, not from a run of the code.
self_test() {
  local T fails=0 self
  self=$(readlink -f -- "${BASH_SOURCE[0]}")
  T=$(mktemp -d -t renovate-cache-test.XXXXXX) || exit 1
  ok() { echo "  ok   $1"; }
  bad() { echo "  FAIL $1"; fails=$((fails + 1)); }
  check() { if eval "$2"; then ok "$1"; else bad "$1"; fi; } # <label> <condition>
  run() { # <case> <verb> → runs the verb, keeps its output and exit status
    local c="$1"
    shift
    RC=0
    # shellcheck disable=SC2034  # RC is read by the conditions check() evals
    env -u GITHUB_ACTIONS -u GITHUB_OUTPUT "${ENVV[@]}" bash "$self" "$@" > "$T/$c.out" 2>&1 || RC=$?
  }
  # A cacache-shaped tree: an index bucket, two content blobs, and a tmp/ leftover.
  fill() {
    mkdir -p "$1/index-v5/aa/bb" "$1/content-v2/sha512/01/23" "$1/content-v2/sha512/45/67" "$1/tmp"
    echo '{"key":"datasource-galaxy-collection-x"}' > "$1/index-v5/aa/bb/cc"
    echo "blob one" > "$1/content-v2/sha512/01/23/blob1"
    echo "blob two" > "$1/content-v2/sha512/45/67/blob2"
    echo "half written" > "$1/tmp/leftover"
  }
  new_case() { # <name> → fresh store + fresh "runner temp"
    S="$T/$1/store"
    W="$T/$1/work"
    D="$W/$ROOT_NAME"
    mkdir -p "$S" "$W"
    ENVV=(RENOVATE_CACHE_STORE_DIR="$S")
  }

  echo "1. first run ever: nothing stored"
  new_case first
  run first-restore restore "$D"
  check "restore exits 0" '[ "$RC" -eq 0 ]'
  check "the mount directory exists, empty, mode 777" '[ -d "$D" ] && [ -z "$(ls -A "$D")" ] && [ "$(stat -c %a "$D")" = 777 ]'
  check "state is absent" '[ "$(cat "$W/restore-state")" = absent ]'
  run first-save-empty save "$D"
  check "save of an empty directory exits 0 and stores nothing" '[ "$RC" -eq 0 ] && [ ! -e "$S/package-cache-v1.tar.gz" ]'
  fill "$D"
  run first-save save "$D"
  check "save of a filled directory exits 0 and stores the object" '[ "$RC" -eq 0 ] && [ -s "$S/package-cache-v1.tar.gz" ]'
  check "the object holds the two blobs and the index, not tmp/" \
    '[ "$(tar -tzf "$S/package-cache-v1.tar.gz" | grep -c -E "/(blob1|blob2|cc)$")" -eq 3 ] && ! tar -tzf "$S/package-cache-v1.tar.gz" | grep -q "/tmp/"'

  echo "2. next run: the round trip"
  mkdir -p "$T/first/work2"
  D2="$T/first/work2/$ROOT_NAME"
  run trip-restore restore "$D2"
  check "restore exits 0 with state restored" '[ "$RC" -eq 0 ] && grep -q "^restored [0-9]" "$T/first/work2/restore-state"'
  rm -rf "$D/tmp"
  check "the restored tree equals the saved one" 'diff -r "$D" "$D2" > /dev/null'
  check "every restored file is writable by another uid" '[ -z "$(find "$D2" ! -perm -o+w -print -quit)" ]'
  echo "blob three" > "$D2/content-v2/sha512/01/23/blob3"
  run trip-save save "$D2"
  check "the second save replaces the object with the grown tree" \
    '[ "$RC" -eq 0 ] && tar -tzf "$S/package-cache-v1.tar.gz" | grep -q "/blob3$"'

  echo "3. the store cannot be read: run without a cache, keep what is stored"
  cp "$S/package-cache-v1.tar.gz" "$T/good.tar.gz"
  for f in stat get; do
    mkdir -p "$T/first/err-$f"
    D3="$T/first/err-$f/$ROOT_NAME"
    ENVV=(RENOVATE_CACHE_STORE_DIR="$S" RENOVATE_CACHE_TEST_FAIL="$f")
    run "err-$f-restore" restore "$D3"
    check "$f fails: restore exits 0, empty directory, state error" \
      '[ "$RC" -eq 0 ] && [ -z "$(ls -A "$D3")" ] && [ "$(cat "$T/first/err-$f/restore-state")" = error ]'
    fill "$D3"
    ENVV=(RENOVATE_CACHE_STORE_DIR="$S")
    run "err-$f-save" save "$D3"
    check "$f fails: save exits 0 and leaves the stored object byte-identical" \
      '[ "$RC" -eq 0 ] && cmp -s "$S/package-cache-v1.tar.gz" "$T/good.tar.gz"'
  done

  echo "4. the stored object is damaged: run without a cache, replace it"
  new_case damaged
  head -c 40 "$T/good.tar.gz" > "$S/package-cache-v1.tar.gz"
  run damaged-restore restore "$D"
  check "truncated: restore exits 0, empty directory, state invalid" \
    '[ "$RC" -eq 0 ] && [ -z "$(ls -A "$D")" ] && [ "$(cat "$W/restore-state")" = invalid ]'
  fill "$D"
  run damaged-save save "$D"
  check "truncated: save replaces it with a readable archive" '[ "$RC" -eq 0 ] && tar -tzf "$S/package-cache-v1.tar.gz" > /dev/null 2>&1'

  echo "5. a hostile archive is refused whole"
  # Each is refused by archive_check, for its own reason (tar's own refusal of a `..` member on
  # extraction is a second line, not the one under test).
  local n why
  for n in outside link dotdot; do
    new_case "hostile-$n"
    mkdir -p "$T/h-$n/$ROOT_NAME/content-v2" "$T/h-$n/elsewhere"
    echo x > "$T/h-$n/$ROOT_NAME/content-v2/blob"
    echo x > "$T/h-$n/elsewhere/planted"
    case "$n" in
      outside) tar -czf "$S/package-cache-v1.tar.gz" -C "$T/h-$n" "$ROOT_NAME" elsewhere ;;
      link)
        ln -s /etc/passwd "$T/h-$n/$ROOT_NAME/content-v2/link"
        tar -czf "$S/package-cache-v1.tar.gz" -C "$T/h-$n" "$ROOT_NAME"
        ;;
      dotdot) tar -czf "$S/package-cache-v1.tar.gz" -C "$T/h-$n" -P "$ROOT_NAME" "$ROOT_NAME/../elsewhere/planted" 2> /dev/null ;;
    esac
    case "$n" in
      outside) why="a member outside" ;;
      link) why="links are refused" ;;
      dotdot) why="a .. component" ;;
    esac
    run "hostile-$n" restore "$D"
    check "$n: restore exits 0, extracts nothing, state invalid, says '$why'" \
      '[ "$RC" -eq 0 ] && [ -z "$(ls -A "$D")" ] && [ ! -e "$W/elsewhere" ] && [ "$(cat "$W/restore-state")" = invalid ] && grep -q -F "$why" "$T/hostile-$n.out"'
  done

  echo "6. the size cap"
  new_case cap
  cp "$T/good.tar.gz" "$S/package-cache-v1.tar.gz"
  ENVV=(RENOVATE_CACHE_STORE_DIR="$S" RENOVATE_CACHE_MAX_BYTES=64) # the object is a few hundred bytes
  run cap-restore restore "$D"
  check "an oversized stored object is not restored (state invalid)" \
    '[ "$RC" -eq 0 ] && [ -z "$(ls -A "$D")" ] && [ "$(cat "$W/restore-state")" = invalid ]'
  fill "$D"
  run cap-save save "$D"
  check "an oversized new archive is not uploaded" '[ "$RC" -eq 0 ] && cmp -s "$S/package-cache-v1.tar.gz" "$T/good.tar.gz"'

  echo "7. a failed upload, and a save with no restore before it"
  new_case putfail
  run putfail-restore restore "$D"
  fill "$D"
  ENVV=(RENOVATE_CACHE_STORE_DIR="$S" RENOVATE_CACHE_TEST_FAIL=put)
  run putfail-save save "$D"
  check "the upload fails: save exits 0, nothing stored" '[ "$RC" -eq 0 ] && [ ! -e "$S/package-cache-v1.tar.gz" ]'
  new_case norestore
  mkdir -p "$D"
  fill "$D"
  run norestore-save save "$D"
  check "no restore state: save exits 0, nothing stored" '[ "$RC" -eq 0 ] && [ ! -e "$S/package-cache-v1.tar.gz" ]'

  echo "8. no credential at all (a fork, or before the secrets are synced)"
  new_case nocred
  ENVV=(RENOVATE_CACHE_S3_ENDPOINT=http://127.0.0.1:9 RENOVATE_CACHE_S3_ACCESS_KEY_ID="")
  run nocred-restore restore "$D"
  check "restore exits 0 with the directory ready and state nocred" \
    '[ "$RC" -eq 0 ] && [ "$(stat -c %a "$D")" = 777 ] && [ "$(cat "$W/restore-state")" = nocred ]'
  fill "$D"
  run nocred-save save "$D"
  check "save exits 0" '[ "$RC" -eq 0 ]'

  echo "9. the S3 branch, against a stub aws (the real CLI's lines)"
  mkdir -p "$T/bin" "$T/s3"
  cat > "$T/bin/aws" << 'STUB'
#!/usr/bin/env bash
# args: --endpoint-url U --cli-connect-timeout N --cli-read-timeout N <s3api head-object …|s3 cp A B …>
[ -n "$AWS_ACCESS_KEY_ID" ] && [ -n "$AWS_SECRET_ACCESS_KEY" ] || { echo "stub: no credentials in env" >&2; exit 253; }
grep -q 'addressing_style = path' "$AWS_CONFIG_FILE" || { echo "stub: not path-style" >&2; exit 253; }
shift 6
obj="$STUB_S3/object"
case "$1 $2" in
  "s3api head-object")
    case "${STUB_MODE:-ok}" in
      denied) echo "aws: [ERROR]: An error occurred (403) when calling the HeadObject operation: Forbidden" >&2; exit 254 ;;
      down) echo "aws: [ERROR]: Could not connect to the endpoint URL" >&2; exit 255 ;;
    esac
    [ -f "$obj" ] || { echo "aws: [ERROR]: An error occurred (404) when calling the HeadObject operation: Not Found" >&2; exit 254; }
    printf '%s\t%s\n' "$(stat -c %s "$obj")" "$(date -u -d "@$(stat -c %Y "$obj")" +%Y-%m-%dT%H:%M:%S+00:00)"
    ;;
  "s3 cp")
    case "$3" in s3://*) cp "$obj" "$4" ;; *) cp "$3" "$obj" ;; esac
    ;;
  "s3 rm") rm -f "$obj" ;;
  *) echo "stub: unexpected call: $*" >&2; exit 2 ;;
esac
STUB
  chmod +x "$T/bin/aws"
  new_case s3
  ENVV=(PATH="$T/bin:$PATH" STUB_S3="$T/s3" RENOVATE_CACHE_S3_ENDPOINT=http://stub:3900
    RENOVATE_CACHE_S3_ACCESS_KEY_ID=GKstub RENOVATE_CACHE_S3_SECRET_ACCESS_KEY=stubsecret)
  run s3-restore-404 restore "$D"
  check "404 on HeadObject is 'absent'" '[ "$RC" -eq 0 ] && [ "$(cat "$W/restore-state")" = absent ]'
  fill "$D"
  run s3-save save "$D"
  check "save uploads and verifies the stored size" '[ "$RC" -eq 0 ] && [ -s "$T/s3/object" ] && grep -q "saved: yes" "$T/s3-save.out"'
  check "the secret is in no output" '! grep -r -q stubsecret "$T"/*.out'
  mkdir -p "$T/s3/work2"
  D2="$T/s3/work2/$ROOT_NAME"
  run s3-restore restore "$D2"
  check "restore downloads and unpacks it" '[ "$RC" -eq 0 ] && [ -f "$D2/content-v2/sha512/01/23/blob1" ] && grep -q "restored: yes" "$T/s3-restore.out"'
  for n in denied down; do
    mkdir -p "$T/s3/$n"
    D3="$T/s3/$n/$ROOT_NAME"
    ENVV=(PATH="$T/bin:$PATH" STUB_S3="$T/s3" STUB_MODE="$n" RENOVATE_CACHE_S3_ENDPOINT=http://stub:3900
      RENOVATE_CACHE_S3_ACCESS_KEY_ID=GKstub RENOVATE_CACHE_S3_SECRET_ACCESS_KEY=stubsecret)
    run "s3-$n" restore "$D3"
    check "HeadObject $n is 'error', never 'absent'" '[ "$RC" -eq 0 ] && [ "$(cat "$T/s3/$n/restore-state")" = error ]'
  done

  echo "10. the packageCache input: reset drops the stored archive, off touches nothing"
  new_case modes
  cp "$T/good.tar.gz" "$S/package-cache-v1.tar.gz"
  ENVV=(RENOVATE_CACHE_STORE_DIR="$S" RENOVATE_CACHE_MODE=off)
  run off-restore restore "$D"
  check "off: restore exits 0 with an empty directory" '[ "$RC" -eq 0 ] && [ -z "$(ls -A "$D")" ] && [ "$(stat -c %a "$D")" = 777 ]'
  fill "$D"
  run off-save save "$D"
  check "off: save exits 0 and the stored object is byte-identical" '[ "$RC" -eq 0 ] && cmp -s "$S/package-cache-v1.tar.gz" "$T/good.tar.gz"'
  ENVV=(RENOVATE_CACHE_STORE_DIR="$S" RENOVATE_CACHE_MODE=reset RENOVATE_CACHE_TEST_FAIL=rm)
  run reset-fail restore "$D"
  check "reset, delete fails: exits 0, says so, state error, object still there" \
    '[ "$RC" -eq 0 ] && grep -q "could NOT delete" "$T/reset-fail.out" && [ "$(cat "$W/restore-state")" = error ] && [ -e "$S/package-cache-v1.tar.gz" ]'
  ENVV=(RENOVATE_CACHE_STORE_DIR="$S" RENOVATE_CACHE_MODE=reset)
  run reset-restore restore "$D"
  check "reset: the stored object is gone BEFORE Renovate runs, the directory is empty" \
    '[ "$RC" -eq 0 ] && [ ! -e "$S/package-cache-v1.tar.gz" ] && [ -z "$(ls -A "$D")" ]'
  echo "fresh blob" > "$T/fresh" && mkdir -p "$D/content-v2/sha512/89/ab" && cp "$T/fresh" "$D/content-v2/sha512/89/ab/fresh"
  run reset-save save "$D"
  check "reset: save stores this run's cache only" \
    '[ "$RC" -eq 0 ] && tar -tzf "$S/package-cache-v1.tar.gz" | grep -q "/fresh$" && ! tar -tzf "$S/package-cache-v1.tar.gz" | grep -q "/blob1$"'
  ENVV=(PATH="$T/bin:$PATH" STUB_S3="$T/s3" RENOVATE_CACHE_MODE=reset RENOVATE_CACHE_S3_ENDPOINT=http://stub:3900
    RENOVATE_CACHE_S3_ACCESS_KEY_ID=GKstub RENOVATE_CACHE_S3_SECRET_ACCESS_KEY=stubsecret)
  mkdir -p "$T/s3/reset"
  run s3-reset restore "$T/s3/reset/$ROOT_NAME"
  check "reset on the S3 branch deletes the object" '[ "$RC" -eq 0 ] && [ ! -e "$T/s3/object" ] && [ "$(cat "$T/s3/reset/restore-state")" = absent ]'

  echo "11. usage"
  ENVV=()
  run usage-name restore "$T/not-the-name"
  check "a directory not named $ROOT_NAME is refused (exit 2)" '[ "$RC" -eq 2 ]'

  if [ "$fails" -ne 0 ]; then
    echo "renovate-cache self-test: $fails FAILED (outputs kept in $T)"
    exit 1
  fi
  rm -rf "$T"
  echo "renovate-cache self-test: all passed"
}

case "${1:-}" in
  restore) cmd_restore "${2:?usage: $0 restore <dir>/$ROOT_NAME}" ;;
  save) cmd_save "${2:?usage: $0 save <dir>/$ROOT_NAME}" ;;
  --self-test) self_test ;;
  *)
    echo "usage: $0 restore|save <dir>/$ROOT_NAME | --self-test" >&2
    exit 2
    ;;
esac
