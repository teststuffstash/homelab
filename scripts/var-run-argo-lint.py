#!/usr/bin/env python3
"""var-run-argo-lint — every Argo pod-producing manifest keeps argoexec's copy off the node disk.

    python3 scripts/var-run-argo-lint.py               (scan the repo; exit 1 + file: spec on a miss)
    python3 scripts/var-run-argo-lint.py --self-test   (the detector against its own negative cases)
    python3 scripts/var-run-argo-lint.py FILE…         (scan just these files)

THE CLASS (homelab#4204, FU-328). Argo's `init` container copies the ~167 MB argoexec binary into
the `var-run-argo` emptyDir at every Workflow pod start, and that emptyDir sits on the node disk
unless the workflow declares a volume of that name. A Memory emptyDir named `var-run-argo` in the
workflow-level `podSpecPatch` (or in `spec.volumes`) replaces it: covered pods write ~0 MB to the
node disk, uncovered ones ~168 MB each (docs/storage-ledger.md §2026-12-14). #4204's first fix
covered five templates and left the rest. This lint makes "covered" a property of the repo.

THE RULE. Every workflow spec — a WorkflowTemplate / ClusterWorkflowTemplate / Workflow `spec`, a
CronWorkflow `spec.workflowSpec`, a Sensor trigger's inline Workflow — that carries its own
`templates:` declares `{name: var-run-argo, emptyDir: {medium: Memory}}` in its `podSpecPatch` or
in its `volumes`. A spec that uses `workflowTemplateRef` and has no `templates:` inherits the
referenced template's patch and is not checked. Manifests embedded as text (the AgentStack
Composition's go-template) are checked per `---` document: a document naming an Argo workflow kind
needs as many Memory `var-run-argo` lines as it has `templates:` keys.

SCOPE: every tracked *.yaml / *.yml that names an Argo workflow kind, except scripts/fixtures/**
(inputs to other guards' tests — data, not deployed manifests).
"""
import json
import os
import re
import subprocess
import sys
import tempfile

# Files whose coverage lands in their own change. A miss there is listed, never fatal; an entry
# whose file is now covered is STALE and fails — delete it in the change that covers the file.
# Shrink-only: a NEW file never goes here.
PENDING = {
    "agents/coordinator/sentinel-argo.yaml":
        "pin-only-lint guarded (ADR-100) — covered by #4547 (operator lane), which deletes this entry",
    "agents/coordinator/reflexes-argo.yaml":
        "pin-only-lint guarded (ADR-100) — covered by #4547 (operator lane), which deletes this entry",
}

KIND_RE = re.compile(r"^\s*kind:\s*(Workflow|WorkflowTemplate|ClusterWorkflowTemplate|CronWorkflow|Sensor)\s*$", re.M)
WF_KIND_RE = re.compile(r"^\s*kind:\s*(Workflow|WorkflowTemplate|ClusterWorkflowTemplate|CronWorkflow)\s*$", re.M)
TEXT_LINE_RE = re.compile(r"name:\s*var-run-argo\s*,\s*emptyDir:\s*\{[^}]*medium:\s*Memory")
TEMPLATES_RE = re.compile(r"^\s*templates:\s*$", re.M)
DOC_SPLIT_RE = re.compile(r"^\s*---\s*$", re.M)


def yaml_docs(path):
    out = subprocess.run(["yq", "-o=json", "-I=0", ".", path], capture_output=True, text=True)
    if out.returncode != 0:
        raise ValueError(f"yq could not parse {path}: {out.stderr.strip()}")
    return [json.loads(l) for l in out.stdout.splitlines() if l.strip() and l.strip() != "null"]


def yaml_text(text):
    out = subprocess.run(["yq", "-o=json", "-I=0", "."], input=text, capture_output=True, text=True)
    if out.returncode != 0:
        raise ValueError(f"podSpecPatch is not YAML: {out.stderr.strip()}")
    return [json.loads(l) for l in out.stdout.splitlines() if l.strip() and l.strip() != "null"]


def memory_vra(volumes):
    return any(isinstance(v, dict) and v.get("name") == "var-run-argo"
               and isinstance(v.get("emptyDir"), dict) and v["emptyDir"].get("medium") == "Memory"
               for v in (volumes or []))


def covered(spec):
    if memory_vra(spec.get("volumes")):
        return True
    psp = spec.get("podSpecPatch")
    if isinstance(psp, str) and psp.strip():
        return any(isinstance(d, dict) and memory_vra(d.get("volumes")) for d in yaml_text(psp))
    return False


def walk(node, where, misses, texts):
    if isinstance(node, dict):
        if isinstance(node.get("templates"), list) and node["templates"]:
            if not covered(node):
                misses.append(where)
        for k, v in node.items():
            walk(v, f"{where}.{k}", misses, texts)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk(v, f"{where}[{i}]", misses, texts)
    elif isinstance(node, str) and "\n" in node and WF_KIND_RE.search(node):
        texts.append((where, node))


def check_text(where, text, misses):
    for i, doc in enumerate(DOC_SPLIT_RE.split(text)):
        m = WF_KIND_RE.search(doc)
        if not m:
            continue
        need = len(TEMPLATES_RE.findall(doc))
        have = len(TEXT_LINE_RE.findall(doc))
        if have < need:
            name = re.search(r"^\s*name:\s*(\S+)", doc[m.end():], re.M)
            misses.append(f"{where}<doc {i}: {m.group(1)}/{name.group(1) if name else '?'}> "
                          f"({need} templates: key(s), {have} Memory var-run-argo line(s))")


