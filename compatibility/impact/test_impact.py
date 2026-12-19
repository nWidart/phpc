import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from coverage_map import c_location, collect, digest, functions
from observe import HERE, controls, measure, observe, run, snapshot
from predict import CASES, changed_ranges, compare, predict, reverse_index


class PredictionTests(unittest.TestCase):
    def setUp(self):
        self.passing = dict.fromkeys(CASES, "PASS")
        self.provenance = {"base": "old", "runtime": "8.4"}
        self.index = reverse_index({
            "loops.phpt": {("src/a.rs", 2, 9), ("src/b.c", 10, 30)},
            "strings.phpt": {("src/b.c", 10, 30)},
            "arithmetic.phpt": {("src/a.rs", 40, 60)},
        }, self.provenance)

    def test_reverse_lookup_and_miss(self):
        ranges = changed_ranges(["src/a.rs", "src/b.c"], """diff --git a/src/a.rs b/src/a.rs
--- a/src/a.rs
+++ b/src/a.rs
@@ -2,3 +2,3 @@
diff --git a/src/b.c b/src/b.c
--- a/src/b.c
+++ b/src/b.c
@@ -30 +30 @@""")
        selected, why = predict(self.index, self.provenance, ranges)
        self.assertEqual(selected, {"loops.phpt", "strings.phpt"})
        after = dict(self.passing, **{"loops.phpt": "FAIL", "arithmetic.phpt": "FAIL"})
        result = compare(self.passing, after, selected, why)
        self.assertEqual(result["missed"], ["arithmetic.phpt"])
        self.assertEqual(result["recall"], 0.5)
        self.assertIsNone(compare(after, after, selected, why)["recall"])

    def test_unknown_stale_and_partial_changes(self):
        for ranges in [None, [], [("src/b.c", 29, 31)], [("src/a.rs", 2, 3), ("src/new.rs", 1, 1)]]:
            self.assertEqual(predict(self.index, self.provenance, ranges)[0], set(CASES))
        for key in self.provenance:
            stale = dict(self.provenance, **{key: "changed"})
            self.assertEqual(predict(self.index, stale, [("src/a.rs", 3, 3)]), (set(CASES), "stale"))
        self.index["schema"] = 0
        self.assertEqual(predict(self.index, self.provenance, [("src/a.rs", 3, 3)])[1], "stale")
        for hunk in ["@@ -3 +3,5 @@", "@@ -3,0 +4 @@", "@@ -3 +2,0 @@", "binary"]:
            self.assertIsNone(changed_ranges(["x"], "--- a/x\n" + hunk))

    def test_partial_index_is_unusable(self):
        for evidence in [{"loops.phpt": {("src/main.rs", 1, 10)}}, dict.fromkeys(CASES, set())]:
            with self.assertRaises(ValueError):
                reverse_index(evidence, self.provenance)

    def test_missing_skipped_or_extra_outcomes(self):
        for rows in [{}, dict(self.passing, other="PASS"), dict.fromkeys(CASES, "SKIP")]:
            with self.assertRaises(ValueError):
                compare(self.passing, rows, set(CASES), None)


