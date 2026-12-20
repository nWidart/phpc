"""Regression controls using synthetic reports and faults at the phpc boundary."""
from argparse import Namespace
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from compare import compare, validate
from public import project
import linux
import run
from verdicts import totals, verdict


def case(name="a.phpt", status="PASS", **values):
    row = dict(test=name, sha256="a" * 64, status=status)
    if status == "PASS":
        row.update(stock_exit=0, run="PASS", vm="PASS")
    else:
        row["reason"] = "stock EXPECT mismatch"
    return dict(row, **values)


def report(*rows):
    def counts(field, *keys):
        return {key: sum(row.get(field) == key for row in rows) for key in keys}

    return dict(php="/bin/php", version="8.3.38", phpc="/bin/phpc", phpc_sha256="b" * 64,
                root="/tests", local=False, files=False, jobs=1, timeout=30,
                allow_unlimited_memory=False, results=list(rows),
                summary=dict(selected=len(rows), **counts("status", "PASS", "FAIL", "SKIP", "UNSUPPORTED")),
                modes={m: counts(m, "PASS", "FAIL") for m in ("run", "vm")},
                pack_diagnostics=counts("pack_diagnostic", "MATCH", "DIFFER"))


class Comparisons(unittest.TestCase):
    def test_verdicts_partition_the_strict_denominator(self):
        rejected = case("parse.phpt", "FAIL", stock_exit=255, run="PASS", vm="FAIL",
                        pack_diagnostic="MATCH", reason="vm pack exit 255, ...")
        various = case("var.phpt", "FAIL", stock_exit=0, run="PASS", vm="FAIL",
                       expectations={"vm": "MATCH"}, reason="vm stdout byte 3, ...")
        rows = [case(), rejected, various, case("skip.phpt", "SKIP"), case("web.phpt", "UNSUPPORTED")]
        data = report(*(dict(r, verdict=verdict(r)) for r in rows))
        data["verdicts"] = totals(rows)
        validate(data)
        self.assertEqual(data["summary"]["FAIL"], 2)
        self.assertEqual(data["verdicts"], dict(selected=5, PASS=1, EXPECTED_REJECTION=1,
                         EXPECTATION_MATCH=1, XFAIL=0, XPASS=0, FAIL=0, SKIP=1, UNSUPPORTED=1))
        for invalid in (dict(data, verdicts={}), dict(data, results=rows)):
            with self.assertRaises(ValueError):
                validate(invalid)
        for index, update in [(1, dict(verdict="PASS")), (1, dict(expectations={"vm": "MATCH"})),
                              (2, dict(expectations={"run": "MATCH"})), (2, dict(reason="vm exec signal 9, stderr ..."))]:
            invalid = deepcopy(data)
            invalid["results"][index].update(update)
            with self.assertRaises(ValueError):
                validate(invalid)
        new = deepcopy(data)
        new["results"][2].update(verdict="FAIL", expectations={"vm": "DIFFER"})
        new["verdicts"] = totals(new["results"])
        self.assertEqual(compare(data, new)["regressions"][0]["issues"],
                         [{"kind": "expectation", "mode": "vm"}])

    def test_xfail_cannot_hide_a_new_candidate_failure(self):
        known = case(status="FAIL", stock_exit=0, run="PASS", vm="PASS", xfail="upstream issue",
                     stock_expectation="DIFFER", verdict="XFAIL")
        def detailed(row):
            return dict(report(row), verdicts=totals([row]))
        for current in (dict(known, vm="FAIL", verdict="FAIL"),
                        dict(known, verdict="XPASS", stock_expectation="MATCH")):
            self.assertEqual(compare(detailed(known), detailed(current))["status"], "regression")
        with self.assertRaises(ValueError):
            validate(detailed(dict(known, verdict="XPASS")))
        with self.assertRaises(ValueError):
            validate(report(known))

    def test_embedded_is_an_independent_required_result(self):
        baseline = report(case(embedded="PASS"))
        with self.assertRaises(ValueError):
            validate(baseline)
        baseline["modes"]["embedded"] = {"PASS": 1, "FAIL": 0}
        self.assertEqual(compare(baseline, report(case()))["changed"], ["modes"])
        reduced = dict(baseline, auto_extensions=True)
        self.assertEqual(compare(baseline, reduced)["changed"], ["auto_extensions"])
        for invalid in (dict(baseline, local=True), dict(baseline, results=[case()]),
                        dict(report(case()), auto_extensions=True)):
            with self.assertRaises(ValueError):
                validate(invalid)
        for message, stage in (("link timed out after 2s", "link"),
                               ("embedded signal 9, stderr b''", "embedded")):
            broken = report(case(status="FAIL", stock_exit=0, run="PASS", vm="PASS",
                                 embedded="FAIL", reason="embedded " + message))
            broken["modes"]["embedded"] = {"PASS": 0, "FAIL": 1}
            changes = compare(baseline, broken)["regressions"][0]["issues"]
            self.assertEqual(changes[0]["stage"], stage)
            self.assertIn({"kind": "embedded"}, changes)
            self.assertEqual(compare(broken, baseline)["status"], "ok")
            broken["results"][0]["status"] = "PASS"
            with self.assertRaisesRegex(ValueError, "inconsistent execution status"):
                validate(broken)

    @staticmethod
    def fingerprinted_report():
        legacy = report(case(embedded="PASS"))
        legacy["modes"]["embedded"] = {"PASS": 1, "FAIL": 0}
        runtime = dict(version=legacy["version"], os="Linux", machine="arm64",
                       int_size=8, zts=False, debug=False, modules={"core": "8.3.38", "json": "8.3.38", "spl": "8.3.38"},
                       libraries={"pcre": "10.49", "timezone": "2026.6"}, php_sha256="1" * 64,
                       opcache_sha256="2" * 64, php_config_sha256="3" * 64)
        sdk = dict(version="phpc-test-v2", runtime=deepcopy(runtime), libphpc_sha256="4" * 64,
                   registry_sha256="5" * 64, producer_sha256="6" * 64)
        passed = case(embedded="PASS", verdict="PASS")
        return dict(legacy, runtime=runtime, sdk=sdk, baseline="host", compiler_revision=None,
                    results=[passed], verdicts=totals([passed]), auto_extensions=False)

    def test_linux_requires_reviewed_hashes_and_all_three_modes(self):
        revision = "f" * 40
        rows = [case(name, sha256=digest, embedded="PASS", selected_extensions=["json"], verdict="PASS")
                for digest, name in (line.split("  ", 1) for line in linux.MANIFEST.read_text().splitlines())]
        data = self.fingerprinted_report()
        data.update(report(*rows), version="8.4.29", baseline="sdk", compiler_revision=revision,
                    auto_extensions=True, verdicts=totals(rows))
        data["modes"]["embedded"] = {"PASS": len(rows), "FAIL": 0}
        data["runtime"].update(version="8.4.29", machine="x86_64")
        data["sdk"].update(runtime=data["runtime"], version="phpc-8.4.29-linux-x86_64-v2")
        public = project(data)
        linux.check(public, revision)
        for edit in (dict(compiler_revision=None), dict(baseline="host"), dict(auto_extensions=False),
                     dict(runtime=dict(public["runtime"], machine="aarch64")), dict(results=rows[:-1])):
            with self.subTest(field=next(iter(edit))), self.assertRaises(ValueError):
                linux.check(dict(public, **edit), revision)
        for edit in (dict(sha256="b" * 64), dict(status="SKIP"), dict(status="UNSUPPORTED"),
                     dict(run="FAIL"), dict(vm="FAIL"), dict(embedded="FAIL")):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                linux.check(dict(public, results=[dict(rows[0], **edit), *rows[1:]]), revision)

    def test_fingerprints_require_consistent_evidence(self):
        base = self.fingerprinted_report()
        sdk, runtime = base["sdk"], base["runtime"]
        for key in ("auto_extensions", "verdicts", "compiler_revision"):
            incomplete = base.copy()
            del incomplete[key]
            with self.assertRaisesRegex(ValueError, key):
                validate(incomplete)
        self.assertEqual(compare(base, dict(base, baseline="sdk"))["changed"], ["baseline"])
        with self.assertRaisesRegex(ValueError, "SDK baseline"):
            validate(dict(base, baseline="sdk", sdk=dict(sdk, runtime=dict(runtime, machine="other"))))
        legacy = report(case(embedded="PASS"))
        legacy["modes"]["embedded"] = {"PASS": 1, "FAIL": 0}
        self.assertEqual(compare(legacy, base)["status"], "incomparable")
        with self.assertRaises(ValueError):
            validate(dict(base, compiler_revision="branch-name"))
        for bad in (dict(base, sdk=None), dict(base, runtime={}), dict(base, version="8.3.39"),
                    dict(base, sdk=dict(sdk, libphpc_sha256="bad")), dict(report(case()), sdk=sdk)):
            with self.assertRaises(ValueError):
                validate(bad)

    def test_relocation_keeps_identity_and_export_omits_legacy_paths(self):
        base = self.fingerprinted_report()
        old = dict(base, environment=dict(php="/bin/php", php_config="/bin/php-config"))
        moved = dict(base, php="/opt/php", compiler_revision="b" * 40,
                     environment=dict(php="/opt/php", php_config="/opt/php-config"))
        self.assertEqual(compare(old, moved)["status"], "ok")
        # A legacy producer could include PHP_BINARY alongside the identity.
        paths = deepcopy(moved)
        for fingerprint in (paths["runtime"], paths["sdk"]["runtime"]):
            fingerprint["php"] = "/private/checkout/bin/php"
        safe = project(paths)
        self.assertNotIn("/private/checkout", json.dumps(safe))
        self.assertEqual(safe["sdk"], base["sdk"])
        self.assertEqual(safe["runtime"], base["runtime"])

    def test_dependency_changes_are_incomparable_under_identical_php_versions(self):
        base = self.fingerprinted_report()
        self.assertEqual(compare(base, dict(base, phpc_sha256="7" * 64))["status"], "ok")
        for field in ("runtime.php_sha256", "runtime.opcache_sha256", "runtime.php_config_sha256",
                      "sdk.runtime.php_sha256", "sdk.libphpc_sha256", "sdk.registry_sha256",
                      "sdk.producer_sha256", "sdk.runtime.libraries.pcre", "runtime.libraries.pcre",
                      "sdk.runtime.modules.json", "runtime.machine"):
            new = deepcopy(base)
            *keys, key = field.split(".")
            target = new
            for part in keys:
                target = target[part]
            target[key] = "8" * 64 if key.endswith("sha256") else "other"
            self.assertEqual(compare(base, new), {"status": "incomparable", "changed": [field]})
            del target[key]
            if key != "json":
                with self.assertRaises(ValueError):
                    validate(new)

    def test_automatic_selection_requires_evidence_and_preserves_link_failure(self):
        base = self.fingerprinted_report()
        passed = base["results"][0]
        auto = dict(base, auto_extensions=True,
                    results=[dict(passed, selected_extensions=["json"])])
        validate(auto)
        for invalid in ([], ["unknown"], ["json", "json"], None):
            with self.assertRaises(ValueError):
                validate(dict(auto, results=[dict(passed, selected_extensions=invalid)]))
        with self.assertRaises(ValueError):
            validate(dict(base, auto_extensions=True))
        other = dict(auto, results=[dict(passed, selected_extensions=["json", "spl"])])
        self.assertEqual(compare(auto, other)["changed"], ["a.phpt: selected_extensions"])
        failure = report(case(status="FAIL", stock_exit=0, run="PASS", vm="PASS",
                              embedded="FAIL", reason="embedded link exit 1"))
        failure["modes"]["embedded"] = {"PASS": 0, "FAIL": 1}
        failure["results"][0]["verdict"] = "FAIL"
        broken = dict(auto, results=failure["results"], modes=failure["modes"],
                      summary=failure["summary"], verdicts=totals(failure["results"]))
        self.assertEqual(compare(auto, broken)["status"], "regression")

    def test_public_evidence_omits_raw_paths_and_free_text(self):
        private = "/private/checkout"
        rejection = case(status="FAIL", stock_exit=255, run="PASS", vm="FAIL",
                         pack_diagnostic="MATCH", reason=f"vm pack exit 255, {private}",
                         fixtures={private: "d" * 64})
        rejection["verdict"] = verdict(rejection)
        raw = dict(report(rejection), php=private, phpc=private, root=private,
                   intl=private, intl_sha256="b" * 64, compiler_revision="c" * 40,
                   verdicts=totals([rejection]), environment=dict(php_config=private))
        safe = project(raw)
        self.assertNotIn(private, json.dumps(safe))
        self.assertEqual(safe["compiler_revision"], raw["compiler_revision"])
        self.assertEqual(safe["results"][0]["verdict"], "EXPECTED_REJECTION")
        self.assertEqual(safe["summary"]["FAIL"], 1)
        self.assertEqual(safe["modes"]["vm"]["PASS"], 0)
        gate = dict(status="error", checks={}, error=private, environment=raw["environment"],
                    suites=dict(controls=dict(regressions=[dict(kind="fail", test="a.phpt", actual=rejection)])))
        self.assertNotIn(private, json.dumps(project(gate)))
        with self.assertRaises(ValueError):
            project(report(case(private + "/test.phpt")))

    def test_equal_counts_hide_replacements_and_new_failures(self):
        old = report(case(), case("b.phpt", "FAIL"))
        new = report(case("b.phpt"), case("c.phpt", "FAIL"))
        self.assertEqual(old["summary"], new["summary"])
        changes = compare(old, new)["regressions"]
        self.assertEqual([(r["test"], r["issues"][0]["kind"]) for r in changes],
                         [("a.phpt", "dropped"), ("c.phpt", "fail")])

    def test_new_and_existing_cases_must_not_lose_coverage(self):
        for status in ("SKIP", "FAIL", "UNSUPPORTED"):
            bad = case(status=status)
            for before, after in ((report(case()), report(bad)),
                                  (report(case("b.phpt")), report(case("b.phpt"), bad))):
                self.assertEqual(compare(before, after)["status"], "regression")
                self.assertEqual(compare(after, before)["status"],
                                 "ok" if len(after["results"]) == 1 else "regression")
        self.assertEqual(compare(report(case(status="FAIL")), report(case(status="UNSUPPORTED")))["status"],
                         "regression")

    def test_diagnostics_do_not_replace_execution(self):
        passed = report(case(stock_exit=255))
        diagnostic = case(status="FAIL", stock_exit=255, run="PASS", vm="FAIL",
                          pack_diagnostic="MATCH", reason="vm pack exit 255, ...")
        rejected = report(diagnostic)
        self.assertEqual(compare(passed, rejected)["status"], "regression")
        self.assertEqual(compare(rejected, passed)["status"], "ok")
        for change in (dict(pack_diagnostic="DIFFER"), dict(run="FAIL")):
            self.assertEqual(compare(rejected, report(dict(diagnostic, **change)))["status"], "regression")
        with self.assertRaises(ValueError):
            validate(report(case(stock_exit=255, pack_diagnostic="MATCH")))

    def test_environment_and_inputs_must_match(self):
        before = report(case())
        for key, value in dict(version="8.3.39", php="/other/php", files=True, local=True,
                               timeout=15, jobs=2, allow_unlimited_memory=True,
                               environment={"machine": "arm64"}).items():
            self.assertEqual(compare(before, dict(before, **{key: value}))["status"], "incomparable")
        for key, value in dict(sha256="c" * 64, fixtures={"d.inc": "d" * 64},
                               source_sha256="e" * 64).items():
            self.assertEqual(compare(before, report(case(**{key: value})))["status"], "incomparable")
        self.assertEqual(compare(before, dict(before, phpc_sha256="f" * 64))["status"], "ok")

    def test_incomplete_or_inconsistent_reports_are_invalid(self):
        for bad in (report(), report(case(), case()), report(case(run="FAIL")),
                    report(case(status="FAIL", stock_exit=0)), dict(report(case()), summary={}),
                    dict(report(case()), modes={}), dict(report(case()), pack_diagnostics={})):
            with self.assertRaises(ValueError):
                compare(report(case()), bad)

    def test_transcript_digests_are_complete_for_executed_stages(self):
        digests = dict(stock="1" * 64, run="2" * 64, vm="3" * 64)
        good = dict(report(case(transcripts=digests)), transcript_digests=True)
        validate(good)
        failed = case(status="FAIL", stock_exit=0, run="PASS", vm="FAIL", reason="vm pack exit 1",
                      transcripts=dict(stock="1" * 64, run="2" * 64))
        validate(dict(report(failed), transcript_digests=True))
        unexecuted = case(status="FAIL", transcripts=dict(stock="1" * 64))
        validate(dict(report(unexecuted), transcript_digests=True))
        for evidence in ([], {}, "1" * 64, dict(stock="x"), dict(stock=None), dict(stock="1" * 64, run="2" * 64)):
            with self.subTest(evidence=evidence), self.assertRaisesRegex(ValueError, "without a stock comparison"):
                validate(dict(report(case(status="FAIL", transcripts=evidence)), transcript_digests=True))
        for bad in (report(case(transcripts=digests)), dict(report(case()), transcript_digests=True),
                    dict(good, transcript_digests=False),
                    dict(report(case(transcripts=dict(digests, vm="x"))), transcript_digests=True),
                    dict(report(case(transcripts=dict(digests, embedded="4" * 64))), transcript_digests=True),
                    dict(report(case(transcripts={k: v for k, v in digests.items() if k != "vm"})),
                         transcript_digests=True),
                    dict(report(case(status="FAIL", stock_exit=0, run="PASS", vm="FAIL", reason="vm pack exit 255",
                                     pack_diagnostic="DIFFER", transcripts=digests)), transcript_digests=True)):
            with self.assertRaises(ValueError):
                validate(bad)

    def test_test_module_identity_scope_and_memory_policy_must_match(self):
        baseline = dict(report(case(zend_test=True)), zend_test="/a/zend_test.so",
                        zend_test_sha256="b" * 64, allow_large_memory=True)
        moved = dict(baseline, zend_test="/b/zend_test.so")
        self.assertEqual(compare(baseline, moved)["status"], "ok")
        for changes in (dict(zend_test_sha256="c" * 64), dict(allow_large_memory=False),
                        dict(results=[case()])):
            self.assertEqual(compare(baseline, dict(moved, **changes))["status"], "incomparable")
        for invalid in (report(case(zend_test=True)), dict(baseline, zend_test_sha256=""),
                        dict(baseline, allow_large_memory=1)):
            with self.assertRaises(ValueError):
                validate(invalid)

    def test_include_compilation_strategy_is_part_of_report_identity(self):
        original = report(case())
        with self.assertRaises(ValueError):
            validate(dict(original, runtime_includes=True))
        physical = dict(original, files=True)
        runtime = dict(physical, runtime_includes=True)
        self.assertEqual(compare(physical, runtime)["status"], "incomparable")

    def test_resource_profile_is_part_of_report_identity(self):
        regular = report(case())
        heavy = dict(regular, resource_heavy=True,
                     resource_env={"USE_ZEND_ALLOC": "1", "RUN_RESOURCE_HEAVY_TESTS": "1"})
        self.assertEqual(compare(regular, heavy)["status"], "incomparable")
        for invalid in (dict(heavy, jobs=2), dict(heavy, resource_env={}),
                        dict(regular, resource_env={"USE_ZEND_ALLOC": True})):
            with self.assertRaises(ValueError):
                validate(invalid)

    def test_optional_extension_identity_and_declaration_scope(self):
        for module in ("intl", "opcache"):
            marker = {module: True}
            config = {module: f"/trusted/{module}.so", module + "_sha256": "1" * 64}
            enabled = dict(report(case(**marker)), **config)
            for other in (dict(enabled, **{module + "_sha256": "2" * 64}),
                          dict(report(case()), **config), report(case())):
                self.assertEqual(compare(enabled, other)["status"], "incomparable")
            for invalid in (report(case(**marker)), dict(enabled, **{module: "relative.so"}),
                            dict(enabled, **{module + "_sha256": ""})):
                with self.assertRaises(ValueError):
                    validate(invalid)

    def test_real_process_faults_are_not_ordinary_known_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.phpt").write_text("--TEST--\nfault\n--FILE--\n<?php echo 42;\n--EXPECT--\n42\n")
            tool = root / "phpc"
            tool.write_text('#!/bin/sh\nif [ "$1" = run ]; then kill -TERM $$; fi\nsleep 30\n')
            tool.chmod(0o700)
            proc = subprocess.run([sys.executable, run.COMPAT / "phpt.py", "--json", "--phpc", tool,
                                   "--php-src", root, "--timeout", "2", "a.phpt"],
                                  capture_output=True, timeout=12)
            self.assertEqual(proc.returncode, 1, proc.stderr)
            actual = json.loads(proc.stdout)
            previous = deepcopy(actual)
            previous["results"][0]["reason"] = "run stdout byte 0 | vm pack exit 1"
            self.assertEqual(compare(previous, actual)["regressions"][0]["issues"], [
                {"kind": "signal", "stage": "run", "signal": 15},
                {"kind": "timeout", "stage": "pack"}])

    def test_signals_are_distinct_from_intentional_nonzero_exits(self):
        passed = report(case(stock_exit=137))
        self.assertEqual(compare(passed, passed)["status"], "ok")
        row = case(status="FAIL", reason="stock EXPECT mismatch, got b'signal 9'")
        self.assertEqual(compare(report(row), report(row))["status"], "ok")
        for reason in ("stock signal 9, stderr b''", "vm exec timed out after 2s",
                       "stock EXPECT mismatch | CLEAN signal 9, stderr b''"):
            bad = report(dict(row, reason=reason))
            self.assertEqual(compare(bad, bad)["status"], "regression")

    def test_signalled_php_child_wrapped_by_phpc(self):
        baseline = case(status="FAIL", stock_exit=0, run="FAIL", vm="PASS", reason="run exit 1 (stock 0)")
        reason = ("run exit 143 (stock 0), stderr byte 0, stock b'', "
                  "got b'phpc: PHP terminated by signal 15\\n'")
        actual = compare(report(baseline), report(dict(baseline, reason=reason)))
        self.assertEqual(actual["regressions"][0]["issues"],
                         [{"kind": "signal", "stage": "run", "signal": 15}])

    def test_cli_json_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            baseline, candidate = Path(tmp) / "baseline", Path(tmp) / "candidate"
            baseline.write_text(json.dumps(report(case())))
            for value, code, status in (
                (report(case()), 0, "ok"),
                (report(case(status="FAIL")), 1, "regression"),
                (dict(report(case()), files=True), 2, "incomparable"),
                ({}, 2, "invalid"),
            ):
                candidate.write_text(json.dumps(value))
                proc = subprocess.run([sys.executable, run.HERE / "compare.py", baseline, candidate],
                                      capture_output=True, timeout=5)
                self.assertEqual(proc.returncode, code, proc.stderr)
                self.assertEqual(json.loads(proc.stdout)["status"], status)


