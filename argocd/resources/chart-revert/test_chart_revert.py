#!/usr/bin/env python3
"""chart-revert unit tests — the predicate, the payload parsing, the ledger decision, and the
whole handle_alert walk against a FAKE runner (no gh, no git, no network).

  devbox run chart-revert-self-test
  (= python3 -m unittest discover -s argocd/resources/chart-revert -p 'test_*.py')

The #2254 fixture below is the REAL squash-commit patch of the argo-workflows 1.1.1 → 2.0.8 bump
(gh api repos/teststuffstash/homelab/commits/4bb522d3): the pin comment was rewritten too, which is
exactly what the predicate must allow and what a `uses:`-shaped grammar would have refused."""

import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chart_revert as cr  # noqa: E402

TARGET_FILE = "argocd/platform/argo-workflows.yaml"
SHA = "4bb522d3aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
PATCH_2254 = (
    "@@ -18,11 +18,13 @@ spec:\n   source:\n     repoURL: https://argoproj.github.io/argo-helm\n"
    "     chart: argo-workflows\n"
    "-    # app v4.0.8 (the last 1.0.x chart; 2.0.x = app v4.1). v4.0.8 carries the two upstream fixes the\n"
    "-    # 2026-09-20 apiserver-restart storm and the 2026-08-31 lock-plane wedge asked for: configmap\n"
    "-    targetRevision: 1.1.1\n"
    "+    # app v4.1.4 (chart 2.0.8). v4.1.x carries the two upstream fixes the 2026-09-20\n"
    "+    # apiserver-restart storm and the 2026-08-31 lock-plane wedge asked for: configmap watchers\n"
    "+    # ahead of v4.1.0-rc1, so v4.1.4 carries them directly — retained, not reverted.\n"
    "+    targetRevision: 2.0.8\n"
    "     helm:\n       valuesObject:\n         crds:"
)
COMMIT_2254 = [{"filename": TARGET_FILE, "status": "modified", "patch": PATCH_2254}]
NOW = datetime(2026, 10, 5, 18, 0, tzinfo=timezone.utc)


def alert(name="ArgoControllerSilent", status="firing", **labels):
    labels.setdefault("alertname", name)
    return {"status": status, "labels": labels, "annotations": {}, "startsAt": "2026-10-05T17:40:00Z"}


def pr(number=2254, merged="2026-10-05T17:30:00Z", head="renovate/argo-workflows-2.x", files=(TARGET_FILE,), oid=SHA):
    return {"number": number, "title": f"chore(deps): update helm release argo-workflows to v2 (#{number})",
            "headRefName": head, "mergedAt": merged, "mergeCommit": {"oid": oid},
            "files": [{"path": f} for f in files], "state": "MERGED"}


class SelectAlerts(unittest.TestCase):
    def test_firing_target_only(self):
        payload = {"alerts": [alert(), alert(status="resolved"), alert(name="Watchdog"), "junk"]}
        self.assertEqual(len(cr.select_alerts(payload)), 1)

    def test_malformed(self):
        for bad in ([], {"alerts": "x"}, {"nope": 1}, None):
            with self.assertRaises(ValueError):
                cr.select_alerts(bad)


class DrillTarget(unittest.TestCase):
    def test_real_alert(self):
        self.assertIsNone(cr.drill_target(alert()))

    def test_drill_label_and_annotation(self):
        self.assertEqual(cr.drill_target(alert(drill="true", drill_pr="2301")), 2301)
        a = alert(drill="True")
        a["annotations"]["drill_pr"] = " 42 "
        self.assertEqual(cr.drill_target(a), 42)

    def test_drill_without_pr_is_an_error(self):
        with self.assertRaises(cr.RunError):
            cr.drill_target(alert(drill="true"))
        with self.assertRaises(cr.RunError):
            cr.drill_target(alert(drill="true", drill_pr="zero"))


class PickCandidate(unittest.TestCase):
    CUTOFF = "2026-10-05T16:00:00Z"

    def test_newest_touching_file_wins(self):
        prs = [pr(1, "2026-10-05T16:30:00Z"), pr(2, "2026-10-05T17:00:00Z"), pr(3, "2026-10-05T17:30:00Z", files=("tofu/x.tf",))]
        self.assertEqual(cr.pick_candidate(prs, TARGET_FILE, self.CUTOFF)["number"], 2)

    def test_window_and_revert_heads_excluded(self):
        prs = [pr(1, "2026-10-05T15:59:59Z"), pr(2, head="revert-chart-deadbeef"), pr(3, oid="")]
        self.assertIsNone(cr.pick_candidate(prs, TARGET_FILE, self.CUTOFF))

    def test_tolerates_junk(self):
        self.assertIsNone(cr.pick_candidate(["x", None, {}], TARGET_FILE, self.CUTOFF))


