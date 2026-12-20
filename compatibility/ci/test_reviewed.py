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
from scopes import SECOND_BATCHES
from test_census import encode, report, REVISION

STAGES = evidence.STAGES
# The twelve registered second batches. Their synthetic Linux reports carry
# transcript digests and the reviewed shape of every exception they hold.
SECOND = tuple(name for name in evidence.SELECTIONS if name in SECOND_BATCHES)
REFUSAL_OUTPUT = "\\nFatal error: Cannot redeclare class in %s on line 2\\n"
PATTERN_PREVIEW = "stock b'string(52) \"/tmp/x.php\"', got b'string(23) \"/__phpc__/x.php\"'"


def synthetic(path, stage, salt=""):
    return hashlib.sha256(f"{path}\0{stage}\0{salt}".encode()).hexdigest()


def refused(path):
    """The driver row of a reviewed refusal: both targets refused, as stock did, and none ran."""
    pin = evidence.REFUSALS[path]
    pack = f"vm pack exit 255, stdout b'{REFUSAL_OUTPUT % path}', stderr b''"
    return dict(status="FAIL", stock_exit=255, run="PASS", vm="FAIL", embedded="FAIL",
                pack_diagnostic="MATCH", link_diagnostic="MATCH",
                reason=f"{pack} | {pack.replace('vm pack ', 'embedded link ', 1)}",
                transcripts=dict(stock=pin.stock, run=pin.run))


def known_failure(path):
    """The driver row of a reviewed known Linux failure with its exact transcripts."""
    return dict(status="FAIL", stock_exit=0, run="PASS", vm="FAIL", embedded="FAIL",
                reason="vm stdout byte 40, expected b'a', got b'b' | embedded stdout byte 40, expected b'a', got b'b'",
                transcripts=dict(zip(STAGES, evidence.KNOWN_FAILURES[path].transcripts)))


def pattern_digests(path, salt="linux"):
    """The pinned digests. A truncated trace gets fresh stock and run digests for each salt."""
    pin = evidence.EXPECTATION_ONLY[path].transcripts
    if path not in evidence.TRACE_EXPECTATIONS:
        return dict(zip(STAGES, pin))
    return dict(stock=synthetic(path, "stock", salt), run=synthetic(path, "run", salt), vm=pin[2], embedded=pin[3])


def matched(path, salt="linux"):
    """The driver row of a reviewed expectation-only comparison: both targets met the PHPT pattern."""
    pin = evidence.EXPECTATION_ONLY[path]
    row = dict(status="FAIL", stock_exit=pin.stock_exit, run="PASS", vm="FAIL", embedded="FAIL",
               expectations=dict(vm="MATCH", embedded="MATCH"),
               reason=f"vm stdout byte 7, {PATTERN_PREVIEW} | embedded stdout byte 7, {PATTERN_PREVIEW}",
               transcripts=pattern_digests(path, salt))
    if pin.traces is not None:
        row["traces"] = dict(zip(STAGES, pin.traces))
    return row