class OfflineGate(unittest.TestCase):
    def test_stdlib_uses_checker_verdict_and_same_compiler(self):
        data = report(case(status="FAIL"))
        with tempfile.TemporaryDirectory() as tmp, patch.object(run.subprocess, "run") as child:
            output = Path(tmp) / "stdlib-controls.json"
            for code in (0, 1):
                child.return_value = subprocess.CompletedProcess([], code, json.dumps(data))
                ok = run.run_selection("stdlib-controls", data, data["phpc_sha256"], output)
                self.assertEqual(ok, code == 0)
                self.assertIn("--controls", child.call_args.args[0])
                self.assertEqual(json.loads(output.read_text())["summary"], data["summary"])
            with self.assertRaisesRegex(ValueError, "different PHP or compiler"):
                run.run_selection("extension-cases", data, "c" * 64, output)
            self.assertIn(run.COMPAT / "extensions/check.py", child.call_args.args[0])
            with self.assertRaisesRegex(ValueError, "bundle mode"):
                run.run_selection("stdlib-moved", data, data["phpc_sha256"], output)
            child.return_value = subprocess.CompletedProcess(
                [], 0, json.dumps(dict(data, files=True)))
            self.assertTrue(run.run_selection("stdlib-moved", data, data["phpc_sha256"], output))

    def test_moved_language_suite_requires_all_fixtures_and_actual_relocation(self):
        names = (run.HERE / "fixtures.txt").read_text().splitlines()
        exits = {"shutdown.phpt": 17, "diagnostics.phpt": 255, "memory-limit.phpt": 255}
        cases = {name: case(name, stock_exit=exits.get(name, 0)) for name in names}
        self.assertEqual(run.check_suite("moved", cases, "8.4"), [])
        self.assertIn("fiber-lifetime.phpt", cases)
        del cases["fiber-lifetime.phpt"]
        self.assertEqual(run.check_suite("moved", cases, "8.4")[0]["kind"], "dropped")
        data = report(*cases.values())
        with tempfile.TemporaryDirectory() as tmp, patch.object(run.subprocess, "run") as child:
            child.return_value = subprocess.CompletedProcess([], 0, json.dumps(data))
            with self.assertRaisesRegex(ValueError, "unexpected driver environment"):
                run.run_suite("moved", Namespace(jobs=1, minor="8.4"), data,
                              Path(tmp) / "moved.json")
            self.assertIn("--files", child.call_args.args[0])

    def test_include_and_source_suites_require_physical_layout_and_real_execution(self):
        for suite, layout, deferred in (("local-includes", "--local", True), ("includes", "--files", True),
                                        ("local-paths", "--local", False), ("files", "--files", False)):
            self.assertIn(layout, run.SUITES[suite])
            self.assertEqual("--runtime-includes" in run.SUITES[suite], deferred)
            names = (["unused-include.phpt", "late-include.phpt"] if deferred else
                     ["source-read.phpt", "reflection-file.phpt", "exception-file.phpt"])
            if suite == "files":
                names += ["server-gpc.phpt", "relocation.phpt"]
            rows = {n: case(n, stock_exit=19 if n == "unused-include.phpt" else 0) for n in names}
            self.assertEqual(run.check_suite(suite, rows, "8.4"), [])
            if deferred:
                rows[names[0]]["stock_exit"] = 0
            else:
                rows[names[0]] = case(names[0], "FAIL", verdict="EXPECTATION_MATCH")
            self.assertEqual([p["test"] for p in run.check_suite(suite, rows, "8.4")], [names[0]])

    def test_config_version_and_binary_identity(self):
        runtime = json.dumps(dict(version="8.3.38", php=sys.executable))
        for version, binary in (("8.4.29", sys.executable), ("8.3.38", __file__)):
            with patch.object(run, "probe", side_effect=[runtime, version, binary]):
                with self.assertRaisesRegex(ValueError, "does not match"):
                    run.preflight("8.3")

    def test_missing_and_unexpected_fixtures(self):
        cases = {"other.phpt": case("other.phpt")}
        problems = run.check_suite("files", cases, "8.3")
        self.assertEqual({p["kind"] for p in problems}, {"dropped", "unreviewed"})
        hooks = "property-hooks.phpt"
        cases = {hooks: case(hooks, "SKIP", reason="skip requires PHP 8.4")}
        for minor, expected in (("8.3", False), ("8.4", True)):
            problems = run.check_suite("local", cases, minor)
            self.assertEqual(any(p["test"] == hooks for p in problems), expected)

    def test_wrong_failure_cannot_satisfy_negative_controls(self):
        for row in (case(status="FAIL", reason="stock timed out after 1s"), case()):
            cases = {name: dict(row, test=name) for name in run.CONTROLS}
            self.assertEqual(len(run.check_suite("controls", cases, "8.4")), 3)
        name = "controls/wrong.phpt"
        reason = run.CONTROLS[name][2] + " | CLEAN timed out after 30s"
        problems = run.check_suite("controls", {name: case(name, "FAIL", reason=reason)}, "8.4")
        self.assertIn(name, [p["test"] for p in problems])

    def test_payload_controls_require_the_exact_refusal_and_the_safe_pass(self):
        name = "controls/payload.phpt"
        refusal = ("vm pack exit 1, stdout b'', stderr b'phpc: cannot pack __halt_compiler() payload in "
                   "{}/work/controls/payload.php: unproven `substr` on line 1 may read it, "
                   "source-free builds omit the payload\\n'")
        old = "vm pack exit 1, stdout b'', stderr b'phpc: cannot pack __halt_compiler() payloads\\n'"
        for root, ok in (("/tmp/phpt-ab1_cd2e", True), ("/private/var/folders/x/T/phpt-ab1_cd2e", True),
                         ("/tmp/other", False)):
            row = case(name, "FAIL", stock_exit=0, run="PASS", reason=refusal.format(root))
            self.assertEqual(name in [p["test"] for p in run.check_suite("controls", {name: row}, "8.4")],
                             not ok)
        for reason in (old, refusal.format("/tmp/phpt-ab1_cd2e") + " | extra",
                       refusal.format("/tmp/phpt-ab1_cd2e").replace("substr", "readfile")):
            row = case(name, "FAIL", stock_exit=0, run="PASS", reason=reason)
            self.assertIn(name, [p["test"] for p in run.check_suite("controls", {name: row}, "8.4")])
        safe = run.SAFE_PAYLOAD
        self.assertEqual(run.check_suite("safe-payload", {safe: case(safe)}, "8.4"), [])
        self.assertEqual(run.check_suite("safe-payload", {safe: case(safe, "FAIL")}, "8.4")[0]["test"], safe)


if __name__ == "__main__":
    unittest.main()