class ClassifyCommit(unittest.TestCase):
    def test_2254_is_pin_only_despite_comment_rewrite(self):
        self.assertEqual(cr.classify_commit(COMMIT_2254, TARGET_FILE), ("pin_only", "1.1.1", "2.0.8"))

    def test_values_edit_is_not_pin_only(self):
        patch = PATCH_2254.replace("     helm:", "-    singleNamespace: false\n+    singleNamespace: true\n     helm:")
        with self.assertRaises(cr.Outcome) as cm:
            cr.classify_commit([{"filename": TARGET_FILE, "patch": patch}], TARGET_FILE)
        self.assertEqual(cm.exception.outcome, "not_pin_only")

    def test_second_file_is_not_pin_only(self):
        files = COMMIT_2254 + [{"filename": "docs/adr.md", "patch": "@@ -1 +1 @@\n-a\n+b"}]
        with self.assertRaises(cr.Outcome) as cm:
            cr.classify_commit(files, TARGET_FILE)
        self.assertEqual(cm.exception.outcome, "not_pin_only")

    def test_wrong_single_file_is_not_pin_only(self):
        with self.assertRaises(cr.Outcome):
            cr.classify_commit([{"filename": "argocd/platform/loki.yaml", "patch": PATCH_2254}], TARGET_FILE)

    def test_comment_only_or_blank_line(self):
        comment_only = "@@ -1,2 +1,2 @@\n-    # old\n+    # new\n     targetRevision: 2.0.8"
        with self.assertRaises(cr.Outcome) as cm:
            cr.classify_commit([{"filename": TARGET_FILE, "patch": comment_only}], TARGET_FILE)
        self.assertEqual(cm.exception.outcome, "not_pin_only")
        blank = PATCH_2254.replace("+    targetRevision: 2.0.8", "+\n+    targetRevision: 2.0.8")
        with self.assertRaises(cr.Outcome):
            cr.classify_commit([{"filename": TARGET_FILE, "patch": blank}], TARGET_FILE)

    def test_two_pins_or_same_version(self):
        two = PATCH_2254.replace("+    targetRevision: 2.0.8", "+    targetRevision: 2.0.8\n+    targetRevision: 2.0.9")
        with self.assertRaises(cr.Outcome):
            cr.classify_commit([{"filename": TARGET_FILE, "patch": two}], TARGET_FILE)
        same = PATCH_2254.replace("-    targetRevision: 1.1.1", "-    targetRevision: 2.0.8 # x")
        with self.assertRaises(cr.Outcome):
            cr.classify_commit([{"filename": TARGET_FILE, "patch": same}], TARGET_FILE)

    def test_missing_patch_fails_closed(self):
        with self.assertRaises(cr.RunError):
            cr.classify_commit([{"filename": TARGET_FILE}], TARGET_FILE)
        with self.assertRaises(cr.RunError):
            cr.classify_commit([], TARGET_FILE)


class Shapes(unittest.TestCase):
    def test_branch_and_title(self):
        self.assertEqual(cr.revert_branch(SHA), "revert-chart-4bb522d3")
        self.assertEqual(cr.pr_title("argo-workflows", "2.0.8", "1.1.1", "ArgoControllerSilent"),
                         "revert: argo-workflows chart 2.0.8 → 1.1.1 (ArgoControllerSilent)")

    def test_body_last_line_is_the_memory_line(self):
        body = cr.pr_body("argo-workflows", "2.0.8", "1.1.1", "ArgoControllerSilent", "2026-10-05T17:40:00Z", 2254, "t", 120, False)
        self.assertEqual(body.splitlines()[-1], "reverted-charts: argo-workflows@2.0.8")
        self.assertIn("startsAt 2026-10-05T17:40:00Z", body)
        self.assertIn("DRILL", cr.pr_body("c", "2", "1", "ArgoControllerSilent", "t", 1, "t", 120, True))

    def test_pin_in_file(self):
        self.assertEqual(cr.pin_in_file("spec:\n  source:\n    targetRevision: 2.0.8 # c\n"), "2.0.8")
        with self.assertRaises(cr.RunError):
            cr.pin_in_file("no pin here")

    def test_metrics_render_every_outcome(self):
        text = cr.render_metrics({"reverted": 1}, {}, 0)
        for o in cr.OUTCOMES:
            self.assertIn(f'chart_revert_alerts_total{{outcome="{o}"}}', text)
        self.assertIn('chart_revert_alerts_total{outcome="reverted"} 1', text)
        self.assertIn("chart_revert_last_run_timestamp_seconds 0", text)
        self.assertIn('chart_revert_webhooks_total{result="queued"} 0', text)


class FakeRunner:
    """Scripted gh/git: `script` maps a command prefix (joined words) to (rc, stdout, stderr)."""

    def __init__(self, script, token="tok", master_pin="2.0.8"):
        self.script, self.token, self.master_pin, self.calls = script, token, master_pin, []

    def run(self, cmd, cwd=None, env=None, timeout=600):
        self.calls.append(cmd)
        joined = " ".join(cmd)
        for prefix, result in self.script.items():
            if joined.startswith(prefix):
                return result
        return 0, "", ""

    def read_token(self):
        if not self.token:
            raise cr.RunError("no token")
        return self.token

    def read_file(self, path):
        return f"    targetRevision: {self.master_pin}\n"

    def fresh_dir(self, path):
        pass


def ok_json(obj):
    import json
    return 0, json.dumps(obj), ""


HAPPY = {
    "gh pr list": ok_json([pr(), pr(2260, "2026-10-05T17:50:00Z", files=("docs/x.md",))]),
    "git -c http.extraHeader=Authorization: Basic": (2, "", ""),  # ls-remote: branch absent
    "gh api repos/teststuffstash/homelab/commits/" + SHA: ok_json({"files": COMMIT_2254}),
    "gh pr create": (0, "https://github.com/teststuffstash/homelab/pull/2300\n", ""),
}


