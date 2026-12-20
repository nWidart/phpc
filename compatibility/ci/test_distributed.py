"""Exercise the full registry with synthetic driver output and no containers."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import certify
import distributed as dist
import test_reviewed
from reviewed import evidence, public_census
from test_census import encode, REVISION


class DistributedTests(unittest.TestCase):
    def setUp(self):
        fixture = test_reviewed.ReviewedTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.manifests = evidence.reviewed_manifests(dist.VERSION, fixture.pins, evidence.SELECTIONS)
        self.raw = fixture.reports()
        report = evidence.decode(self.raw["upstream"])
        self.candidate = dict(revision=REVISION, image="sha256:" + "f" * 64,
                              phpc_sha256=report["phpc_sha256"],
                              sdk_fingerprint=dist.fingerprint(report["sdk"]),
                              groups=dist.schedule({}))

    def batches(self):
        def run(name, manifest, directory, revision):
            self.assertEqual(manifest, self.manifests[name])
            self.assertEqual(revision, REVISION)
            return self.raw[name]

        with patch.object(dist.reviewed, "stage_cases", return_value=self.manifests), \
                patch.object(dist.reviewed, "run_selection", side_effect=run) as submit:
            batches = {i: dist.worker(".", self.candidate, i)
                       for i in reversed(range(len(self.candidate["groups"])))}
        self.assertCountEqual([c.args[0] for c in submit.call_args_list], evidence.SELECTIONS)
        return batches

    def test_schedule_uses_measured_cost_and_stable_fallback(self):
        with patch.object(dist, "MAX_WORKERS", 1):
            default = dist.schedule({})
            order = sorted(evidence.SELECTIONS, key=lambda n: -evidence.SELECTIONS[n].size)
            self.assertEqual([lane[0] for lane in default[0]], order[:2])
            slow = order[-1]
            history = {name: dict(ms=100, controls=dist.controls(name)) for name in order}
            history[slow]["ms"] = 100000
            self.assertEqual(dist.schedule(history)[0][0], [slow])
            self.assertEqual(dist.schedule({slow: dict(ms=100000, controls={})}), default)
            self.assertEqual(dist.schedule({slow: dict(ms=True, controls=dist.controls(slow))}), default)

    def test_build_probe_and_plan(self):
        report = evidence.decode(self.raw["upstream"])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "output"
            (Path(tmp) / "history.json").write_text("invalid")
            replies = [encode([report["phpc_sha256"], report["sdk"]]), self.candidate["image"]]
            with patch.dict(os.environ, GITHUB_SHA=REVISION, GITHUB_OUTPUT=str(out)), \
                    patch.object(dist.subprocess, "check_output", side_effect=replies) as docker:
                dist.plan(Path(tmp))
            outputs = dict(line.split("=", 1) for line in out.read_text().splitlines())
            self.assertEqual(json.loads(outputs["candidate"]), self.candidate)
            self.assertEqual(json.loads(outputs["workers"]), list(range(len(self.candidate["groups"]))))
            cmd = docker.call_args_list[0].args[0]
            self.assertIn("--tmpfs", cmd)
            self.assertIn('os.environ["PATH"]', cmd[-1])
            compile(cmd[-1], "<probe>", "exec")

    def test_public_parity_including_reviewed_failure_and_regression(self):
        # Certification checks the entire release denominator, including unmeasured paths.
        total = evidence.RELEASES[dist.VERSION][1]
        paths = len(self.fixture.pins) - 1
        self.fixture.pins.update({f"other-{i}.phpt": "a" * 64
                                  for i in range(total - len(self.fixture.pins))})
        for rows in self.fixture.inputs.values():
            for row in rows:
                path = row["test"]
                if path in dist.reviewed.UNEXECUTED:
                    row.clear()
                    row.update(test=path, sha256=self.fixture.pins[path], **self.fixture.unexecuted(path))
                elif path in dist.reviewed.REJECTIONS:
                    kind = "Parse" if path in dist.reviewed.PARSE_ERRORS else "Fatal"
                    line = dist.reviewed.REJECTION_LINES.get(path, 3)
                    diagnostics = getattr(dist.reviewed, "DIAGNOSTICS", {})
                    if path in diagnostics:
                        line = diagnostics[path][0]
                    row.update(self.fixture.rejection(path, kind, line))
                elif path in dist.reviewed.DUMPS:
                    row.update(self.fixture.dump(path, dist.reviewed.DUMPS[path]))
        for status in ("ok", "regression"):
            if status == "regression":
                self.fixture.inputs["zend-calls"][0].update(self.fixture.rejection("wrong", "Fatal", 1))
            self.raw = self.fixture.reports()
            batches = self.batches()
            for private in ("/private/", "/tmp/", "reason", "stdout", "stderr", "stock_exit"):
                self.assertNotIn(private, json.dumps(batches))
            result, history = dist.merge(".", self.candidate, batches)
            self.assertEqual(result, public_census(".", REVISION, self.raw))
            self.assertEqual(result["status"], status)
            if status == "ok":
                self.assertEqual((result["counts"]["skip"], result["counts"]["unsupported"]), (4 + 3, 7 + 1))
                certificate = certify.certificate(result, REVISION)
                self.assertEqual(certificate["paths"], paths)
                self.assertEqual(certificate["matches"], result["counts"]["pass"])
            else:
                with self.assertRaises(ValueError):
                    certify.certificate(result, REVISION)
            self.assertEqual(history.keys(), evidence.SELECTIONS.keys())

    def test_file_transport_and_incomplete_retry(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                os.environ, RUNNER_TEMP=tmp, GITHUB_SHA=REVISION, CANDIDATE=json.dumps(self.candidate)):
            root = Path(tmp)
            (root / "php-src").mkdir()
            with patch.object(dist.reviewed, "stage_cases", return_value=self.manifests), \
                    patch.object(dist.reviewed, "run_selection", side_effect=lambda n, *args: self.raw[n]), \
                    patch.object(sys, "argv", ["distributed", "worker"]):
                for i in range(len(self.candidate["groups"])):
                    os.environ["WORKER"] = str(i)
                    self.assertEqual(dist.main(), 0)
                    dest = root / "batches" / f"census-batch-1-{i}"
                    dest.mkdir(parents=True)
                    (root / "batch.json").rename(dest / "batch.json")
            with patch.object(sys, "argv", ["distributed", "merge"]):
                self.assertEqual(dist.main(), 0)
                output = root / "census.json"
                self.assertEqual(evidence.decode(output.read_bytes()), self.fixture.census())
                history = evidence.decode((root / "history.json").read_bytes())
                self.assertEqual(history.keys(), evidence.SELECTIONS.keys())
                dest.rename(root / "omitted")
                with self.assertRaisesRegex(ValueError, "missing or unknown worker"):
                    dist.main()
                self.assertFalse(output.exists())

    def test_worker_rejects_identity_controls_or_missing_rows(self):
        for key, value in (("compiler_revision", "c" * 40), ("phpc_sha256", "d" * 64),
                           ("jobs", 2), ("timeout", 60), ("auto_extensions", True),
                           ("results", []), ("libphpc_sha256", "e" * 64)):
            report = evidence.decode(self.raw["upstream"])
            (report if key in report else report["sdk"])[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                dist.sanitize("upstream", encode(report), self.manifests["upstream"], self.candidate)

    def test_sanitized_upstream_xfail_requires_review_and_matching_modes(self):
        path = next(iter(evidence.XFAILS))
        row = dict(outcome="xfail", unexpected=False, row_sha256="e" * 64,
                   run="PASS", vm="PASS", embedded="PASS")
        dist.validate_row(path, row)
        # A reviewed XFAIL relabeled as a strict pass is invalid too.
        for bad_path, edit in ((path, dict(vm="FAIL")), (path, dict(unexpected=True)),
                               ("ext/spl/tests/other.phpt", {}), (path, dict(outcome="pass"))):
            with self.subTest(path=bad_path, edit=edit), self.assertRaises(ValueError):
                dist.validate_row(bad_path, dict(row, **edit))
        dist.validate_row("ext/spl/tests/other.phpt", dict(row, outcome="pass"))
        self.assertTrue(dist.reviewed.accepted(dict(test=path), "xfail"))
        self.assertFalse(dist.reviewed.accepted(dict(test=path), "pass"))
        self.assertFalse(dist.reviewed.accepted(dict(test="ext/spl/tests/other.phpt"), "xfail"))
        self.assertTrue(dist.reviewed.accepted(dict(test="ext/spl/tests/other.phpt"), "pass"))

    def test_sanitized_unseeded_diagnostic_requires_review_and_execution(self):
        path, other = next(iter(evidence.UNSEEDED)), "ext/random/tests/other.phpt"
        row = dict(outcome="diagnostic_only", unexpected=False, row_sha256="e" * 64,
                   run="PASS", vm="FAIL", embedded="PASS")
        dist.validate_row(path, row)
        dist.validate_row(path, dict(row, vm="PASS"))
        # A real failure stays visible as an unexpected comparison failure.
        dist.validate_row(path, dict(row, outcome="comparison_failure", unexpected=True))
        for bad_path, edit in ((path, dict(vm=None)), (path, dict(unexpected=True)),
                               (other, {}), (path, dict(outcome="pass", vm="PASS")),
                               (path, dict(outcome="expectation_only")),
                               (path, dict(outcome="comparison_failure"))):
            with self.subTest(path=bad_path, edit=edit), self.assertRaises(ValueError):
                dist.validate_row(bad_path, dict(row, **edit))
        dist.validate_row(other, dict(row, outcome="pass", vm="PASS"))
        self.assertTrue(dist.reviewed.accepted(dict(test=path), "diagnostic_only"))
        self.assertFalse(dist.reviewed.accepted(dict(test=path), "pass"))
        self.assertFalse(dist.reviewed.accepted(dict(test=other), "diagnostic_only"))
        self.assertTrue(dist.reviewed.accepted(dict(test=other), "pass"))

    def test_merge_requires_exact_batches_controls_and_rows(self):
        batches = self.batches()
        for change in ("missing", "extra", "candidate", "duplicate", "omitted", "controls",
                       "row", "diagnostic", "outcome", "conflict"):
            copy = deepcopy(batches)
            batch = copy[0]
            selections = batch["selections"]
            name = next(iter(selections))
            item = selections[name]
            rows = item["rows"]
            row = next(iter(rows.values()))
            if change == "missing":
                del copy[0]
            elif change == "extra":
                copy[len(copy)] = batch
            elif change == "candidate":
                batch["candidate"] = dist.fingerprint(dict(self.candidate, image="other"))
            elif change == "duplicate":
                copy[1]["selections"][name] = item
            elif change == "omitted":
                del selections[name]
            elif change == "controls":
                item["controls"]["timeout"] += 1
            elif change == "row":
                rows.popitem()
            elif change == "diagnostic":
                row["reason"] = "/private"
            elif change == "outcome":
                row["outcome"] = "harness_error"
            elif change == "conflict":
                shared = next(iter(self.manifests["stdlib"].keys() & self.manifests["upstream"].keys()))
                owner = next(b["selections"]["stdlib"] for b in copy.values() if "stdlib" in b["selections"])
                owner["rows"][shared]["row_sha256"] = "1" * 64
            with self.subTest(change=change), self.assertRaises(ValueError):
                dist.merge(".", self.candidate, copy)
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            evidence.decode('{"selections": {}, "selections": {}}')


if __name__ == "__main__":
    unittest.main()