def check_file(path):
    misses, texts = [], []
    for d in yaml_docs(path):
        if not isinstance(d, dict):
            continue
        walk(d, f"{d.get('kind')}/{(d.get('metadata') or {}).get('name')}", misses, texts)
    for where, text in texts:
        check_text(where, text, misses)
    return misses


def tracked():
    out = subprocess.run(["git", "ls-files", "*.yaml", "*.yml"], capture_output=True, text=True, check=True)
    for f in out.stdout.splitlines():
        if f.startswith("scripts/fixtures/") or not os.path.isfile(f):
            continue
        with open(f, encoding="utf-8", errors="replace") as fh:
            if KIND_RE.search(fh.read()):
                yield f


def scan(files, pending):
    rc, n = 0, 0
    for f in files:
        n += 1
        misses = check_file(f)
        if f in pending:
            if misses:
                print(f"pending: {f} — {len(misses)} uncovered spec(s), {pending[f]}")
            else:
                print(f"STALE pending entry: {f} is covered now — delete it from PENDING")
                rc = 1
            continue
        for m in misses:
            print(f"{f}: {m} — no Memory `var-run-argo` volume in podSpecPatch/volumes (homelab#4204)")
            rc = 1
    return rc, n


COVERED_LINE = "- { name: var-run-argo, emptyDir: { medium: Memory, sizeLimit: 512Mi } }"
CASES = [
    # (name, manifest, want_misses)
    ("template with the patch", f"""apiVersion: argoproj.io/v1alpha1
kind: WorkflowTemplate
metadata: {{name: ok}}
spec:
  podSpecPatch: |
    volumes:
      {COVERED_LINE}
  templates:
    - {{name: main, container: {{image: x}}}}
""", 0),
    ("template without the volume", """apiVersion: argoproj.io/v1alpha1
kind: WorkflowTemplate
metadata: {name: bare}
spec:
  templates:
    - {name: main, container: {image: x}}
""", 1),
    ("patch without the volume", """apiVersion: argoproj.io/v1alpha1
kind: WorkflowTemplate
metadata: {name: spread-only}
spec:
  podSpecPatch: |
    topologySpreadConstraints: []
  templates:
    - {name: main, container: {image: x}}
""", 1),
    ("disk-backed var-run-argo", """apiVersion: argoproj.io/v1alpha1
kind: WorkflowTemplate
metadata: {name: disk}
spec:
  volumes:
    - {name: var-run-argo, emptyDir: {}}
  templates:
    - {name: main, container: {image: x}}
""", 1),
    ("cron workflowSpec in spec.volumes", f"""apiVersion: argoproj.io/v1alpha1
kind: CronWorkflow
metadata: {{name: cron}}
spec:
  workflowSpec:
    volumes:
      {COVERED_LINE}
    templates:
      - {{name: main, container: {{image: x}}}}
""", 0),
    ("sensor inline workflow without, ref trigger skipped", """apiVersion: argoproj.io/v1alpha1
kind: Sensor
metadata: {name: s}
spec:
  triggers:
    - template:
        argoWorkflow:
          source:
            resource:
              kind: Workflow
              spec: {workflowTemplateRef: {name: ok}}
    - template:
        argoWorkflow:
          source:
            resource:
              kind: Workflow
              spec:
                templates:
                  - {name: main, container: {image: x}}
""", 1),
    ("embedded go-template document without", """apiVersion: apiextensions.crossplane.io/v1
kind: Composition
metadata: {name: c}
spec:
  pipeline:
    - input:
        inline:
          template: |
            apiVersion: v1
            kind: ConfigMap
            ---
            apiVersion: argoproj.io/v1alpha1
            kind: CronWorkflow
            metadata:
              name: probe-{{ $stack }}
            spec:
              workflowSpec:
                templates:
                  - name: main
""", 1),
]


def self_test():
    rc = 0
    with tempfile.TemporaryDirectory() as d:
        for name, text, want in CASES:
            p = os.path.join(d, "m.yaml")
            with open(p, "w") as fh:
                fh.write(text)
            got = len(check_file(p))
            ok = got == want
            print(f"{'✓' if ok else '✗'} {name}: {got} miss(es), want {want}")
            rc |= 0 if ok else 1
        # pending: a listed file that is covered is STALE (red); a listed miss is not fatal.
        p = os.path.join(d, "m.yaml")
        with open(p, "w") as fh:
            fh.write(CASES[0][1])
        src, _ = scan([p], {p: "test"})
        print(f"{'✓' if src == 1 else '✗'} a covered file left in PENDING is STALE (rc {src}, want 1)")
        rc |= 0 if src == 1 else 1
        with open(p, "w") as fh:
            fh.write(CASES[1][1])
        src, _ = scan([p], {p: "test"})
        print(f"{'✓' if src == 0 else '✗'} an uncovered PENDING file is listed, not fatal (rc {src}, want 0)")
        rc |= 0 if src == 0 else 1
    return rc


def main(argv):
    if argv[:1] == ["--self-test"]:
        return self_test()
    files = argv or list(tracked())
    rc, n = scan(files, PENDING)
    if rc == 0:
        print(f"var-run-argo-lint: OK — {n} Argo manifest file(s), every workflow spec keeps var-run-argo on tmpfs")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