class HandleAlert(unittest.TestCase):
    def test_reverted(self):
        r = FakeRunner(dict(HAPPY))
        outcome, reason = cr.handle_alert(alert(), r, now=NOW, workdir="/tmp/x")
        self.assertEqual(outcome, "reverted", reason)
        joined = [" ".join(c) for c in r.calls]
        self.assertTrue(any(c.startswith("git clone -c http.extraHeader=Authorization: Basic") for c in joined))
        self.assertIn("git checkout -b revert-chart-4bb522d3", joined)
        self.assertIn(f"git revert --no-edit {SHA}", joined)
        self.assertIn("git push origin revert-chart-4bb522d3", joined)
        self.assertTrue(any(c.startswith("gh pr edit 2300 --repo teststuffstash/homelab --add-label automerge --add-label dependencies") for c in joined))
        self.assertIn("gh pr merge --auto --squash 2300 --repo teststuffstash/homelab", joined)
        self.assertFalse(any("--force" in c for c in joined))
        create = next(c for c in r.calls if c[:3] == ["gh", "pr", "create"])
        self.assertEqual(create[create.index("--body") + 1].splitlines()[-1], "reverted-charts: argo-workflows@2.0.8")
        self.assertNotIn("tok", " ".join(create))  # the token never lands in the PR

    def test_already_by_branch(self):
        s = dict(HAPPY)
        s["git -c http.extraHeader=Authorization: Basic"] = (0, f"{SHA}\trefs/heads/revert-chart-4bb522d3\n", "")
        r = FakeRunner(s)
        self.assertEqual(cr.handle_alert(alert(), r, now=NOW, workdir="/tmp/x")[0], "already")
        self.assertFalse(any(c[:2] == ["git", "clone"] for c in r.calls))

    def test_already_by_master_pin(self):
        r = FakeRunner(dict(HAPPY), master_pin="1.1.1")
        outcome, _ = cr.handle_alert(alert(), r, now=NOW, workdir="/tmp/x")
        self.assertEqual(outcome, "already")
        self.assertFalse(any(c[:2] == ["git", "push"] for c in r.calls))

    def test_no_candidate_outside_window(self):
        s = dict(HAPPY)
        s["gh pr list"] = ok_json([pr(merged="2026-10-05T15:00:00Z")])
        self.assertEqual(cr.handle_alert(alert(), FakeRunner(s), now=NOW, workdir="/tmp/x")[0], "no_candidate")

    def test_not_pin_only_never_clones(self):
        s = dict(HAPPY)
        s["gh api repos/teststuffstash/homelab/commits/" + SHA] = ok_json({"files": COMMIT_2254 + [{"filename": "README.md", "patch": "@@ -1 +1 @@\n-a\n+b"}]})
        r = FakeRunner(s)
        self.assertEqual(cr.handle_alert(alert(), r, now=NOW, workdir="/tmp/x")[0], "not_pin_only")
        self.assertFalse(any(c[:2] == ["git", "clone"] for c in r.calls))

    def test_conflict_aborts_and_pushes_nothing(self):
        s = dict(HAPPY)
        s[f"git revert --no-edit {SHA}"] = (1, "", "CONFLICT (content)")
        r = FakeRunner(s)
        self.assertEqual(cr.handle_alert(alert(), r, now=NOW, workdir="/tmp/x")[0], "conflict")
        self.assertIn(["git", "revert", "--abort"], r.calls)
        self.assertFalse(any(c[:2] == ["git", "push"] for c in r.calls))

    def test_unreadable_gh_is_error(self):
        s = dict(HAPPY)
        s["gh pr list"] = (1, "", "HTTP 502")
        self.assertEqual(cr.handle_alert(alert(), FakeRunner(s), now=NOW, workdir="/tmp/x")[0], "error")
        s["gh pr list"] = (0, "not json", "")
        self.assertEqual(cr.handle_alert(alert(), FakeRunner(s), now=NOW, workdir="/tmp/x")[0], "error")

    def test_no_token_is_error(self):
        r = FakeRunner(dict(HAPPY), token="")
        self.assertEqual(cr.handle_alert(alert(), r, now=NOW, workdir="/tmp/x")[0], "error")
        self.assertEqual(r.calls, [])

    def test_drill_targets_named_pr_outside_window(self):
        s = dict(HAPPY)
        old = pr(2254, merged="2026-10-01T00:00:00Z")
        s["gh pr view 2254"] = ok_json(old)
        r = FakeRunner(s)
        outcome, reason = cr.handle_alert(alert(drill="true", drill_pr="2254"), r, now=NOW, workdir="/tmp/x")
        self.assertEqual(outcome, "reverted", reason)
        self.assertFalse(any(c[:3] == ["gh", "pr", "list"] for c in r.calls))

    def test_drill_unmerged_or_wrong_file_is_not_reverted(self):
        s = dict(HAPPY)
        s["gh pr view 7"] = ok_json({**pr(7), "state": "OPEN"})
        self.assertEqual(cr.handle_alert(alert(drill="true", drill_pr="7"), FakeRunner(s), now=NOW, workdir="/tmp/x")[0], "error")
        s["gh pr view 8"] = ok_json(pr(8, files=("tofu/x.tf",)))
        self.assertEqual(cr.handle_alert(alert(drill="true", drill_pr="8"), FakeRunner(s), now=NOW, workdir="/tmp/x")[0], "no_candidate")

    def test_unknown_alertname(self):
        self.assertEqual(cr.handle_alert(alert(name="Other"), FakeRunner({}), now=NOW)[0], "no_candidate")