def linux_evidence(row):
    """Shape one second-batch driver row like the reviewed Linux probe: exceptions exact, others pass."""
    path = row["test"]
    row["transcripts"] = {stage: synthetic(path, stage) for stage in STAGES}
    if path in evidence.TRACE_EXPECTATIONS:
        # The driver records trace digests only for the truncated traces.
        row["traces"] = {stage: synthetic(path, stage, "trace") for stage in STAGES}
    if path in evidence.EXTERNAL_SOURCES:
        row["source_sha256"] = evidence.EXTERNAL_SOURCES[path].sha256
    if path in evidence.KNOWN_FAILURES:
        row.update(known_failure(path))
    elif path in evidence.REFUSALS:
        row.update(refused(path))
    elif path in evidence.EXPECTATION_ONLY:
        row.update(matched(path))
    elif path in reviewed.UNEXECUTED:
        outcome, reason = reviewed.UNEXECUTED[path]
        sha256 = row["sha256"]
        row.clear()
        row.update(test=path, sha256=sha256, status=outcome.upper(), reason=reason)
    elif path in evidence.XFAILS:
        reason = evidence.XFAILS[path].reason
        row.update(status="FAIL", xfail=reason, stock_expectation="DIFFER", reason=f"XFAIL {reason}")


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
        for name in SECOND:
            for row in self.inputs[name]:
                linux_evidence(row)
        stub = patch.object(evidence, "inventory", return_value=self.pins)
        stub.start()
        self.addCleanup(stub.stop)
        # The import checks each reviewed external source against the release blob.
        external = {source.path: source.sha256 for source in evidence.EXTERNAL_SOURCES.values()}
        release = patch.object(evidence, "release_digest", side_effect=lambda repo, version, path: external[path])
        release.start()
        self.addCleanup(release.stop)

    def reports(self, digests=True):
        """One synthetic Linux report per selection. Only second batches request transcript digests."""
        reports = {}
        for name, rows in self.inputs.items():
            if name in SECOND and not digests:
                rows = [{k: v for k, v in row.items() if k not in ("transcripts", "traces")} for row in rows]
            raw = report(name, rows)
            raw["runtime"]["machine"] = "aarch64"
            raw["sdk"]["version"] = "phpc-8.4.29-linux-aarch64-v2"
            if name in SECOND and digests:
                raw["transcript_digests"] = True
            reports[name] = encode(raw)
        return reports

    def census(self):
        return reviewed.public_census(".", REVISION, self.reports())

    def test_registered_selections_and_overlaps(self):
        data = self.census()
        self.assertEqual(data["status"], "ok")
        self.assertEqual((len(evidence.SELECTIONS), len(SECOND), len(data["results"])), (72, 12, 9580))
        owners = {row["test"]: row["selection"] for row in data["results"]}
        for row in self.inputs["upstream"]:
            self.assertEqual(owners[row["test"]], "upstream")
        counts = data["counts"]
        self.assertEqual(counts["unmeasured"], 1)
        # The second batches keep the reviewed Linux shape of #469: 1,194 strict
        # passes among 1,507 rows. Every other row earns no credit.
        self.assertEqual({k: v for k, v in counts.items() if v and k not in ("pass", "unmeasured")},
                         dict(comparison_failure=20, expectation_only=28, xfail=1, diagnostic_only=3,
                              skip=3, unsupported=1, harness_error=257))
        self.assertEqual(data["verified_coverage"]["matches"], len(self.pins) - 1 - 313)
        self.assertEqual(data["tested_agreement"]["total"], len(self.pins) - 1 - 313 + 20 + 28)
        self.assertEqual(set(data["selections"]), evidence.SELECTIONS.keys())
        exceptions = (reviewed.REJECTIONS, reviewed.DUMPS.keys(), reviewed.UNEXECUTED.keys())
        # Every reviewed exception belongs to a registered selection.
        self.assertLessEqual(set().union(*exceptions) | evidence.COMPLETE_EVIDENCE, self.pins.keys())
        self.assertEqual(sum(map(len, exceptions)), len(set().union(*exceptions)))
        self.assertLessEqual(reviewed.PARSE_ERRORS, reviewed.REJECTIONS)
        self.assertNotIn("Zend/tests/ns_080.phpt", set().union(*exceptions))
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
        entry = Path(path).with_suffix(".php")
        if path in reviewed.INVALID_UTF8 or path in reviewed.HALT_REFUSALS:
            if path in reviewed.INVALID_UTF8:
                message = f"invalid utf-8 sequence of 1 bytes from index {reviewed.INVALID_UTF8[path]}"
            else:
                token, line = reviewed.HALT_REFUSALS[path]
                message = (f"cannot pack __halt_compiler() payload in /tmp/phpt-abcdefgh/work/{entry}: "
                           f"unproven `{token}` on line {line} may read it, source-free builds omit the payload")
            refusal = f"exit 1, stdout b'', stderr {f'phpc: {message}{chr(10)}'.encode()!r}"
            return dict(status="FAIL", stock_exit=0, run="PASS", vm="FAIL", embedded="FAIL",
                        reason=f"vm pack {refusal} | embedded link {refusal}")
        message = reviewed.DIAGNOSTICS.get(path, (None, "message"))[1]
        location = f"/tmp/phpt-abcdefgh/work/{entry} on line {line}"
        if path in reviewed.NO_FILE:
            kind, message = reviewed.NO_FILE[path]
            location = "[no active file] on line 0"
        # The driver keeps the first 300 bytes of each stream.
        output = f"\n{kind} error: {message} in {location}\n".encode()[:300]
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

    @staticmethod
    def unexecuted(path):
        outcome, reason = reviewed.UNEXECUTED[path]
        return dict(status=outcome.upper(), reason=reason)

    def test_only_reviewed_shapes_permitted_and_never_credited(self):
        for rows in self.inputs.values():
            for row in rows:
                path = row["test"]
                if path in reviewed.UNEXECUTED:
                    row.clear()
                    row.update(test=path, sha256=self.pins[path], **self.unexecuted(path))
                elif path in reviewed.REJECTIONS:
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
        # Zend/tests/ns_080.phpt passes since source-free builds omit its payload.
        # Synthetic counts with every reviewed shape, not a measured result.
        self.assertEqual(data["counts"]["unmeasured"], 12140)
        self.assertEqual(data["counts"]["harness_error"], 318 + 153 + 257)
        self.assertEqual(data["counts"]["expectation_only"], 21 + 33 + 28)
        self.assertEqual(data["counts"]["comparison_failure"], 20)
        self.assertEqual((data["counts"]["skip"], data["counts"]["unsupported"]), (4 + 3, 7 + 1))
        self.assertEqual(data["verified_coverage"], evidence.ratio(4883 + 2654 + 1194, 21720))
        self.assertEqual(data["tested_agreement"], evidence.ratio(8731, 8731 + 54 + 28 + 20))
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

    def test_source_refusals_are_specific_to_each_file(self):
        old = r"exit 1, stdout b'', stderr b'phpc: cannot pack __halt_compiler() payloads\n'"
        for path in ("Zend/tests/ns_080.phpt", "ext/simplexml/tests/012.phpt"):
            row = dict(test=path, status="FAIL", stock_exit=0, run="PASS", vm="FAIL", embedded="FAIL",
                       reason=f"vm pack {old} | embedded link {old}")
            self.assertFalse(reviewed.accepted(row, "harness_error"))
        for path in [*reviewed.INVALID_UTF8, *reviewed.HALT_REFUSALS]:
            row = dict(test=path, **self.rejection(path, None, None))
            with self.subTest(path=path):
                self.assertTrue(reviewed.accepted(row, "harness_error"))
                pack = row["reason"].partition(" | ")[0]
                for change in (dict(test="Zend/tests/ns_081.phpt"), dict(stock_exit=255),
                               dict(run="FAIL"), dict(pack_diagnostic="MATCH"),
                               dict(reason=row["reason"].replace("phpc: ", "phpc: other ")),
                               dict(reason=row["reason"].replace("index ", "index 1")),
                               dict(reason=row["reason"].replace("line ", "line 1")),
                               dict(reason=row["reason"].replace("/work/", "/edit/")),
                               dict(reason=row["reason"].replace("exit 1", "exit 2", 1)),
                               dict(reason=pack + " | embedded link exit 1, unrelated")):
                    if change.get("reason") != row["reason"]:
                        self.assertFalse(reviewed.accepted(dict(row, **change), "harness_error"))

    def test_unexecuted_cases_require_their_reviewed_reason(self):
        linux = "phpc-8.4.29-linux-aarch64-v2"
        for path, (outcome, reason) in reviewed.UNEXECUTED.items():
            row = dict(test=path, **self.unexecuted(path))
            with self.subTest(path=path):
                self.assertTrue(reviewed.accepted(row, outcome, linux))
                # The #460 cases need the Linux SDK that reported them. The others do not.
                bound = path in reviewed.LINUX_UNEXECUTED
                self.assertEqual(reviewed.accepted(row, outcome), not bound)
                self.assertEqual(reviewed.accepted(row, outcome, "phpc-8.4.29-darwin-aarch64-v2"), not bound)
                other = "unsupported" if outcome == "skip" else "skip"
                self.assertFalse(reviewed.accepted(row, other, linux))
                self.assertFalse(reviewed.accepted(dict(row, reason=reason + "!"), outcome, linux))
                self.assertFalse(reviewed.accepted(dict(row, test="other.phpt"), outcome, linux))
                self.assertFalse(reviewed.accepted(dict(row, run="PASS"), outcome, linux))
                self.assertTrue(reviewed.accepted(dict(test=path), "pass"))

    def test_path_length_dumps_require_matching_target_previews(self):
        for path, code in reviewed.PATH_LENGTH_DUMPS.items():
            row = dict(test=path, **self.dump(path, code))
            with self.subTest(path=path):
                self.assertTrue(reviewed.accepted(row, "expectation_only"))
                vm = row["reason"].partition(" | ")[0]
                for change in (dict(reason=f"{vm} | embedded stdout byte 0, other"),
                               dict(stock_exit=1 if code == 0 else 0), dict(vm="PASS"),
                               dict(expectations={"vm": "MATCH", "embedded": "DIFFER"})):
                    self.assertFalse(reviewed.accepted(dict(row, **change), "expectation_only"))

    def test_truncated_previews_still_check_every_visible_byte(self):
        long = [p for p, (line, message) in reviewed.DIAGNOSTICS.items()
                if len(f"\nFatal error: {message} in /tmp/phpt-abcdefgh/work/{p} on line {line}\n") > 300]
        self.assertEqual(len(long), 4)
        for path in long:
            line, message = reviewed.DIAGNOSTICS[path]
            row = dict(test=path, **self.rejection(path, "Fatal", line))
            with self.subTest(path=path):
                self.assertNotIn(" on line ", row["reason"])
                self.assertTrue(reviewed.accepted(row, "harness_error"))
                pack = row["reason"].partition(" | ")[0]
                for before, after in (("compatible", "compatable"), ("/tmp/", "/var/"),
                                      ("Zend/tests/parameter_", "Zend/tests/parametex_")):
                    changed = pack.replace(before, after, 1)
                    changed += " | " + changed.replace("vm pack ", "embedded link ", 1)
                    self.assertFalse(reviewed.accepted(dict(row, reason=changed), "harness_error"))
        path = next(iter(reviewed.NO_FILE))
        row = dict(test=path, **self.rejection(path, "Parse", 0))
        self.assertTrue(reviewed.accepted(row, "harness_error"))
        for change in (dict(reason=row["reason"].replace("[no active file]", "file")), dict(stock_exit=0)):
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
                                      (".php on", ".phpx on"), (kind, "Other"), ("/tests/", "/test/")):
                    # Four Linux previews end before the location. Check the rest.
                    if before in row["reason"]:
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

    def test_stage_reviewed_external_source_from_verified_checkout(self):
        phpt_digest = hashlib.sha256(b"ok").hexdigest()
        source_digest = hashlib.sha256(b"<?php").hexdigest()
        trusted = {"Zend/a.phpt": evidence.External(phpt_digest, "Zend/a.inc", source_digest)}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "Zend").mkdir()
            (root / "Zend/a.phpt").write_bytes(b"ok")
            source = root / "Zend/a.inc"
            with patch.object(evidence, "reviewed_manifests", return_value={"t": {"Zend/a.phpt": phpt_digest}}), \
                    patch.dict(evidence.EXTERNAL_SOURCES, trusted, clear=True), \
                    patch.object(evidence, "release_digest", return_value=source_digest) as release:
                with self.assertRaises(FileNotFoundError):
                    reviewed.stage_cases(root, root / "missing")
                source.write_bytes(b"<?php\n")
                with self.assertRaisesRegex(ValueError, "changed PHPT or source"):
                    reviewed.stage_cases(root, root / "changed")
                source.unlink()
                (root / "other.inc").write_bytes(b"<?php")
                source.symlink_to("../other.inc")
                with self.assertRaisesRegex(ValueError, "unsafe path"):
                    reviewed.stage_cases(root, root / "symlink")
                source.unlink()
                source.write_bytes(b"<?php")
                release.return_value = "f" * 64
                with self.assertRaisesRegex(ValueError, "differs from release"):
                    reviewed.stage_cases(root, root / "release")
                release.return_value = source_digest
                dest = root / "cases"
                reviewed.stage_cases(root, dest)
                release.assert_called_with(root, reviewed.VERSION, "Zend/a.inc")
                self.assertEqual((dest / "Zend/a.inc").read_bytes(), b"<?php")
                self.assertEqual(sorted(str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file()),
                                 ["Zend/a.inc", "Zend/a.phpt"])
                with patch.dict(evidence.EXTERNAL_SOURCES, {"Zend/a.phpt": trusted["Zend/a.phpt"]._replace(
                        phpt_sha256="e" * 64)}), self.assertRaisesRegex(ValueError, "differs from release"):
                    reviewed.stage_cases(root, root / "phpt")
                with patch.dict(evidence.EXTERNAL_SOURCES, {"Zend/a.phpt": trusted["Zend/a.phpt"]._replace(
                        path="Zend/../a.inc")}), self.assertRaisesRegex(ValueError, "unsafe external"):
                    reviewed.stage_cases(root, root / "unsafe")
            # Without a reviewed entry nothing beside the PHPT is staged.
            with patch.object(evidence, "reviewed_manifests", return_value={"t": {"Zend/a.phpt": phpt_digest}}), \
                    patch.dict(evidence.EXTERNAL_SOURCES, {}, clear=True):
                dest = root / "plain"
                reviewed.stage_cases(root, dest)
                self.assertFalse((dest / "Zend/a.inc").exists())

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
