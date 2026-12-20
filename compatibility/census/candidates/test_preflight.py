"""Synthetic numbered batches and reports against the registered manifests. No PHP or Git.

All twelve real second batches are registered now. Most tests remove them
from the registry in memory, as it stood before registration, to keep the
preflight that admitted them. Later numbered batches run against the full
registry.
"""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import candidates
import evidence
import preflight
import scopes
from test_census import REVISION, encode, report

PATHS = ("Zend/tests/bug00001_preflight.phpt", "Zend/tests/bug00002_preflight.phpt")


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.full = dict(evidence.SELECTIONS)
        registry = patch.dict(evidence.SELECTIONS, {
            name: policy for name, policy in evidence.SELECTIONS.items() if name not in scopes.SECOND_BATCHES},
            clear=True)
        registry.start()
        self.addCleanup(registry.stop)
        self.pins = {}
        for policy in self.full.values():
            for line in policy.manifest.read_text().splitlines():
                digest, path = line.split("  ", 1)
                self.pins[path] = digest
        claimed = set(self.pins)
        self.assertEqual(len(claimed), 9580)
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

    def test_known_linux_failure_needs_exact_digests_on_linux(self):
        path = "Zend/tests/008.phpt"
        known = evidence.KNOWN_FAILURES[path]
        self.pins[path] = known.phpt_sha256
        self.pool.append(candidates.Candidate(path, known.phpt_sha256, "ready", ()))
        policies = self.policy(path, name="zend-direct-f-z-2")
        pinned = dict(zip(evidence.STAGES, known.transcripts))
        row = dict(test=path, sha256=known.phpt_sha256, status="FAIL", stock_exit=0, run="PASS", vm="FAIL",
                   embedded="FAIL", reason="vm stdout byte 0, detail | embedded stdout byte 0, detail")

        def check(target, transcripts):
            data = json.loads(self.report(policies, [dict(row, transcripts=transcripts)], target)[
                "zend-direct-f-z-2"])
            data["transcript_digests"] = True
            return self.check(policies, {"zend-direct-f-z-2": encode(data)})

        text, blocked = check("linux-aarch64", pinned)
        self.assertFalse(blocked)
        # The failure stays a failure in the counts.
        self.assertIn("comparison_failure 1", text.decode().splitlines()[-2])
        for target, transcripts in (("linux-aarch64", dict(pinned, embedded="0" * 64)),
                                    ("darwin-aarch64", pinned)):
            text, blocked = check(target, transcripts)
            with self.subTest(target=target):
                self.assertTrue(blocked)
                self.assertIn("blocker unexpected comparison_failure 1 pack_match 0", text.decode().splitlines())

    def test_later_numbered_batch_is_ready_against_the_full_registry(self):
        with patch.dict(evidence.SELECTIONS, self.full, clear=True):
            self.registry = dict(evidence.SELECTIONS)
            self.assertEqual(len(self.registry), 72)
            policies = self.policy(*PATHS, name="zend-bugs-low-3")
            text, blocked = self.check(policies, self.report(policies))
            lines = text.decode().splitlines()
            self.assertFalse(blocked)
            self.assertEqual(lines[0], "batch zend-bugs-low-3 scope zend-bugs-low cases 2 ready 2 review 0 "
                                       f"blocked 0 sha256 {policies['zend-bugs-low-3'].sha256}")
            self.assertEqual(lines[-1], "status ready")
            # A registered batch is no longer a candidate for preflight.
            second = {"zend-bugs-low-2": self.policy(*PATHS)["zend-bugs-low-2"]}
            with self.assertRaisesRegex(ValueError, "not an unregistered numbered batch"):
                self.check(second, self.report(second))
            # A pin that a registered batch measures is no longer a remaining candidate.
            taken = evidence.SELECTIONS["zend-bugs-low-2"].manifest.read_text().split()[1]
            self.pool.append(candidates.Candidate(taken, self.pins[taken], "ready", ()))
            policies = self.policy(taken, name="zend-bugs-low-3")
            with self.assertRaisesRegex(ValueError, "overlapping selection"):
                self.check(policies, self.report(policies, [dict(
                    test=taken, sha256=self.pins[taken], status="PASS", stock_exit=0,
                    run="PASS", vm="PASS", embedded="PASS")]))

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


    def cli(self, policies, report):
        """Run the command line on one synthetic batch. Return exit status and all output."""
        (name, policy), = policies.items()
        shard = self.tmp / "shards" / name
        shutil.rmtree(shard.parent, ignore_errors=True)
        shard.mkdir(parents=True)
        (shard / "php-8.4.29.sha256").write_bytes(policy.manifest.read_bytes())
        argv = ["preflight.py", ".", "--revision", REVISION,
                "--batch", name, str(policy.size), policy.sha256, str(report)]
        out, err = io.TextIOWrapper(io.BytesIO()), io.StringIO()
        with patch.object(preflight, "SHARDS", self.tmp / "shards"), patch("sys.argv", argv), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                self.assertRaises(SystemExit) as exit:
            preflight.main()
        self.assertEqual(evidence.SELECTIONS, self.registry)
        out.flush()
        return exit.exception.code, out.buffer.getvalue().decode() + err.getvalue()

    def test_cli_errors_hide_private_paths_and_report_fields(self):
        policies = self.policy(*PATHS)
        secret = "SECRET_PRIVATE_MARKER"
        code, output = self.cli(policies, self.tmp / secret / "report.json")
        self.assertEqual(code, 2)
        self.assertTrue(output.rstrip().endswith("error: cannot read a report"))
        self.assertNotIn(secret, output)
        third = self.policy(*PATHS, name="zend-bugs-low-3")
        report = self.tmp / "third.json"
        report.write_bytes(self.report(third)["zend-bugs-low-3"])
        code, output = self.cli(third, report)
        self.assertEqual((code, output.splitlines()[-1]), (0, "status ready"))
        for name in ("zend-bugs-low-03", "zend-bugs-low-1", "upstream-2", "zend-calls-2"):
            with self.subTest(name=name):
                code, output = self.cli({name: third["zend-bugs-low-3"]}, report)
                self.assertEqual(code, 2)
                self.assertTrue(output.rstrip().endswith("error: invalid batch arguments"))

        data = json.loads(self.report(policies)["zend-bugs-low-2"])
        data["results"][0]["source_sha256"] = secret
        data["results"][0]["test"] = f"Zend/tests/{secret}.phpt"
        malformed = [data, [secret], {secret: secret}, {**data, "results": secret}, secret]
        # The library error carries the report-controlled path. The command line must not.
        with self.assertRaisesRegex(ValueError, secret):
            evidence.strict_outcome(data["results"][0])
        for index, value in enumerate(malformed):
            path = self.tmp / f"malformed-{index}.json"
            path.write_text(json.dumps(value))
            with self.subTest(index):
                code, output = self.cli(policies, path)
                self.assertEqual(code, 2)
                self.assertTrue(output.rstrip().endswith("error: batches or reports failed validation"))
                self.assertNotIn(secret, output)
                self.assertNotIn("Traceback", output)


if __name__ == "__main__":
    unittest.main()