# ── the image target (homelab#1988's base-image post-merge half, Part 7) ─────────────────────
# The fixture is the REAL squash commit of #3040, the 2026-10-30 coordinator deploy-pin
# (gh api repos/teststuffstash/homelab/commits/df99ff4a): four files, one tag moved everywhere —
# re-laid onto the agent-images Component (FU-328): the pin pair moved from agents/images.env +
# agents/coordinator/kustomization.yaml `newTag:` to argocd/components/agent-images/{images.env,
# kustomization.yaml}, the latter one flow-style `- { name: <image>, newTag: <tag> }` line per image.
# Expected values come from that diff and the predicate's contract (chart_revert.classify_image_commit
# docstring): old = the removed tag, new = the added tag, memory line = `reverted-coordinator: <new>`.
IMG = cr.TARGETS["AgentLoopWorkflowsFailing"]
KUST = "argocd/components/agent-images/kustomization.yaml"
ENVF = "argocd/components/agent-images/images.env"
ISHA = "df99ff4a58ae1e0e31ff9b7cada5be41554de570"
T_OLD, T_NEW = "2026.10.28-g950b7f0b8201", "2026.10.30-g4944d7039514"
REF = "registry.teststuff.net/agent-coordinator"
BASE_REF = "registry.teststuff.net/agent-base"


def _img_patch(line_fmt):
    return f"@@ -1,3 +1,3 @@\n context\n-{line_fmt.format(T_OLD)}\n+{line_fmt.format(T_NEW)}\n context"


COMMIT_3040 = [
    {"filename": KUST, "status": "modified", "patch": _img_patch("  - {{ name: " + REF + ", newTag: {} }}")},
    {"filename": ENVF, "status": "modified", "patch": "@@ -17,7 +17,7 @@\n # agent-base — worker/fixer pods (agent-runtime's deploy-pin).\n AGENT_BASE_IMAGE=registry.teststuff.net/agent-base:2026.10.28-g2a1ab2455a9c.122\n # agent-coordinator — coordinator/reviewer/reflex pods (agent-coordinator's deploy-pin).\n" + f"-AGENT_COORDINATOR_IMAGE={REF}:{T_OLD}\n+AGENT_COORDINATOR_IMAGE={REF}:{T_NEW}\n # dind sidecar"},
    {"filename": "argocd/resources/agentstack/composition.yaml", "status": "modified",
     "patch": "\n".join([_img_patch("                      image: " + REF + ":{}")] * 4)},
    {"filename": "argocd/resources/registry-cache/gc-mirrors.yaml", "status": "modified", "patch": _img_patch("              image: " + REF + ":{}")},
]


def alert_img(**labels):
    return alert(name="AgentLoopWorkflowsFailing", exported_namespace="agent-coordinator", **labels)


def pr_img(number=3040, merged="2026-10-30T18:37:21Z", head="deploy/agent-coordinator", files=(KUST, ENVF), oid=ISHA):
    return pr(number, merged, head, files, oid) | {"title": f"deploy: agent-coordinator {T_NEW} (#{number})"}


class ImageSelect(unittest.TestCase):
    # The pre-fix guard: TARGETS held ArgoControllerSilent only, so this alert was `ignored` and
    # the coordinator image had no revert actor at all — this assertion reds on that receiver.
    def test_loop_failing_alert_is_a_target(self):
        self.assertEqual(len(cr.select_alerts({"alerts": [alert_img(), alert(name="ArgoWorkflowsFailing")]})), 1)


class ImageClassify(unittest.TestCase):
    def test_3040_is_pin_only(self):
        self.assertEqual(cr.classify_image_commit(COMMIT_3040, IMG), ("pin_only", T_OLD, T_NEW))

    def test_pin_file_required(self):
        with self.assertRaises(cr.Outcome) as cm:
            cr.classify_image_commit(COMMIT_3040[1:], IMG)
        self.assertEqual(cm.exception.outcome, "not_pin_only")

    def test_smuggled_line_is_not_pin_only(self):
        bad = [dict(COMMIT_3040[0]), *COMMIT_3040[1:]]
        bad[0]["patch"] += "\n+  - island-intake-argo.yaml"
        with self.assertRaises(cr.Outcome) as cm:
            cr.classify_image_commit(bad, IMG)
        self.assertEqual(cm.exception.outcome, "not_pin_only")

    def test_other_image_or_other_newtag_is_not_pin_only(self):
        # agent-base moving in the same commit is ANOTHER consumer's pin — outside this revert
        base = COMMIT_3040 + [{"filename": ENVF, "patch": "@@ -1 +1 @@\n-AGENT_BASE_IMAGE=registry.teststuff.net/agent-base:a\n+AGENT_BASE_IMAGE=registry.teststuff.net/agent-base:b"}]
        with self.assertRaises(cr.Outcome):
            cr.classify_image_commit(base, IMG)
        # a newTag in ANOTHER kustomization (agent-gateway's) is not this image's pin
        gw = COMMIT_3040 + [{"filename": "argocd/resources/agent-gateway/kustomization.yaml", "patch": _img_patch("    newTag: {}")}]
        with self.assertRaises(cr.Outcome):
            cr.classify_image_commit(gw, IMG)

    def test_two_tags_or_unchanged(self):
        split = [dict(f) for f in COMMIT_3040]
        split[3]["patch"] = split[3]["patch"].replace(T_NEW, "2026.10.31-gdeadbeef0000")
        with self.assertRaises(cr.Outcome):
            cr.classify_image_commit(split, IMG)
        same = [{"filename": KUST, "patch": f"@@ -1 +1 @@\n-  - {{ name: {REF}, newTag: {T_NEW} }}\n+  - {{ name: {REF}, newTag: {T_NEW} }}"}]
        with self.assertRaises(cr.Outcome):
            cr.classify_image_commit(same, IMG)

    def test_missing_patch_fails_closed(self):
        with self.assertRaises(cr.RunError):
            cr.classify_image_commit([{"filename": KUST}], IMG)
        with self.assertRaises(cr.RunError):
            cr.classify_image_commit([], IMG)


