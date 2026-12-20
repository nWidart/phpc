"""Reviewed second-batch expectation-only comparisons and unexecuted cases (#460).

Exact Linux evidence keeps each outcome, earns no credit and only stops the
row being unexpected. The twelve second batches are not registered. These
tests add them to the registry in memory only, with synthetic driver reports.
"""
from collections import Counter
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import certify
import distributed as dist
import reviewed
import second_batches
import targeted
import test_refusals
import test_reviewed
from reviewed import evidence
from test_census import encode, report, REVISION

STAGES = evidence.STAGES
PINS = evidence.EXPECTATION_ONLY
UNSTABLE = evidence.UNREPEATABLE_EXPECTATIONS
# The macOS review in #450 and the Linux probe in #453 counted these per batch.
EXPECTED = {name: unexpected.get("expectation_only", 0) for name, (_, unexpected, _) in second_batches.MACOS.items()}
UNEXECUTED = {
    "Zend/tests/traits/constant_016.phpt": "1025c3a651cbd984d4de9397f1b9f6ad03923864a4dfbc7f22cc4c03ccfc0e04",
    "ext/dom/tests/gh17145.phpt": "7d0986754e0eb6907b3f2f260410a025f3aa882ab7f1a1129982987fa833b9f4",
    "ext/standard/tests/password/password_get_info_argon2.phpt":
        "4eb9cabc80bd62d4516ce1937ec0453a26fc5d6da042926e3b3e1fed6fa70d41",
    "ext/standard/tests/password/password_hash_error_argon2.phpt":
        "7335652ee4e9328b2e40196323987d1a4a3ac75d15c7eae58892102845c2ad08",
}
PATH = "Zend/tests/magic_const_in_global_scope.phpt"
OTHER = "ext/spl/tests/bug46051.phpt"
manifest = test_refusals.manifest
synthetic = test_refusals.synthetic


def pinned(path):
    return dict(zip(STAGES, PINS[path].transcripts))


def matched(path, stock_exit, transcripts):
    """The driver row of an expectation-only comparison: both targets met the PHPT pattern."""
    preview = "stock b'string(52) \"/tmp/x.php\"', got b'string(23) \"/__phpc__/x.php\"'"
    return dict(status="FAIL", stock_exit=stock_exit, run="PASS", vm="FAIL", embedded="FAIL",
                expectations=dict(vm="MATCH", embedded="MATCH"),
                reason=f"vm stdout byte 7, {preview} | embedded stdout byte 7, {preview}",
                transcripts=transcripts)


def unexecuted(path):
    outcome, reason = reviewed.UNEXECUTED[path]
    return dict(status=outcome.upper(), reason=reason)


