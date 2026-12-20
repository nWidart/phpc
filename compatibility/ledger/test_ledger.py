"""Synthetic driver evidence and a frozen test inventory. Never execute PHP."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import ledger
from ledger import evidence, inventory
from render import render
from test_census import COMPILER, REVISION, VERSION, encode, report


class LedgerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.pins = {"sapi/cli/unknown.phpt": COMPILER}
        self.inputs = {}
        self.claims = []
        for name in ("upstream", "stdlib"):
            manifest = evidence.SELECTIONS[name][0]
            self.claims.append(("reviewed", manifest))
            rows = []
            for line in manifest.read_text().splitlines():
                digest, path = line.split("  ", 1)
                self.pins[path] = digest
                rows.append(dict(test=path, sha256=digest, status="PASS", stock_exit=0,
                                 run="PASS", vm="PASS", embedded="PASS"))
            self.inputs[name] = rows
        self.manifest = self.root / f"php-{VERSION}.shards"
        self.manifest.write_bytes(inventory.manifest(VERSION, self.pins))
        for stub in (patch.object(inventory, "HERE", self.root),
                     patch.object(inventory, "scan", return_value=self.pins)):
            stub.start()
            self.addCleanup(stub.stop)
        self.trust = evidence.census(VERSION, ".", REVISION, self.reports())

    def reports(self):
        return {name: encode(report(name, rows)) for name, rows in self.inputs.items()}

    def snapshot(self, **kwargs):
        return ledger.build(VERSION, ".", self.trust, self.reports(), **kwargs)

    def test_rerun_replaces_credit_even_with_old_trusted_totals(self):
        del self.inputs["upstream"]
        before = self.snapshot()
        row = self.inputs["stdlib"][0]
        row.update(status="FAIL", vm="FAIL", reason="vm exit 1 (stock 0)")
        after = self.snapshot()
        self.assertEqual(before["totals"]["strict"]["verified_coverage"], evidence.ratio(64, 147))
        self.assertEqual(after["totals"]["strict"]["verified_coverage"], evidence.ratio(63, 147))
        self.assertEqual(after["totals"]["strict"]["tested_agreement"], evidence.ratio(63, 64))
        self.assertEqual(after["totals"]["vm"]["counts"]["comparison_failure"], 1)
        self.assertEqual(after["totals"]["embedded"]["counts"]["pass"], 64)
        self.assertEqual(self.snapshot(), after)
        # Recomputed driver totals cannot hide the loss of a failing path.
        self.inputs["stdlib"].pop(0)
        with self.assertRaisesRegex(ValueError, "complete reviewed selection"):
            self.snapshot()

    def test_external_source_requires_reviewed_hash(self):
        before = self.snapshot()["totals"]
        shared = {r["test"] for r in self.inputs["upstream"]}
        index, row = next((i, dict(r)) for i, r in enumerate(self.inputs["stdlib"])
                          if r["test"] not in shared)
        sibling = row["test"].rpartition("/")[0] + "/source.inc"
        trusted = {row["test"]: evidence.External(row["sha256"], sibling, "e" * 64)}
        with patch.dict(evidence.EXTERNAL_SOURCES, trusted, clear=True):
            with self.assertRaisesRegex(ValueError, "external source"):
                ledger.project(row)
            with self.assertRaisesRegex(ValueError, "external source"):
                ledger.project(dict(row, source_sha256="f" * 64))
            self.assertEqual(ledger.project(dict(row, source_sha256="e" * 64))["strict"], "pass")
            self.inputs["stdlib"][index]["source_sha256"] = "e" * 64
            with patch.object(evidence, "release_digest", return_value="e" * 64):
                self.assertEqual(self.snapshot()["totals"], before)
            with patch.object(evidence, "release_digest", return_value="f" * 64), \
                    self.assertRaisesRegex(ValueError, "differs from php-8.4.29"):
                self.snapshot()
        with self.assertRaisesRegex(ValueError, "unreviewed external source"):
            ledger.project(dict(row, source_sha256="e" * 64))

    def test_upstream_xfail_earns_no_mode_credit(self):
        path = "ext/spl/tests/gh10519.phpt"
        xfail = evidence.XFAILS[path]
        row = dict(test=path, sha256=xfail.phpt_sha256, status="FAIL", reason=f"XFAIL {xfail.reason}",
                   verdict="XFAIL", xfail=xfail.reason, stock_expectation="DIFFER", stock_exit=0,
                   run="PASS", vm="PASS", embedded="PASS")
        self.assertEqual(ledger.project(row), dict.fromkeys(ledger.VIEWS, "xfail"))
        summary = ledger.summarize([path], {path: ledger.project(row)})
        for view in ledger.VIEWS:
            self.assertEqual(summary[view]["counts"]["xfail"], 1)
            self.assertEqual(summary[view]["verified_coverage"], evidence.ratio(0, 1))
            self.assertEqual(summary[view]["tested_agreement"], evidence.ratio(0, 0))

    def test_unseeded_diagnostic_earns_no_mode_credit(self):
        path = "ext/random/tests/03_randomizer/methods/getFloat_error.phpt"
        row = dict(test=path, sha256=evidence.UNSEEDED[path].phpt_sha256, status="FAIL",
                   verdict="EXPECTATION_MATCH", stock_exit=0, expectations={"vm": "MATCH"},
                   reason="vm stdout byte 536, stock b'float(1)', got b'float(1.0000000000000002)'",
                   run="PASS", vm="FAIL", embedded="PASS")
        chance = dict(test=path, sha256=row["sha256"], status="PASS", verdict="PASS", stock_exit=0,
                      run="PASS", vm="PASS", embedded="PASS")
        for case in (row, chance):
            self.assertEqual(ledger.project(case), dict.fromkeys(ledger.VIEWS, "diagnostic_only"))
            summary = ledger.summarize([path], {path: ledger.project(case)})
            for view in ledger.VIEWS:
                self.assertEqual(summary[view]["counts"]["diagnostic_only"], 1)
                self.assertEqual(summary[view]["verified_coverage"], evidence.ratio(0, 1))
                self.assertEqual(summary[view]["tested_agreement"], evidence.ratio(0, 0))
        self.assertIn("Unseeded diagnostic", render(self.snapshot()))

    def test_dropping_a_whole_selection_keeps_the_release_denominator(self):
        before = self.snapshot()
        del self.inputs["upstream"]
        after = self.snapshot()
        self.assertEqual(before["totals"]["strict"]["verified_coverage"], evidence.ratio(146, 147))
        self.assertEqual(after["totals"]["strict"]["verified_coverage"], evidence.ratio(64, 147))
        self.assertEqual(after["totals"]["strict"]["counts"]["unmeasured"], 83)
        self.assertEqual(after["suites"]["sapi/cli"]["strict"]["tested_agreement"], evidence.ratio(0, 0))

    def test_separate_modes_diagnostics_and_blockers(self):
        del self.inputs["upstream"]
        rows = self.inputs["stdlib"]
        rows[0].update(status="FAIL", stock_exit=255, vm="FAIL", pack_diagnostic="MATCH",
                       reason="vm pack exit 255, private diagnostic")
        rows[1].update(status="FAIL", vm="FAIL", embedded="FAIL", expectations={"vm": "MATCH"},
                       reason="vm stdout byte 3, private output | embedded exit 1 (stock 0)")
        rows[2].update(status="FAIL", embedded="FAIL", reason="embedded link timed out after 45s")
        for index, status in enumerate(("SKIP", "UNSUPPORTED", "FAIL"), 3):
            rows[index] = dict(test=rows[index]["test"], sha256=rows[index]["sha256"],
                               status=status, reason="private reason")
        result = self.snapshot()
        totals = result["totals"]
        self.assertEqual(totals["strict"]["counts"], {
            "pass": 58, "comparison_failure": 1, "expectation_only": 0, "xfail": 0, "diagnostic_only": 0,
            "matching_rejection": 1, "harness_error": 2, "skip": 1, "unsupported": 1, "unmeasured": 83})
        self.assertEqual(totals["strict"]["tested_agreement"], evidence.ratio(58, 59))
        self.assertEqual(totals["vm"]["tested_agreement"], evidence.ratio(59, 60))
        self.assertEqual(totals["vm"]["counts"]["expectation_only"], 1)
        self.assertEqual(totals["vm"]["counts"]["matching_rejection"], 1)
        self.assertEqual(totals["run"]["tested_agreement"], evidence.ratio(61, 61))
        self.assertEqual(totals["embedded"]["tested_agreement"], evidence.ratio(59, 60))
        self.assertNotIn("private", json.dumps(result))
        html = render(result)
        self.assertNotIn("private", html)
        self.assertIn("58/147", html)
        self.assertIn("58/59", html)
        self.assertIn("matching_rejection", html)
        self.assertIn("sapi/cli/unknown.phpt", html)

    def test_trust_manifest_and_complete_reports_required(self):
        for key in ledger.IDENTITY:
            with self.subTest(key=key), self.assertRaises(ValueError):
                ledger.build(VERSION, ".", dict(self.trust, **{key: "0" * 40}), self.reports())
        with self.assertRaises(ValueError):
            ledger.build(VERSION, ".", {}, self.reports())
        with self.assertRaises(ValueError):
            ledger.build(VERSION, ".", self.trust, {"stdlib": encode(self.trust)})
        with self.assertRaises(ValueError):
            ledger.build(VERSION, ".", self.trust, {})
        self.manifest.write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "frozen"):
            self.snapshot()

    def test_incompatible_profiles_cannot_pool_or_replace_trusted_runtime(self):
        reports = self.reports()
        data = json.loads(reports["stdlib"])
        other = deepcopy(data)
        for runtime in (other["runtime"], other["sdk"]["runtime"]):
            runtime.update(os="Darwin", machine="arm64")
        other["sdk"]["version"] = f"phpc-{VERSION}-darwin-aarch64-v2"
        for changed in (other, dict(data, baseline="host"), dict(data, phpc_sha256="7" * 64),
                        dict(data, sdk=dict(data["sdk"], registry_sha256="8" * 64))):
            for batch in ({"stdlib": encode(changed)}, dict(reports, stdlib=encode(changed))):
                with self.assertRaises(ValueError):
                    ledger.build(VERSION, ".", self.trust, batch)

    def test_release_identity_separates_even_identical_paths(self):
        version = "8.3.38"
        pins = {row["test"]: row["sha256"] for row in self.inputs["stdlib"]}
        (self.root / f"php-{version}.shards").write_bytes(inventory.manifest(version, pins))
        data = report("stdlib", self.inputs["stdlib"])
        data["version"] = version
        for runtime in (data["runtime"], data["sdk"]["runtime"]):
            runtime["version"] = runtime["modules"]["core"] = version
        data["sdk"]["version"] = f"phpc-{version}-linux-x86_64-v2"
        reports = {"stdlib": encode(data)}
        with patch.object(inventory, "scan", return_value=pins):
            trusted = evidence.census(version, ".", REVISION, reports)
            result = ledger.build(version, ".", trusted, reports)
            self.assertEqual(result["totals"]["strict"]["verified_coverage"], evidence.ratio(64, 64))
            with self.assertRaisesRegex(ValueError, "unexpected census identity"):
                ledger.build(version, ".", self.trust, reports)

    def test_conflicting_overlap_invalidates_stale_credit(self):
        upstream = {row["test"] for row in self.inputs["upstream"]}
        shared = next(row for row in self.inputs["stdlib"] if row["test"] in upstream)
        shared.update(status="FAIL", vm="FAIL", reason="vm exit 1 (stock 0)")
        with self.assertRaisesRegex(ValueError, "conflicting evidence"):
            self.snapshot()

    def test_disjoint_queue_with_conflicting_claims(self):
        result = self.snapshot(claims=self.claims * 2)
        self.assertEqual(result["conflicts"], {})
        self.assertEqual(result["owners"]["reviewed"]["strict"]["counts"]["pass"], 146)
        self.assertEqual(result["queue"]["sapi/cli/001"]["unclaimed"], ["sapi/cli/unknown.phpt"])
        claims = [("one", self.claims[0][1]), ("two", self.claims[1][1])]
        split = self.snapshot(claims=claims)
        self.assertEqual(split["totals"], result["totals"])
        self.assertEqual(len(split["conflicts"]), 8)
        self.assertTrue(all(names == ["one", "two"] for names in split["conflicts"].values()))
        self.assertEqual({name: views["strict"]["counts"]["pass"] for name, views in split["owners"].items()},
                         {"one": 82, "two": 56, "(conflict)": 8, "(unclaimed)": 0})
        paths = [p for shard in split["queue"].values()
                 for key in ("assigned", "unclaimed", "conflicts") for p in shard[key]]
        self.assertCountEqual(paths, list(self.pins))
        for bad in ("", COMPILER + "  ../outside.phpt", "0" * 64 + "  sapi/cli/unknown.phpt"):
            manifest = self.root / "bad.sha256"
            manifest.write_text(bad)
            with self.assertRaises(ValueError):
                self.snapshot(claims=[("bad", manifest)])

    def test_cli_replays_and_conflicts(self):
        trust = self.root / "trust.json"
        trust.write_bytes(encode(self.trust))
        args = ["ledger.py", VERSION, ".", "--trust", str(trust)]
        for name, raw in self.reports().items():
            file = self.root / name
            file.write_bytes(raw)
            args.extend(["--report", name, str(file)])

        def invoke(argv, status):
            output = io.StringIO()
            with patch.object(sys, "argv", argv), redirect_stdout(output):
                self.assertEqual(ledger.main(), status)
            return json.loads(output.getvalue())

        self.assertEqual(invoke(args, 0), invoke(args + args[-3:], 0))
        for _, manifest in self.claims:
            args.extend(["--claim", manifest.stem, str(manifest)])
        self.assertEqual(len(invoke(args, 1)["conflicts"]), 8)
        stale = self.root / "stale"
        stale.write_bytes((self.root / "stdlib").read_bytes() + b" ")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            invoke(args + ["--report", "stdlib", str(stale)], 2)
        self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