class ImageShapes(unittest.TestCase):
    def test_branch_title_body(self):
        self.assertEqual(cr.revert_branch(ISHA, "image"), "revert-coord-df99ff4a")
        self.assertEqual(cr.image_pr_title("agent-coordinator", T_NEW, T_OLD, "AgentLoopWorkflowsFailing"),
                         f"revert: agent-coordinator image {T_NEW} → {T_OLD} (AgentLoopWorkflowsFailing)")
        body = cr.image_pr_body("agent-coordinator", T_NEW, T_OLD, "AgentLoopWorkflowsFailing", "t0", 3040, "t", 120, False)
        self.assertEqual(body.splitlines()[-1], f"reverted-coordinator: {T_NEW}")
        self.assertIn(f"{T_NEW} → {T_OLD}", body)

    def test_image_tag_in_file(self):
        both = f"images:\n  # c\n  - {{ name: {REF}, newTag: {T_NEW} }}\n  # b\n  - {{ name: {BASE_REF}, newTag: 2026.12.7-gb }}\n"
        self.assertEqual(cr.image_tag_in_file(both, REF), T_NEW)
        self.assertEqual(cr.image_tag_in_file(both, BASE_REF), "2026.12.7-gb")
        with self.assertRaises(cr.RunError):
            cr.image_tag_in_file("images: []\n", REF)
        # the pre-FU-328 block shape is not the Component's pin line — fail closed, never misread
        with self.assertRaises(cr.RunError):
            cr.image_tag_in_file(f"images:\n  - name: {REF}\n    newTag: {T_NEW}\n", REF)


class ImageRunner(FakeRunner):
    def read_file(self, path):
        return (f"images:\n  # agent-coordinator\n  - {{ name: {REF}, newTag: {self.master_pin} }}\n"
                f"  # agent-base\n  - {{ name: {BASE_REF}, newTag: 2026.12.7-g8adf6c117731.145 }}\n")


def wf(name, phase, started, finished=None):
    return {"metadata": {"name": name}, "status": {"phase": phase, "startedAt": started, "finishedAt": finished}}


def argo_list(*items):
    """The Argo server's list answer under the receiver's `fields=` filter (shape read live
    2026-12-21: `metadata` always present, `items` null when the namespace has none)."""
    return ok_json({"metadata": {"resourceVersion": "1"}, "items": list(items) or None})


ARGO = "curl -sSf"
IMG_HAPPY = {
    "gh pr list": ok_json([pr_img(), pr(3041, "2026-10-30T19:00:00Z", files=("docs/x.md",))]),
    # Failures that ran the NEW tag: both started after #3040 merged (18:37:21Z) and the second after
    # the agent-base pin in test_agent_base_pin… (19:10Z); both finished inside the alert's 1 h
    # range ending NOW_IMG (19:40Z) → counted.
    ARGO: argo_list(wf("switchboard-a", "Failed", "2026-10-30T18:50:00Z", "2026-10-30T19:00:00Z"),
                    wf("update-pr-branch-cron-b", "Error", "2026-10-30T19:15:00Z", "2026-10-30T19:25:00Z")),
    "git -c http.extraHeader=Authorization: Basic": (2, "", ""),
    "gh api repos/teststuffstash/homelab/commits/" + ISHA: ok_json({"files": COMMIT_3040}),
    "gh pr create": (0, "https://github.com/teststuffstash/homelab/pull/3060\n", ""),
}
NOW_IMG = datetime(2026, 10, 30, 19, 40, tzinfo=timezone.utc)


