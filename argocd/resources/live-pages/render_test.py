#!/usr/bin/env python3
"""Tests for render.py (ADR-171). Stdlib unittest: `python3 argocd/resources/live-pages/render_test.py`.

The fake Prometheus answers by exact expression, so each case states the world it renders against.
The storage-page case renders the REAL template (pages/storage.md) over the 2026-12-05 shape —
hg5d's headroom at caps −19.1 GiB — and asserts the page marks it ❌: the finding #4034's body missed.
"""
import json
import os
import re
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render  # noqa: E402

AT = 1796500000.0  # 2026-12-05T19:46:40Z
GIB = 2**30


def fake(world):
    def query(expr, at):
        assert at == AT, "every block must be evaluated at the one render instant"
        ans = world[expr]
        if isinstance(ans, Exception):
            raise ans
        return ans
    return query


class Blocks(unittest.TestCase):
    def tpl(self, info, body):
        return f"# T\n\n<!-- template-note -->\nnote\n<!-- /template-note -->\n\n```promql live {info}\n{body}\n```\n"

    def test_columns_join_on_by_and_stamp_replaces_note(self):
        md, failed = render.render(
            self.tpl("by=tier format=bytes", "a: q_a\nb: q_b"),
            fake({"q_a": [({"tier": "std"}, 2 * GIB), ({"tier": "bulk"}, 1 * GIB)],
                  "q_b": [({"tier": "std"}, 3 * GIB)]}),
            AT, "test-prom", "argocd/resources/live-pages/pages/t.md")
        self.assertEqual(failed, 0)
        self.assertIn("rendered **2026-12-05T19:46:40Z** from test-prom", md)
        self.assertNotIn("template-note", md)
        self.assertIn("| tier | a | b |", md)
        self.assertIn("| bulk | 1.0 GiB | — |", md)
        self.assertIn("| std | 2.0 GiB | 3.0 GiB |", md)

    def test_target_applies_in_scope_only(self):
        md, _ = render.render(
            self.tpl('by=tier format=percent target="<= 1.0" scope="tier=std"', "c: q"),
            fake({"q": [({"tier": "std"}, 0.84), ({"tier": "bulk"}, 1.09)]}), AT, "p", "pages/t.md")
        self.assertIn("| std | 84.0 % | <= 1.0 | ✅ |", md)
        self.assertIn("| bulk | 109.0 % | — |  |", md)
        md, _ = render.render(
            self.tpl('by=tier format=percent target="<= 1.0" scope="tier=std"', "c: q"),
            fake({"q": [({"tier": "std"}, 1.02)]}), AT, "p", "pages/t.md")
        self.assertIn("| std | 102.0 % | <= 1.0 | ❌ |", md)

    def test_expect_empty(self):
        md, _ = render.render(self.tpl("by=volume expect=empty", "n: q"), fake({"q": []}), AT, "p", "pages/t.md")
        self.assertIn("✅ **No series**", md)
        md, _ = render.render(self.tpl("by=volume expect=empty", "n: q"),
                              fake({"q": [({"volume": "colo"}, 1)]}), AT, "p", "pages/t.md")
        self.assertIn("| colo | 1 | no series | ❌ |", md)

    def test_failed_read_is_loud_and_counted(self):
        md, failed = render.render(self.tpl("by=tier", "a: q"),
                                   fake({"q": render.LiveReadError("Prometheus unreachable")}), AT, "p", "pages/t.md")
        self.assertEqual(failed, 1)
        self.assertIn("**LIVE READ FAILED** — Prometheus unreachable", md)
        self.assertNotIn("| tier |", md)

    def test_success_with_no_series_is_a_finding_and_counts_as_failed(self):
        md, failed = render.render(self.tpl('by=tier target=">= 0"', "a: q"), fake({"q": []}), AT, "p", "pages/t.md")
        self.assertEqual(failed, 1, "a block with no series withholds the page's success")
        self.assertIn("**NO SERIES**", md)
        self.assertNotIn("✅", md)

    def test_a_malformed_answer_fails_its_block_not_the_page(self):
        md, failed = render.render(
            self.tpl("by=tier", "a: q") + "\n```promql live by=tier\nb: q2\n```\n",
            fake({"q": [({"tier": "std"}, "not-a-number-but-a-str")], "q2": [({"tier": "std"}, 1.0)]}),
            AT, "p", "pages/t.md")
        self.assertEqual(failed, 1)
        self.assertIn("**LIVE READ FAILED** — ValueError", md)
        self.assertIn("| std | 1 |", md)

    def test_format_list_is_per_column_last_repeating(self):
        md, _ = render.render(self.tpl("by=d format=bytes,number", "cap: q_a\nhours: q_b\nmore: q_c"),
                              fake({"q_a": [({"d": "x"}, 2 * GIB)], "q_b": [({"d": "x"}, 6333.0)],
                                    "q_c": [({"d": "x"}, 7.0)]}), AT, "p", "pages/t.md")
        self.assertIn("| x | 2.0 GiB | 6333 | 7 |", md)

    def test_bare_expression_with_recording_rule_colons_is_one_column(self):
        self.assertEqual(render.parse_columns("storage:tier_committed_bytes / storage:tier_allocatable_bytes"),
                         [("value", "storage:tier_committed_bytes / storage:tier_allocatable_bytes")])
        self.assertEqual(render.parse_columns("committed / allocatable: storage:a / storage:b"),
                         [("committed / allocatable", "storage:a / storage:b")])

    def test_links_are_rewritten_for_live_dir(self):
        md = render.relink("[a](../../../../docs/adr.md#adr-171) [b](../../longhorn-alerts/x.yaml) [c](https://x) [d](#y)",
                           "argocd/resources/live-pages/pages/storage.md")
        self.assertEqual(md, "[a](../docs/adr.md#adr-171) [b](../argocd/resources/longhorn-alerts/x.yaml) [c](https://x) [d](#y)")


