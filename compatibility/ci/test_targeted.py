"""Offline selector, driver and artifact controls using real registered manifests."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import targeted
from targeted import evidence, reviewed
from test_census import report, REVISION
import test_reviewed
from test_reviewed import refused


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
                                                  "array-extra", "array-extra-2", "strings-extra",
                                                  "mbstring-values"})
        self.assertTrue(plan["skipped"])
        self.assertTrue(all(s["reason"] for s in plan["selected"] + plan["skipped"]))
        self.assertTrue(any(not c["embedded"] for c in cases.values()))

    def test_related_topics_extend_existing_groups_without_selecting_everything(self):
        for path, related in (
                ("src/parser/constants.rs", {"zend-names", "class-semantics", "reflection-api"}),
                ("tests/properties.rs", {"lazy-objects", "property-hooks", "zend-objects"}),
                ("tests/methods.rs", {"trait-composition", "zend-invocation", "language-classes"}),
                ("tests/closures.rs", {"zend-invocation", "zend-types", "zend-calls",
                                       "zend-type-declarations", "zend-type-declarations-2"}),
                ("tests/byte_strings.rs", {"strings-extra", "mbstring-values"}),
                ("tests/table_loops.rs", {"array-extra", "array-extra-2"})):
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
        if targeted.digests(batch, paths):
            # A sampled reviewed second-batch exception needs complete digests. Fresh ones pass.
            data["transcript_digests"] = True
            for row in data["results"]:
                row["transcripts"] = {stage: test_reviewed.synthetic(row["test"], stage, "targeted")
                                      for stage in evidence.STAGES}
                if row["test"] in evidence.TRACE_EXPECTATIONS:
                    row["traces"] = {stage: test_reviewed.synthetic(row["test"], stage, "trace")
                                     for stage in evidence.STAGES}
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


KNOWN = evidence.KNOWN_FAILURES
REFUSALS = evidence.REFUSALS
NAME = "zend-direct-f-z-2"
XFAIL = "ext/spl/tests/gh10519.phpt"


def pinned(path):
    return dict(zip(evidence.STAGES, KNOWN[path].transcripts))


class TargetedExceptionTests(unittest.TestCase):
    """Sampled reviewed exceptions run all modes. Known failures need exact digests."""

    def setUp(self):
        self.assertIn(NAME, targeted.REGISTRY.values())
        pins = {}
        for item in evidence.SELECTIONS.values():
            for line in item.manifest.read_text().splitlines():
                digest, path = line.split("  ", 1)
                pins[path] = digest
        self.manifests = evidence.reviewed_manifests(reviewed.VERSION, pins, evidence.SELECTIONS)

    def promoted(self, manifests, *paths):
        plan, cases = targeted.select(paths, manifests)
        with patch.object(targeted, "EXCEPTIONS", frozenset()):
            before_plan, before = targeted.select(paths, manifests)
        # Promotion changes modes only. The sampled set and its counts stay the same.
        self.assertEqual(cases.keys(), before.keys())
        self.assertEqual([{k: v for k, v in s.items() if k != "planned"} for s in plan["selected"]],
                         [{k: v for k, v in s.items() if k != "planned"} for s in before_plan["selected"]])
        changed = {p for p in cases if cases[p]["embedded"] != before[p]["embedded"]}
        self.assertTrue(changed <= targeted.EXCEPTIONS)
        self.assertTrue(all(cases[p]["embedded"] for p in cases if p in targeted.EXCEPTIONS))
        return cases, changed

    def test_sampled_known_failure_xfail_and_unseeded_paths_run_all_modes(self):
        # A registered focus samples a known failure and two refusals. Without promotion they ran two modes.
        cases, changed = self.promoted(self.manifests, "compatibility/shards/zend-direct-f-z-2/probe.py")
        self.assertEqual(changed, {"Zend/tests/settype_object.phpt", "Zend/tests/numeric_literal_separator_007.phpt",
                                   "Zend/tests/objects_008.phpt"})
        self.assertEqual(len(cases.keys() & KNOWN.keys()), 1)
        self.assertEqual(len(cases.keys() & REFUSALS.keys()), 2)
        # A small synthetic selection samples every exception kind and one ordinary path.
        unseeded = next(iter(evidence.UNSEEDED))
        known = "Zend/tests/008.phpt"
        synthetic = dict(upstream=self.manifests["upstream"], synthetic={
            XFAIL: evidence.XFAILS[XFAIL].phpt_sha256, unseeded: evidence.UNSEEDED[unseeded].phpt_sha256,
            known: KNOWN[known].phpt_sha256, "ext/other.phpt": "a" * 64})
        cases, changed = self.promoted(synthetic, "src/lib.rs")
        ranked = sorted(synthetic["synthetic"], key=lambda p: hashlib.sha256(p.encode()).digest())
        self.assertEqual(changed, {XFAIL, unseeded, known} - {ranked[0]})
        self.assertEqual(cases["ext/other.phpt"]["embedded"], ranked[0] == "ext/other.phpt")
        batches = dict(targeted.batches(cases))
        self.assertTrue({XFAIL, unseeded, known} <= set(batches["all"]))
        self.assertFalse(targeted.EXCEPTIONS & set(batches.get("run-vm", ())))

    def driver(self, paths, digests=True, sdk="phpc-8.4.29-linux-aarch64-v2", edit=None, refuse=None):
        """A consistent driver report. `edit` changes each known failure row and `refuse`
        each refusal row before totals."""
        rows = []
        for path in paths:
            row = dict(test=path, sha256=self.cases[path]["sha256"], status="PASS", stock_exit=0,
                       run="PASS", vm="PASS", embedded="PASS")
            if path in KNOWN:
                row.update(status="FAIL", vm="FAIL", embedded="FAIL", transcripts=pinned(path),
                           reason="vm stdout byte 40, expected b'a', got b'b' | "
                                  "embedded stdout byte 40, expected b'a', got b'b'")
                if edit:
                    edit(row)
            elif path in REFUSALS:
                row.update(refused(path))
                if refuse:
                    refuse(row)
            elif digests:
                row["transcripts"] = {s: hashlib.sha256(f"{path}{s}".encode()).hexdigest()
                                      for s in evidence.STAGES}
            rows.append(row)
        data = report("upstream", rows)
        data.update(jobs=2, timeout=45, transcript_digests=True)
        data["runtime"]["machine"] = "aarch64"
        data["sdk"]["version"] = sdk
        if not digests:
            del data["transcript_digests"]
            for row in data["results"]:
                row.pop("transcripts", None)
        return data

    def check(self, data, paths, batch="all"):
        identity = {k: data[k] for k in ("runtime", "phpc_sha256", "sdk")}
        return {r["test"]: r for r in targeted.check(data, batch, paths, self.cases, REVISION, identity)}

    def known_batch(self):
        _, self.cases = targeted.select(["compatibility/shards/zend-direct-f-z-2/probe.py"], self.manifests)
        paths = dict(targeted.batches(self.cases))["all"]
        known = next(p for p in paths if p in KNOWN)
        return paths, known

    def test_exact_known_failure_is_accepted_without_credit(self):
        paths, known = self.known_batch()
        rows = self.check(self.driver(paths), paths)
        self.assertEqual(rows[known], dict(test=known, selection=NAME, outcome="comparison_failure",
                                           unexpected=False, run="PASS", vm="FAIL", embedded="FAIL",
                                           transcripts=pinned(known)))
        refusals = rows.keys() & REFUSALS.keys()
        self.assertEqual(len(refusals), 2)
        for path in refusals:
            self.assertEqual(rows[path], dict(test=path, selection=NAME, outcome="harness_error", unexpected=False,
                                              run="PASS", vm="FAIL", embedded="FAIL",
                                              transcripts=dict(stock=REFUSALS[path].stock, run=REFUSALS[path].run,
                                                               vm=None, embedded=None),
                                              diagnostics=dict(pack="MATCH", link="MATCH")))
        self.assertFalse(any("transcripts" in r for p, r in rows.items() if p not in evidence.COMPLETE_EVIDENCE))
        result = dict(results=list(rows.values()), counts={})
        targeted.finish(result, 1)
        self.assertEqual(result["counts"]["unexpected"], 0)
        self.assertEqual(result["outcomes"]["comparison_failure"], 1)
        self.assertEqual(result["outcomes"]["harness_error"], 2)
        self.assertEqual(result["modes"]["vm"]["FAIL"], 3)
        self.assertNotIn("verified_coverage", result)

    def test_partial_altered_or_relabeled_known_evidence_stays_unexpected(self):
        paths, known = self.known_batch()
        edits = {
            "changed vm digest": lambda r: r["transcripts"].update(vm="0" * 64),
            "changed stock digest": lambda r: r["transcripts"].update(stock="0" * 64),
            "missing embedded digest": lambda r: r["transcripts"].pop("embedded"),
            "swapped targets": lambda r: r["transcripts"].update(
                vm=r["transcripts"]["embedded"], embedded=r["transcripts"]["vm"]),
            "relabeled pass": lambda r: (r.update(status="PASS", vm="PASS", embedded="PASS"), r.pop("reason")),
            "different failed mode": lambda r: r.update(run="FAIL", reason="run stdout byte 1, x | " + r["reason"]),
            "stock exit": lambda r: r.update(stock_exit=255),
        }
        for label, edit in edits.items():
            with self.subTest(label):
                row = self.check(self.driver(paths, edit=edit), paths)[known]
                self.assertTrue(row["unexpected"])
                self.assertNotEqual(row["outcome"], "xfail")

        # A genuine fix keeps its strict pass with complete, new target digests.
        def fix(row, transcripts):
            row.update(status="PASS", vm="PASS", embedded="PASS", transcripts=transcripts)
            del row["reason"]

        fixed = {s: hashlib.sha256(s.encode()).hexdigest() for s in evidence.STAGES}
        row = self.check(self.driver(paths, edit=lambda r: fix(r, fixed)), paths)[known]
        self.assertEqual((row["outcome"], row["unexpected"]), ("pass", False))
        # A pass that still shows the reviewed failure transcript stays unexpected.
        row = self.check(self.driver(paths, edit=lambda r: fix(r, pinned(known))), paths)[known]
        self.assertEqual((row["outcome"], row["unexpected"]), ("pass", True))

    def test_digest_profile_is_exact_per_batch(self):
        paths, known = self.known_batch()
        # Missing digests, a different SDK or a two-mode batch never accept a known failure.
        with self.assertRaisesRegex(ValueError, "unexpected driver profile"):
            self.check(self.driver(paths, digests=False), paths)
        with self.assertRaisesRegex(ValueError, "wrong SDK"):
            self.check(self.driver(paths, sdk="phpc-8.4.29-darwin-aarch64-v2"), paths)
        with self.assertRaisesRegex(ValueError, "outside a full batch"):
            self.check(self.driver(paths), paths, "run-vm")
        # Digests are requested only for batches that hold a known failure or refusal path.
        others = [p for p in paths if p not in evidence.COMPLETE_EVIDENCE]
        with self.assertRaisesRegex(ValueError, "unexpected driver profile"):
            self.check(self.driver(others), others)
        self.assertFalse(any(r["unexpected"] for r in self.check(self.driver(others, digests=False), others).values()))
        bad = subprocess.CompletedProcess([], 0, b'{"summary":{"FAIL":1,"PASS":0}}')
        for batch, names, count in (("all", paths, 1), ("all", others, 0), ("smoke", list(targeted.SMOKE), 0),
                                    ("run-vm", paths, 0)):
            for extra in ((), ("--transcript-digests",)):
                with patch.object(subprocess, "run", return_value=bad) as run, self.assertRaises(ValueError):
                    targeted.run(batch, names, "/tmp/cases", REVISION, "image", extra)
                self.assertEqual(run.call_args.args[0].count("--transcript-digests"), max(count, len(extra)))

    def test_xfail_is_accepted_only_in_a_full_batch(self):
        cases = dict(targeted.select(["src/lib.rs"], self.manifests)[1])
        cases[XFAIL] = dict(selection="synthetic", sha256=evidence.XFAILS[XFAIL].phpt_sha256, embedded=True)
        self.cases = cases
        reason = evidence.XFAILS[XFAIL].reason
        data = self.driver([XFAIL], digests=False)
        data["results"] = [dict(r, status="FAIL", reason=f"XFAIL {reason}", xfail=reason, stock_expectation="DIFFER")
                           for r in data["results"]]
        data = report("upstream", [{k: v for k, v in r.items() if k != "verdict"} for r in data["results"]]) | {
            k: data[k] for k in ("jobs", "timeout", "runtime", "sdk")}
        self.assertEqual(self.check(data, [XFAIL])[XFAIL]["outcome"], "xfail")
        self.assertFalse(self.check(data, [XFAIL])[XFAIL]["unexpected"])
        with self.assertRaisesRegex(ValueError, "outside a full batch"):
            self.check(data, [XFAIL], "run-vm")

    def test_end_to_end_known_failure_batch(self):
        _, self.cases = targeted.select(["compatibility/shards/zend-direct-f-z-2/probe.py"], self.manifests)

        def driver(batch, paths, *args):
            data = self.driver(paths, digests=targeted.digests(batch, paths))
            if batch == "run-vm":
                del data["sdk"], data["modes"]["embedded"]
                data["baseline"] = "host"
                for row in data["results"]:
                    del row["embedded"]
            return data

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "targeted.json"
            with patch("sys.argv", ["targeted", tmp, REVISION, str(output)]), \
                    patch.object(targeted, "changes", return_value=(
                        "base", "head", ["compatibility/shards/zend-direct-f-z-2/probe.py"])), \
                    patch.object(reviewed, "stage_cases", return_value=self.manifests), \
                    patch.object(targeted, "run", side_effect=driver):
                self.assertEqual(targeted.main(), 0)
            data = json.loads(output.read_text())
        self.assertEqual((data["status"], data["counts"]["unexpected"]), ("ok", 0))
        self.assertEqual(data["outcomes"]["comparison_failure"], 1)
        self.assertEqual(data["outcomes"]["harness_error"], 2)
        self.assertEqual([r["test"] for r in data["results"] if "transcripts" in r],
                         ["Zend/tests/numeric_literal_separator_007.phpt", "Zend/tests/objects_008.phpt",
                          "Zend/tests/settype_object.phpt"])

    def test_changed_or_incomplete_refusal_evidence_stays_unexpected(self):
        paths, _ = self.known_batch()
        edits = {
            "link differs after the preview": lambda r: r.update(link_diagnostic="DIFFER"),
            "link left output": lambda r: r.pop("link_diagnostic"),
            "pack differs": lambda r: r.update(pack_diagnostic="DIFFER"),
            "changed stock digest": lambda r: r["transcripts"].update(stock="0" * 64),
            "changed run digest": lambda r: r["transcripts"].update(run="0" * 64),
            "run failed": lambda r: r.update(run="FAIL", reason="run stdout byte 1, x | " + r["reason"]),
            "link timeout": lambda r: (r.pop("link_diagnostic"), r.update(
                reason=r["reason"].partition(" | ")[0] + " | embedded link timed out after 30s")),
        }
        for label, edit in edits.items():
            with self.subTest(label):
                rows = self.check(self.driver(paths, refuse=edit), paths)
                for path in rows.keys() & REFUSALS.keys():
                    self.assertTrue(rows[path]["unexpected"])
                    self.assertNotEqual(rows[path]["outcome"], "pass")
        # A refused target that executed contradicts the driver check.
        with self.assertRaisesRegex(ValueError, "invalid transcript digests"):
            self.check(self.driver(paths, refuse=lambda r: r["transcripts"].update(embedded="0" * 64)), paths)

        # A fix keeps its strict pass only with a digest for every target.
        def fix(row, stages):
            row.update(status="PASS", stock_exit=0, vm="PASS", embedded="PASS",
                       transcripts={s: hashlib.sha256(s.encode()).hexdigest() for s in stages})
            for key in ("reason", "pack_diagnostic", "link_diagnostic"):
                del row[key]

        rows = self.check(self.driver(paths, refuse=lambda r: fix(r, evidence.STAGES)), paths)
        self.assertTrue(all((rows[p]["outcome"], rows[p]["unexpected"]) == ("pass", False)
                            for p in rows.keys() & REFUSALS.keys()))


if __name__ == "__main__":
    unittest.main()
