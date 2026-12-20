"""Reviewed second-batch expectation-only comparisons and unexecuted cases (#460, #465).

Exact Linux evidence keeps each outcome, earns no credit and only stops the
row being unexpected. The twelve second batches are not registered. These
tests add them to the registry in memory only, with synthetic driver reports.
"""
import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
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
import phpt
from test_census import encode, report, REVISION

STAGES = evidence.STAGES
PINS = evidence.EXPECTATION_ONLY
# The truncated traces: stock and run bound by trace digests (#465).
TRACED = evidence.TRACE_EXPECTATIONS
PLAIN = PINS.keys() - TRACED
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
TRACE = "Zend/tests/bug72101.phpt"
TRACE_OTHER = "Zend/tests/bug74164.phpt"
# The #463 replay that confirmed the truncated traces.
REPLAY = "31d9e421fa361e3897765954d304d93ec09ce72e"
manifest = test_refusals.manifest
synthetic = test_refusals.synthetic


def pinned(path, salt="linux"):
    """The pinned driver digests. A truncated trace gets fresh stock and run digests for each salt."""
    pin = PINS[path].transcripts
    if path not in TRACED:
        return dict(zip(STAGES, pin))
    return dict(stock=synthetic(path, "stock", salt), run=synthetic(path, "run", salt), vm=pin[2], embedded=pin[3])


def traces(path):
    return dict(zip(STAGES, PINS[path].traces))