class Main(unittest.TestCase):
    """The Deployment's exact command line, and run_once's success rule."""

    def test_deployment_command_parses(self):
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "deployment.yaml"), encoding="utf-8") as f:
            y = f.read()
        m = re.search(r"command: (\[[^\]]*\])", y, re.S)
        cmd = json.loads(m.group(1))
        self.assertEqual(cmd[:3], ["python3", "-u", "/app/render.py"])
        args = render.build_parser().parse_args(cmd[3:])  # argparse exits on an unknown flag
        self.assertFalse(args.once)
        self.assertEqual(args.interval, 60)

    def test_local_fallback_finds_the_templates(self):
        os.environ.pop("LIVE_PAGES_DIR", None)
        if not os.path.isdir("/pages"):
            self.assertTrue(os.path.isfile(os.path.join(render.default_pages(), "storage.md")))

    def _run(self, world):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "t.md"), "w") as f:
                f.write("# T\n\n```promql live by=tier\na: q\n```\n")
            written = {}
            args = types.SimpleNamespace(pages=d, source="p", template_root="pages", pushgateway="")
            ok = render.run_once(args, lambda e, at: world[e] if not isinstance(world[e], Exception) else (_ for _ in ()).throw(world[e]),
                                 lambda n, b: written.__setitem__(n, b))
            return ok, written

    def test_run_once_success_needs_every_block(self):
        ok, written = self._run({"q": [({"tier": "std"}, 1.0)]})
        self.assertTrue(ok)
        self.assertEqual(sorted(written), ["index.txt", "t.md"])
        ok, written = self._run({"q": render.LiveReadError("down")})
        self.assertFalse(ok, "a page full of LIVE READ FAILED is written but is not a success")
        self.assertIn("t.md", written)