class PinTests(unittest.TestCase):
    def test_pins_are_the_repeatable_expectation_only_results_of_unregistered_batches(self):
        self.assertEqual((len(PINS), len(UNSTABLE)), (23, 5))
        self.assertFalse(PINS.keys() & UNSTABLE)
        self.assertEqual(sum(EXPECTED.values()), 28)
        owners = Counter()
        for name in second_batches.BATCHES:
            pins = manifest(name)
            for path in pins.keys() & (PINS.keys() | UNSTABLE):
                owners[name] += 1
                if path in PINS:
                    self.assertEqual(PINS[path].phpt_sha256, pins[path])
        self.assertEqual(+owners, +Counter(EXPECTED))
        for pin in PINS.values():
            self.assertIn(pin.stock_exit, (0, 255))
            self.assertEqual(len(set(pin.transcripts)), 4)
            self.assertTrue(all(map(evidence.digest, pin.transcripts)))
        self.assertEqual(Counter(pin.stock_exit for pin in PINS.values()), {0: 22, 255: 1})
        self.assertEqual(evidence.EXPECTATION_SDK, dist.SDK)
        registered = {line.split("  ", 1)[1] for policy in evidence.SELECTIONS.values()
                      for line in policy.manifest.read_text().splitlines()}
        self.assertFalse(registered & (PINS.keys() | UNSTABLE | UNEXECUTED.keys()))

    def test_pins_stay_separate_from_every_other_exception(self):
        others = (evidence.KNOWN_FAILURES, evidence.REFUSALS, evidence.XFAILS, evidence.UNSEEDED,
                  evidence.EXTERNAL_SOURCES, reviewed.REJECTIONS, reviewed.DUMPS, reviewed.UNEXECUTED)
        for table in others:
            self.assertFalse(set(table) & (PINS.keys() | UNSTABLE))
        self.assertLessEqual(PINS.keys(), evidence.COMPLETE_EVIDENCE)
        self.assertFalse(UNSTABLE & evidence.COMPLETE_EVIDENCE)

    def test_unexecuted_reasons_reproduce_the_linux_row_hashes(self):
        # #453 publishes no reason text. Its row_sha256 hashes the complete
        # driver row, which for an unexecuted case holds only these fields.
        owned = {}
        for name in second_batches.BATCHES:
            owned.update(manifest(name))
        self.assertLessEqual(UNEXECUTED.keys(), reviewed.UNEXECUTED.keys())
        for path, row_sha256 in UNEXECUTED.items():
            status = reviewed.UNEXECUTED[path][0].upper()
            row = dict(test=path, sha256=owned[path], status=status, verdict=status,
                       reason=reviewed.UNEXECUTED[path][1])
            self.assertEqual(second_batches.fingerprint(row), row_sha256, path)
            self.assertNotEqual(second_batches.fingerprint(dict(row, reason=row["reason"] + ".")), row_sha256)

    @unittest.skipUnless(os.environ.get("PHPC_EXCEPTION_EVIDENCE"),
                         "set PHPC_EXCEPTION_EVIDENCE to the private #453 artifact and release checkout")
    def test_pins_equal_the_linux_artifact_and_release(self):
        # second-batches.json from #453 and a checkout of the php-8.4.29 tag under php-src/.
        root = Path(os.environ["PHPC_EXCEPTION_EVIDENCE"])
        linux = second_batches.check_public(json.loads((root / "second-batches.json").read_bytes()))
        self.assertEqual((linux["status"], linux["identity"]["sdk"]["version"]), ("complete", evidence.EXPECTATION_SDK))
        cases = {case["test"]: case for case in linux["cases"] if case["outcome"] == "expectation_only"}
        self.assertEqual(cases.keys(), PINS.keys() | UNSTABLE)
        for path, case in cases.items():
            self.assertEqual((case["status"], case["verdict"], case["modes"], case["expectations"],
                              case["pack_diagnostic"], case["xfail"]),
                             ("FAIL", "EXPECTATION_MATCH", dict(run="PASS", vm="FAIL", embedded="FAIL"),
                              dict(run=None, vm="MATCH", embedded="MATCH"), None, False))
            if path in PINS:
                self.assertEqual((case["sha256"], case["stock_exit"], case["transcripts"]),
                                 (PINS[path].phpt_sha256, PINS[path].stock_exit, pinned(path)))
        skipped = {case["test"]: case for case in linux["cases"] if case["outcome"] in ("skip", "unsupported")}
        self.assertEqual({path: case["row_sha256"] for path, case in skipped.items()}, UNEXECUTED)
        self.assertTrue(all(reviewed.UNEXECUTED[path][0] == case["outcome"] for path, case in skipped.items()))
        source = root / "php-src"
        self.assertEqual(subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip(),
                         evidence.RELEASES[reviewed.VERSION][0])
        for path, case in {**cases, **skipped}.items():
            blob = subprocess.check_output(["git", "-C", source, "show", f"HEAD:{path}"])
            self.assertEqual(hashlib.sha256(blob).hexdigest(), case["sha256"], path)


