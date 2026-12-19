"""Synthetic inputs and the frozen snapshot. No php-src checkout, PHP or PHPT execution."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import reachability
from reachability import Case, Manifest, analyze, category, compile_signal, environment, primary
import candidates
import evidence

SNAPSHOT = reachability.HERE / f"php-{reachability.VERSION}.reachability"


def phpt(expect, section=b"EXPECTF"):
    return b"--TEST--\nx\n--FILE--\n<?php\n--" + section + b"--\n" + expect + b"\n"


def records():
    lines = SNAPSHOT.read_text().splitlines()
    return lines[0].split(), [line.split() for line in lines[1:]]


ONE, LATER = "a" * 64, "b" * 64


def fixture():
    """A twelve-path release with one certified selection of four paths."""
    baseline = {
        "version": reachability.VERSION, "total": 12,
        "certificate": {
            "platform": "linux", "revision": "0" * 40, "registry": "1" * 40, "paths": 4,
            "counts": {"pass": 2, "comparison_failure": 0, "matching_rejection": 0,
                       "expectation_only": 1, "skip": 0, "unsupported": 0,
                       "harness_error": 1, "unmeasured": 8},
            "selections": {"one": {"sha256": ONE, "paths": 4, "pass": 2,
                                   "expectation_only": 1, "harness_error": 1}},
            "evidence": {"harness_error": {"compile-diagnostic-exact": 1, "halt-compiler-payload": 0},
                         "expectation_only": {"relocated-length-probed": 1}},
            "compile_signal": {"flagged": 2, "flagged_harness_error": 1, "unflagged_harness_error": 0},
        },
        "reported": {"later": {"sha256": LATER, "paths": 2, "pass": 1, "expectation_only": 0,
                               "compile_diagnostic": 1, "unsupported": 0}},
    }
    registered = {"one": {f"Zend/tests/a{i}.phpt" for i in range(4)}}
    pending = {"later": Manifest(LATER, frozenset({"Zend/tests/bug1.phpt", "Zend/tests/bug2.phpt"}))}
    cases = [Case("Zend/tests/b.phpt", "ready", (), True),
             Case("ext/standard/tests/file/c.phpt", "review", ("filesystem", "section:SKIPIF"), False),
             Case("ext/opcache/tests/d.phpt", "review", ("section:INI",), False),
             Case("ext/intl/tests/e.phpt", "blocked", ("extension:intl",), False),
             Case("ext/opcache/tests/f.phpt", "blocked",
                  ("ini:INI_directive_opcache.preload", "unsupported-section:CONFLICTS"), False),
             Case("Zend/tests/g.phpt", "blocked", ("unsupported-section:heredoc",), True)]
    signals = {path: path.endswith("a0.phpt") for path in registered["one"]}
    return baseline, registered, pending, cases, signals


def run(baseline, registered, pending, cases, signals, digests=None):
    digests = {"one": ONE, **(digests or {})}
    policies = {name: evidence.SELECTIONS["upstream"]._replace(sha256=digests.get(name, "f" * 64))
                for name in registered}
    with patch.dict(evidence.SELECTIONS, policies, clear=True):
        return analyze(12, baseline, registered, pending, cases, signals)


def lines_of(output, kind):
    return {line.split()[1]: line.split()[2:] for line in output if line.startswith(kind + " ")}


class ClassifyTests(unittest.TestCase):
    def test_blocker_categories(self):
        expected = {
            "extension:com_dotnet": "platform", "extension:mysqli": "service",
            "extension:zend_test": "test-extension", "extension:intl": "library-extension",
            "sapi:fpm": "sapi", "unsupported-section:POST": "sapi",
            "unsupported-section:EXPECTHEADERS": "sapi", "unsupported-section:CONFLICTS": "driver-section",
            "unsupported-section:heredoc": "driver-header", "unsupported-section:AaB03x": "driver-header",
            "driver:unknown_EXPECTF_placeholder": "driver-parse",
            "ini:INI_directive_phar.readonly": "ini", "env:ENV_variable_TZ": "env",
        }
        for reason, name in expected.items():
            with self.subTest(reason=reason):
                self.assertEqual(category(reason), name)
        with self.assertRaises(ValueError):
            category("network:x")

    def test_primary_blocker_is_the_most_expensive(self):
        self.assertEqual(primary(("ini:INI_directive_x", "extension:intl")), "library-extension")
        self.assertEqual(primary(("unsupported-section:CONFLICTS", "sapi:cgi")), "sapi")
        self.assertEqual(primary(("extension:mysqli", "extension:com_dotnet")), "platform")

    def test_review_environment_precedence(self):
        self.assertEqual(environment(("filesystem", "network", "section:INI")), "network")
        self.assertEqual(environment(("clock", "random")), "clock")
        self.assertEqual(environment(("section:SKIPIF",)), "sections")

    def test_compile_signal(self):
        flagged = [b"Fatal error: Cannot redeclare %s in %s on line %d",
                   b"\nDeprecated: x in %s on line %d\n\nFatal error: y in %s on line %d",
                   b"PHP Parse error: syntax error, unexpected end of file in %s on line %d"]
        plain = [b"1\nFatal error: y in %s on line %d",
                 b"Fatal error: Uncaught Exception: x in %s:%d\nStack trace:\n#0 {main}",
                 b"Fatal error: Allowed memory size of %d bytes exhausted",
                 b"Warning: x in %s on line %d", b""]
        for expect in flagged:
            self.assertTrue(compile_signal(phpt(expect)), expect)
        self.assertTrue(compile_signal(phpt(flagged[0], b"EXPECT")))
        for expect in plain:
            self.assertFalse(compile_signal(phpt(expect)), expect)
        self.assertFalse(compile_signal(b"--FILE--\n<?php\n"))


class BaselineTests(unittest.TestCase):
    def write(self, baseline):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        self.addCleanup(Path(handle.name).unlink)
        with handle:
            json.dump(baseline, handle)
        return Path(handle.name)

    def test_committed_baseline_is_consistent(self):
        baseline = reachability.load_baseline()
        self.assertEqual(baseline["certificate"]["counts"]["pass"], 4882)
        self.assertEqual(baseline["total"], 21720)
        self.assertEqual(baseline["certificate"]["evidence"]["harness_error"],
                         {"compile-diagnostic-exact": 282, "compile-diagnostic-preview-only": 36,
                          "halt-compiler-payload": 1})
        for name, row in baseline["certificate"]["selections"].items():
            self.assertEqual(row["sha256"], evidence.SELECTIONS[name].sha256, name)

    def test_inconsistent_counts_are_refused(self):
        base = json.loads(reachability.BASELINE.read_text())
        edits = {
            "counts": lambda b: b["certificate"]["counts"].update({"pass": 1}),
            "row": lambda b: b["certificate"]["selections"]["upstream"].update({"pass": 89}),
            "manifest": lambda b: b["certificate"]["selections"]["upstream"].update({"sha256": "x"}),
            "reported-manifest": lambda b: b["reported"]["zend-bugs-low"].pop("sha256"),
            "evidence": lambda b: b["certificate"]["evidence"]["harness_error"].update(
                {"halt-compiler-payload": 2}),
            "signal": lambda b: b["certificate"]["compile_signal"].update(unflagged_harness_error=0),
            "reported": lambda b: b["reported"]["zend-bugs-low"].update({"pass": 0}),
        }
        for name, edit in edits.items():
            with self.subTest(name=name):
                changed = copy.deepcopy(base)
                edit(changed)
                with self.assertRaises((ValueError, KeyError)):
                    reachability.load_baseline(self.write(changed))


class AnalyzeTests(unittest.TestCase):
    def test_every_path_lands_once(self):
        output = run(*fixture())
        paths = lines_of(output, "path")
        self.assertEqual(sum(int(fields[0]) for fields in paths.values()), 12)
        self.assertEqual(paths["strict-pass"][0], "2")
        self.assertEqual(paths["pending:compile-diagnostic"][0], "1")
        self.assertEqual(paths["static-review:filesystem"][0], "1")
        self.assertEqual(paths["static-review:sections"][0], "1")
        self.assertEqual(paths["static-blocked:driver-header"][0], "1")
        self.assertEqual(paths["static-blocked:ini"][0], "1")
        self.assertEqual(paths["static-blocked:library-extension"][0], "1")

    def test_bounds_are_separate_from_scenarios(self):
        output = run(*fixture())
        bound, reported = lines_of(output, "bound"), lines_of(output, "reported")
        scenario = lines_of(output, "scenario")
        # Only the certified compile rejection is rigorous. The pending one is reported.
        self.assertEqual(bound["strict-max"][0], "11")
        self.assertEqual(reported["strict-max"][0], "10")
        # Static tiers remove three blocked paths in a scenario only.
        self.assertEqual(scenario["strict-max-if-static-blocked-stay"][0], "7")
        self.assertEqual(scenario["compile-signal-unmeasured"],
                         ["2", "static-open", "1", "expected-rejections", "1", "static-open-expected", "0"])
        self.assertEqual(scenario["strict-max-if-signal"][0], "9")
        self.assertEqual(scenario["compile-signal"][:2], ["certified", "1"])

    def test_unlocks_accumulate_from_the_cheapest_category(self):
        output = run(*fixture())
        unlock = {line.split()[2]: line.split()[3:] for line in output
                  if line.startswith("static-unlock category")}
        self.assertEqual(unlock["driver-header"], ["primary", "1", "sole", "1", "cumulative", "1"])
        self.assertEqual(unlock["ini"], ["primary", "1", "sole", "0", "cumulative", "2"])
        self.assertEqual(unlock["platform"][-1], "3")
        self.assertIn("static-unlock reason extension:intl library-extension sole 1\n", output)

    def test_registry_growth_is_reported_not_refused(self):
        baseline, registered, pending, cases, signals = fixture()
        registered["new"] = {"Zend/tests/bug1.phpt"}
        pending = {"later": Manifest("c" * 64, frozenset({"Zend/tests/bug2.phpt"}))}
        paths = lines_of(run(baseline, registered, pending, cases, signals), "path")
        self.assertEqual(paths["registered-uncertified"][0], "1")
        self.assertEqual(paths["pending:unreported"][0], "1")
        self.assertEqual(paths["pending:pass"][0], "0")

    def test_same_size_certified_substitution_is_refused(self):
        baseline, registered, pending, cases, signals = fixture()
        with self.assertRaises(ValueError):
            run(baseline, registered, pending, cases, signals, {"one": "c" * 64})
        with self.assertRaises(ValueError):
            run(baseline, {"other": registered["one"]}, pending, cases, signals)
        registered["one"] = set(list(registered["one"])[:3])
        with self.assertRaises(ValueError):
            run(baseline, registered, pending, cases, signals)

    def test_same_size_pending_substitution_earns_no_reported_result(self):
        baseline, registered, pending, cases, signals = fixture()
        changed = {"later": pending["later"]._replace(sha256="c" * 64)}
        output = run(baseline, registered, changed, cases, signals)
        paths = lines_of(output, "path")
        self.assertEqual((paths["pending:unreported"][0], paths["pending:pass"][0]), ("2", "0"))
        self.assertIn(f"input pending later paths 2 sha256 {'c' * 64} reported no\n", output)
        before = lines_of(run(*fixture()), "input")["all"]
        self.assertNotEqual(lines_of(output, "input")["all"], before)

    def test_partition_mismatch_is_refused(self):
        baseline, registered, pending, cases, signals = fixture()
        with self.assertRaises(ValueError):
            run(baseline, registered, pending, cases[1:], signals)


class PendingTests(unittest.TestCase):
    def test_manifests_are_checked_against_the_release(self):
        pins = {"Zend/tests/a.phpt": "1" * 64, "Zend/tests/b.phpt": "2" * 64}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "later" / f"php-{reachability.VERSION}.sha256"
            manifest.parent.mkdir()
            registered_manifest = root / "known" / manifest.name
            registered_manifest.parent.mkdir()
            registered_manifest.write_text(f"{'2' * 64}  Zend/tests/b.phpt\n")
            policy = evidence.SELECTIONS["upstream"]._replace(manifest=registered_manifest)
            with patch.object(reachability, "SHARDS", root), \
                    patch.dict(evidence.SELECTIONS, {"known": policy}, clear=True):
                manifest.write_text(f"{'1' * 64}  Zend/tests/a.phpt\n")
                text = f"{'1' * 64}  Zend/tests/a.phpt\n"
                self.assertEqual(reachability.pending_manifests(pins, {"known": {"Zend/tests/b.phpt"}}),
                                 {"later": Manifest(hashlib.sha256(text.encode()).hexdigest(),
                                                    frozenset({"Zend/tests/a.phpt"}))})
                for text in (f"{'3' * 64}  Zend/tests/a.phpt\n", f"{'2' * 64}  Zend/tests/b.phpt\n", ""):
                    manifest.write_text(text)
                    with self.assertRaises(ValueError):
                        reachability.pending_manifests(pins, {"known": {"Zend/tests/b.phpt"}})


class SnapshotTests(unittest.TestCase):
    def test_snapshot_partitions_the_release(self):
        header, rows = records()
        total = int(header[3])
        paths = {row[1]: int(row[2]) for row in rows if row[0] == "path"}
        self.assertEqual(sum(paths.values()), total)
        values = {(row[0], row[1]): int(row[2]) for row in rows
                  if row[0] in ("bound", "reported", "scenario") and row[2].isdigit()}
        rejections = values["bound", "certified-compile-rejections"]
        self.assertEqual(rejections, sum(count for name, count in paths.items()
                                         if name.startswith("certified-harness-error:compile")))
        self.assertEqual(values["bound", "strict-max"], total - rejections)
        self.assertEqual(values["reported", "strict-max"], values["bound", "strict-max"]
                         - values["reported", "compile-rejections"] - values["reported", "driver-refusals"])
        blocked = sum(count for name, count in paths.items() if name.startswith("static-blocked:"))
        self.assertEqual(values["scenario", "strict-max-if-static-blocked-stay"],
                         values["reported", "strict-max"] - blocked)
        unlocks = [row for row in rows if row[:2] == ["static-unlock", "category"]]
        self.assertEqual([row[2] for row in unlocks], list(reachability.CATEGORIES))
        self.assertEqual(int(unlocks[-1][-1]), blocked)
        for row in unlocks:
            self.assertEqual(int(row[4]), paths["static-blocked:" + row[2]])
        suites = [row for row in rows if row[0] == "suite"]
        self.assertEqual(sum(int(row[3]) for row in suites), total)
        scopes = [row[1] for row in rows if row[0] == "scope"]
        self.assertEqual(scopes, [scope.name for scope in candidates.SCOPES])

    def test_snapshot_identifies_its_inputs(self):
        baseline = reachability.load_baseline()
        _, rows = records()
        certificate = next(row for row in rows if row[0] == "certificate")
        self.assertEqual(certificate[2], baseline["certificate"]["revision"])
        canonical = json.dumps(baseline, sort_keys=True, separators=(",", ":")).encode()
        inputs = [line for line in SNAPSHOT.read_text().splitlines(keepends=True)
                  if line.startswith("input ")]
        self.assertEqual(inputs[0].split()[-1], hashlib.sha256(canonical).hexdigest())
        self.assertEqual(inputs[-1].split()[-1], hashlib.sha256("".join(inputs[:-1]).encode()).hexdigest())
        pending = {line.split()[2]: line.split()[6] for line in inputs if line.startswith("input pending")}
        for name, digest in pending.items():
            self.assertEqual(baseline["reported"][name]["sha256"], digest, name)
        paths = {row[1]: int(row[2]) for row in rows if row[0] == "path"}
        self.assertEqual(paths["strict-pass"], baseline["certificate"]["counts"]["pass"])
        calibration = next(row for row in rows if row[:2] == ["scenario", "compile-signal"])
        flagged = str(baseline["certificate"]["compile_signal"]["flagged"])
        self.assertEqual((calibration[3], calibration[5]), (flagged, flagged))


if __name__ == "__main__":
    unittest.main()
