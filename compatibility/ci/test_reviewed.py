"""Offline gate controls. Synthetic reports, real reviewed manifest hashes."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import reviewed
from reviewed import evidence
from test_census import encode, report, REVISION


class ReviewedTests(unittest.TestCase):
    def setUp(self):
        self.pins = {"unmeasured.phpt": "a" * 64}
        self.inputs = {}
        for name, policy in evidence.SELECTIONS.items():
            rows = []
            for line in policy.manifest.read_text().splitlines():
                digest, path = line.split("  ", 1)
                self.pins[path] = digest
                rows.append(dict(test=path, sha256=digest, status="PASS",
                                 stock_exit=0, run="PASS", vm="PASS", embedded="PASS"))
            self.inputs[name] = rows
        stub = patch.object(evidence, "inventory", return_value=self.pins)
        stub.start()
        self.addCleanup(stub.stop)

    def reports(self):
        reports = {}
        for name, rows in self.inputs.items():
            raw = report(name, rows)
            raw["runtime"]["machine"] = "aarch64"
            raw["sdk"]["version"] = "phpc-8.4.29-linux-aarch64-v2"
            reports[name] = encode(raw)
        return reports

    def census(self):
        return reviewed.public_census(".", REVISION, self.reports())

    def test_registered_selections_and_overlaps(self):
        data = self.census()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(len(data["results"]), len(self.pins) - 1)
        self.assertEqual(data["counts"]["unmeasured"], 1)
        self.assertEqual(data["verified_coverage"]["matches"], len(self.pins) - 1)
        self.assertEqual(data["tested_agreement"]["total"], len(self.pins) - 1)
        self.assertEqual(set(data["selections"]), evidence.SELECTIONS.keys())
        self.assertNotIn("/private", json.dumps(data))

    def test_missing_selection_row_or_revision_fails_closed(self):
        raw = self.reports()
        with self.assertRaisesRegex(ValueError, "missing or unknown"):
            reviewed.public_census(".", REVISION, {"stdlib": raw["stdlib"]})
        with self.assertRaisesRegex(ValueError, "revision"):
            reviewed.public_census(".", "1" * 40, raw)
        self.inputs["zend-calls"].pop()
        with self.assertRaisesRegex(ValueError, "complete reviewed"):
            self.census()

    def test_only_reviewed_shapes_permitted_and_never_credited(self):
        text = r"exit 255, stdout b'\nFatal error: message in /private/tmp.php on line 3\n', stderr b''"
        for rows in self.inputs.values():
            for row in rows:
                if row["test"] in reviewed.REJECTIONS:
                    error = text.replace("Fatal", "Parse") if row["test"] == reviewed.PARSE_ERROR else text
                    row.update(status="FAIL", stock_exit=255, vm="FAIL", embedded="FAIL",
                               pack_diagnostic="MATCH",
                               reason=f"vm pack {error} | embedded link {error}")
                elif row["test"] in reviewed.DUMPS:
                    row.update(status="FAIL", vm="FAIL", embedded="FAIL",
                               stock_exit=255 if row["test"].endswith("closure_020.phpt") else 0,
                               expectations={"vm": "MATCH", "embedded": "MATCH"},
                               reason="vm stdout byte 1, /private | embedded stdout byte 1, /private")
        data = self.census()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["counts"]["harness_error"], len(reviewed.REJECTIONS.intersection(self.pins)))
        self.assertEqual(data["counts"]["expectation_only"], len(reviewed.DUMPS))
        self.assertEqual(data["tested_agreement"]["total"], len(data["results"]) - len(reviewed.REJECTIONS.intersection(self.pins)))
        self.assertNotIn("/private", json.dumps(data))
        failed = next(row for row in self.inputs["zend-calls"] if row["test"] in reviewed.REJECTIONS)
        failed["reason"] = f"vm pack {text} | embedded link exit 255, unrelated"
        self.assertEqual(self.census()["status"], "regression")
        failed["reason"] = f"vm pack {text} | embedded link {text}"
        failed["pack_diagnostic"] = "DIFFER"
        self.assertEqual(self.census()["status"], "regression")

    def test_only_one_known_parse_error(self):
        message = r"exit 255, stdout b'\nParse error: message on line 4\n', stderr b''"
        row = dict(test=reviewed.PARSE_ERROR, run="PASS", stock_exit=255,
                   vm="FAIL", embedded="FAIL", pack_diagnostic="MATCH",
                   reason=f"vm pack {message} | embedded link {message}")
        self.assertTrue(reviewed.accepted(row, "harness_error"))
        row["test"] = "Zend/tests/named_params/positional_after_named.phpt"
        self.assertFalse(reviewed.accepted(row, "harness_error"))

    def test_new_difference_is_a_regression_even_with_matching_expectation(self):
        row = next(r for r in self.inputs["standard-array"] if r["test"] not in reviewed.DUMPS)
        row.update(status="FAIL", vm="FAIL", embedded="FAIL",
                   expectations={"vm": "MATCH", "embedded": "MATCH"},
                   reason="vm stdout byte 0, private | embedded stdout byte 0, private")
        result = self.census()
        self.assertEqual(result["status"], "regression")
        self.assertEqual([r["test"] for r in result["results"] if r["unexpected"]], [row["test"]])

    def test_reject_modified_working_file_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            inputs = {"test": {"a.phpt": hashlib.sha256(b"ok").hexdigest()}}
            dest = root / "cases"
            with patch.object(evidence, "reviewed_manifests", return_value=inputs):
                source = root / "a.phpt"
                source.write_bytes(b"edited")
                with self.assertRaisesRegex(ValueError, "changed PHPT"):
                    reviewed.stage_cases(root, dest)
                source.unlink()
                (root / "other").write_bytes(b"ok")
                source.symlink_to("other")
                with self.assertRaisesRegex(ValueError, "unsafe path"):
                    reviewed.stage_cases(root, dest)

    def test_container_isolation_and_driver_exit(self):
        result = subprocess.CompletedProcess([], 0, encode(dict(summary=dict(FAIL=1, PASS=0))))
        with patch.object(subprocess, "run", return_value=result) as run:
            with self.assertRaisesRegex(ValueError, "driver exit"):
                reviewed.run_selection("stdlib", ["a.phpt"], "/tmp/cases", REVISION)
        command = run.call_args.args[0]
        self.assertEqual(command[command.index("--network") + 1], "none")
        self.assertEqual(command[command.index("--timeout") + 1], "45")
        self.assertIn("type=bind,source=/tmp/cases,target=/cases,readonly", command)
        self.assertIn("--read-only", command)
        self.assertIn("65534:65534", command)
        self.assertIn("no-new-privileges", command)
        self.assertEqual(command[command.index("--pull") + 1], "never")
        self.assertIn("--embedded", command)
        self.assertEqual(command[-1], "a.phpt")


if __name__ == "__main__":
    unittest.main()
