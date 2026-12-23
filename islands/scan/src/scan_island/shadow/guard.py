"""The write guard (SCAN-SWITCH-SHADOW): a `gh`, a `kubectl` and a `curl` that let a read through to the real tool.

Run as a script by the three wrappers the shadow run writes: `guard.py <config.json> <gh|kubectl|curl> <args…>`.
An allowlist: a call that is not a known read is refused — exit 1, one line on stderr, a `would-write` record, nothing sent.
Standard library only; the file stands alone (it is started by path, not as a module).
"""

from __future__ import annotations

import json
import os
import re
import sys

GH_GROUPS = {"issue", "pr", "run", "label", "repo"}
GH_VERBS = {"list", "view", "diff", "checks"}
GH_API_VALUE_FLAGS = {"-X", "--method", "-f", "--raw-field", "-F", "--field", "-H", "--header", "-q", "--jq", "-t", "--template",
                      "--input", "--cache", "--hostname", "-p", "--preview"}
GH_API_FIELD_FLAGS = {"-f", "--raw-field", "-F", "--field"}
KUBE_VALUE_FLAGS = {"--kubeconfig", "-n", "--namespace", "--context", "--cluster", "--user", "--server", "-s", "--token",
                    "--request-timeout", "-v", "--as", "--as-group", "--cache-dir", "--certificate-authority", "--tls-server-name"}
CURL_DATA = {"-d", "--data", "--data-binary", "--data-raw", "--data-urlencode", "--data-ascii", "--json", "-F", "--form",
             "--form-string", "-T", "--upload-file", "-K", "--config", "-I", "--head"}
CURL_SHORT_VALUE = set("XdFTHomuAebcwxyYzrCEKQ")
CURL_SHORT_REFUSED = set("dFTKI")


def _mutation_text(value: str) -> str:
    """The text of a `-f query=…` value, reading `@file` when the value names one."""
    key, _, rest = value.partition("=")
    if rest.startswith("@"):
        try:
            return key + "=" + open(rest[1:], encoding="utf-8", errors="replace").read()
        except OSError:
            return value + " mutation"  # unreadable: refuse
    return value


def gh_allowed(args: list[str]) -> bool:
    if len(args) >= 2 and args[0] in GH_GROUPS:
        return args[1] in GH_VERBS
    if not args or args[0] != "api":
        return False
    method, fields, positional, texts = "", False, [], []
    rest, i = args[1:], 0
    while i < len(rest):
        a = rest[i]
        flag, val, has_val = a, "", False
        if a.startswith("--") and "=" in a:
            flag, val = a.split("=", 1)
            has_val = True
        elif a not in GH_API_VALUE_FLAGS and not a.startswith("--") and a[:2] in GH_API_VALUE_FLAGS and len(a) > 2:
            flag, val, has_val = a[:2], a[2:], True
        if flag in GH_API_VALUE_FLAGS:
            if not has_val:
                i += 1
                val = rest[i] if i < len(rest) else ""
            if flag in ("-X", "--method"):
                method = val
            elif flag == "--input":
                return False
            elif flag in GH_API_FIELD_FLAGS:
                fields = True
                texts.append(_mutation_text(val))
        elif not a.startswith("-"):
            positional.append(a)
        i += 1
    endpoint = positional[0] if positional else ""
    if endpoint == "graphql":
        return not any("mutation" in t.lower() for t in texts) and method.upper() in ("", "POST", "GET")
    return method.upper() == "GET" or (method == "" and not fields)


def kube_split(args: list[str]) -> tuple[list[str], list[str]]:
    """(the global flags before the verb, the rest from the verb on)."""
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("-"):
            i += 1 if ("=" in a or a not in KUBE_VALUE_FLAGS) else 2
        else:
            break
    return args[:i], args[i:]


def kube_allowed(args: list[str]) -> bool:
    _, rest = kube_split(args)
    return bool(rest) and rest[0] in ("get", "logs")


def curl_allowed(args: list[str]) -> bool:
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("--"):
            flag, eq, val = a.partition("=")
            if flag in CURL_DATA:
                return False
            if flag == "--request":
                if not eq:
                    i += 1
                    val = args[i] if i < len(args) else ""
                if val.upper() != "GET":
                    return False
        elif a.startswith("-") and len(a) > 1:
            j = 1
            while j < len(a):
                c = a[j]
                if c in CURL_SHORT_REFUSED:
                    return False
                if c in CURL_SHORT_VALUE:
                    val = a[j + 1:]
                    if not val:
                        i += 1
                        val = args[i] if i < len(args) else ""
                    if c == "X" and val.upper() != "GET":
                        return False
                    break
                j += 1
        i += 1
    return True


def allowed(tool: str, args: list[str]) -> bool:
    return {"gh": gh_allowed, "kubectl": kube_allowed, "curl": curl_allowed}.get(tool, lambda _a: False)(args)


def describe(tool: str, args: list[str]) -> str:
    return re.sub(r"\s+", " ", " ".join([tool, *args])).strip()


def main(argv: list[str]) -> int:
    config_path, tool, args = argv[0], argv[1], argv[2:]
    with open(config_path, encoding="utf-8") as f:
        cfg = json.load(f)
    who = os.environ.get("SCAN_ISLAND_SHADOW_WHO", "?")
    if not allowed(tool, args):
        with open(cfg["would_write"], "a", encoding="utf-8") as f:
            f.write(f"would-write {who} {describe(tool, args)}\n")
        print(f"shadow guard: refused {describe(tool, args)}", file=sys.stderr)
        return 1
    real = cfg["tools"].get(tool)
    if not real:
        print(f"shadow guard: no {tool} to let a read through to", file=sys.stderr)
        return 127
    env = dict(os.environ)
    env.update(cfg["restore"])
    if tool == "kubectl":
        flags, _ = kube_split(args)
        named = any(f == "--kubeconfig" or f.startswith("--kubeconfig=") for f in flags)
        if cfg.get("kubeconfig") and not named:
            args = ["--kubeconfig", cfg["kubeconfig"], *args]
    os.execve(real, [real, *args], env)
    return 127  # not reached


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
