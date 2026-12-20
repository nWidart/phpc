"""Reviewed second-batch refusals: complete link evidence, no execution, no credit.

The six batches that hold the 257 refusals are not registered. These tests
add them to the registry in memory only, with synthetic driver reports.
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
from compare import validate
import distributed as dist
import reviewed
import second_batches
import test_reviewed
from reviewed import evidence
from test_census import encode, report, REVISION

STAGES = evidence.STAGES
REFUSALS = evidence.REFUSALS
# Each batch's refusals, as the macOS review in #450 and the Linux probe in #453 counted them.
BATCHES = {name: unexpected["harness_error"] for name, (_, unexpected, _) in second_batches.MACOS.items()
           if "harness_error" in unexpected}
PATH = "Zend/tests/bug41117_1.phpt"
OTHER = next(path for path in sorted(REFUSALS) if path != PATH)
OUTPUT = "\\nFatal error: Cannot redeclare class in %s on line 2\\n"


def synthetic(path, stage, salt=""):
    return hashlib.sha256(f"{path}\0{stage}\0{salt}".encode()).hexdigest()


def pinned(path):
    pin = REFUSALS[path]
    return dict(stock=pin.stock, run=pin.run, vm=None, embedded=None)


def refused(path):
    """The driver row of a reviewed refusal: both targets refused, as stock did, and none ran."""
    output = OUTPUT % path
    pack = f"vm pack exit 255, stdout b'{output}', stderr b''"
    return dict(status="FAIL", stock_exit=255, run="PASS", vm="FAIL", embedded="FAIL",
                pack_diagnostic="MATCH", link_diagnostic="MATCH",
                reason=f"{pack} | {pack.replace('vm pack ', 'embedded link ', 1)}",
                transcripts=dict(stock=REFUSALS[path].stock, run=REFUSALS[path].run))


def manifest(name):
    path = evidence.HERE.parent / "shards" / name / f"php-{reviewed.VERSION}.sha256"
    return {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in path.read_text().splitlines()}


class PinTests(unittest.TestCase):
    def test_pins_are_the_exact_reviewed_refusals_of_six_unregistered_batches(self):
        self.assertEqual(len(REFUSALS), 257)
        self.assertEqual(sum(BATCHES.values()), 257)
        owners = Counter()
        for name in second_batches.BATCHES:
            pins = manifest(name)
            for path in pins.keys() & REFUSALS.keys():
                self.assertEqual(REFUSALS[path].phpt_sha256, pins[path])
                owners[name] += 1
        self.assertEqual(dict(owners), BATCHES)
        self.assertEqual(sum(owners.values()), len(REFUSALS))
        self.assertTrue(all(pin.stock != pin.run for pin in REFUSALS.values()))
        self.assertEqual(evidence.REFUSAL_SDK, dist.SDK)
        registered = {line.split("  ", 1)[1] for policy in evidence.SELECTIONS.values()
                      for line in policy.manifest.read_text().splitlines()}
        self.assertFalse(registered & REFUSALS.keys())
        self.assertFalse(BATCHES.keys() & evidence.SELECTIONS.keys())

    def test_pins_stay_separate_from_every_other_exception(self):
        others = (evidence.KNOWN_FAILURES, evidence.EXPECTATION_ONLY, evidence.XFAILS, evidence.UNSEEDED,
                  evidence.EXTERNAL_SOURCES,
                  reviewed.REJECTIONS, reviewed.DUMPS, reviewed.UNEXECUTED, reviewed.INVALID_UTF8,
                  reviewed.HALT_REFUSALS, reviewed.MULTI_LOCATION, reviewed.NO_FILE, reviewed.DIAGNOSTICS)
        for table in others:
            self.assertFalse(set(table) & REFUSALS.keys())
        self.assertEqual(evidence.COMPLETE_EVIDENCE,
                         evidence.KNOWN_FAILURES.keys() | evidence.EXPECTATION_ONLY.keys() | REFUSALS.keys())

    def test_changed_pin_bytes_fail_closed(self):
        raw = evidence.REFUSAL_PINS.read_bytes()
        lines = raw.splitlines(keepends=True)
        self.assertEqual(evidence.refusal_pins(raw), REFUSALS)
        for label, change in {
            "dropped": b"".join(lines[1:]),
            "duplicated": raw + lines[0],
            "reordered": b"".join([lines[1], lines[0], *lines[2:]]),
            "changed digest": raw.replace(lines[0][:64], b"0" * 64, 1),
            "added": raw + b"0" * 64 + b"  " + b"1" * 64 + b"  " + b"2" * 64 + b"  Zend/tests/new.phpt\n",
        }.items():
            with self.subTest(label), self.assertRaisesRegex(ValueError, "changed refusal pins"):
                evidence.refusal_pins(change)
        # Even with a matching file hash, a malformed or short set is refused.
        for label, change in {"short": b"".join(lines[:-1]), "malformed": raw.replace(b".phpt\n", b".php\n", 1)}.items():
            with self.subTest(label), patch.object(evidence, "REFUSAL_PINS_SHA256", hashlib.sha256(change).hexdigest()), \
                    self.assertRaises(ValueError):
                evidence.refusal_pins(change)

    @unittest.skipUnless(os.environ.get("PHPC_REFUSAL_EVIDENCE"),
                         "set PHPC_REFUSAL_EVIDENCE to the private #453 artifact and macOS reports")
    def test_pins_equal_the_linux_artifact_macos_reports_and_release(self):
        # second-batches.json from #453, the twelve macOS <batch>.json reports
        # from #450 under macos/, and a checkout of the php-8.4.29 tag under php-src/.
        root = Path(os.environ["PHPC_REFUSAL_EVIDENCE"])
        linux = second_batches.check_public(json.loads((root / "second-batches.json").read_bytes()))
        self.assertEqual((linux["status"], linux["identity"]["sdk"]["version"]), ("complete", evidence.REFUSAL_SDK))
        cases = {case["test"]: case for case in linux["cases"] if case["outcome"] == "harness_error"}
        self.assertEqual(cases.keys(), REFUSALS.keys())
        for path, case in cases.items():
            self.assertEqual((case["sha256"], case["transcripts"], case["stock_exit"], case["pack_diagnostic"],
                              case["modes"]),
                             (REFUSALS[path].phpt_sha256, pinned(path), 255, "MATCH",
                              dict(run="PASS", vm="FAIL", embedded="FAIL")))
        macos = {}
        for name in second_batches.BATCHES:
            rows = evidence.decode((root / "macos" / f"{name}.json").read_bytes())["results"]
            macos.update({row["test"]: row for row in rows if evidence.classify(row) == "harness_error"})
        self.assertEqual({path: row["sha256"] for path, row in macos.items()},
                         {path: pin.phpt_sha256 for path, pin in REFUSALS.items()})
        self.assertTrue(all(row["pack_diagnostic"] == "MATCH" and row["stock_exit"] == 255
                            and "link_diagnostic" not in row for row in macos.values()))
        source = root / "php-src"
        self.assertEqual(subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip(),
                         evidence.RELEASES[reviewed.VERSION][0])
        for path, pin in REFUSALS.items():
            blob = subprocess.check_output(["git", "-C", source, "show", f"HEAD:{path}"])
            self.assertEqual(hashlib.sha256(blob).hexdigest(), pin.phpt_sha256, path)


class SecondBatchFixture:
    """Register `batches` in memory with synthetic reports: refusals and known failures exact, others pass."""
    batches = BATCHES

    def setUp(self):
        registry = patch.dict(evidence.SELECTIONS, {
            name: evidence.scoped(name, *second_batches.BATCHES[name]) for name in self.batches})
        registry.start()
        self.addCleanup(registry.stop)
        fixture = test_reviewed.ReviewedTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        total = evidence.RELEASES[reviewed.VERSION][1]
        fixture.pins.update({f"other-{i}.phpt": "a" * 64 for i in range(total - len(fixture.pins))})
        self.rows = {row["test"]: row for name in self.batches for row in fixture.inputs[name]}
        self.assertLessEqual(REFUSALS.keys(), self.rows.keys())
        for path, row in self.rows.items():
            row["transcripts"] = {stage: synthetic(path, stage) for stage in STAGES}
            if path in evidence.TRACE_EXPECTATIONS:
                # The driver records trace digests only for the truncated traces.
                row["traces"] = {stage: synthetic(path, stage, "trace") for stage in STAGES}
            if path in evidence.EXTERNAL_SOURCES:
                row["source_sha256"] = evidence.EXTERNAL_SOURCES[path].sha256
            if path in evidence.KNOWN_FAILURES:
                row.update(status="FAIL", stock_exit=0, vm="FAIL", embedded="FAIL",
                           reason="vm stdout byte 40, expected b'a' | embedded stdout byte 40, expected b'a'",
                           transcripts=dict(zip(STAGES, evidence.KNOWN_FAILURES[path].transcripts)))
            if path in REFUSALS:
                row.update(refused(path))
        external = {source.path: source.sha256 for source in evidence.EXTERNAL_SOURCES.values()}
        release = patch.object(evidence, "release_digest", side_effect=lambda repo, version, path: external[path])
        release.start()
        self.addCleanup(release.stop)
        self.manifests = evidence.reviewed_manifests(reviewed.VERSION, fixture.pins, evidence.SELECTIONS)

    def reports(self, digests=True):
        raw = {}
        for name, rows in self.fixture.inputs.items():
            if name in self.batches and not digests:
                rows = [{k: v for k, v in row.items() if k not in ("transcripts", "traces")} for row in rows]
            data = report(name, rows)
            data["runtime"]["machine"] = "aarch64"
            data["sdk"]["version"] = dist.SDK
            if name in self.batches and digests:
                data["transcript_digests"] = True
            raw[name] = encode(data)
        return raw

    def distributed(self, raw):
        data = evidence.decode(raw["upstream"])
        candidate = dict(revision=REVISION, image="sha256:" + "f" * 64, phpc_sha256=data["phpc_sha256"],
                         sdk_fingerprint=dist.fingerprint(data["sdk"]), groups=dist.schedule({}))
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


class RefusalTests(SecondBatchFixture, unittest.TestCase):
    def refusal_rows(self, result):
        return {row["test"]: row for row in result["results"] if row["test"] in REFUSALS}

    def test_exact_refusals_stay_harness_errors_without_execution_or_credit(self):
        result = self.census()
        self.assertEqual(result["status"], "ok")
        rows = self.refusal_rows(result)
        self.assertEqual(rows.keys(), REFUSALS.keys())
        for path, row in rows.items():
            self.assertEqual(row, dict(test=path, selection=row["selection"], outcome="harness_error",
                                       unexpected=False, run="PASS", vm="FAIL", embedded="FAIL",
                                       transcripts=pinned(path), diagnostics=dict(pack="MATCH", link="MATCH")))
        self.assertEqual(Counter(row["selection"] for row in rows.values()), BATCHES)
        counts = result["counts"]
        self.assertEqual(counts["harness_error"], 257)
        # A refusal is neither a strict match nor a tested comparison.
        self.assertEqual(result["verified_coverage"]["matches"], counts["pass"])
        self.assertEqual(result["tested_agreement"]["total"], counts["pass"] + counts["comparison_failure"])
        self.assertEqual({row["test"] for row in result["results"] if "diagnostics" in row}, REFUSALS.keys())
        certificate = certify.certificate(result, REVISION)
        self.assertEqual((certificate["matches"], certificate["refusals"], certificate["known_failures"]),
                         (counts["pass"], 257, 20))

    def test_changed_missing_or_unrelated_evidence_blocks(self):
        good = deepcopy(self.rows[PATH])
        pins = pinned(PATH)
        late = "a" * 400
        preview = f"vm pack exit 255, stdout b'{late[:300]}', stderr b''"
        variants = {
            # The 300-byte previews agree, but the complete link output did not.
            "link differs after the preview": dict(link_diagnostic="DIFFER",
                                                   reason=f"{preview} | {preview.replace('vm pack', 'embedded link')}"),
            "link left output": {"link_diagnostic": None},
            "pack differs": dict(pack_diagnostic="DIFFER"),
            "stock digest": dict(transcripts=dict(good["transcripts"], stock=synthetic(PATH, "stock", "x"))),
            "run digest": dict(transcripts=dict(good["transcripts"], run=synthetic(PATH, "run", "x"))),
            "swapped digests": dict(transcripts=dict(stock=pins["run"], run=pins["stock"])),
            "other path digests": dict(transcripts=dict(stock=REFUSALS[OTHER].stock, run=REFUSALS[OTHER].run)),
            "run failed": dict(run="FAIL", reason="run stdout byte 1, expected b'a', got b'b' | " + good["reason"],
                               transcripts=dict(stock=pins["stock"])),
            "link timeout": dict(link_diagnostic=None, reason=good["reason"].partition(" | ")[0]
                                 + " | embedded link timed out after 30s"),
        }
        for label, change in variants.items():
            self.rows[PATH].clear()
            self.rows[PATH].update(deepcopy(good), **change)
            if self.rows[PATH]["link_diagnostic"] is None:
                del self.rows[PATH]["link_diagnostic"]
            with self.subTest(label):
                result = self.census()
                row = self.refusal_rows(result)[PATH]
                self.assertTrue(row["unexpected"])
                self.assertNotEqual(row["outcome"], "pass")
                self.assertEqual(result["status"], "regression")
                with self.assertRaisesRegex(ValueError, "gate"):
                    certify.certificate(result, REVISION)
        # A passing run without its digest fails the driver check for the whole report.
        self.rows[PATH].clear()
        self.rows[PATH].update(deepcopy(good), transcripts=dict(stock=pins["stock"]))
        with self.assertRaisesRegex(ValueError, "invalid transcript digests"):
            reviewed.public_census(".", REVISION, self.reports())
        self.rows[PATH].clear()
        self.rows[PATH].update(good)
        # Reports without digests keep every refusal unexpected.
        raw = self.reports(digests=False)
        result = reviewed.public_census(".", REVISION, raw)
        self.assertEqual(result["status"], "regression")
        rows = self.refusal_rows(result)
        self.assertTrue(all(row["unexpected"] and row["outcome"] == "harness_error" for row in rows.values()))
        self.assertTrue(all(row["transcripts"] == dict.fromkeys(STAGES) for row in rows.values()))

    def test_fake_execution_is_rejected_by_the_driver_check(self):
        # A target digest or expectation would mean a refused target ran.
        data = evidence.decode(self.reports()["zend-bugs-low-2"])
        for label, change in {
            "embedded digest": dict(transcripts=dict(pinned(PATH), vm=None, embedded="0" * 64)),
            "vm digest": dict(transcripts=dict(stock=REFUSALS[PATH].stock, run=REFUSALS[PATH].run, vm="0" * 64)),
            "embedded pass": dict(embedded="PASS"),
            "link expectation": dict(expectations=dict(embedded="MATCH")),
            "matching link with stock exit 0": dict(stock_exit=0),
            "unknown link state": dict(link_diagnostic="SAME"),
        }.items():
            copy = deepcopy(data)
            row = next(r for r in copy["results"] if r["test"] == PATH)
            row.update(change)
            row["transcripts"] = {k: v for k, v in row["transcripts"].items() if v is not None}
            with self.subTest(label), self.assertRaises(ValueError):
                validate(copy)
        # A refused link outside embedded mode cannot exist.
        copy = deepcopy(data)
        copy["modes"].pop("embedded")
        copy.pop("sdk")
        copy["baseline"] = "host"
        for row in copy["results"]:
            row.pop("embedded", None)
            if isinstance(row.get("transcripts"), dict):
                row["transcripts"].pop("embedded", None)
        with self.assertRaises(ValueError):
            validate(copy)

    def test_stale_or_fresh_passes(self):
        # A fixed path passes only with evidence that every target ran.
        self.rows[PATH].update(status="PASS", vm="PASS", embedded="PASS",
                               transcripts={stage: synthetic(PATH, stage, "fixed") for stage in STAGES})
        for key in ("reason", "pack_diagnostic", "link_diagnostic"):
            del self.rows[PATH][key]
        self.rows[PATH]["stock_exit"] = 0
        result = self.census()
        row = self.refusal_rows(result)[PATH]
        self.assertEqual((row["outcome"], row["unexpected"]), ("pass", False))
        certificate = certify.certificate(result, REVISION)
        self.assertEqual(certificate["refusals"], 256)
        # Without a digest for a target, the pass cannot be fresh.
        row = dict(self.rows[PATH], verdict="PASS")
        for stage in ("vm", "embedded"):
            stale = dict(row, transcripts={s: v for s, v in row["transcripts"].items() if s != stage})
            with self.subTest(stage):
                self.assertFalse(reviewed.accepted(stale, "pass", dist.SDK))
        self.assertFalse(reviewed.accepted({k: v for k, v in row.items() if k != "transcripts"}, "pass", dist.SDK))
        # Without the SDK binding, an ordinary pass keeps its ordinary acceptance.
        self.assertTrue(reviewed.accepted(row, "pass"))

    def test_acceptance_is_bound_to_path_hash_sdk_and_shape(self):
        row = dict(self.rows[PATH], verdict="FAIL")
        self.assertEqual(evidence.classify(row), "harness_error")
        self.assertTrue(reviewed.accepted(row, "harness_error", dist.SDK))
        other = next(path for path in self.rows if path not in evidence.COMPLETE_EVIDENCE)
        rejected = [
            (row, "harness_error", None),
            (row, "harness_error", "phpc-8.4.29-darwin-aarch64-v2"),
            (row, "comparison_failure", dist.SDK),
            (row, "matching_rejection", dist.SDK),
            (dict(row, sha256="0" * 64), "harness_error", dist.SDK),
            (dict(row, test=other), "harness_error", dist.SDK),
            (dict(row, status="PASS"), "harness_error", dist.SDK),
            (dict(row, verdict="EXPECTED_REJECTION"), "harness_error", dist.SDK),
            (dict(row, stock_exit=0), "harness_error", dist.SDK),
            (dict(row, xfail="x", stock_expectation="DIFFER"), "harness_error", dist.SDK),
            (dict(row, source_sha256="0" * 64), "harness_error", dist.SDK),
            (dict(row, reason="vm pack exit 255, stdout b'', stderr b'' | embedded timed out after 30s"),
             "harness_error", dist.SDK),
            (dict(row, reason="vm run timed out after 30s | embedded link exit 255, stdout b'', stderr b''"),
             "harness_error", dist.SDK),
            (dict(row, transcripts=dict(row["transcripts"], vm=None)), "harness_error", dist.SDK),
            ({k: v for k, v in row.items() if k != "pack_diagnostic"}, "harness_error", dist.SDK),
            ({k: v for k, v in row.items() if k != "link_diagnostic"}, "harness_error", dist.SDK),
            ({k: v for k, v in row.items() if k != "transcripts"}, "harness_error", dist.SDK),
        ]
        for value, outcome, sdk in rejected:
            with self.subTest(outcome=outcome, sdk=sdk):
                self.assertFalse(reviewed.accepted(value, outcome, sdk))

    def test_relabeled_or_forged_sanitized_evidence_is_rejected(self):
        raw = self.reports()
        candidate, batches = self.distributed(raw)
        known = "Zend/tests/008.phpt"
        other = next(p for p in self.rows if p not in evidence.COMPLETE_EVIDENCE)

        def owner(copy, path):
            return next(b["selections"][n]["rows"] for b in copy.values() for n in b["selections"]
                        if path in b["selections"][n]["rows"])

        edits = {
            "missing digests": (PATH, lambda row: row.pop("transcripts")),
            "missing diagnostics": (PATH, lambda row: row.pop("diagnostics")),
            "link differs": (PATH, lambda row: row["diagnostics"].update(link="DIFFER")),
            "no link": (PATH, lambda row: row["diagnostics"].update(link=None)),
            "pack differs": (PATH, lambda row: row["diagnostics"].update(pack="DIFFER")),
            "reordered diagnostics": (PATH, lambda row: row.update(diagnostics=dict(link="MATCH", pack="MATCH"))),
            "invalid diagnostic": (PATH, lambda row: row["diagnostics"].update(link="SAME")),
            "executed target": (PATH, lambda row: row["transcripts"].update(embedded="0" * 64)),
            "changed stock": (PATH, lambda row: row["transcripts"].update(stock="0" * 64)),
            "relabeled pass": (PATH, lambda row: row.update(outcome="pass")),
            "forged pass": (PATH, lambda row: row.update(outcome="pass", vm="PASS", embedded="PASS")),
            "relabeled failure": (PATH, lambda row: row.update(outcome="comparison_failure")),
            "unexpected without evidence": (PATH, lambda row: row.update(unexpected=True) or row.pop("diagnostics")),
            "diagnostics on another path": (other, lambda row: row.update(diagnostics=dict(pack="MATCH", link="MATCH"))),
            "diagnostics on a known failure": (known, lambda row: row.update(diagnostics=dict(pack=None, link=None))),
            "accepted other": (other, lambda row: row.update(outcome="harness_error", vm="FAIL", embedded="FAIL")),
        }
        for label, (path, edit) in edits.items():
            copy = deepcopy(batches)
            edit(owner(copy, path)[path])
            with self.subTest(label), self.assertRaises(ValueError), patch("builtins.print"):
                dist.merge(".", candidate, copy)

        with patch("builtins.print"):
            result, _ = dist.merge(".", candidate, batches)
        index = next(i for i, row in enumerate(result["results"]) if row["test"] == PATH)
        forged = {
            "missing transcript evidence": lambda row: row.pop("diagnostics"),
            "unrecognized refusal": lambda row: row["diagnostics"].update(link="DIFFER"),
            "unrecognized refusal ": lambda row: row["transcripts"].update(run="0" * 64),
            "reviewed failure transcripts": lambda row: row.update(outcome="pass", vm="PASS", embedded="PASS"),
            "unexpected result": lambda row: row.update(unexpected=True),
        }
        for message, edit in forged.items():
            data = deepcopy(result)
            edit(data["results"][index])
            with self.subTest(message), self.assertRaisesRegex(ValueError, message.strip()):
                certify.certificate(data, REVISION)
        data = deepcopy(result)
        next(row for row in data["results"] if row["test"] == other)["diagnostics"] = dict(pack="MATCH", link="MATCH")
        with self.assertRaisesRegex(ValueError, "missing transcript evidence"):
            certify.certificate(data, REVISION)

    def test_runner_requests_digests_for_refusal_selections(self):
        result = subprocess.CompletedProcess([], 0, encode(dict(summary=dict(FAIL=0, PASS=1))))
        with patch.object(subprocess, "run", return_value=result) as run, patch("builtins.print"):
            reviewed.run_selection("zend-bugs-low-2", sorted(self.manifests["zend-bugs-low-2"]), "/tmp/cases",
                                   REVISION)
        self.assertEqual(run.call_args.args[0].count("--transcript-digests"), 1)

    def test_second_batch_probe_and_macos_preflight_keep_refusals_unexpected(self):
        # The probe checks acceptance without the SDK binding, and the macOS
        # preflight binds the Darwin SDK, so exact evidence changes nothing there.
        raw = self.reports()
        name = "zend-bugs-low-2"
        policy = second_batches.policies()[name]
        _, cases = second_batches.sanitize(name, raw[name], self.manifests[name], policy, REVISION)
        refusals = [case for case in cases if case["test"] in REFUSALS]
        self.assertEqual(len(refusals), BATCHES[name])
        self.assertTrue(all(c["outcome"] == "harness_error" and c["unexpected"] for c in refusals))
        row = dict(self.rows[PATH], verdict="FAIL")
        self.assertFalse(reviewed.accepted(row, "harness_error"))
        self.assertFalse(reviewed.accepted(row, "harness_error", "phpc-8.4.29-darwin-aarch64-v2"))


if __name__ == "__main__":
    unittest.main()