def evidence_of(path, salt="linux"):
    """The digests a row of a pinned path carries."""
    return dict(transcripts=pinned(path, salt), **(dict(traces=traces(path)) if path in TRACED else {}))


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
    def test_pins_are_the_expectation_only_results_of_unregistered_batches(self):
        self.assertEqual((len(PINS), len(TRACED)), (28, 5))
        self.assertEqual(TRACED, {"Zend/tests/bug41209.phpt", "Zend/tests/bug45805.phpt", "Zend/tests/bug51394.phpt",
                                  TRACE, TRACE_OTHER})
        self.assertEqual(sum(EXPECTED.values()), 28)
        owners = Counter()
        for name in second_batches.BATCHES:
            pins = manifest(name)
            for path in pins.keys() & PINS.keys():
                owners[name] += 1
                self.assertEqual(PINS[path].phpt_sha256, pins[path])
        self.assertEqual(+owners, +Counter(EXPECTED))
        for path, pin in PINS.items():
            self.assertIn(pin.stock_exit, (0, 255))
            if path in TRACED:
                # Stock and run are bound only by their trace digests.
                self.assertEqual((pin.stock_exit, pin.transcripts[:2]), (255, (None, None)))
                digests = [*pin.transcripts[2:], *pin.traces]
            else:
                self.assertIsNone(pin.traces)
                digests = pin.transcripts
            self.assertEqual(len(set(digests)), len(digests))
            self.assertTrue(all(map(evidence.digest, digests)))
        self.assertEqual(Counter(pin.stock_exit for pin in PINS.values()), {0: 22, 255: 6})
        # The driver records trace digests for exactly these release PHPTs.
        self.assertEqual(phpt.TRACE_TESTS, {PINS[path].phpt_sha256 for path in TRACED})
        self.assertEqual(evidence.EXPECTATION_SDK, dist.SDK)
        registered = {line.split("  ", 1)[1] for policy in evidence.SELECTIONS.values()
                      for line in policy.manifest.read_text().splitlines()}
        self.assertFalse(registered & (PINS.keys() | UNEXECUTED.keys()))

    def test_pins_stay_separate_from_every_other_exception(self):
        others = (evidence.KNOWN_FAILURES, evidence.REFUSALS, evidence.XFAILS, evidence.UNSEEDED,
                  evidence.EXTERNAL_SOURCES, reviewed.REJECTIONS, reviewed.DUMPS, reviewed.UNEXECUTED)
        for table in others:
            self.assertFalse(set(table) & PINS.keys())
        self.assertLessEqual(PINS.keys(), evidence.COMPLETE_EVIDENCE)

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
        self.assertEqual(cases.keys(), PINS.keys())
        for path, case in cases.items():
            self.assertEqual((case["status"], case["verdict"], case["modes"], case["expectations"],
                              case["pack_diagnostic"], case["xfail"]),
                             ("FAIL", "EXPECTATION_MATCH", dict(run="PASS", vm="FAIL", embedded="FAIL"),
                              dict(run=None, vm="MATCH", embedded="MATCH"), None, False))
            self.assertEqual((case["sha256"], case["stock_exit"]), (PINS[path].phpt_sha256, PINS[path].stock_exit))
            if path in TRACED:
                # #453 already printed the same target transcripts.
                self.assertEqual([case["transcripts"][s] for s in ("vm", "embedded")], list(PINS[path].transcripts[2:]))
            else:
                self.assertEqual(case["transcripts"], pinned(path))
        skipped = {case["test"]: case for case in linux["cases"] if case["outcome"] in ("skip", "unsupported")}
        self.assertEqual({path: case["row_sha256"] for path, case in skipped.items()}, UNEXECUTED)
        self.assertTrue(all(reviewed.UNEXECUTED[path][0] == case["outcome"] for path, case in skipped.items()))
        source = root / "php-src"
        self.assertEqual(subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip(),
                         evidence.RELEASES[reviewed.VERSION][0])
        for path, case in {**cases, **skipped}.items():
            blob = subprocess.check_output(["git", "-C", source, "show", f"HEAD:{path}"])
            self.assertEqual(hashlib.sha256(blob).hexdigest(), case["sha256"], path)


    @unittest.skipUnless(os.environ.get("PHPC_TRACE_EVIDENCE"),
                         "set PHPC_TRACE_EVIDENCE to the private #463 second-batches.json")
    def test_trace_pins_equal_both_independent_linux_repeats(self):
        linux = second_batches.check_public(json.loads(Path(os.environ["PHPC_TRACE_EVIDENCE"]).read_bytes()))
        self.assertEqual((linux["status"], linux["revision"], linux["identity"]["sdk"]["version"]),
                         ("complete", REPLAY, evidence.EXPECTATION_SDK))
        self.assertEqual(linux["traces"]["repeated"], dict.fromkeys(sorted(TRACED), True))
        main = {case["test"]: case for case in linux["cases"]}
        runs = linux["traces"]["runs"]
        self.assertEqual([run["status"] for run in runs], ["ok", "ok"])
        for path in TRACED:
            pin = PINS[path]
            seen = [next(case for case in run["cases"] if case["test"] == path) for run in runs]
            for case in [main[path], *seen]:
                self.assertEqual((case["sha256"], case["stock_exit"], case["transcripts"]["vm"],
                                  case["transcripts"]["embedded"]),
                                 (pin.phpt_sha256, pin.stock_exit, *pin.transcripts[2:]), path)
            for case in seen:
                self.assertEqual((case["traces"], case["spans"]), (traces(path), second_batches.TRACE_SPANS))
            # The plain stock and run digests differ in every container: they cannot be pinned.
            self.assertEqual(len({case["transcripts"]["stock"] for case in [main[path], *seen]}), 3)
            self.assertEqual(len({case["transcripts"]["run"] for case in [main[path], *seen]}), 3)


