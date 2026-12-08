#!/usr/bin/env python3
"""Live pages renderer (ADR-171, docs/live-pages.md).

A page template is markdown with `promql live` fenced blocks. Each block's lines are columns,
`name: <PromQL>` (one bare line = a column named `value`); the info string carries attributes:

    ```promql live id=STOR-TIER-COMMITTED by=tier format=percent target="<= 1.0" scope="tier=std"
    committed / allocatable: storage:tier_committed_bytes / storage:tier_allocatable_bytes
    ```

  by      the labels that key a row (comma-separated); the columns are joined on them
  format  bytes | percent | days | number   (how the values print); a comma list gives one per
          column in order, the last repeating ("bytes,number")
  target  "<op> <number>" checked against the FIRST column; omitted = informational
  scope   "label=value" — the target applies only to rows matching it (others show —)
  expect  "empty" — the block passes when its query SUCCEEDS with no series

render() keeps the template text and inserts, after each block, the table Prometheus answered at
ONE evaluation instant. A failed query prints LIVE READ FAILED in place of a table, never a
cached value. The template-note marker block is replaced by the live stamp.

Run: `render.py --once --out DIR` (local files; templates default to pages/ beside this file), or with no
`--once` (the Deployment: loops every --interval seconds, S3 + pushgateway).
Stdlib only, so the container is a plain python image with this file mounted.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import hmac
import json
import os
import posixpath
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BLOCK = re.compile(r"^```promql live(?P<attrs>[^\n]*)\n(?P<body>.*?)^```[ \t]*$", re.M | re.S)
ATTR = re.compile(r'(\w+)=(?:"([^"]*)"|(\S+))')
LINK = re.compile(r"\]\((?!https?:|#|mailto:)([^)\s]+)\)")
NOTE = re.compile(r"<!-- template-note -->.*?<!-- /template-note -->", re.S)
OPS = {"<=": lambda a, b: a <= b, "<": lambda a, b: a < b, ">=": lambda a, b: a >= b,
       ">": lambda a, b: a > b, "==": lambda a, b: a == b}
STALE_AFTER_S = 300


class LiveReadError(Exception):
    pass


def parse_attrs(s: str) -> dict:
    return {m.group(1): (m.group(2) if m.group(2) is not None else m.group(3)) for m in ATTR.finditer(s)}


def parse_columns(body: str) -> list[tuple[str, str]]:
    cols = []
    for line in body.strip().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([^:]+?):\s+(.+)$", line)
        # a PromQL expr may itself hold ':' (recording-rule names) — a column name never holds '('
        if m and "(" not in m.group(1) and not re.match(r"^[a-z_]+:[a-z_:]+$", m.group(1)):
            cols.append((m.group(1).strip(), m.group(2).strip()))
        else:
            cols.append(("value", line))
    return cols


def fmt(v: float, kind: str) -> str:
    if kind == "bytes":
        return f"{v / 2**30:,.1f} GiB"
    if kind == "percent":
        return f"{v * 100:.1f} %"
    if kind == "days":
        return f"{v:.2f} d"
    return f"{v:g}"


def check(value: float, target: str) -> bool:
    m = re.match(r"^\s*(<=|>=|==|<|>)\s*(-?[0-9.]+)\s*$", target)
    if not m:
        raise ValueError(f"bad target {target!r}")
    return OPS[m.group(1)](value, float(m.group(2)))


def render_block(attrs: dict, cols: list[tuple[str, str]], query, at: float) -> str:
    by = [b for b in attrs.get("by", "").split(",") if b]
    kinds = attrs.get("format", "number").split(",")
    target, expect = attrs.get("target"), attrs.get("expect")
    scope = attrs.get("scope")
    rows: dict[tuple, dict] = {}
    try:
        for name, expr in cols:
            for labels, value in query(expr, at):
                key = tuple(labels.get(b, "") for b in by) if by else tuple(sorted(labels.items()))
                rows.setdefault(key, {"_labels": labels})[name] = value
    except LiveReadError as e:
        return f"> ⚠ **LIVE READ FAILED** — {e}. No value is shown; never a cached one.\n"
    except Exception as e:  # noqa: BLE001 — a malformed answer or block fails THIS block, never the page
        return f"> ⚠ **LIVE READ FAILED** — {type(e).__name__}: {e}. No value is shown; never a cached one.\n"
    if expect == "empty":
        if not rows:
            return "✅ **No series** — the query succeeded and matched nothing (the requirement holds).\n"
    elif not rows:
        return "> ⚠ **NO SERIES** — the query succeeded and returned nothing: the metric is absent, which is a finding, not a pass.\n"
    keycols = by or ["series"]
    names = [n for n, _ in cols]
    head = keycols + names + (["target", ""] if target or expect else [])
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for key in sorted(rows):
        r = rows[key]
        cells = list(key) if by else [", ".join(f"{k}={v}" for k, v in key if k != "__name__")]
        cells += [fmt(r[n], kinds[min(i, len(kinds) - 1)]) if n in r else "—" for i, n in enumerate(names)]
        if expect == "empty":
            cells += ["no series", "❌"]
        elif target:
            in_scope = True
            if scope:
                sk, _, sv = scope.partition("=")
                in_scope = r["_labels"].get(sk) == sv
            first = r.get(names[0])
            if in_scope and first is not None:
                try:
                    cells += [target, "✅" if check(first, target) else "❌"]
                except ValueError as e:
                    return f"> ⚠ **LIVE READ FAILED** — {e}. No value is shown; never a cached one.\n"
            else:
                cells += ["—", ""]
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"


def relink(md: str, template_path: str, live_dir: str = "live") -> str:
    """Template links are relative to the template's directory; the rendered page lives in live/."""
    tdir = posixpath.dirname(template_path)

    def fix(m: re.Match) -> str:
        target, _, frag = m.group(1).partition("#")
        rel = posixpath.relpath(posixpath.normpath(posixpath.join(tdir, target)), live_dir)
        return "](" + rel + ("#" + frag if frag else "") + ")"
    return LINK.sub(fix, md)


