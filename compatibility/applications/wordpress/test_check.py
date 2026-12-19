"""Check the WordPress inventory guards without downloads or an SDK."""

from pathlib import Path
import tempfile
import unittest

import check


class InventoryTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.site = Path(scratch.name)
        (self.site / "index.php").write_bytes(b"<?php return 1;")
        (self.site / "helper.inc").write_bytes(b"<? echo 42; ?>")
        (self.site / "font.woff2").write_bytes(b"\0\xff<?")
        (self.site / "plain.js").write_bytes(b"safe")
        self.modules = {check.SITE + name for name in ("index.php", "helper.inc")}
        self.resources = {check.SITE + "plain.js"}
        self.blocked = {check.SITE + "font.woff2"}
        self.plan = {"modules": sorted(self.modules), "resources": list(self.resources),
                     "blocked": {check.SITE + "font.woff2": check.REASON},
                     "excluded": [], "templates": []}

    def test_only_exact_non_module_matches_can_be_removed(self):
        self.assertEqual(check.inventory(self.site, {"font.woff2"}),
                         (self.modules, self.resources, self.blocked))
        for pins in [set(), {"font.woff2", "plain.js"}, {"font.woff2", "helper.inc"}]:
            with self.subTest(pins=pins), self.assertRaisesRegex(ValueError, "unexpected tagged"):
                check.inventory(self.site, pins)
        (self.site / "extra.js").write_bytes(b"<? echo 1; ?>")
        with self.assertRaisesRegex(ValueError, "extra.js"):
            check.inventory(self.site, {"font.woff2"})

    def test_audit_cannot_add_drop_or_reclassify_blockers(self):
        check.check_plan(self.plan, self.modules, self.resources, self.blocked)
        for change in [
            {"blocked": {}},
            {"blocked": {check.SITE + "font.woff2": "cannot parse"}},
            {"blocked": {**self.plan["blocked"], check.SITE + "index.php": check.REASON}},
            {"blocked": {**self.plan["blocked"], "main.php": check.REASON}},
            {"modules": self.plan["modules"] + list(self.blocked)},
            {"resources": self.plan["resources"] + list(self.blocked)},
            {"excluded": [check.SITE + "helper.inc"]},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                check.check_plan({**self.plan, **change}, self.modules, self.resources, self.blocked)

    def test_reduced_audit_retains_all_code_and_safe_resources(self):
        reduced = {**self.plan, "blocked": {}}
        check.check_plan(reduced, self.modules, self.resources, set())
        for change in [{"modules": []}, {"resources": []}, {"blocked": self.plan["blocked"]},
                       {"resources": self.plan["resources"] + list(self.blocked)}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                check.check_plan({**reduced, **change}, self.modules, self.resources, set())


if __name__ == "__main__":
    unittest.main()