class ImageHandleAlert(unittest.TestCase):
    def test_reverted_to_previous_tag(self):
        r = ImageRunner(dict(IMG_HAPPY), master_pin=T_NEW)
        outcome, reason = cr.handle_alert(alert_img(), r, now=NOW_IMG, workdir="/tmp/x")
        self.assertEqual(outcome, "reverted", reason)
        joined = [" ".join(c) for c in r.calls]
        self.assertIn("git checkout -b revert-coord-df99ff4a", joined)
        self.assertIn(f"git revert --no-edit {ISHA}", joined)
        self.assertIn("git push origin revert-coord-df99ff4a", joined)
        self.assertIn("gh pr merge --auto --squash 3060 --repo teststuffstash/homelab", joined)
        create = next(c for c in r.calls if c[:3] == ["gh", "pr", "create"])
        self.assertEqual(create[create.index("--title") + 1], f"revert: agent-coordinator image {T_NEW} → {T_OLD} (AgentLoopWorkflowsFailing)")
        self.assertEqual(create[create.index("--body") + 1].splitlines()[-1], f"reverted-coordinator: {T_NEW}")

    def test_already_when_master_moved_on(self):
        r = ImageRunner(dict(IMG_HAPPY), master_pin=T_OLD)
        self.assertEqual(cr.handle_alert(alert_img(), r, now=NOW_IMG, workdir="/tmp/x")[0], "already")
        self.assertFalse(any(c[:2] == ["git", "push"] for c in r.calls))

    def test_no_pin_in_window_is_no_candidate(self):
        # the 2026-10-17 17:31Z episode (the only firing in retention): no coordinator pin merged
        # in the 120 m before it — the newest was #2592 at 2026-10-15T18:49Z → not a rollback case.
        s = dict(IMG_HAPPY)
        s["gh pr list"] = ok_json([pr_img(2592, "2026-10-15T18:49:26Z")])
        r = ImageRunner(s, master_pin=T_NEW)
        now = datetime(2026, 10, 17, 17, 31, tzinfo=timezone.utc)
        self.assertEqual(cr.handle_alert(alert_img(), r, now=now, workdir="/tmp/x")[0], "no_candidate")
        self.assertFalse(any(c[:2] == ["git", "clone"] for c in r.calls))
        self.assertFalse(any(c[0] == "curl" for c in r.calls))  # no pin in the window → no Argo read

    def test_non_pin_merge_to_the_pin_file_stays_human(self):
        # #3004 (island intake) edited the kustomization's resources: list — not a pin
        s = dict(IMG_HAPPY)
        s["gh api repos/teststuffstash/homelab/commits/" + ISHA] = ok_json({"files": [{"filename": KUST, "patch": "@@ -1 +1,2 @@\n   - island-intake-argo.yaml\n+  - x.yaml"}]})
        self.assertEqual(cr.handle_alert(alert_img(), ImageRunner(s, master_pin=T_NEW), now=NOW_IMG, workdir="/tmp/x")[0], "not_pin_only")

    def test_agent_base_pin_in_the_shared_file_is_passed_over(self):
        # FU-328: the Component's file carries BOTH pins, so a newer agent-base deploy-pin touches
        # it too. It names no coordinator tag → not this target's candidate; the older coordinator
        # pin in the window is still found and reverted (pre-fix: the base pin was picked and the
        # alert ended not_pin_only, leaving a broken coordinator pin in place).
        bsha = "b" * 40
        base_commit = [
            {"filename": KUST, "patch": "@@ -1,3 +1,3 @@\n # agent-base\n-  - { name: " + BASE_REF + ", newTag: 2026.12.7-ga }\n+  - { name: " + BASE_REF + ", newTag: 2026.12.8-gb }"},
            {"filename": ENVF, "patch": f"@@ -1 +1 @@\n-AGENT_BASE_IMAGE={BASE_REF}:2026.12.7-ga\n+AGENT_BASE_IMAGE={BASE_REF}:2026.12.8-gb"},
        ]
        s = dict(IMG_HAPPY)
        s["gh pr list"] = ok_json([pr_img(), pr_img(3050, "2026-10-30T19:10:00Z", head="deploy/agent-base", oid=bsha)])
        s["gh api repos/teststuffstash/homelab/commits/" + bsha] = ok_json({"files": base_commit})
        r = ImageRunner(s, master_pin=T_NEW)
        outcome, reason = cr.handle_alert(alert_img(), r, now=NOW_IMG, workdir="/tmp/x")
        self.assertEqual(outcome, "reverted", reason)
        self.assertIn(f"git revert --no-edit {ISHA}", [" ".join(c) for c in r.calls])
        # … and with ONLY the base pin in the window there is no coordinator candidate at all
        s["gh pr list"] = ok_json([pr_img(3050, "2026-10-30T19:10:00Z", head="deploy/agent-base", oid=bsha)])
        r = ImageRunner(s, master_pin=T_NEW)
        self.assertEqual(cr.handle_alert(alert_img(), r, now=NOW_IMG, workdir="/tmp/x")[0], "no_candidate")
        self.assertFalse(any(c[:2] == ["git", "clone"] for c in r.calls))

    def test_old_layout_newtag_line_is_not_a_pin(self):
        # the pre-FU-328 `newTag:` block line no longer counts as the coordinator pin
        old = [{"filename": KUST, "patch": _img_patch("    newTag: {}")}, *COMMIT_3040[1:]]
        with self.assertRaises(cr.Outcome) as cm:
            cr.classify_image_commit(old, IMG)
        self.assertEqual(cm.exception.outcome, "not_pin_only")


# ── the onset legs (operator ruling 2026-12-21; Part 7 §Onset) ───────────────────────────────
# Two REAL false positives. Expected outcomes come from the ruling, not from running the code:
# (1) a pin is a candidate only if a counted Failed/Error workflow in the alert's namespace STARTED
# after its merge; (2) a pin whose removed and added tags share the `-g<hex>` source is no candidate.
# Each real case fails BOTH legs; the leg-alone cases below swap one input to show each leg alone
# refuses, and the positive case flips both to show the predicate still reverts.
def coord_commit(old, new):
    """A coordinator deploy-pin squash commit in #4742/#4553's real file set (gh api
    repos/teststuffstash/homelab/commits/{f38bdfb0,d5b27497}: the Component's pin line, images.env,
    composition.yaml ×4, gc-mirrors.yaml) with `old` → `new`."""
    def hunk(fmt):
        return f"@@ -1,3 +1,3 @@\n context\n-{fmt.format(old)}\n+{fmt.format(new)}\n context"
    return [
        {"filename": KUST, "patch": hunk("  - {{ name: " + REF + ", newTag: {} }}")},
        {"filename": ENVF, "patch": hunk("AGENT_COORDINATOR_IMAGE=" + REF + ":{}")},
        {"filename": "argocd/resources/agentstack/composition.yaml",
         "patch": "\n".join([hunk("                      image: " + REF + ":{}")] * 4)},
        {"filename": "argocd/resources/registry-cache/gc-mirrors.yaml", "patch": hunk("              image: " + REF + ":{}")},
    ]