def render(template: str, query, at: float, source: str, template_path: str) -> tuple[str, int]:
    """Returns (markdown, failed_block_count). `query(expr, at)` → [(labels, value)] or raises LiveReadError."""
    template = relink(template, template_path)
    stamp = dt.datetime.fromtimestamp(at, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    failed = 0

    def block(m: re.Match) -> str:
        nonlocal failed
        try:
            table = render_block(parse_attrs(m.group("attrs")), parse_columns(m.group("body")), query, at)
        except Exception as e:  # noqa: BLE001 — anything wrong in one block fails THAT block, never the page
            table = f"> ⚠ **LIVE READ FAILED** — {type(e).__name__}: {e}. No value is shown; never a cached one.\n"
        if "LIVE READ FAILED" in table or "**NO SERIES**" in table:
            failed += 1
        return m.group(0) + "\n\n" + table

    body = BLOCK.sub(block, template)
    header = (f"> **LIVE** — rendered **{stamp}** from {source}; every query below was evaluated at that one "
              f"instant. Older than {STALE_AFTER_S // 60} minutes = stale (the renderer stopped; "
              f"`LivePagesStale` fires). Template, the only copy to edit: `{template_path}` "
              f"([ADR-171](../docs/adr.md), [docs/live-pages.md](../docs/live-pages.md)).")
    if NOTE.search(body):
        body = NOTE.sub(header, body, count=1)
    else:
        body = header + "\n\n" + body
    return body, failed


# ── Prometheus ──────────────────────────────────────────────────────────────────────────────
def prom_query(base: str):
    def query(expr: str, at: float):
        url = f"{base}/api/v1/query?" + urllib.parse.urlencode({"query": expr, "time": f"{at:.3f}"})
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                doc = json.load(r)
        except urllib.error.HTTPError as e:  # a 400 carries Prometheus's parse error in its body
            try:
                detail = json.load(e).get("error", "")
            except (ValueError, OSError):
                detail = ""
            raise LiveReadError(f"Prometheus HTTP {e.code}: {detail or e.reason}") from e
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise LiveReadError(f"Prometheus unreachable or bad answer ({e})") from e
        if doc.get("status") != "success":
            raise LiveReadError(f"query failed: {doc.get('error', doc)}")
        data = doc["data"]
        if data["resultType"] == "scalar":
            return [({}, float(data["result"][1]))]
        return [(s["metric"], float(s["value"][1])) for s in data["result"]]
    return query


# ── S3 (SigV4, path-style — Garage) ─────────────────────────────────────────────────────────
def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def s3_request(method: str, endpoint: str, bucket: str, key: str, akid: str, secret: str,
               region: str, body: bytes = b"", content_type: str = "") -> bytes:
    u = urllib.parse.urlparse(endpoint)
    path = "/" + bucket + "/" + urllib.parse.quote(key)
    now = dt.datetime.now(dt.timezone.utc)
    amz, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    phash = hashlib.sha256(body).hexdigest()
    headers = {"host": u.netloc, "x-amz-content-sha256": phash, "x-amz-date": amz}
    if content_type:
        headers["content-type"] = content_type
    signed = ";".join(sorted(headers))
    canon = "\n".join([method, path, "", "".join(f"{k}:{headers[k]}\n" for k in sorted(headers)), signed, phash])
    scope = f"{day}/{region}/s3/aws4_request"
    sts = "\n".join(["AWS4-HMAC-SHA256", amz, scope, hashlib.sha256(canon.encode()).hexdigest()])
    k = _sign(_sign(_sign(_sign(("AWS4" + secret).encode(), day), region), "s3"), "aws4_request")
    sig = hmac.new(k, sts.encode(), hashlib.sha256).hexdigest()
    headers["authorization"] = f"AWS4-HMAC-SHA256 Credential={akid}/{scope}, SignedHeaders={signed}, Signature={sig}"
    req = urllib.request.Request(f"{u.scheme}://{u.netloc}{path}", data=body if method == "PUT" else None,
                                 method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def s3_put_verified(cfg: dict, key: str, body: bytes, content_type: str) -> None:
    """PUT, then read the object back and compare — a bucket over quota must fail LOUD (oracle-fleet#318)."""
    s3_request("PUT", cfg["endpoint"], cfg["bucket"], key, cfg["akid"], cfg["secret"], cfg["region"], body, content_type)
    got = s3_request("GET", cfg["endpoint"], cfg["bucket"], key, cfg["akid"], cfg["secret"], cfg["region"])
    if hashlib.sha256(got).digest() != hashlib.sha256(body).digest():
        raise RuntimeError(f"read-back of {key} differs from what was written")


def push_metrics(gw: str, page: str, ok: bool, failed: int, at: float) -> None:
    """ok = written AND read back AND no block failed: a stamped page without numbers is not a success."""
    lines = ["# TYPE live_pages_render_failed_blocks gauge", f"live_pages_render_failed_blocks {failed}",
             "# TYPE live_pages_write_ok gauge", f"live_pages_write_ok {1 if ok else 0}"]
    if ok:
        lines += ["# TYPE live_pages_last_success_timestamp_seconds gauge",
                  f"live_pages_last_success_timestamp_seconds {at:.0f}"]
    req = urllib.request.Request(f"{gw}/metrics/job/live_pages/page/{page}",
                                 data=("\n".join(lines) + "\n").encode(), method="POST")
    try:
        urllib.request.urlopen(req, timeout=5).read()
    except (urllib.error.URLError, OSError) as e:
        print(f"live-pages: pushgateway unreachable ({e}) — LivePagesStale will read this as stale", file=sys.stderr)


def pages(src: str) -> list[str]:
    return sorted(f for f in os.listdir(src) if f.endswith(".md"))


def run_once(args, query, write) -> bool:
    at = time.time()
    all_ok = True
    for name in pages(args.pages):
        with open(os.path.join(args.pages, name), encoding="utf-8") as f:
            tpl = f.read()
        md, failed = render(tpl, query, at, args.source, f"{args.template_root}/{name}")
        try:
            write(name, md.encode())
            ok = failed == 0
            if failed:
                print(f"live-pages: {name}: {failed} block(s) failed or returned no series — written, NOT counted as a success", file=sys.stderr)
                all_ok = False
        except Exception as e:  # noqa: BLE001 — any write failure is a stale page; say so and go on
            print(f"live-pages: write of {name} failed: {e}", file=sys.stderr)
            ok = all_ok = False
        if args.pushgateway:
            push_metrics(args.pushgateway, name.removesuffix(".md"), ok, failed, at)
    try:
        write("index.txt", ("\n".join(pages(args.pages)) + "\n").encode())
    except Exception as e:  # noqa: BLE001
        print(f"live-pages: index write failed: {e}", file=sys.stderr)
        all_ok = False
    return all_ok


def default_pages() -> str:
    """The pod mounts templates at /pages; a checkout reads them from pages/ beside this file."""
    if os.environ.get("LIVE_PAGES_DIR"):
        return os.environ["LIVE_PAGES_DIR"]
    return "/pages" if os.path.isdir("/pages") else os.path.join(os.path.dirname(os.path.abspath(__file__)), "pages")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pages", default=None, help="template dir (default: /pages in the pod, else pages/ beside this file)")
    ap.add_argument("--template-root", default="argocd/resources/live-pages/pages")
    ap.add_argument("--prometheus", default=os.environ.get("PROMETHEUS", "http://kube-prometheus-stack-prometheus.monitoring.svc:9090"))
    ap.add_argument("--source", default="the in-cluster Prometheus")
    ap.add_argument("--pushgateway", default=os.environ.get("PUSHGATEWAY", ""))
    ap.add_argument("--out", help="write rendered pages into this directory instead of S3")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--interval", type=int, default=60)
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    args.pages = args.pages or default_pages()
    query = prom_query(args.prometheus)
    if args.out:
        os.makedirs(args.out, exist_ok=True)

        def write(name, body):
            with open(os.path.join(args.out, name), "wb") as f:
                f.write(body)
    else:
        cfg = {"endpoint": os.environ["S3_ENDPOINT"], "bucket": os.environ["S3_BUCKET"],
               "akid": os.environ["S3_ACCESS_KEY_ID"], "secret": os.environ["S3_SECRET_ACCESS_KEY"],
               "region": os.environ.get("S3_REGION", "garage")}

        def write(name, body):
            s3_put_verified(cfg, name, body, "text/markdown; charset=utf-8" if name.endswith(".md") else "text/plain")
    if args.once:
        return 0 if run_once(args, query, write) else 1
    while True:
        started = time.time()
        run_once(args, query, write)
        time.sleep(max(1, args.interval - (time.time() - started)))


if __name__ == "__main__":
    sys.exit(main())
