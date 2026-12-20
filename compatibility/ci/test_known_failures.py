"""Known Linux comparison failures: exact evidence, no credit, no relabeling.

The 20 zend-direct-f-z-2 script reads are not registered. These tests add
the batch to the registry in memory only, with synthetic driver reports.
"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import certify
import distributed as dist
import reviewed
import second_batches
import test_reviewed
from reviewed import evidence
from test_census import encode, report, REVISION

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shards" / "zend-direct-f-z-2"))
import probe  # noqa: E402
import transcripts as macos  # noqa: E402

NAME = "zend-direct-f-z-2"
STAGES = evidence.STAGES
KNOWN = evidence.KNOWN_FAILURES


def synthetic(path, stage, salt=""):
    return hashlib.sha256(f"{path}\0{stage}\0{salt}".encode()).hexdigest()


def pinned(path):
    return dict(zip(STAGES, KNOWN[path].transcripts))


def failure(path):
    return dict(status="FAIL", stock_exit=0, run="PASS", vm="FAIL", embedded="FAIL",
                reason="vm stdout byte 40, expected b'a', got b'b' | embedded stdout byte 40, expected b'a', got b'b'",
                transcripts=pinned(path))


class ReviewedPinTests(unittest.TestCase):
    def test_pins_are_bound_to_audited_release_hashes_and_both_linux_runs(self):
        manifest = macos.manifest()
        self.assertEqual(KNOWN.keys(), macos.PINS.keys())
        self.assertEqual(len(KNOWN), 20)
        self.assertEqual(evidence.KNOWN_FAILURE_SDK, dist.SDK)
        self.assertEqual(hashlib.sha256(macos.MANIFEST.read_bytes()).hexdigest(), second_batches.BATCHES[NAME][1])
        differences = set()
        for path, known in KNOWN.items():
            self.assertEqual(known.phpt_sha256, manifest[path])
            self.assertEqual(len(set(known.transcripts)), len(STAGES))
            differences |= {(path, stage) for stage, linux, darwin
                            in zip(STAGES, known.transcripts, macos.PINS[path]) if linux != darwin}
        # Linux and macOS printed the same transcripts, except stock and run for 017.
        self.assertEqual(differences, {("Zend/tests/017.phpt", "stock"), ("Zend/tests/017.phpt", "run")})

    @unittest.skipUnless(os.environ.get("PHPC_KNOWN_FAILURE_ARTIFACTS"), "needs the two Linux artifacts")
    def test_pins_equal_both_linux_artifacts(self):
        # source-read-probe.json from #449 and second-batches.json from #453.
        root = Path(os.environ["PHPC_KNOWN_FAILURE_ARTIFACTS"])
        runs = (probe.check_public(json.loads((root / "source-read-probe.json").read_bytes())),
                second_batches.check_public(json.loads((root / "second-batches.json").read_bytes())))
        self.assertEqual([run["revision"] for run in runs], ["da5c63440e8d75571f45fc7694518da787d774da",
                                                             "ff215ea048f887ea8d52f7b54a132b2de52716bd"])
        probe_cases = {case["test"]: case for case in runs[0]["cases"]}
        batch_cases = {case["test"]: case for case in runs[1]["cases"] if case["test"] in KNOWN}
        for run in runs:
            self.assertEqual(run["status"], "complete")
            self.assertEqual(run["identity"]["sdk"]["version"], evidence.KNOWN_FAILURE_SDK)
        for path in KNOWN:
            with self.subTest(path):
                self.assertEqual(probe_cases[path]["transcripts"], pinned(path))
                self.assertEqual(batch_cases[path]["transcripts"], pinned(path))
                self.assertEqual((batch_cases[path]["sha256"], batch_cases[path]["outcome"],
                                  batch_cases[path]["modes"], batch_cases[path]["stock_exit"]),
                                 (KNOWN[path].phpt_sha256, "comparison_failure",
                                  dict(run="PASS", vm="FAIL", embedded="FAIL"), 0))
        self.assertEqual(sum(case["outcome"] == "comparison_failure" for case in runs[1]["cases"]), len(KNOWN))

    def test_no_known_failure_is_registered(self):
        registered = {line.split("  ", 1)[1] for policy in evidence.SELECTIONS.values()
                      for line in policy.manifest.read_text().splitlines()}
        self.assertNotIn(NAME, evidence.SELECTIONS)
        self.assertFalse(registered & KNOWN.keys())


class KnownFailureTests(unittest.TestCase):
    def setUp(self):
        size, sha256 = second_batches.BATCHES[NAME]
        registry = patch.dict(evidence.SELECTIONS, {NAME: evidence.scoped(NAME, size, sha256)})
        registry.start()
        self.addCleanup(registry.stop)
        fixture = test_reviewed.ReviewedTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        # Certification checks the entire release denominator, including unmeasured paths.
        total = evidence.RELEASES[reviewed.VERSION][1]
        fixture.pins.update({f"other-{i}.phpt": "a" * 64 for i in range(total - len(fixture.pins))})
        self.rows = {row["test"]: row for row in fixture.inputs[NAME]}
        self.assertLessEqual(KNOWN.keys(), self.rows.keys())
        for path, row in self.rows.items():
            row["transcripts"] = {stage: synthetic(path, stage) for stage in STAGES}
            if path in evidence.EXTERNAL_SOURCES:
                row["source_sha256"] = evidence.EXTERNAL_SOURCES[path].sha256
            if path in KNOWN:
                row.update(failure(path))
        external = {source.path: source.sha256 for source in evidence.EXTERNAL_SOURCES.values()}
        release = patch.object(evidence, "release_digest", side_effect=lambda repo, version, path: external[path])
        release.start()
        self.addCleanup(release.stop)
        self.manifests = evidence.reviewed_manifests(reviewed.VERSION, fixture.pins, evidence.SELECTIONS)

    def reports(self, digests=True):
        raw = {}
        for name, rows in self.fixture.inputs.items():
            if name == NAME and not digests:
                rows = [{k: v for k, v in row.items() if k != "transcripts"} for row in rows]
            data = report(name, rows)
            data["runtime"]["machine"] = "aarch64"
            data["sdk"]["version"] = dist.SDK
            if name == NAME and digests:
                data["transcript_digests"] = True
            raw[name] = encode(data)
        return raw

    def candidate(self, raw):
        data = evidence.decode(raw["upstream"])
        return dict(revision=REVISION, image="sha256:" + "f" * 64, phpc_sha256=data["phpc_sha256"],
                    sdk_fingerprint=dist.fingerprint(data["sdk"]), groups=dist.schedule({}))

    def distributed(self, raw):
        candidate = self.candidate(raw)
        with patch.object(dist.reviewed, "stage_cases", return_value=self.manifests), \
                patch.object(dist.reviewed, "run_selection", side_effect=lambda name, *args: raw[name]), \
                patch("builtins.print"):
            batches = {i: dist.worker(".", candidate, i) for i in range(len(candidate["groups"]))}
        return candidate, batches

    def census(self, digests=True):
        raw = self.reports(digests)
        result = reviewed.public_census(".", REVISION, raw)
        candidate, batches = self.distributed(raw)
        with patch("builtins.print"):
            merged, _ = dist.merge(".", candidate, batches)
        self.assertEqual(merged, result)
        return result

    def known_rows(self, result):
        return {row["test"]: row for row in result["results"] if row["test"] in KNOWN}

    def test_exact_failures_stay_failures_in_the_denominator_without_credit(self):
        result = self.census()
        self.assertEqual(result["status"], "ok")
        for path, row in self.known_rows(result).items():
            self.assertEqual(row, dict(test=path, selection=NAME, outcome="comparison_failure", unexpected=False,
                                       run="PASS", vm="FAIL", embedded="FAIL", transcripts=pinned(path)))
        counts = result["counts"]
        self.assertEqual(counts["comparison_failure"], 20)
        self.assertEqual(result["verified_coverage"]["matches"], counts["pass"])
        self.assertEqual(result["tested_agreement"]["total"], counts["pass"] + 20)
        # Only known failure and refusal paths carry digests in the public census.
        self.assertEqual({row["test"] for row in result["results"] if "transcripts" in row},
                         evidence.COMPLETE_EVIDENCE & self.rows.keys())
        certificate = certify.certificate(result, REVISION)
        self.assertEqual((certificate["matches"], certificate["known_failures"]), (counts["pass"], 20))

    def test_genuine_fix_keeps_its_strict_pass(self):
        path = "Zend/tests/settype_int.phpt"
        self.rows[path].update(status="PASS", vm="PASS", embedded="PASS",
                               transcripts={stage: synthetic(path, stage, "fixed") for stage in STAGES})
        del self.rows[path]["reason"]
        result = self.census()
        row = self.known_rows(result)[path]
        self.assertEqual((row["outcome"], row["unexpected"]), ("pass", False))
        certificate = certify.certificate(result, REVISION)
        self.assertEqual(certificate["known_failures"], 19)
        self.assertEqual(result["counts"]["comparison_failure"], 19)
        # A pass that still printed the reviewed failure in a target contradicts itself.
        for stage in ("vm", "embedded"):
            transcripts = dict(self.rows[path]["transcripts"], **{stage: pinned(path)[stage]})
            self.rows[path]["transcripts"] = transcripts
            with self.subTest(stage=stage):
                raw = self.reports()
                result = reviewed.public_census(".", REVISION, raw)
                self.assertTrue(self.known_rows(result)[path]["unexpected"])
                self.assertEqual(result["status"], "regression")
                # Distributed merge never accepts an unexpected strict pass.
                candidate, batches = self.distributed(raw)
                with self.assertRaisesRegex(ValueError, "unexpected strict pass"), patch("builtins.print"):
                    dist.merge(".", candidate, batches)
            self.rows[path]["transcripts"] = {s: synthetic(path, s, "fixed") for s in STAGES}

    def test_changed_or_missing_evidence_and_other_results_block(self):
        path = "Zend/tests/017.phpt"
        good = deepcopy(self.rows[path])
        pins = pinned(path)
        variants = {f"{stage} digest": dict(transcripts=dict(pins, **{stage: synthetic(path, stage, "x")}))
                    for stage in STAGES}
        variants.update({
            "swapped targets": dict(transcripts=dict(pins, vm=pins["embedded"], embedded=pins["vm"])),
            "macOS stock": dict(transcripts=dict(pins, stock=macos.PINS[path][0])),
            "missing target digest": dict(transcripts={s: pins[s] for s in ("stock", "run", "vm")}),
            "stock exit": dict(stock_exit=255, reason="vm exit 0 (stock 255) | embedded exit 0 (stock 255)"),
            "expectation match": dict(expectations=dict(vm="MATCH", embedded="MATCH")),
            "timeout": dict(reason="vm run timed out after 30s | embedded timed out after 30s"),
            "only embedded fails": dict(vm="PASS", reason="embedded stdout byte 40, expected b'a', got b'b'"),
        })
        for label, change in variants.items():
            self.rows[path].clear()
            self.rows[path].update(deepcopy(good), **change)
            with self.subTest(label):
                result = self.census()
                row = self.known_rows(result)[path]
                self.assertTrue(row["unexpected"])
                self.assertNotEqual(row["outcome"], "pass")
                self.assertEqual(result["status"], "regression")
                with self.assertRaisesRegex(ValueError, "gate"):
                    certify.certificate(result, REVISION)
        self.rows[path].clear()
        self.rows[path].update(good)
        # Reports without digests keep every known failure unexpected. The
        # passes of refusal paths in this batch lack evidence that every target
        # ran, so the distributed merge refuses them.
        raw = self.reports(digests=False)
        result = reviewed.public_census(".", REVISION, raw)
        candidate, batches = self.distributed(raw)
        with self.assertRaisesRegex(ValueError, "unexpected strict pass"), patch("builtins.print"):
            dist.merge(".", candidate, batches)
        self.assertEqual(result["status"], "regression")
        rows = self.known_rows(result)
        self.assertTrue(all(row["unexpected"] and row["outcome"] == "comparison_failure" for row in rows.values()))
        self.assertTrue(all(row["transcripts"] == dict.fromkeys(STAGES) for row in rows.values()))

    def test_acceptance_is_bound_to_path_hash_sdk_and_shape(self):
        path = "Zend/tests/019.phpt"
        row = dict(self.rows[path], verdict="FAIL")
        self.assertEqual(evidence.classify(row), "comparison_failure")
        self.assertTrue(reviewed.accepted(row, "comparison_failure", dist.SDK))
        rejected = [
            (row, "comparison_failure", None),
            (row, "comparison_failure", "phpc-8.4.29-darwin-aarch64-v2"),
            (row, "expectation_only", dist.SDK),
            (row, "harness_error", dist.SDK),
            (dict(row, sha256="0" * 64), "comparison_failure", dist.SDK),
            (dict(row, test="Zend/tests/018.phpt"), "comparison_failure", dist.SDK),
            (dict(row, pack_diagnostic="DIFFER"), "comparison_failure", dist.SDK),
            (dict(row, transcripts=pinned("Zend/tests/008.phpt")), "comparison_failure", dist.SDK),
            ({k: v for k, v in row.items() if k != "transcripts"}, "comparison_failure", dist.SDK),
        ]
        for value, outcome, sdk in rejected:
            with self.subTest(outcome=outcome, sdk=sdk):
                self.assertFalse(reviewed.accepted(value, outcome, sdk))

    def test_relabeled_or_forged_sanitized_evidence_is_rejected(self):
        raw = self.reports()
        candidate, batches = self.distributed(raw)
        path, other = "Zend/tests/gc_034.phpt", next(p for p in self.rows if p not in KNOWN)

        def owner(copy):
            return next(b["selections"][NAME]["rows"] for b in copy.values() if NAME in b["selections"])

        edits = {
            "missing": lambda rows: rows[path].pop("transcripts"),
            "extra": lambda rows: rows[other].update(transcripts=dict.fromkeys(STAGES)),
            "partial": lambda rows: rows[path]["transcripts"].pop("embedded"),
            "changed": lambda rows: rows[path]["transcripts"].update(vm="0" * 64),
            "invalid": lambda rows: rows[path]["transcripts"].update(vm="unknown"),
            "relabeled pass": lambda rows: rows[path].update(outcome="pass"),
            "forged pass": lambda rows: rows[path].update(outcome="pass", vm="PASS", embedded="PASS"),
            "pass without evidence": lambda rows: rows[path].update(outcome="pass", vm="PASS", embedded="PASS")
            or rows[path].pop("transcripts"),
            "unexpected without evidence": lambda rows: rows[path].update(unexpected=True) or rows[path].pop("transcripts"),
            "expectation": lambda rows: rows[path].update(outcome="expectation_only"),
            "harness": lambda rows: rows[path].update(outcome="harness_error"),
            "accepted other": lambda rows: rows[other].update(outcome="comparison_failure", vm="FAIL",
                                                              embedded="FAIL"),
        }
        for label, edit in edits.items():
            copy = deepcopy(batches)
            edit(owner(copy))
            with self.subTest(label), self.assertRaises(ValueError), patch("builtins.print"):
                dist.merge(".", candidate, copy)

        with patch("builtins.print"):
            result, _ = dist.merge(".", candidate, batches)
        index = next(i for i, row in enumerate(result["results"]) if row["test"] == path)
        forged = {
            "missing transcript evidence": lambda row: row.pop("transcripts"),
            "unrecognized known failure": lambda row: row["transcripts"].update(stock="0" * 64),
            "reviewed failure transcripts": lambda row: row.update(outcome="pass", vm="PASS", embedded="PASS"),
            "unexpected result": lambda row: row.update(unexpected=True),
        }
        for message, edit in forged.items():
            data = deepcopy(result)
            edit(data["results"][index])
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                certify.certificate(data, REVISION)
        data = deepcopy(result)
        next(row for row in data["results"] if row["test"] == other)["transcripts"] = dict.fromkeys(STAGES)
        with self.assertRaisesRegex(ValueError, "missing transcript evidence"):
            certify.certificate(data, REVISION)

    def test_report_schema_admits_only_driver_digests(self):
        raw = self.reports()
        data = evidence.decode(raw[NAME])
        expected = self.manifests[NAME]
        evidence.validate_report(data, NAME, reviewed.VERSION, expected)
        for change in (dict(transcript_digests=False), dict(other=True)):
            with self.subTest(change), self.assertRaises(ValueError):
                evidence.validate_report(dict(data, **change), NAME, reviewed.VERSION, expected)
        # Digests without the driver flag are rejected.
        with self.assertRaisesRegex(ValueError, "unexpected transcript digests"):
            evidence.validate_report({k: v for k, v in data.items() if k != "transcript_digests"},
                                     NAME, reviewed.VERSION, expected)

    def test_only_selections_with_known_failures_request_digests(self):
        result = subprocess.CompletedProcess([], 0, encode(dict(summary=dict(FAIL=0, PASS=1))))
        commands = {}
        for name, names, extra in (("stdlib", ["a.phpt"], ()), (NAME, sorted(self.manifests[NAME]), ()),
                                   (NAME, sorted(KNOWN), ("--transcript-digests",))):
            with patch.object(subprocess, "run", return_value=result) as run, patch("builtins.print"):
                reviewed.run_selection(name, names, "/tmp/cases", REVISION, extra=extra)
            commands[name, bool(extra)] = run.call_args.args[0]
        self.assertNotIn("--transcript-digests", commands["stdlib", False])
        self.assertEqual(commands[NAME, False].count("--transcript-digests"), 1)
        self.assertEqual(commands[NAME, True].count("--transcript-digests"), 1)

    def test_second_batch_probe_keeps_known_failures_unexpected(self):
        # The second-batch probe checks acceptance without the SDK binding, so
        # exact digests change nothing there. test_targeted covers the targeted gate.
        raw = self.reports()
        policy = second_batches.policies()[NAME]
        _, cases = second_batches.sanitize(NAME, raw[NAME], self.manifests[NAME], policy, REVISION)
        known = [case for case in cases if case["test"] in KNOWN]
        self.assertEqual(len(known), 20)
        self.assertTrue(all(c["outcome"] == "comparison_failure" and c["unexpected"] for c in known))
        self.assertTrue(all(c["transcripts"] == pinned(c["test"]) for c in known))
        # Without the SDK binding even exact digests are not accepted.
        row = dict(self.rows["Zend/tests/008.phpt"], verdict="FAIL")
        self.assertFalse(reviewed.accepted(row, "comparison_failure"))


if __name__ == "__main__":
    unittest.main()