class CollectorTests(unittest.TestCase):
    def test_reviewed_inputs(self):
        for case, sha in CASES.items():
            self.assertEqual(digest((HERE.parent / "fixtures" / case).read_bytes()), sha)

    def test_positive_and_negative_controls(self):
        hits = {("src/backend.rs", 1, 10000), ("src/vm.c", 1, 10000)}
        self.assertTrue(controls(HERE.parents[1], hits))
        self.assertFalse(controls(HERE.parents[1], hits | {("src/embedded.rs", 1, 10000)}))

    @patch("observe.subprocess.run")
    def test_reject_modified_fixture(self, command):
        def extract(args, **kwargs):
            if args[0] == "tar":
                fixtures = args[-1] / "compatibility/fixtures"
                fixtures.mkdir(parents=True)
                (fixtures / "arithmetic.phpt").write_bytes(b"modified")
        command.side_effect = extract
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            snapshot("base", Path(tmp) / "old")

    @patch("coverage_map.functions")
    def test_zero_counter_and_external_paths_excluded(self, counters):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "object.1").mkdir()
            (root / "object.1/native.c").write_text("generated")
            rust = dict(count=1, filenames=[str(root / "src/main.rs")],
                        regions=[[2, 1, 3, 5, 1, 0, 0, 0], [5, 1, 8, 2, 0, 0, 0, 0]])
            counters.side_effect = [
                [rust, dict(rust, count=0, filenames=[str(root / "src/other.rs")]),
                 dict(rust, filenames=["/private/external.rs"])],
                [dict(rust, filenames=["/private/native.c"])],
            ]
            hits, gaps = collect(root, root, None)
            self.assertEqual(hits, {("src/main.rs", 2, 8)})
            self.assertEqual(gaps, {"external_rust": 1, "unmapped_c": 1})

    def test_unique_template_only(self):
        lines = [b"generated", b"{", b"return;", b"}"]
        sources = {"src/x.c": b"\nfoo\n{\nreturn;\n}\n"}
        self.assertEqual(c_location(lines, sources, 2, 4), ("src/x.c", 2, 4))
        self.assertIsNone(c_location(lines, sources, 1, 4))
        sources["src/y.c"] = sources["src/x.c"]
        self.assertIsNone(c_location(lines, sources, 2, 4))

    def test_missing_symlink_and_corrupt_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile = root / "1.profraw"
            with self.assertRaises(ValueError):
                functions("c", root, None)
            profile.symlink_to(__file__)
            with self.assertRaises(ValueError):
                functions("c", root, None)
            profile.unlink()
            profile.write_bytes(b"bad")
            with patch("coverage_map.llvm", return_value="tool"), patch("subprocess.run") as command:
                command.return_value.stderr = b"warning"
                with self.assertRaises(ValueError):
                    functions("c", root, None)

    @patch("observe.run", return_value=({"loops.phpt": "PASS"}, "runtime"))
    @patch("observe.collect")
    def test_control_rejects_missing_c_and_cross_contamination(self, collect, run_case):
        for paths in [["src/backend.rs"], ["src/backend.rs", "src/module.c", "src/vm.c", "src/embedded.c"]]:
            collect.return_value = ({(path, 1, 10000) for path in paths}, {})
            with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
                measure(HERE.parents[1], "plain", "instrumented", Path(tmp), "loops.phpt", "runtime")

    @patch("observe.subprocess.run")
    def test_invalid_runner_exit(self, execute):
        row = dict(test="loops.phpt", status="PASS", run="PASS", vm="PASS")
        execute.return_value = subprocess.CompletedProcess([], 1, json.dumps({"results": [row]}))
        with self.assertRaises(ValueError):
            run(Path("."), "phpc", ["loops.phpt"])

    @patch("observe.snapshot")
    @patch("observe.build", return_value=Path(__file__))
    @patch("observe.output", return_value=b"private path")
    @patch("observe.run")
    @patch("observe.measure", side_effect=ValueError("private output"))
    def test_partial_coverage_preserves_complete_comparison(self, measure_case, execute, *_):
        before = dict.fromkeys(CASES, "PASS")
        after = dict(before, **{"loops.phpt": "FAIL"})
        execute.side_effect = [(before, "runtime"), (after, "runtime")]
        with tempfile.TemporaryDirectory() as tmp:
            report = observe(Path(tmp), "base", "head")
        self.assertEqual([call.args[2] for call in execute.call_args_list], [CASES, CASES])
        self.assertEqual(report["predicted"], sorted(CASES))
        self.assertEqual(report["regressions"], ["loops.phpt"])
        self.assertIsNone(report["recall"])
        self.assertEqual(report["failed_stage"], "arithmetic.phpt")
        self.assertNotIn("index", report)
        self.assertNotIn("private", json.dumps(report))