# #4744 (2026-12-21) reverted #4742. #4742 merged 10:50:13Z, tags 2026.12.17 → 2026.12.21, both
# built from g32a74e77f0b7; the alert fired 10:51:02Z. Its counted failures, from the Argo server's
# list read 2026-12-21: switchboard-9khqr 09:58:34Z→10:09:01Z, automerge-stamp-cron-1797849000
# 10:30:03Z→10:40:12Z, and one more that ended 10:41Z (gone by the read; its start is set to the
# latest it can be, 10:41:00Z — still before the merge). A Running workflow started after the merge
# is not a counted failure.
SHA_4742 = "f38bdfb0b7e7817a87d8ccdace0f3c4a93992b0a"
TAGS_4742 = ("2026.12.17-g32a74e77f0b7", "2026.12.21-g32a74e77f0b7")
FAILS_4744 = [wf("switchboard-9khqr", "Failed", "2026-12-21T09:58:34Z", "2026-12-21T10:09:01Z"),
              wf("automerge-stamp-cron-1797849000", "Failed", "2026-12-21T10:30:03Z", "2026-12-21T10:40:12Z"),
              wf("third-1041", "Error", "2026-12-21T10:41:00Z", "2026-12-21T10:41:30Z"),
              wf("update-pr-edge-run", "Running", "2026-12-21T10:51:00Z")]
NOW_4744 = datetime(2026, 12, 21, 10, 51, 30, tzinfo=timezone.utc)

# #4558 (2026-12-14) reverted #4553. #4553 merged 21:11:16Z, tags 2026.12.10 → 2026.12.14, both from
# gbefda72bb36c; the alert fired 21:21:02Z. Counted failures finished 21:01–21:10Z: the cron runs'
# start is their schedule (1797282000 = 21:00:00Z, the controller starts within seconds), the edge
# run's start is set to 20:54Z (any start ≤ its 21:04Z finish is before the merge).
SHA_4553 = "d5b27497c6e978ec98220c44766b50e6b86590e3"
TAGS_4553 = ("2026.12.10-gbefda72bb36c", "2026.12.14-gbefda72bb36c")
FAILS_4558 = [wf("specs-review-1797282000", "Failed", "2026-12-14T21:00:00Z", "2026-12-14T21:01:00Z"),
              wf("automerge-stamp-edge-fpc7p", "Failed", "2026-12-14T20:54:00Z", "2026-12-14T21:04:00Z"),
              wf("retro-activity-collect-1797282000", "Failed", "2026-12-14T21:00:03Z", "2026-12-14T21:10:00Z"),
              wf("ledger-reflex-1797282000", "Error", "2026-12-14T21:00:00Z", "2026-12-14T21:10:00Z")]
NOW_4558 = datetime(2026, 12, 14, 21, 21, 30, tzinfo=timezone.utc)


def onset_script(number, merged, sha, tags, fails):
    return {
        "gh pr list": ok_json([pr_img(number, merged, oid=sha)]),
        "git -c http.extraHeader=Authorization: Basic": (2, "", ""),
        "gh api repos/teststuffstash/homelab/commits/" + sha: ok_json({"files": coord_commit(*tags)}),
        ARGO: argo_list(*fails),
        "gh pr create": (0, "https://github.com/teststuffstash/homelab/pull/4999\n", ""),
    }


class OnsetUnits(unittest.TestCase):
    def test_tag_source_is_pin_only_lints(self):
        # scripts/pin-only-lint.sh coord_source: the last -g<7+ hex>, else the tag itself
        self.assertEqual(cr.tag_source("2026.12.21-g32a74e77f0b7"), "g32a74e77f0b7")
        self.assertEqual(cr.tag_source("2026.12.7-g8adf6c117731.145"), "g8adf6c117731")
        self.assertEqual(cr.tag_source("2026.9.25"), "2026.9.25")

    def test_same_source_rebuild(self):
        self.assertTrue(cr.same_source_rebuild(coord_commit(*TAGS_4742), IMG))
        self.assertTrue(cr.same_source_rebuild(coord_commit(*TAGS_4553), IMG))
        self.assertFalse(cr.same_source_rebuild(COMMIT_3040, IMG))  # g950b7f0b8201 → g4944d7039514
        self.assertFalse(cr.same_source_rebuild([{"filename": KUST, "patch": "@@ -1 +1 @@\n-a\n+b"}], IMG))

    def test_counted_failure_starts(self):
        # range = the rule's [1h] ending now: switchboard-9khqr (10:09) and the two later ones count;
        # Running is not a failure; one that ended 09:50 is outside the range; Succeeded never counts.
        wfs = FAILS_4744 + [wf("old", "Failed", "2026-12-21T09:40:00Z", "2026-12-21T09:50:00Z"),
                            wf("ok", "Succeeded", "2026-12-21T10:51:00Z", "2026-12-21T10:51:20Z"), "junk"]
        self.assertEqual(sorted(cr.counted_failure_starts(wfs, NOW_4744)),
                         ["2026-12-21T09:58:34Z", "2026-12-21T10:30:03Z", "2026-12-21T10:41:00Z"])

    def test_argo_read_fails_closed(self):
        ns = "agent-coordinator"
        self.assertEqual(cr.argo_workflows(FakeRunner({ARGO: argo_list()}), ns), [])
        for bad in [(7, "", "connection refused"), (0, "not json", ""), (0, '{"items": []}', "")]:
            with self.assertRaises(cr.RunError):
                cr.argo_workflows(FakeRunner({ARGO: bad}), ns)
        for bad_ns in (None, "", "a/b", "../x"):
            with self.assertRaises(cr.RunError):
                cr.argo_workflows(FakeRunner({ARGO: argo_list()}), bad_ns)
        r = FakeRunner({ARGO: argo_list()})
        cr.argo_workflows(r, ns, "http://argo:2746")
        self.assertTrue(r.calls[0][-1].startswith("http://argo:2746/api/v1/workflows/agent-coordinator?fields="))