class ExceptionTests(test_refusals.SecondBatchFixture, unittest.TestCase):
    """The census, distributed merge and certificate with every second batch registered in memory."""
    batches = dict(second_batches.BATCHES)

    def setUp(self):
        super().setUp()
        for path, row in self.rows.items():
            if path in PINS:
                row.update(matched(path, PINS[path].stock_exit, pinned(path)))
            elif path in UNEXECUTED:
                row.clear()
                row.update(test=path, sha256=self.fixture.pins[path], **unexecuted(path))
            elif path in evidence.XFAILS:
                reason = evidence.XFAILS[path].reason
                row.update(status="FAIL", xfail=reason, stock_expectation="DIFFER", reason=f"XFAIL {reason}")

    def pattern_rows(self, result):
        return {row["test"]: row for row in result["results"] if row["test"] in PINS.keys() | UNSTABLE}

    def test_exact_comparisons_stay_expectation_only_without_credit(self):
        result = self.census()
        self.assertEqual(result["status"], "ok")
        rows = self.pattern_rows(result)
        self.assertEqual(rows.keys(), PINS.keys() | UNSTABLE)
        for path in PINS:
            self.assertEqual(rows[path], dict(test=path, selection=rows[path]["selection"], outcome="expectation_only",
                                              unexpected=False, run="PASS", vm="FAIL", embedded="FAIL",
                                              transcripts=pinned(path)))
        counts = result["counts"]
        self.assertEqual(counts["expectation_only"], 23)
        # A pattern match is a tested comparison that failed, never a strict match.
        self.assertEqual(result["verified_coverage"]["matches"], counts["pass"])
        self.assertEqual(result["tested_agreement"]["total"],
                         counts["pass"] + counts["comparison_failure"] + counts["expectation_only"])
        for path, (outcome, _) in reviewed.UNEXECUTED.items():
            if path in UNEXECUTED:
                row = next(r for r in result["results"] if r["test"] == path)
                self.assertEqual((row["outcome"], row["unexpected"], row["run"], row["vm"], row["embedded"]),
                                 (outcome, False, None, None, None))
        self.assertEqual((counts["skip"], counts["unsupported"]), (3, 1))
        certificate = certify.certificate(result, REVISION)
        self.assertEqual((certificate["matches"], certificate["expectation_only"], certificate["known_failures"],
                          certificate["refusals"]), (counts["pass"], 23, 20, 257))

    def test_unrepeatable_results_stay_unexpected(self):
        # Even exact-looking rows with complete digests are never accepted for these paths.
        for path in UNSTABLE:
            self.rows[path].update(matched(path, 255, {stage: synthetic(path, stage) for stage in STAGES}))
        result = self.census()
        self.assertEqual(result["status"], "regression")
        rows = self.pattern_rows(result)
        self.assertTrue(all(rows[p]["outcome"] == "expectation_only" and rows[p]["unexpected"] for p in UNSTABLE))
        self.assertTrue(all("transcripts" not in rows[p] for p in UNSTABLE))
        self.assertTrue(all(not rows[p]["unexpected"] for p in PINS))
        with self.assertRaisesRegex(ValueError, "gate"):
            certify.certificate(result, REVISION)

    def test_changed_missing_or_relabeled_evidence_blocks(self):
        good = deepcopy(self.rows[PATH])
        pins = pinned(PATH)
        mismatch = good["reason"].replace("vm stdout byte 7", "vm exit 1 (stock 0)")
        variants = {
            "stock digest": dict(transcripts=dict(pins, stock=synthetic(PATH, "stock", "x"))),
            "run digest": dict(transcripts=dict(pins, run=synthetic(PATH, "run", "x"))),
            "vm digest": dict(transcripts=dict(pins, vm=synthetic(PATH, "vm", "x"))),
            "embedded digest": dict(transcripts=dict(pins, embedded=synthetic(PATH, "embedded", "x"))),
            "swapped targets": dict(transcripts=dict(pins, vm=pins["embedded"], embedded=pins["vm"])),
            "other path digests": dict(transcripts=pinned(OTHER)),
            "stock exit": dict(stock_exit=255),
            "pattern missed": dict(expectations=dict(vm="DIFFER", embedded="MATCH")),
            "one target matched": dict(expectations=dict(vm="MATCH")),
            "exit differs": dict(expectations={}, reason=mismatch),
            "run failed": dict(run="FAIL", reason="run stdout byte 1, x | " + good["reason"]),
            "vm timeout": dict(expectations=dict(embedded="MATCH"),
                               transcripts={k: v for k, v in pins.items() if k != "vm"},
                               reason="vm timed out after 30s | " + good["reason"].split(" | ")[1]),
        }
        for label, change in variants.items():
            self.rows[PATH].clear()
            self.rows[PATH].update(deepcopy(good), **change)
            with self.subTest(label):
                result = self.census()
                row = self.pattern_rows(result)[PATH]
                self.assertTrue(row["unexpected"])
                self.assertNotEqual(row["outcome"], "pass")
                self.assertEqual(result["status"], "regression")
                with self.assertRaisesRegex(ValueError, "gate"):
                    certify.certificate(result, REVISION)
        self.rows[PATH].clear()
        self.rows[PATH].update(good)
        # Reports without digests keep every pinned comparison unexpected.
        result = reviewed.public_census(".", REVISION, self.reports(digests=False))
        self.assertEqual(result["status"], "regression")
        rows = self.pattern_rows(result)
        self.assertTrue(all(rows[p]["unexpected"] and rows[p]["outcome"] == "expectation_only" for p in PINS))
        self.assertTrue(all(rows[p]["transcripts"] == dict.fromkeys(STAGES) for p in PINS))

    def test_acceptance_is_bound_to_path_hash_sdk_and_shape(self):
        row = dict(self.rows[PATH], test=PATH, verdict="EXPECTATION_MATCH")
        self.assertEqual(evidence.classify(row), "expectation_only")
        self.assertTrue(reviewed.accepted(row, "expectation_only", dist.SDK))
        rejected = [
            (row, "expectation_only", None),
            (row, "expectation_only", "phpc-8.4.29-darwin-aarch64-v2"),
            (row, "comparison_failure", dist.SDK),
            (row, "harness_error", dist.SDK),
            (dict(row, sha256="0" * 64), "expectation_only", dist.SDK),
            (dict(row, test=OTHER), "expectation_only", dist.SDK),
            (dict(row, status="PASS"), "expectation_only", dist.SDK),
            (dict(row, verdict="FAIL"), "expectation_only", dist.SDK),
            (dict(row, pack_diagnostic="MATCH"), "expectation_only", dist.SDK),
            (dict(row, link_diagnostic="MATCH"), "expectation_only", dist.SDK),
            (dict(row, xfail="x", stock_expectation="DIFFER"), "expectation_only", dist.SDK),
            (dict(row, source_sha256="0" * 64), "expectation_only", dist.SDK),
            (dict(row, transcripts=dict(row["transcripts"], embedded=None)), "expectation_only", dist.SDK),
            ({k: v for k, v in row.items() if k != "transcripts"}, "expectation_only", dist.SDK),
            ({k: v for k, v in row.items() if k != "expectations"}, "expectation_only", dist.SDK),
        ]
        for value, outcome, sdk in rejected:
            with self.subTest(outcome=outcome, sdk=sdk):
                self.assertFalse(reviewed.accepted(value, outcome, sdk))

    def test_genuine_fix_passes_only_with_new_target_transcripts(self):
        self.rows[PATH].update(status="PASS", vm="PASS", embedded="PASS",
                               transcripts={stage: synthetic(PATH, stage, "fixed") for stage in STAGES})
        for key in ("reason", "expectations"):
            del self.rows[PATH][key]
        self.rows[PATH]["stock_exit"] = 0
        result = self.census()
        row = self.pattern_rows(result)[PATH]
        self.assertEqual((row["outcome"], row["unexpected"]), ("pass", False))
        self.assertEqual(certify.certificate(result, REVISION)["expectation_only"], 22)
        # A pass that still printed a reviewed target transcript is stale.
        row = dict(self.rows[PATH], verdict="PASS")
        for stage in ("vm", "embedded"):
            stale = dict(row, transcripts=dict(row["transcripts"], **{stage: pinned(PATH)[stage]}))
            with self.subTest(stage):
                self.assertFalse(reviewed.accepted(stale, "pass", dist.SDK))
        self.assertFalse(reviewed.accepted({k: v for k, v in row.items() if k != "transcripts"}, "pass", dist.SDK))
        # Without the SDK binding, an ordinary pass keeps its ordinary acceptance.
        self.assertTrue(reviewed.accepted(row, "pass"))

    def test_relabeled_or_forged_sanitized_evidence_is_rejected(self):
        raw = self.reports()
        candidate, batches = self.distributed(raw)
        skipped = "ext/dom/tests/gh17145.phpt"
        ordinary = next(p for p in self.rows if p not in evidence.COMPLETE_EVIDENCE and p not in reviewed.UNEXECUTED
                        and p not in evidence.XFAILS and p not in evidence.UNSEEDED)

        def owner(copy, path):
            return next(b["selections"][n]["rows"] for b in copy.values() for n in b["selections"]
                        if path in b["selections"][n]["rows"])

        edits = {
            "missing digests": (PATH, lambda row: row.pop("transcripts")),
            "changed vm": (PATH, lambda row: row["transcripts"].update(vm="0" * 64)),
            "changed stock": (PATH, lambda row: row["transcripts"].update(stock="0" * 64)),
            "reordered digests": (PATH, lambda row: row.update(transcripts=dict(reversed(row["transcripts"].items())))),
            "diagnostics": (PATH, lambda row: row.update(diagnostics=dict(pack=None, link=None))),
            "relabeled pass": (PATH, lambda row: row.update(outcome="pass")),
            "forged pass": (PATH, lambda row: row.update(outcome="pass", vm="PASS", embedded="PASS")),
            "relabeled failure": (PATH, lambda row: row.update(outcome="comparison_failure")),
            "relabeled diagnostic": (PATH, lambda row: row.update(outcome="diagnostic_only")),
            "digests on unstable path": (sorted(UNSTABLE)[0],
                                         lambda row: row.update(transcripts=dict.fromkeys(STAGES))),
            "accepted unstable": (sorted(UNSTABLE)[0], lambda row: row.update(
                outcome="expectation_only", vm="FAIL", embedded="FAIL")),
            "accepted ordinary": (ordinary, lambda row: row.update(outcome="expectation_only", vm="FAIL",
                                                                   embedded="FAIL")),
            "relabeled skip": (skipped, lambda row: row.update(outcome="unsupported")),
            "executed skip": (skipped, lambda row: row.update(run="PASS", vm="PASS", embedded="PASS")),
        }
        for label, (path, edit) in edits.items():
            copy = deepcopy(batches)
            edit(owner(copy, path)[path])
            with self.subTest(label), self.assertRaises(ValueError), patch("builtins.print"):
                dist.merge(".", candidate, copy)

        with patch("builtins.print"):
            result, _ = dist.merge(".", candidate, batches)
        index = next(i for i, row in enumerate(result["results"]) if row["test"] == PATH)
        skip = next(i for i, row in enumerate(result["results"]) if row["test"] == skipped)
        forged = {
            "missing transcript evidence": (index, lambda row: row.pop("transcripts")),
            "unrecognized expectation-only comparison": (index, lambda row: row["transcripts"].update(run="0" * 64)),
            "reviewed failure transcripts": (index, lambda row: row.update(outcome="pass", vm="PASS",
                                                                           embedded="PASS")),
            "unrecognized known failure": (index, lambda row: row.update(outcome="comparison_failure")),
            "unrecognized exception": (skip, lambda row: row.update(outcome="unsupported")),
            "unexpected result": (index, lambda row: row.update(unexpected=True)),
        }
        for message, (position, edit) in forged.items():
            data = deepcopy(result)
            edit(data["results"][position])
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                certify.certificate(data, REVISION)
        data = deepcopy(result)
        row = next(row for row in data["results"] if row["test"] == sorted(UNSTABLE)[0])
        row.update(outcome="expectation_only", vm="FAIL", embedded="FAIL")
        with self.assertRaisesRegex(ValueError, "unrecognized exception"):
            certify.certificate(data, REVISION)

    def test_runner_and_targeted_batches_request_digests(self):
        result = subprocess.CompletedProcess([], 0, encode(dict(summary=dict(FAIL=0, PASS=1))))
        with patch.object(subprocess, "run", return_value=result) as run, patch("builtins.print"):
            reviewed.run_selection("spl-extra-2", sorted(self.manifests["spl-extra-2"]), "/tmp/cases", REVISION)
        self.assertEqual(run.call_args.args[0].count("--transcript-digests"), 1)
        self.assertTrue(targeted.digests("all", [OTHER]))
        self.assertFalse(targeted.digests("run-vm", [OTHER]))
        self.assertFalse(targeted.digests("all", sorted(UNSTABLE | UNEXECUTED.keys())))
        self.assertLessEqual(PINS.keys() | UNEXECUTED.keys(), targeted.EXCEPTIONS)

    def test_targeted_check_accepts_only_exact_evidence(self):
        cases = {path: dict(sha256=self.fixture.pins[path], selection="spl-extra-2", embedded=True)
                 for path in self.manifests["spl-extra-2"]}
        paths = sorted(cases)
        spl = {path: self.rows[path] for path in paths}

        def driver(edit=None, sdk=dist.SDK, digests=True):
            rows = deepcopy(list(spl.values()))
            for row in rows:
                if row["test"] == OTHER and edit:
                    edit(row)
            data = report("spl-extra-2", rows)
            data.update(jobs=2, timeout=45, transcript_digests=True)
            data["runtime"]["machine"] = "aarch64"
            data["sdk"]["version"] = sdk
            if not digests:
                del data["transcript_digests"]
                for row in data["results"]:
                    row.pop("transcripts", None)
            identity = {k: data[k] for k in ("runtime", "phpc_sha256", "sdk")}
            return {r["test"]: r for r in targeted.check(data, "all", paths, cases, REVISION, identity)}

        rows = driver()
        self.assertEqual(rows[OTHER], dict(test=OTHER, selection="spl-extra-2", outcome="expectation_only",
                                           unexpected=False, run="PASS", vm="FAIL", embedded="FAIL",
                                           transcripts=pinned(OTHER)))
        for label, edit in {"vm digest": lambda r: r["transcripts"].update(vm="0" * 64),
                            "stock exit": lambda r: r.update(stock_exit=255)}.items():
            with self.subTest(label):
                self.assertTrue(driver(edit)[OTHER]["unexpected"])
        # Another SDK or a report without digests fails the whole batch.
        with self.assertRaisesRegex(ValueError, "wrong SDK"):
            driver(sdk="phpc-8.4.29-darwin-aarch64-v2")
        with self.assertRaisesRegex(ValueError, "unexpected driver profile"):
            driver(digests=False)

    def test_historical_probe_and_macos_preflight_keep_their_unexpected_counts(self):
        # The #453 probe and the macOS preflight check acceptance without the
        # Linux SDK. The newly reviewed unexecuted cases stay unexpected there,
        # so the frozen #450 counts still describe the probe's output.
        raw = self.reports()
        policies = second_batches.policies()
        for name in ("dom-extra-2", "standard-values-2", "zend-features-n-z-2"):
            _, cases = second_batches.sanitize(name, raw[name], self.manifests[name], policies[name], REVISION)
            own = [case for case in cases if case["test"] in UNEXECUTED]
            unexpected = second_batches.MACOS[name][1]
            with self.subTest(name):
                self.assertTrue(own and all(case["unexpected"] for case in own))
                self.assertEqual(Counter(case["outcome"] for case in own),
                                 {k: v for k, v in unexpected.items() if k in ("skip", "unsupported")})
        for path in UNEXECUTED:
            row = dict(test=path, sha256=self.fixture.pins[path], **unexecuted(path))
            outcome = reviewed.UNEXECUTED[path][0]
            self.assertFalse(reviewed.accepted(row, outcome))
            self.assertFalse(reviewed.accepted(row, outcome, "phpc-8.4.29-darwin-aarch64-v2"))
            self.assertTrue(reviewed.accepted(row, outcome, dist.SDK))

    def test_targeted_full_batch_without_digests_accepts_reviewed_unexecuted_cases(self):
        # A sample without pinned comparisons requests no digests.
        paths = sorted(p for p in self.manifests["standard-values-2"] if p not in evidence.COMPLETE_EVIDENCE)
        cases = {path: dict(sha256=self.fixture.pins[path], selection="standard-values-2", embedded=True)
                 for path in paths}
        rows = [{k: v for k, v in self.rows[path].items() if k != "transcripts"} for path in paths]
        data = report("standard-values-2", rows)
        data.update(jobs=2, timeout=45)
        data["runtime"]["machine"] = "aarch64"
        data["sdk"]["version"] = dist.SDK
        self.assertFalse(targeted.digests("all", paths))
        identity = {k: data[k] for k in ("runtime", "phpc_sha256", "sdk")}
        results = {r["test"]: r for r in targeted.check(data, "all", paths, cases, REVISION, identity)}
        skipped = UNEXECUTED.keys() & results.keys()
        self.assertEqual(len(skipped), 2)
        for path in skipped:
            self.assertEqual((results[path]["outcome"], results[path]["unexpected"]), ("skip", False))
        self.assertFalse(any(r["unexpected"] for r in results.values()))

    def test_second_batch_probe_keeps_pinned_comparisons_unexpected(self):
        # The probe checks acceptance without the SDK binding, so exact digests change nothing there.
        raw = self.reports()
        name = "core-extensions-2"
        policy = second_batches.policies()[name]
        _, cases = second_batches.sanitize(name, raw[name], self.manifests[name], policy, REVISION)
        patterns = [case for case in cases if case["test"] in PINS]
        self.assertEqual(len(patterns), EXPECTED[name])
        self.assertTrue(all(c["outcome"] == "expectation_only" and c["unexpected"] for c in patterns))



if __name__ == "__main__":
    unittest.main()
