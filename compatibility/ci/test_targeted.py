"""Offline selector, driver and artifact controls using real registered manifests."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import targeted
from targeted import evidence, reviewed
from test_census import report, REVISION


class TargetedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pins = {}
        for policy in evidence.SELECTIONS.values():
            for line in policy.manifest.read_text().splitlines():
                digest, path = line.split("  ", 1)
                pins[path] = digest
        cls.manifests = evidence.reviewed_manifests(reviewed.VERSION, pins, evidence.SELECTIONS)

    def plan(self, *paths):
        return targeted.select(paths, self.manifests)

    def test_merge_tree_includes_both_move_paths_and_deleted_files(self):
        with tempfile.TemporaryDirectory() as repo:
            def git(*args):
                return subprocess.check_output(["git", "-C", repo, "-c", "user.name=Test",
                                                "-c", "user.email=test@example.org",
                                                "-c", "commit.gpgsign=false", *args]).decode().strip()

            git("init", "-q", "-b", "main")
            root = Path(repo)
            (root / "tests").mkdir()
            (root / "tests/json.rs").write_text("json")
            (root / "tests/vm.rs").write_text("vm")
            git("add", ".")
            git("commit", "-qm", "base")
            with self.assertRaises(ValueError):
                targeted.changes(git("rev-parse", "HEAD"), repo)
            git("checkout", "-qb", "topic")
            git("mv", "tests/json.rs", "tests/byte_strings.rs")
            git("rm", "-q", "tests/vm.rs")
            (root / "space and\nnewline").touch()
            git("add", ".")
            git("commit", "-qm", "move")
            head = git("rev-parse", "HEAD")
            git("checkout", "-q", "main")
            (root / "base-only").touch()
            git("add", ".")
            git("commit", "-qm", "concurrent change")
            base = git("rev-parse", "HEAD")
            git("merge", "-q", "--no-ff", "topic", "-m", "merge")
            self.assertEqual(targeted.changes(git("rev-parse", "HEAD"), repo),
                             (base, head, ["space and\nnewline", "tests/byte_strings.rs",
                                           "tests/json.rs", "tests/vm.rs"]))
            with self.assertRaises(ValueError):
                targeted.changes(head, repo)

    def test_smoke_focus_union_and_exclusions(self):
        plan, cases = self.plan("README.md")
        self.assertEqual(set(cases), set(targeted.SMOKE))
        self.assertTrue(all(c["embedded"] for c in cases.values()))
        paths = ["src/parser/tables.rs", "tests/byte_strings.rs"]
        plan, cases = self.plan(*paths)
        self.assertEqual((plan, cases), self.plan(*reversed(paths)))
        self.assertEqual({s["selection"] for s in plan["selected"]},
                         self.manifests.keys() & {"upstream", "standard-array", "array-functions",
                                                  "array-transforms", "zend-dimensions", "string-formats",
                                                  "standard-strings", "string-functions", "unicode-text",
                                                  "array-extra", "strings-extra", "mbstring-values"})
        self.assertTrue(plan["skipped"])
        self.assertTrue(all(s["reason"] for s in plan["selected"] + plan["skipped"]))
        self.assertTrue(any(not c["embedded"] for c in cases.values()))

    def test_related_topics_extend_existing_groups_without_selecting_everything(self):
        for path, related in (
                ("src/parser/constants.rs", {"zend-names", "class-semantics", "reflection-api"}),
                ("tests/properties.rs", {"lazy-objects", "property-hooks", "zend-objects"}),
                ("tests/methods.rs", {"trait-composition", "zend-invocation", "language-classes"}),
                ("tests/closures.rs", {"zend-invocation", "zend-types", "zend-calls",
                                       "zend-type-declarations"}),
                ("tests/byte_strings.rs", {"strings-extra", "mbstring-values"}),
                ("tests/table_loops.rs", {"array-extra"})):
            with self.subTest(path=path):
                plan, cases = self.plan(path)
                self.assertFalse(plan["broad_inputs"])
                for name in related:
                    paths = self.manifests[name].keys() & cases.keys()
                    self.assertEqual(len(paths), 16)
                    self.assertTrue(any(cases[p]["embedded"] for p in paths))

    def test_json_includes_legacy_cases(self):
        _, cases = self.plan("src/parser/json.rs")
        for name in evidence.LEGACY:
            self.assertTrue(all(p in cases for p in self.manifests[name] if p.startswith("ext/json/")))

    def test_broad_and_vm_only_modes(self):
        for path in ["Cargo.lock", "src/lib.rs", "src/unknown.rs", "experiments/embedded/build.py",
                     "compatibility/phpt.py", "src/embedded.c"]:
            plan, cases = self.plan(path, "tests/properties.rs")
            self.assertFalse(plan["skipped"])
            self.assertLess(len(cases), sum(map(len, self.manifests.values())) // 2)
            self.assertTrue(all(any(cases[p]["embedded"] for p in group if p in cases)
                                for group in self.manifests.values()))
        _, vm = self.plan("tests/vm.rs")
        _, shared = self.plan("src/vm.c")
        self.assertLess(sum(c["embedded"] for c in vm.values()), sum(c["embedded"] for c in shared.values()))
        for path, case in vm.items():
            if path in reviewed.REJECTIONS or path in reviewed.DUMPS:
                self.assertTrue(case["embedded"])

    def test_pins_full_overlap_and_unregistered(self):
        paths = [p.manifest.relative_to(targeted.ROOT).as_posix() for p in evidence.SELECTIONS.values()]
        for path, name in zip(paths, evidence.SELECTIONS):
            plan, cases = self.plan(path)
            self.assertFalse(plan["invalid_pins"])
            self.assertTrue(all(cases[p]["embedded"] for p in self.manifests[name]))
        _, cases = self.plan(*paths[:2])
        tested = [p for _, batch in targeted.batches(cases) for p in batch]
        self.assertCountEqual(tested, list(self.manifests["upstream"].keys() | self.manifests["stdlib"].keys()))
        for path in ["compatibility/shards/new/php-8.4.29.sha256", "compatibility/runtime/upstream.sha256",
                     "compatibility/census/php-8.3.38.shards"]:
            self.assertEqual(self.plan(path, "src/lib.rs")[0]["invalid_pins"], [path])

    def test_only_new_disjoint_release_pins_may_await_registration(self):
        path = "compatibility/shards/new/php-8.4.29.sha256"
        test = "Zend/tests/new.phpt"
        digest = "f" * 64
        line = f"{digest}  {test}\n"
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(subprocess, "check_output", return_value=path.encode() + b"\0") as diff, \
                patch.object(evidence, "inventory", return_value={test: digest}):
            root = Path(tmp).resolve()
            file = root / path
            file.parent.mkdir(parents=True)

            def validate():
                return targeted.awaiting_registration([path], "base", REVISION, root, self.manifests, root)

            file.write_text(line)
            pending = validate()
            plan, cases = targeted.select([path], self.manifests, pending)
            self.assertEqual(len(plan["selected"]), len(self.manifests))
            self.assertEqual(plan["skipped"], [dict(selection="new", reason="awaiting registration", excluded=1)])
            self.assertNotIn(test, cases)
            self.assertFalse(plan["invalid_pins"])
            for bad in ("", line.rstrip(), line.replace("  ", " "), line + line, "0" + line[1:]):
                file.write_text(bad)
                with self.assertRaises(ValueError):
                    validate()
            file.write_text(line)
            earlier = file.parent.parent / "earlier" / file.name
            earlier.parent.mkdir()
            earlier.write_text(line)
            with self.assertRaisesRegex(ValueError, "overlapping"):
                validate()
            diff.return_value = b""
            self.assertEqual(validate(), {})
            self.assertEqual(self.plan(path)[0]["invalid_pins"], [path])

    def driver(self, batch, paths, *args):
        rows = [dict(test=p, sha256=self.cases[p]["sha256"], status="PASS", stock_exit=0,
                     run="PASS", vm="PASS", embedded="PASS") for p in paths]
        data = report("upstream", rows)
        data.update(jobs=2, timeout=45)
        data["runtime"]["machine"] = "aarch64"
        data["sdk"]["version"] = "phpc-8.4.29-linux-aarch64-v2"
        if batch == "run-vm":
            del data["sdk"], data["modes"]["embedded"]
            data["baseline"] = "host"
            for row in data["results"]:
                del row["embedded"]
        return data

    def test_wrong_identity_missing_rows_and_modes(self):
        _, self.cases = self.plan("src/lib.rs")
        identity = self.driver("smoke", targeted.SMOKE)
        for batch, paths in targeted.batches(self.cases):
            for key, value in [("compiler_revision", "c" * 40), ("phpc_sha256", "d" * 64),
                               ("baseline", "other"), ("modes", {}), ("results", [])]:
                data = self.driver(batch, paths)
                data[key] = value
                with self.subTest(batch=batch, key=key), self.assertRaises(ValueError):
                    targeted.check(data, batch, paths, self.cases, REVISION, identity)
            data = self.driver(batch, paths)
            data["runtime"]["php_sha256"] = "e" * 64
            with self.assertRaises(ValueError):
                targeted.check(data, batch, paths, self.cases, REVISION, identity)
            with self.assertRaises(ValueError):
                targeted.check(self.driver(batch, paths), batch, paths[:-1], self.cases, REVISION, identity)

    def test_regression_and_non_execution(self):
        _, self.cases = self.plan("src/lib.rs")
        identity = self.driver("smoke", targeted.SMOKE)
        path = targeted.SMOKE[0]
        for status in ("SKIP", "UNSUPPORTED", "FAIL"):
            row = dict(test=path, sha256=self.cases[path]["sha256"], status=status, reason="raw-diagnostic-canary")
            data = report("upstream", [row])
            data.update(jobs=2, timeout=45, runtime=identity["runtime"], sdk=identity["sdk"])
            rows = targeted.check(data, "smoke", [path], self.cases, REVISION, identity)
            self.assertTrue(rows[0]["unexpected"])
            self.assertNotIn("raw-diagnostic-canary", json.dumps(rows))
            result = dict(results=rows, counts={})
            targeted.finish(result, 601)
            self.assertFalse(result["timing"]["within_goal"])
            self.assertEqual(result["modes"]["run"], {"PASS": 0, "FAIL": 0})

    def test_isolation_and_exit_mismatch(self):
        bad = subprocess.CompletedProcess([], 0, b'{"summary":{"FAIL":1,"PASS":0}}')
        for batch in ("smoke", "run-vm", "all"):
            with patch.object(subprocess, "run", return_value=bad) as run:
                with self.assertRaisesRegex(ValueError, "driver exit"):
                    targeted.run(batch, ["test.phpt"], "/tmp/cases", REVISION, "image")
            command = run.call_args.args[0]
            self.assertIn("type=bind,source=/tmp/cases,target=/cases,readonly", command)
            for flag, value in [("--network", "none"), ("--pull", "never"), ("--cap-drop", "ALL"),
                                ("--user", "65534:65534"), ("--security-opt", "no-new-privileges")]:
                self.assertEqual(command[command.index(flag) + 1], value)
            self.assertIn("--read-only", command)
            self.assertEqual("--embedded" in command, batch != "run-vm")

    def test_rejection_does_not_count_as_execution(self):
        data = dict(counts={}, results=[dict(run="PASS", vm="FAIL", embedded="FAIL",
                                             outcome="harness_error", unexpected=False)])
        targeted.finish(data, 600)
        self.assertEqual(data["executed"], {"run": 1, "vm": 0, "embedded": 0})
        self.assertTrue(data["timing"]["within_goal"])

    def test_artifact_and_error_exit(self):
        _, self.cases = self.plan("src/lib.rs")
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "targeted.json"
            with patch("sys.argv", ["targeted", tmp, REVISION, str(output)]), \
                    patch.object(targeted, "changes", return_value=("base", "head", ["src/lib.rs"])), \
                    patch.object(reviewed, "stage_cases", return_value=self.manifests), \
                    patch.object(targeted, "run", side_effect=self.driver) as run:
                self.assertEqual(targeted.main(), 0)
                data = json.loads(output.read_text())
                self.assertEqual(data["kind"], "targeted")
                self.assertEqual(data["counts"]["reported"], len(self.cases))
                self.assertEqual(data["modes"]["vm"]["PASS"], len(self.cases))
                self.assertLess(data["modes"]["embedded"]["PASS"], len(self.cases))
                self.assertNotIn("verified_coverage", data)
                self.assertNotIn("tested_agreement", data)
                self.assertNotIn("/private/", output.read_text())
                def mismatch(batch, paths, *args):
                    result = self.driver(batch, paths)
                    if batch == "run-vm":
                        result["results"][0].update(status="FAIL", verdict="FAIL", vm="FAIL",
                                                    reason="vm stdout byte 0, raw-diagnostic-canary")
                        for counts in (result["summary"], result["verdicts"], result["modes"]["vm"]):
                            counts["PASS"] -= 1
                            counts["FAIL"] += 1
                    return result

                run.side_effect = mismatch
                self.assertEqual(targeted.main(), 1)
                data = json.loads(output.read_text())
                self.assertEqual(data["status"], "regression")
                self.assertEqual(data["counts"]["unexpected"], 1)
                self.assertNotIn("raw-diagnostic-canary", output.read_text())
                run.side_effect = ValueError("raw-diagnostic-canary failure")
                with self.assertRaises(ValueError):
                    targeted.main()
                self.assertEqual(json.loads(output.read_text())["status"], "error")
                self.assertNotIn("raw-diagnostic-canary", output.read_text())


if __name__ == "__main__":
    unittest.main()