class OnsetHandleAlert(unittest.TestCase):
    def run_case(self, script, master_pin, now):
        r = ImageRunner(script, master_pin=master_pin)
        return cr.handle_alert(alert_img(), r, now=now, workdir="/tmp/x"), r

    def test_4744_is_no_longer_reverted(self):
        (outcome, reason), r = self.run_case(onset_script(4742, "2026-12-21T10:50:13Z", SHA_4742, TAGS_4742, FAILS_4744),
                                             TAGS_4742[1], NOW_4744)
        self.assertEqual(outcome, "no_candidate", reason)
        self.assertFalse(any(c[:2] == ["git", "clone"] for c in r.calls))
        self.assertFalse(any(c[:3] == ["gh", "pr", "create"] for c in r.calls))

    def test_4558_is_no_longer_reverted(self):
        (outcome, reason), r = self.run_case(onset_script(4553, "2026-12-14T21:11:16Z", SHA_4553, TAGS_4553, FAILS_4558),
                                             TAGS_4553[1], NOW_4558)
        self.assertEqual(outcome, "no_candidate", reason)
        self.assertFalse(any(c[:2] == ["git", "clone"] for c in r.calls))

    def test_onset_leg_alone(self):
        # #4744's timestamps, tags from DIFFERENT sources: every counted failure still started
        # before the merge → no candidate (leg 1 refuses on its own)
        tags = ("2026.12.17-gaaaaaaaaaaaa", "2026.12.21-g32a74e77f0b7")
        (outcome, reason), _ = self.run_case(onset_script(4742, "2026-12-21T10:50:13Z", SHA_4742, tags, FAILS_4744),
                                             tags[1], NOW_4744)
        self.assertEqual(outcome, "no_candidate", reason)

    def test_source_leg_alone(self):
        # #4742's same-source tags, plus a counted failure that STARTED after the merge (10:50:30Z →
        # 10:51:10Z): leg 1 passes, the same-source rebuild still refuses (leg 2 on its own)
        fails = FAILS_4744 + [wf("switchboard-late", "Failed", "2026-12-21T10:50:30Z", "2026-12-21T10:51:10Z")]
        (outcome, reason), _ = self.run_case(onset_script(4742, "2026-12-21T10:50:13Z", SHA_4742, TAGS_4742, fails),
                                             TAGS_4742[1], NOW_4744)
        self.assertEqual(outcome, "no_candidate", reason)

    def test_pin_before_new_image_failures_from_a_new_source_still_reverts(self):
        # The positive case: same clock as #4744, a pin from a NEW source, and a counted failure that
        # started after the merge (it ran the new image) → reverted to the removed tag.
        tags = ("2026.12.17-gaaaaaaaaaaaa", "2026.12.21-g32a74e77f0b7")
        fails = FAILS_4744 + [wf("switchboard-late", "Failed", "2026-12-21T10:50:30Z", "2026-12-21T10:51:10Z")]
        (outcome, reason), r = self.run_case(onset_script(4742, "2026-12-21T10:50:13Z", SHA_4742, tags, fails),
                                             tags[1], NOW_4744)
        self.assertEqual(outcome, "reverted", reason)
        joined = [" ".join(c) for c in r.calls]
        self.assertIn(f"git revert --no-edit {SHA_4742}", joined)
        create = next(c for c in r.calls if c[:3] == ["gh", "pr", "create"])
        self.assertEqual(create[create.index("--title") + 1],
                         f"revert: agent-coordinator image {tags[1]} → {tags[0]} (AgentLoopWorkflowsFailing)")
        self.assertEqual(sum(c[0] == "curl" for c in r.calls), 1)  # one Argo read per alert

    def test_unreadable_argo_or_no_namespace_is_error(self):
        s = onset_script(4742, "2026-12-21T10:50:13Z", SHA_4742, TAGS_4742, FAILS_4744)
        s[ARGO] = (7, "", "Failed to connect")
        (outcome, _), r = self.run_case(s, TAGS_4742[1], NOW_4744)
        self.assertEqual(outcome, "error")
        self.assertFalse(any(c[:2] == ["git", "clone"] for c in r.calls))
        r = ImageRunner(onset_script(4742, "2026-12-21T10:50:13Z", SHA_4742, TAGS_4742, FAILS_4744), master_pin=TAGS_4742[1])
        a = alert(name="AgentLoopWorkflowsFailing")  # no exported_namespace label
        self.assertEqual(cr.handle_alert(a, r, now=NOW_4744, workdir="/tmp/x")[0], "error")


if __name__ == "__main__":
    unittest.main()