class DriverTraceTests(unittest.TestCase):
    """The driver records trace digests beside its own, only for the reviewed PHPT hashes. No process runs."""
    TEST = "Zend/tests/bug72101.phpt"
    PHPT = b"--TEST--\nTrace\n--FILE--\n<?php\n--EXPECTF--\n%a\n"

    @staticmethod
    def output(stage, command):
        """A Zend uncaught error whose stack frame cuts the file argument to 15 bytes, as PHP prints it."""
        entry = str(command[command.index("-f") + 1] if stage == "stock" else command[-1] if stage == "run"
                    else "/__phpc__/bug72101.php")
        frame = f"#0 {entry}(3): handler(2, 'Undefined varia...', '{entry[:15]}...', 3)\n"
        return 255, f"PHP Fatal error:  Uncaught ErrorException in {entry}:3\nStack trace:\n{frame}".encode(), b""

    def run_case(self, digests=True, traced=True):
        calls = {}

        def invoke(stage, command, cwd, timeout, stdin=b"", path_env=None, case_env=None):
            if stage in ("pack", "link"):
                return 0, b"", b""
            calls[stage] = (command, self.output(stage, command))
            return calls[stage][1]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / self.TEST
            path.parent.mkdir(parents=True)
            path.write_bytes(self.PHPT)
            sha256 = hashlib.sha256(self.PHPT).hexdigest()
            options = argparse.Namespace(
                root=root, files=False, local=False, runtime_includes=False, timeout=5, embedded=True,
                allow_unlimited_memory=False, allow_large_memory=False, zend_test=None, phpc="phpc",
                transcript_digests=digests, auto_extensions=False)
            result = {"test": self.TEST}
            # The PHPT expectation would run PHP's matcher: every stage meets it here.
            with patch.object(phpt, "invoke", side_effect=invoke), patch.object(phpt, "check_expectation"), \
                    patch.object(phpt, "TRACE_TESTS", frozenset({sha256} if traced else set())):
                phpt.run_case(path, options, set(), result)
        return result, calls, sha256

    def test_only_listed_hashes_record_trace_digests_beside_driver_digests(self):
        result, calls, sha256 = self.run_case()
        self.assertEqual(list(result["traces"]), list(result["transcripts"]))
        self.assertEqual(list(result["traces"]), list(STAGES))
        stages = dict(stock="stock", run="run", vm="exec", embedded="embedded")
        stock = calls["stock"][0]
        entry = stock[stock.index("-f") + 1]
        base = str(entry)[:str(entry).index("/work/")]
        for stage, name in stages.items():
            outcome = calls[name][1]
            value, spans = phpt.trace_digest(outcome, base, sha256, stage, entry)
            # Unchanged driver digests, plus one trace digest that cut exactly the staged argument.
            self.assertEqual(result["transcripts"][stage], phpt.transcript_digest(outcome, base, sha256, stage))
            self.assertEqual((result["traces"][stage], spans), (value, 1 if stage in ("stock", "run") else 0))
        self.assertNotIn("traces", self.run_case(traced=False)[0])
        self.assertNotIn("traces", self.run_case(digests=False)[0])

    def test_trace_digests_repeat_across_staging_directories(self):
        # Whether the 15 bytes hold random characters depends on the host's temporary directory.
        # TraceDigestTests in test_second_batches.py covers that with Linux-shaped paths.
        first, second = self.run_case()[0], self.run_case()[0]
        self.assertEqual(first["traces"], second["traces"])
        self.assertEqual([first["transcripts"][s] for s in ("vm", "embedded")],
                         [second["transcripts"][s] for s in ("vm", "embedded")])


