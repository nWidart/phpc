"""Offline gate controls. Synthetic reports, real reviewed manifest hashes."""
from concurrent.futures import Future
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import reviewed
import phpt
from reviewed import evidence
from test_census import encode, report, REVISION


class ReviewedTests(unittest.TestCase):
    def setUp(self):
        self.pins = {"unmeasured.phpt": "a" * 64}
        self.inputs = {}
        for name, policy in evidence.SELECTIONS.items():
            rows = []
            for line in policy.manifest.read_text().splitlines():
                digest, path = line.split("  ", 1)
                self.pins[path] = digest
                rows.append(dict(test=path, sha256=digest, status="PASS",
                                 stock_exit=0, run="PASS", vm="PASS", embedded="PASS"))
            self.inputs[name] = rows
        stub = patch.object(evidence, "inventory", return_value=self.pins)
        stub.start()
        self.addCleanup(stub.stop)

    def reports(self):
        reports = {}
        for name, rows in self.inputs.items():
            raw = report(name, rows)
            raw["runtime"]["machine"] = "aarch64"
            raw["sdk"]["version"] = "phpc-8.4.29-linux-aarch64-v2"
            reports[name] = encode(raw)
        return reports

    def census(self):
        return reviewed.public_census(".", REVISION, self.reports())

    def test_registered_selections_and_overlaps(self):
        data = self.census()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(len(data["results"]), 5222)
        owners = {row["test"]: row["selection"] for row in data["results"]}
        for row in self.inputs["upstream"]:
            self.assertEqual(owners[row["test"]], "upstream")
        self.assertEqual(data["counts"]["unmeasured"], 1)
        self.assertEqual(data["verified_coverage"]["matches"], len(self.pins) - 1)
        self.assertEqual(data["tested_agreement"]["total"], len(self.pins) - 1)
        self.assertEqual(set(data["selections"]), evidence.SELECTIONS.keys())
        self.assertLessEqual(reviewed.REJECTIONS | reviewed.DUMPS.keys(), self.pins.keys())
        self.assertLessEqual(reviewed.PARSE_ERRORS, reviewed.REJECTIONS)
        self.assertFalse(reviewed.REJECTIONS.intersection(reviewed.DUMPS))
        self.assertNotIn("/private/", json.dumps(data))

    def test_missing_selection_row_or_revision_fails_closed(self):
        raw = self.reports()
        for name in raw:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "missing or unknown"):
                reviewed.public_census(".", REVISION, {k: v for k, v in raw.items() if k != name})
        with self.assertRaisesRegex(ValueError, "revision"):
            reviewed.public_census(".", "1" * 40, raw)
        self.inputs["zend-calls"].pop()
        with self.assertRaisesRegex(ValueError, "complete reviewed"):
            self.census()

    def test_new_reports_cannot_change_toolchain_or_legacy_rows(self):
        raw = self.reports()
        for key in ("compiler_revision", "phpc_sha256", "registry_sha256", "producer_sha256",
                    "libphpc_sha256", "php_sha256"):
            data = json.loads(raw["spl-collections"])
            if key == "php_sha256":
                data["runtime"][key] = data["sdk"]["runtime"][key] = "f" * 64
            elif key in data:
                data[key] = "f" * len(data[key])
            else:
                data["sdk"][key] = "f" * 64
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "revision mismatch|mixed compiler"):
                reviewed.public_census(".", REVISION, {**raw, "spl-collections": encode(data)})
        shared = {row["test"] for row in self.inputs["upstream"]}
        duplicates = [row for row in self.inputs["stdlib"] if row["test"] in shared]
        self.assertEqual(len(duplicates), 8)
        duplicates[0]["stock_exit"] = 255
        with self.assertRaisesRegex(ValueError, "conflicting evidence"):
            self.census()

    def rejection(self, path, kind, line):
        if path == reviewed.HALT_PAYLOAD:
            refusal = r"exit 1, stdout b'', stderr b'phpc: cannot pack __halt_compiler() payloads\n'"
            return dict(status="FAIL", stock_exit=0, run="PASS", vm="FAIL", embedded="FAIL",
                        reason=f"vm pack {refusal} | embedded link {refusal}")
        entry = Path(path).with_suffix(".php")
        message = reviewed.DIAGNOSTICS.get(path, (None, "message"))[1]
        output = f"\n{kind} error: {message} in /tmp/phpt-abcdefgh/work/{entry} on line {line}\n".encode()
        if path in reviewed.MULTI_LOCATION:
            location = f"/tmp/phpt-abcdefgh/work/{entry}"
            output = reviewed.MULTI_LOCATION[path].replace("<entry>", location).encode()
        error = f"exit 255, stdout {output!r}, stderr b''"
        return dict(status="FAIL", stock_exit=255, run="PASS", vm="FAIL", embedded="FAIL",
                    pack_diagnostic="MATCH", reason=f"vm pack {error} | embedded link {error}")

    def dump(self, path, exit_code):
        # Exercise the real preview truncation and root translation without running PHP.
        entry = Path("/tmp/phpt-abcdefgh/work") / Path(path).with_suffix(".php")
        virtual = Path("/__phpc__") / entry.name

        def output(name):
            if path in reviewed.VALUE_DUMPS:
                size, prefix = reviewed.VALUE_DUMPS[path]
                value = prefix + str(name)
                if prefix == "{closure:":
                    value += reviewed.CLOSURE_SUFFIXES[path]
                if prefix.startswith("Method "):
                    value = f"{prefix} {{\n  @@ {name}"
                    size += len(str(name)) - len(str(virtual))
                else:
                    size = len(value)
                if path in reviewed.CLOSURE_FILES:
                    return (exit_code, (f'string({size}) "{value}"\n  ["file"]=>\n'
                                        f'  string({len(str(name))}) "{name}"\n').encode(), b"")
                return exit_code, f'string({size}) "{value}"\n'.encode(), b""
            return exit_code, (f'string({len(str(name))}) "{name}"\n' * 2).encode(), b""

        with self.assertRaises(phpt.Failure) as failure:
            phpt.compare(output(entry), output(virtual), entry.parent, True)
        return dict(status="FAIL", stock_exit=exit_code, run="PASS", vm="FAIL", embedded="FAIL",
                    expectations={"vm": "MATCH", "embedded": "MATCH"},
                    reason=f"vm {failure.exception} | embedded {failure.exception}")

    def test_only_reviewed_shapes_permitted_and_never_credited(self):
        for rows in self.inputs.values():
            for row in rows:
                path = row["test"]
                if path in reviewed.REJECTIONS:
                    kind = "Parse" if path in reviewed.PARSE_ERRORS else "Fatal"
                    line = reviewed.REJECTION_LINES.get(path, 3)
                    if path in reviewed.DIAGNOSTICS:
                        line = reviewed.DIAGNOSTICS[path][0]
                    row.update(self.rejection(path, kind, line))
                elif path in reviewed.DUMPS:
                    row.update(self.dump(path, reviewed.DUMPS[path]))
        self.pins.update({f"other-{i}.phpt": "a" * 64 for i in range(21720 - len(self.pins))})
        data = self.census()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["counts"]["unmeasured"], 16498)
        self.assertEqual(data["counts"]["harness_error"], 319)
        self.assertEqual(data["counts"]["expectation_only"], 21)
        self.assertEqual(data["verified_coverage"], evidence.ratio(4882, 21720))
        self.assertEqual(data["tested_agreement"], evidence.ratio(4882, 4903))
        self.assertNotIn("/private/", json.dumps(data))
        self.assertNotIn("/tmp/", json.dumps(data))
        failed = next(row for row in self.inputs["zend-calls"] if row["test"] in reviewed.REJECTIONS)
        original = failed["reason"]
        failed["reason"] = original.partition(" | ")[0] + " | embedded link exit 255, unrelated"
        self.assertEqual(self.census()["status"], "regression")
        failed.update(reason=original, pack_diagnostic="DIFFER")
        self.assertEqual(self.census()["status"], "regression")

    def test_rejections_require_exact_paths_kinds_and_locations(self):
        for path, kind, line in (
                ("Zend/tests/type_declarations/typed_properties_025.phpt", "Parse", 4),
                ("tests/classes/constants_error_006.phpt", "Parse", 8),
                ("tests/classes/constants_error_007.phpt", "Parse", 8),
                ("tests/classes/abstract_derived.phpt", "Fatal", 6),
                ("ext/bcmath/tests/number/class_extends_error.phpt", "Fatal", 3)):
            with self.subTest(path=path):
                row = dict(test=path, **self.rejection(path, kind, line))
                self.assertTrue(reviewed.accepted(row, "harness_error"))
                other = "Parse" if kind == "Fatal" else "Fatal"
                for change in (dict(pack_diagnostic="DIFFER"), dict(stock_exit=0), dict(run="FAIL"),
                               dict(reason=row["reason"].replace(kind, other)),
                               dict(reason=row["reason"].replace(kind, other, 1))):
                    self.assertFalse(reviewed.accepted(dict(row, **change), "harness_error"))
                if not path.startswith("Zend/"):
                    for change in (self.rejection(path, kind, line + 1),
                                   self.rejection("other.phpt", kind, line)):
                        self.assertFalse(reviewed.accepted(dict(row, **change), "harness_error"))
        other = "tests/classes/constants_basic_001.phpt"
        self.assertFalse(reviewed.accepted(dict(test=other, **self.rejection(other, "Fatal", 5)),
                                           "harness_error"))

    def test_filename_exceptions_require_both_expected_lengths_and_exits(self):
        for path, code, size in (("tests/classes/constants_basic_001.phpt", 255, 33),
                                 ("ext/reflection/tests/ReflectionFunction_getFileName.002.phpt", 0, 48)):
            with self.subTest(path=path):
                row = dict(test=path, **self.dump(path, code))
                self.assertTrue(reviewed.accepted(row, "expectation_only"))
                reason = row["reason"]
                for change in (dict(stock_exit=255 - code), dict(vm="PASS"),
                               dict(expectations={"vm": "MATCH", "embedded": "DIFFER"}),
                               dict(reason=reason.replace(f"string({size})", "string(99)")),
                               dict(reason=reason.replace("/work/", "/edit/", 1)),
                               dict(reason="vm stdout byte 3, other | embedded stdout byte 3, other")):
                    self.assertFalse(reviewed.accepted(dict(row, **change), "expectation_only"))

    def test_halt_compiler_refusal_is_specific_to_the_unexecuted_payload(self):
        path = "Zend/tests/ns_080.phpt"
        row = dict(test=path, **self.rejection(path, None, None))
        self.assertTrue(reviewed.accepted(row, "harness_error"))
        for change in (dict(test="Zend/tests/ns_081.phpt"), dict(stock_exit=255),
                       dict(run="FAIL"), dict(pack_diagnostic="MATCH"),
                       dict(reason=row["reason"].replace("cannot pack", "error")),
                       dict(reason=row["reason"].replace("exit 1", "exit 2", 1))):
            self.assertFalse(reviewed.accepted(dict(row, **change), "harness_error"))

    def test_multiple_locations_must_match_the_same_source(self):
        for path in reviewed.MULTI_LOCATION:
            row = dict(test=path, **self.rejection(path, "Fatal", 3))
            self.assertTrue(reviewed.accepted(row, "harness_error"))
            for before, after in (("/work/", "/edit/"), ("Fatal", "Other"), (" on line ", " at ")):
                changed = row["reason"].replace(before, after)
                self.assertFalse(reviewed.accepted(dict(row, reason=changed), "harness_error"))
            pack = row["reason"].partition(" | ")[0].replace("abcdefgh", "12345678", 1)
            changed = pack + " | " + pack.replace("vm pack", "embedded link", 1)
            self.assertFalse(reviewed.accepted(dict(row, reason=changed), "harness_error"))

    def test_expanded_gate_rejects_changed_previews_even_when_both_targets_agree(self):
        for path, (line, _) in reviewed.DIAGNOSTICS.items():
            kind = "Parse" if path in reviewed.PARSE_ERRORS else "Fatal"
            row = dict(test=path, **self.rejection(path, kind, line))
            with self.subTest(path=path):
                self.assertTrue(reviewed.accepted(row, "harness_error"))
                for before, after in (("error: ", "error: other "), (f"line {line}", "line 0"),
                                      (".php on", ".phpx on"), (kind, "Other")):
                    changed = dict(row, reason=row["reason"].replace(before, after))
                    self.assertFalse(reviewed.accepted(changed, "harness_error"))
        for path, (size, prefix) in reviewed.VALUE_DUMPS.items():
            row = dict(test=path, **self.dump(path, reviewed.DUMPS[path]))
            with self.subTest(path=path):
                self.assertTrue(reviewed.accepted(row, "expectation_only"))
                for before, after in ((f"string({size})", "string(99)"), (prefix or "/work/", "other"),
                                      ("stdout", "stderr")):
                    changed = dict(row, reason=row["reason"].replace(before, after))
                    self.assertFalse(reviewed.accepted(changed, "expectation_only"))
                if path in reviewed.CLOSURE_FILES:
                    length = len("/__phpc__/" + Path(path).with_suffix(".php").name)
                    reason = row["reason"].replace(f"string({length}", "string(00")
                    self.assertFalse(reviewed.accepted(dict(row, reason=reason), "expectation_only"))
                self.assertFalse(reviewed.accepted(dict(row, stock_exit=1), "expectation_only"))

    def test_new_difference_is_a_regression_even_with_matching_expectation(self):
        row = next(r for r in self.inputs["standard-array"] if r["test"] not in reviewed.DUMPS)
        row.update(status="FAIL", vm="FAIL", embedded="FAIL",
                   expectations={"vm": "MATCH", "embedded": "MATCH"},
                   reason="vm stdout byte 0, private | embedded stdout byte 0, private")
        result = self.census()
        self.assertEqual(result["status"], "regression")
        self.assertEqual([r["test"] for r in result["results"] if r["unexpected"]], [row["test"]])

    def test_reject_modified_working_file_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            inputs = {"test": {"a.phpt": hashlib.sha256(b"ok").hexdigest()}}
            dest = root / "cases"
            with patch.object(evidence, "reviewed_manifests", return_value=inputs):
                source = root / "a.phpt"
                source.write_bytes(b"edited")
                with self.assertRaisesRegex(ValueError, "changed PHPT"):
                    reviewed.stage_cases(root, dest)
                source.unlink()
                (root / "other").write_bytes(b"ok")
                source.symlink_to("other")
                with self.assertRaisesRegex(ValueError, "unsafe path"):
                    reviewed.stage_cases(root, dest)

    def test_large_selections_start_first_but_reports_keep_registration_order(self):
        manifests = {"small": ["a"], "large": ["b", "c", "d"],
                     "medium": ["e", "f"], "tie": ["g", "h"]}
        with patch.object(reviewed, "ThreadPoolExecutor") as executor:
            submit = executor.return_value.__enter__.return_value.submit
            submit.side_effect = lambda fn, name, *args: self.completed(name)
            reports = reviewed.run_selections(manifests, "/cases", REVISION)
        executor.assert_called_once_with(max_workers=2)
        self.assertEqual([call.args[1] for call in submit.call_args_list],
                         ["large", "medium", "tie", "small"])
        self.assertEqual(list(reports.items()), [(name, name) for name in manifests])

    @staticmethod
    def completed(value):
        future = Future()
        future.set_result(value)
        return future

    def test_runner_submits_every_registered_manifest_once(self):
        manifests = evidence.reviewed_manifests(reviewed.VERSION, self.pins, evidence.SELECTIONS)
        reports = self.reports()

        def run(name, paths, directory, revision):
            self.assertEqual(list(paths), [row["test"] for row in self.inputs[name]])
            self.assertEqual(revision, REVISION)
            return reports[name]

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "census.json"
            with patch.object(reviewed, "stage_cases", return_value=manifests), \
                    patch.object(reviewed, "run_selection", side_effect=run) as submit, \
                    patch.object(sys, "argv", ["reviewed", tmp, REVISION, str(output)]):
                with patch("builtins.print"):
                    self.assertEqual(reviewed.main(), 0)
            self.assertCountEqual([c.args[0] for c in submit.call_args_list], evidence.SELECTIONS)
            self.assertEqual(json.loads(output.read_bytes()), self.census())

    def test_failed_selection_cannot_publish_stale_or_partial_coverage(self):
        manifests = {"small": ["a"], "large": ["b", "c"]}

        def run(name, paths, directory, revision):
            if name == "small":
                raise ValueError("driver failed")
            return b"{}"

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "census.json"
            output.write_text("stale")
            with patch.object(reviewed, "stage_cases", return_value=manifests), \
                    patch.object(reviewed, "run_selection", side_effect=run), \
                    patch.object(sys, "argv", ["reviewed", tmp, REVISION, str(output)]):
                with self.assertRaisesRegex(ValueError, "driver failed"):
                    reviewed.main()
            self.assertFalse(output.exists())

    def test_container_isolation_and_driver_exit(self):
        result = subprocess.CompletedProcess([], 0, encode(dict(summary=dict(FAIL=1, PASS=0))))
        with patch.object(subprocess, "run", return_value=result) as run:
            with self.assertRaisesRegex(ValueError, "driver exit"):
                reviewed.run_selection("stdlib", ["a.phpt"], "/tmp/cases", REVISION)
        command = run.call_args.args[0]
        self.assertEqual(command[command.index("--network") + 1], "none")
        self.assertEqual(command[command.index("--timeout") + 1], "45")
        self.assertIn("type=bind,source=/tmp/cases,target=/cases,readonly", command)
        self.assertIn("--read-only", command)
        self.assertIn("65534:65534", command)
        self.assertIn("no-new-privileges", command)
        self.assertEqual(command[command.index("--pull") + 1], "never")
        self.assertIn("--embedded", command)
        self.assertEqual(command[-1], "a.phpt")


if __name__ == "__main__":
    unittest.main()
