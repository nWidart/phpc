"""Synthetic second batches and reports against the registered manifests. No PHP or Git."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import candidates
import evidence
import preflight
from test_census import REVISION, encode, report

PATHS = ("Zend/tests/bug00001_preflight.phpt", "Zend/tests/bug00002_preflight.phpt")


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.pins = {}
        for policy in evidence.SELECTIONS.values():
            for line in policy.manifest.read_text().splitlines():
                digest, path = line.split("  ", 1)
                self.pins[path] = digest
        claimed = set(self.pins)
        self.pins.update({path: hashlib.sha256(path.encode()).hexdigest() for path in PATHS})
        self.pool = [candidates.Candidate(path, self.pins[path], "ready", ()) for path in PATHS]
        frozen = (candidates.HERE / f"php-{candidates.VERSION}.candidates").read_bytes()
        for stub in (patch.object(candidates, "collect", return_value=(self.pins, claimed, self.pool)),
                     patch.object(candidates, "summary", return_value=frozen),
                     patch.object(evidence, "inventory", return_value=self.pins)):
            stub.start()
            self.addCleanup(stub.stop)
        self.registry = dict(evidence.SELECTIONS)

    def policy(self, *paths, name="zend-bugs-low-2"):
        raw = "".join(f"{self.pins[path]}  {path}\n" for path in paths).encode()
        manifest = self.tmp / f"{name}.sha256"
        manifest.write_bytes(raw)
        return {name: candidates.batch_policy(name, manifest, str(len(paths)), hashlib.sha256(raw).hexdigest())}

    def report(self, policies, rows=None, target="linux-aarch64"):
        rows = rows or [dict(test=path, sha256=self.pins[path], status="PASS", stock_exit=0,
                             run="PASS", vm="PASS", embedded="PASS") for path in PATHS]
        with preflight.registered(policies):
            data = report(*policies, rows)
        data["runtime"].update(os=target.split("-")[0].capitalize(), machine=target.split("-")[1])
        data["sdk"]["version"] = f"phpc-8.4.29-{target}-v2"
        return {name: encode(data) for name in policies}

    def check(self, policies, reports, revision=REVISION):
        try:
            return preflight.preflight(".", revision, policies, reports)
        finally:
            # The batches never stay in the registry.
            self.assertEqual(evidence.SELECTIONS, self.registry)

    def test_clean_linux_batch_is_ready(self):
        policies = self.policy(*PATHS)
        text, blocked = self.check(policies, self.report(policies))
        lines = text.decode().splitlines()
        self.assertFalse(blocked)
        self.assertIn("candidates 2 consumed 2 remaining 0", lines)
        self.assertIn("total pass 2 comparison_failure 0 matching_rejection 0 expectation_only 0 "
                      "xfail 0 diagnostic_only 0 skip 0 unsupported 0 harness_error 0 cases 2 "
                      "unexpected 0", lines)
        self.assertEqual(lines[-1], "status ready")
        self.assertEqual(text, self.check(policies, self.report(policies))[0])

    def test_blockers_are_counted_by_category_without_reasons(self):
        policies = self.policy(*PATHS)
        failure = "vm stdout byte 0, private detail | embedded stdout byte 0, private detail"
        rows = [dict(test=PATHS[0], sha256=self.pins[PATHS[0]], status="PASS", stock_exit=0,
                     run="PASS", vm="PASS", embedded="PASS"),
                dict(test=PATHS[1], sha256=self.pins[PATHS[1]], status="FAIL", stock_exit=0,
                     run="PASS", vm="FAIL", embedded="FAIL", reason=failure,
                     expectations={"vm": "DIFFER", "embedded": "DIFFER"})]
        text, blocked = self.check(policies, self.report(policies, rows, "darwin-aarch64"))
        lines = text.decode().splitlines()
        self.assertTrue(blocked)
        self.assertIn("blocker target phpc-8.4.29-darwin-aarch64-v2 requires "
                      "phpc-8.4.29-linux-aarch64-v2", lines)
        self.assertIn("blocker unexpected comparison_failure 1 pack_match 0", lines)
        self.assertEqual(lines[-1], "status blocked")
        self.assertNotIn(b"private", text)

    def test_invalid_batches_and_reports_are_rejected(self):
        policies = self.policy(*PATHS)
        reports = self.report(policies)
        wrong = self.policy(*PATHS, name="date-extra-2")
        partial = self.report(policies, [dict(test=PATHS[0], sha256=self.pins[PATHS[0]], status="PASS",
                                              stock_exit=0, run="PASS", vm="PASS", embedded="PASS")])
        cases = {
            "one report per batch": (policies, {}),
            "complete reviewed selection": (policies, partial),
            "out-of-scope pin": (wrong, {"date-extra-2": reports["zend-bugs-low-2"]}),
        }
        for message, (batch, given) in cases.items():
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                self.check(batch, given)
        with self.assertRaisesRegex(ValueError, "compiler revision"):
            self.check(policies, reports, "1" * 40)
        # A path the first batch measures is no longer a remaining candidate.
        registered = evidence.SELECTIONS["zend-bugs-low"].manifest.read_text().split()[1]
        with self.assertRaisesRegex(ValueError, "not a remaining candidate"):
            self.check(self.policy(registered), reports)


if __name__ == "__main__":
    unittest.main()