class StoragePage(unittest.TestCase):
    """The real template over the 2026-12-05 live shape (Longhorn Node/Replica/Volume CRs, read 19:2xZ)."""

    def world(self):
        disk = "storage:disk_info{allow_scheduling=\"true\"}"
        fits = ("storage:disk_headroom_at_caps_bytes * on (node, disk) group_left (tier) " + disk)
        free = ("max by (node, disk, disk_path) (kube_longhorn_node_disk_available_bytes) * on (node, disk) group_left (tier) " + disk)
        floor = ("max by (node, disk, disk_path) (kube_longhorn_node_disk_maximum_bytes) * 0.25 * on (node, disk) group_left (tier) " + disk)
        std = lambda n, d: {"node": n, "disk": d, "tier": "std"}  # noqa: E731
        return {
            "storage:tier_raw_bytes": [({"tier": "std"}, 893e9), ({"tier": "bulk"}, 1265e9)],
            "storage:tier_allocatable_bytes": [({"tier": "std"}, 786e9), ({"tier": "bulk"}, 1158e9)],
            "storage:tier_committed_bytes": [({"tier": "std"}, 661e9), ({"tier": "bulk"}, 1267e9)],
            "storage:tier_used_bytes": [({"tier": "std"}, 340e9), ({"tier": "bulk"}, 452e9)],
            "storage:tier_committed_bytes / storage:tier_allocatable_bytes": [({"tier": "std"}, 661 / 786), ({"tier": "bulk"}, 1267 / 1158)],
            fits: [(std("hp-01", "hg5d"), -19.1 * GIB), (std("hp-01", "intel7600p"), 148.7 * GIB), (std("m70s", "nvme"), 46.8 * GIB)],
            free: [(std("hp-01", "hg5d"), 39.0 * GIB), (std("hp-01", "intel7600p"), 219.7 * GIB), (std("m70s", "nvme"), 256.9 * GIB)],
            floor: [(std("hp-01", "hg5d"), 29.8 * GIB), (std("hp-01", "intel7600p"), 59.6 * GIB), (std("m70s", "nvme"), 118.6 * GIB)],
            "storage:volume_nodes:count < 2 and on (volume) storage:volume_replicas:count >= 2 and on (volume) storage:volume_tier:info{tier=\"std\"}": [],
            **self.demand(),
        }

    def demand(self):
        """The demand rows over the 2026-12-06 live shape, keyed (block id, column) → the template's expr."""
        pod = {"pod": "prometheus-kube-prometheus-stack-prometheus-0"}
        hg5d, nvme = {"node": "hp-01", "disk": "hg5d"}, {"node": "m70s", "disk": "nvme"}
        zone = lambda z: {"zone": z}  # noqa: E731
        disk = lambda n, d: {"node": n, "disk": d}  # noqa: E731
        zones = lambda a, b, c: [(zone("m70s"), a), (zone("wk-metal-01"), b), (zone("wk-metal-04"), c)]  # noqa: E731
        gdisks = lambda a, b, c: [(disk("m70s", "nvme"), a), (disk("wk-metal-01", "mx500"), b), (disk("wk-metal-04", "intel1"), c)]  # noqa: E731
        answers = {
            ("STOR-PROM-30D-HELD", "days held"): [(pod, 14.73)],
            ("STOR-PROM-30D-FITS", "volume − 30-day need"): [(pod, -35.3 * GIB)],
            ("STOR-PROM-30D-FITS", "30-day need"): [(pod, 90.3 * GIB)],
            ("STOR-PROM-30D-FITS", "volume size"): [(pod, 55.0 * GIB)],
            ("STOR-PROM-30D-FITS", "on disk now"): [(pod, 41.0 * GIB)],
            ("STOR-PROM-30D-FITS", "retentionSize"): [(pod, 45.0 * GIB)],
            ("STOR-PROM-30D-FITS", "blocks per day"): [(pod, 2.7 * GIB)],
            ("STOR-PROM-30D-GROW-DISKS", "headroom at caps after the grow"): [(hg5d, -54.5 * GIB), (nvme, 0.4 * GIB)],
            ("STOR-PROM-30D-GROW-DISKS", "headroom at caps now"): [(hg5d, -19.2 * GIB), (nvme, 35.8 * GIB)],
            ("STOR-PROM-30D-GROW-DISKS", "grow"): [(hg5d, 35.3 * GIB), (nvme, 35.3 * GIB)],
            ("STOR-GARAGE-PLANNED-ADDITION", "total addition"): [({}, 168.0 * GIB)],
            ("STOR-GARAGE-PLANNED-ADDITION", "zips"): [({}, 84e9)],
            ("STOR-GARAGE-PLANNED-ADDITION", "oracle quotas unused"): [({}, 89.8 * GIB)],
            ("STOR-GARAGE-ZONE-ROOM", "free after the addition"): zones(-90.8 * GIB, -90.8 * GIB, -90.5 * GIB),
            ("STOR-GARAGE-ZONE-ROOM", "free after the zips only"): zones(-1.0 * GIB, -1.0 * GIB, -0.7 * GIB),
            ("STOR-GARAGE-ZONE-ROOM", "free now"): zones(77.2 * GIB, 77.2 * GIB, 77.5 * GIB),
            ("STOR-GARAGE-ZONE-ROOM", "used"): zones(72.7 * GIB, 72.7 * GIB, 72.4 * GIB),
            ("STOR-GARAGE-ZONE-ROOM", "data volume size"): zones(149.9 * GIB, 149.9 * GIB, 149.9 * GIB),
            ("STOR-GARAGE-ZONE-DISKS", "free after the addition"): gdisks(81.1 * GIB, 62.5 * GIB, -45.4 * GIB),
            ("STOR-GARAGE-ZONE-DISKS", "free now"): gdisks(245.4 * GIB, 227.3 * GIB, 120.0 * GIB),
            ("STOR-GARAGE-ZONE-DISKS", "headroom at caps after the grow"): gdisks(-55.0 * GIB, -277.9 * GIB, -266.8 * GIB),
            ("STOR-GARAGE-ZONE-DISKS", "headroom at caps now"): gdisks(35.8 * GIB, -187.0 * GIB, -176.3 * GIB),
        }
        out = {}
        for m in render.BLOCK.finditer(self.template()):
            bid = render.parse_attrs(m.group("attrs")).get("id")
            for name, expr in render.parse_columns(m.group("body")):
                if (bid, name) in answers:
                    out[expr] = answers[(bid, name)]
        self.assertEqual(len(out), len(answers), "every demand column in the world maps to a template expr")
        return out

    def template(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pages", "storage.md"), encoding="utf-8") as f:
            return f.read()

    def test_storage_template_renders_and_flags_hg5d(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pages", "storage.md")
        with open(path, encoding="utf-8") as f:
            tpl = f.read()
        md, failed = render.render(tpl, fake(self.world()), AT, "test-prom", "argocd/resources/live-pages/pages/storage.md")
        self.assertEqual(failed, 0)
        self.assertIn("| std | 84.1 % | <= 1.0 | ✅ |", md)
        self.assertIn("| hp-01 | hg5d | std | -19.1 GiB | 39.0 GiB | 29.8 GiB | >= 0 | ❌ |", md)
        self.assertIn("| m70s | nvme | std | 46.8 GiB |", md)
        self.assertIn("✅ **No series**", md)
        self.assertIn("](../docs/storage-ledger.md)", md)
        self.assertNotIn("../../../../", md)
        self.assertIn("](../argocd/resources/longhorn-alerts/storage-ledger.yaml)", md)
        # demand rows
        self.assertIn("| prometheus-kube-prometheus-stack-prometheus-0 | 14.73 d | >= 30 | ❌ |", md)
        self.assertIn("| prometheus-kube-prometheus-stack-prometheus-0 | -35.3 GiB | 90.3 GiB | 55.0 GiB |", md)
        self.assertIn("| hp-01 | hg5d | -54.5 GiB | -19.2 GiB | 35.3 GiB | >= 0 | ❌ |", md)
        self.assertIn("| m70s | nvme | 0.4 GiB | 35.8 GiB | 35.3 GiB | >= 0 | ✅ |", md)
        self.assertIn("|  | 168.0 GiB | 78.2 GiB | 89.8 GiB |", md)
        self.assertIn("| wk-metal-04 | -90.5 GiB | -0.7 GiB | 77.5 GiB |", md)
        self.assertIn("| wk-metal-04 | intel1 | -45.4 GiB | 120.0 GiB |", md)



class DisksPage(unittest.TestCase):
    """The real disks template over the 2026-12-06 live shape (smartctl + node_exporter, read 11:38Z)."""

    def world(self):
        hp = {"node": "hp-01", "device": "nvme0", "model": "WDC PC SN530 SDBPNPZ-256G-1006", "interface": "NVMe"}
        nx = {"node": "nx-02", "device": "nvme1", "model": "MTFDHBA256TCK-1AS1AABHA", "interface": "NVMe"}
        sa = {"node": "nx-02", "device": "sda", "model": "KINGSTON SA400S37960G", "interface": "ATA"}
        return {
            "disk:capacity_bytes": [(hp, 256060514304.0)],
            "disk:power_on_hours": [(hp, 6333.0), (nx, 2356.0), (sa, 3619.0)],
            "disk:wear_days_to_full": [(hp, 36500.0), (nx, 53.67)],
            "disk:percentage_used": [(hp, 2.0), (nx, 54.0)],
            "disk:written_bytes:per_day_7d": [(hp, 2.4 * GIB), (nx, 669.6 * GIB), (sa, 51.1 * GIB)],
            "disk:percentage_used:gain_7d": [(hp, 0.0), (nx, 6.0)],
            "disk:wear_days_to_full:written_basis": [(hp, 36500.0)],
            "disk:wear_days_to_full:slope_basis": [(nx, 53.67)],
            # nx-01's SK hynix BC711, the one unrepresentable counter in the fleet (read 2026-12-12)
            "disk:health_counter_unrepresentable": [
                ({"job": "smartctl-exporter", "node": "nx-01", "device": "nvme1", "field": "media_errors"},
                 1.3880547726167931e+26)],
        }

    def test_disks_template_renders_and_flags_nx02(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pages", "disks.md")
        with open(path, encoding="utf-8") as f:
            tpl = f.read()
        md, failed = render.render(tpl, fake(self.world()), AT, "test-prom", "argocd/resources/live-pages/pages/disks.md")
        self.assertEqual(failed, 0)
        self.assertIn("| nx-02 | sda | KINGSTON SA400S37960G | ATA | — | 3619 |", md, "a missing capacity: shown as —, not guessed")
        self.assertIn("| hp-01 | nvme0 | WDC PC SN530 SDBPNPZ-256G-1006 | NVMe | 238.5 GiB | 6333 |", md)
        self.assertIn("| nx-02 | nvme1 | MTFDHBA256TCK-1AS1AABHA | 53.67 d | 54 | 669.6 GiB | 6 | — | 53.67 d | > 180 | ❌ |", md)
        self.assertIn("| nx-02 | sda | KINGSTON SA400S37960G | — | — | 51.1 GiB | — | — | — | — |  |", md)
        self.assertIn("](../argocd/resources/smartctl-exporter/disk-inventory.yaml)", md)
        self.assertIn("| nx-01 | nvme1 | media_errors | 1.38805e+26 | no series | ❌ |", md,
                      "an unwatched counter is a listed row, failing the empty-list requirement")


if __name__ == "__main__":
    unittest.main(verbosity=1)