class ExceptionTests(test_refusals.SecondBatchFixture, unittest.TestCase):
    """The census, distributed merge and certificate with every second batch registered in memory."""
    batches = dict(second_batches.BATCHES)

    def setUp(self):
        super().setUp()
        for path, row in self.rows.items():
            if path in PINS:
                row.update(matched(path, PINS[path].stock_exit, pinned(path)))
                if path in TRACED:
                    row["traces"] = traces(path)
            elif path in UNEXECUTED:
                row.clear()
                row.update(test=path, sha256=self.fixture.pins[path], **unexecuted(path))
            elif path in evidence.XFAILS:
                reason = evidence.XFAILS[path].reason
                row.update(status="FAIL", xfail=reason, stock_expectation="DIFFER", reason=f"XFAIL {reason}")

    def pattern_rows(self, result):
        return {row["test"]: row for row in result["results"] if row["test"] in PINS}

    def test_exact_comparisons_stay_expectation_only_without_credit(self):
        result = self.census()
        self.assertEqual(result["status"], "ok")
        rows = self.pattern_rows(result)
        self.assertEqual(rows.keys(), PINS.keys())
        for path in PINS:
            self.assertEqual(rows[path], dict(test=path, selection=rows[path]["selection"], outcome="expectation_only",
                                              unexpected=False, run="PASS", vm="FAIL", embedded="FAIL",
                                              **evidence_of(path)))
        counts = result["counts"]
        self.assertEqual(counts["expectation_only"], 28)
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
                          certificate["refusals"]), (counts["pass"], 28, 20, 257))

    def test_truncated_traces_repeat_through_new_staging_directories(self):
        # Each run prints five new random characters, so stock and run digests change. The traces do not.
        for salt in ("first", "second"):
            for path in TRACED:
                self.rows[path]["transcripts"] = pinned(path, salt)
            with self.subTest(salt):
                result = self.census()
                self.assertEqual(result["status"], "ok")
                rows = self.pattern_rows(result)
                for path in TRACED:
                    self.assertEqual((rows[path]["outcome"], rows[path]["unexpected"], rows[path]["traces"]),
                                     ("expectation_only", False, traces(path)))
                self.assertEqual(certify.certificate(result, REVISION)["expectation_only"], 28)

    def test_changed_or_missing_trace_evidence_blocks(self):
        good = deepcopy(self.rows[TRACE])
        pins = pinned(TRACE)
        stages = traces(TRACE)
        variants = {
            "no trace digests": dict(traces=None),
            "plain digests only": dict(traces=None, transcripts=dict(pins, stock=synthetic(TRACE, "stock"))),
            "other trace pins": dict(traces=traces(TRACE_OTHER)),
            "swapped traces": dict(traces=dict(stages, stock=stages["run"], run=stages["stock"])),
            "vm digest": dict(transcripts=dict(pins, vm=synthetic(TRACE, "vm", "x"))),
            "embedded digest": dict(transcripts=dict(pins, embedded=pins["vm"])),
            "stock exit": dict(stock_exit=0),
            "pattern missed": dict(expectations=dict(vm="DIFFER", embedded="MATCH")),
            "vm timeout": dict(expectations=dict(embedded="MATCH"),
                               transcripts={k: v for k, v in pins.items() if k != "vm"},
                               traces={k: v for k, v in stages.items() if k != "vm"},
                               reason="vm timed out after 30s | " + good["reason"].split(" | ")[1]),
            **{f"{stage} trace": dict(traces=dict(stages, **{stage: synthetic(TRACE, stage, "x")}))
               for stage in STAGES},
        }
        for label, change in variants.items():
            self.rows[TRACE].clear()
            self.rows[TRACE].update(deepcopy(good), **change)
            if self.rows[TRACE]["traces"] is None:
                del self.rows[TRACE]["traces"]
            with self.subTest(label):
                result = self.census()
                row = self.pattern_rows(result)[TRACE]
                self.assertTrue(row["unexpected"])
                self.assertEqual(result["status"], "regression")
                with self.assertRaisesRegex(ValueError, "gate"):
                    certify.certificate(result, REVISION)
        self.rows[TRACE].clear()
        self.rows[TRACE].update(good)
        # Reports without digests keep every truncated trace unexpected.
        result = reviewed.public_census(".", REVISION, self.reports(digests=False))
        rows = self.pattern_rows(result)
        self.assertTrue(all(rows[p]["unexpected"] and rows[p]["traces"] == dict.fromkeys(STAGES) for p in TRACED))

    def test_trace_digests_belong_only_to_the_truncated_traces(self):
        for path in (PATH, "ext/dom/tests/gh17145.phpt",
                     next(p for p in self.rows if p not in evidence.COMPLETE_EVIDENCE)):
            self.rows[path]["traces"] = {stage: synthetic(path, stage, "trace") for stage in self.rows[path].get(
                "transcripts", {"stock": None})}
            with self.subTest(path), self.assertRaisesRegex(ValueError, "trace digests"):
                reviewed.public_census(".", REVISION, self.reports())
            del self.rows[path]["traces"]
        # The driver writes one trace digest beside each driver digest.
        self.rows[TRACE]["traces"] = {k: v for k, v in traces(TRACE).items() if k != "embedded"}
        with self.assertRaisesRegex(ValueError, "invalid trace digests"):
            reviewed.public_census(".", REVISION, self.reports())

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
            (dict(row, traces=traces(TRACE)), "expectation_only", dist.SDK),
        ]
        trace = dict(self.rows[TRACE], test=TRACE, verdict="EXPECTATION_MATCH")
        self.assertTrue(reviewed.accepted(trace, "expectation_only", dist.SDK))
        rejected += [
            (trace, "expectation_only", None),
            (trace, "expectation_only", "phpc-8.4.29-darwin-aarch64-v2"),
            (dict(trace, sha256=PINS[TRACE_OTHER].phpt_sha256), "expectation_only", dist.SDK),
            (dict(trace, test=TRACE_OTHER), "expectation_only", dist.SDK),
            (dict(trace, transcripts=dict(trace["transcripts"], stock=None)), "expectation_only", dist.SDK),
            (dict(trace, transcripts=dict(trace["transcripts"], run="x")), "expectation_only", dist.SDK),
            ({k: v for k, v in trace.items() if k != "traces"}, "expectation_only", dist.SDK),
            (dict(trace, link_diagnostic="DIFFER"), "expectation_only", dist.SDK),
        ]
        for value, outcome, sdk in rejected:
            with self.subTest(test=value["test"], outcome=outcome, sdk=sdk):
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
        self.assertEqual(certify.certificate(result, REVISION)["expectation_only"], 27)
        # A pass that still printed a reviewed target transcript is stale.
        row = dict(self.rows[PATH], verdict="PASS")
        for stage in ("vm", "embedded"):
            stale = dict(row, transcripts=dict(row["transcripts"], **{stage: pinned(PATH)[stage]}))
            with self.subTest(stage):
                self.assertFalse(reviewed.accepted(stale, "pass", dist.SDK))
        self.assertFalse(reviewed.accepted({k: v for k, v in row.items() if k != "transcripts"}, "pass", dist.SDK))
        # Without the SDK binding, an ordinary pass keeps its ordinary acceptance.
        self.assertTrue(reviewed.accepted(row, "pass"))

    def test_genuine_trace_fix_passes_only_with_new_target_traces(self):
        fixed = {stage: synthetic(TRACE, stage, "fixed") for stage in STAGES}
        self.rows[TRACE].update(status="PASS", vm="PASS", embedded="PASS", transcripts=fixed,
                                traces={stage: synthetic(TRACE, stage, "fixed trace") for stage in STAGES})
        for key in ("reason", "expectations"):
            del self.rows[TRACE][key]
        result = self.census()
        row = self.pattern_rows(result)[TRACE]
        self.assertEqual((row["outcome"], row["unexpected"]), ("pass", False))
        self.assertEqual(certify.certificate(result, REVISION)["expectation_only"], 27)
        row = dict(self.rows[TRACE], verdict="PASS")
        self.assertTrue(reviewed.accepted(row, "pass", dist.SDK))
        stale = {
            **{f"{stage} trace": dict(traces=dict(row["traces"], **{stage: traces(TRACE)[stage]}))
               for stage in ("vm", "embedded")},
            "vm digest": dict(transcripts=dict(fixed, vm=pinned(TRACE)["vm"])),
            "missing trace": dict(traces=dict(row["traces"], run=None)),
        }
        for label, change in stale.items():
            with self.subTest(label):
                self.assertFalse(reviewed.accepted(dict(row, **change), "pass", dist.SDK))
        self.assertFalse(reviewed.accepted({k: v for k, v in row.items() if k != "traces"}, "pass", dist.SDK))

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
            "traces on plain pin": (PATH, lambda row: row.update(traces=traces(TRACE))),
            "missing traces": (TRACE, lambda row: row.pop("traces")),
            "changed trace": (TRACE, lambda row: row["traces"].update(stock="0" * 64)),
            "other trace pins": (TRACE, lambda row: row.update(traces=traces(TRACE_OTHER))),
            "reordered traces": (TRACE, lambda row: row.update(traces=dict(reversed(row["traces"].items())))),
            "invalid trace": (TRACE, lambda row: row["traces"].update(vm="x")),
            "relabeled trace pass": (TRACE, lambda row: row.update(outcome="pass", vm="PASS", embedded="PASS")),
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
        trace = next(i for i, row in enumerate(result["results"]) if row["test"] == TRACE)
        forged = {
            "missing transcript evidence": (index, lambda row: row.pop("transcripts")),
            "missing transcript evidence ": (trace, lambda row: row.pop("traces")),
            "missing transcript evidence  ": (index, lambda row: row.update(traces=traces(TRACE))),
            "unrecognized expectation-only comparison ": (trace, lambda row: row["traces"].update(run="0" * 64)),
            "unrecognized expectation-only comparison  ": (trace, lambda row: row["transcripts"].update(
                embedded="0" * 64)),
            "reviewed failure transcripts ": (trace, lambda row: row.update(outcome="pass", vm="PASS",
                                                                            embedded="PASS")),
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
            with self.subTest(message), self.assertRaisesRegex(ValueError, message.strip()):
                certify.certificate(data, REVISION)

    def test_runner_and_targeted_batches_request_digests(self):
        result = subprocess.CompletedProcess([], 0, encode(dict(summary=dict(FAIL=0, PASS=1))))
        with patch.object(subprocess, "run", return_value=result) as run, patch("builtins.print"):
            reviewed.run_selection("spl-extra-2", sorted(self.manifests["spl-extra-2"]), "/tmp/cases", REVISION)
        self.assertEqual(run.call_args.args[0].count("--transcript-digests"), 1)
        self.assertTrue(targeted.digests("all", [OTHER]))
        self.assertFalse(targeted.digests("run-vm", [OTHER]))
        self.assertTrue(targeted.digests("all", [TRACE]))
        self.assertFalse(targeted.digests("all", sorted(UNEXECUTED)))
        self.assertLessEqual(PINS.keys() | UNEXECUTED.keys(), targeted.EXCEPTIONS)

    def targeted(self, name, path):
        """Run the targeted check over one batch, editing one driver row."""
        cases = {p: dict(sha256=self.fixture.pins[p], selection=name, embedded=True) for p in self.manifests[name]}
        paths = sorted(cases)
        selected = {p: self.rows[p] for p in paths}

        def driver(edit=None, sdk=dist.SDK, digests=True):
            rows = deepcopy(list(selected.values()))
            for row in rows:
                if row["test"] == path and edit:
                    edit(row)
            data = report(name, rows)
            data.update(jobs=2, timeout=45, transcript_digests=True)
            data["runtime"]["machine"] = "aarch64"
            data["sdk"]["version"] = sdk
            if not digests:
                del data["transcript_digests"]
                for row in data["results"]:
                    row.pop("transcripts", None)
                    row.pop("traces", None)
            identity = {k: data[k] for k in ("runtime", "phpc_sha256", "sdk")}
            return {r["test"]: r for r in targeted.check(data, "all", paths, cases, REVISION, identity)}
        return driver

    def test_targeted_check_accepts_only_exact_evidence(self):
        driver = self.targeted("spl-extra-2", OTHER)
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

    def test_targeted_check_accepts_only_exact_trace_evidence(self):
        driver = self.targeted("zend-bugs-high-2", TRACE)
        rows = driver()
        self.assertEqual(rows[TRACE], dict(test=TRACE, selection="zend-bugs-high-2", outcome="expectation_only",
                                           unexpected=False, run="PASS", vm="FAIL", embedded="FAIL",
                                           **evidence_of(TRACE)))
        # New random stock and run digests still match.
        self.assertFalse(driver(lambda r: r.update(transcripts=pinned(TRACE, "again")))[TRACE]["unexpected"])
        for label, edit in {"stock trace": lambda r: r["traces"].update(stock="0" * 64),
                            "missing traces": lambda r: r.pop("traces"),
                            "embedded digest": lambda r: r["transcripts"].update(embedded="0" * 64)}.items():
            with self.subTest(label):
                self.assertTrue(driver(edit)[TRACE]["unexpected"])
        with self.assertRaisesRegex(ValueError, "invalid trace digests"):
            driver(lambda r: r["traces"].pop("vm"))
        with self.assertRaisesRegex(ValueError, "wrong SDK"):
            driver(sdk="phpc-8.4.29-darwin-aarch64-v2")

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
        self.assertEqual(len(PINS.keys() & self.manifests[name].keys()), EXPECTED[name])
        self.assertTrue(all(c["outcome"] == "expectation_only" and c["unexpected"] for c in patterns))



if __name__ == "__main__":
    unittest.main()
