"""Controls for the script-read audit. Needs no SDK, PHP or private report.

Set PHP_SRC to a tagged php-8.4.29 checkout to also audit the pinned files,
and SCRIPT_READ_REPORT to a private relocatable report to check its rows.
"""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import audit
from audit import CASES, check_row, classify

HANDLE = b"""<?php
$fp = fopen(__FILE__, "r");
var_dump($fp);
fclose($fp);
"""
NAME = "Zend/tests/settype_int.phpt"
ROOT = "/tmp/phpt-abcdefgh/work/"


def row(name=NAME, stock=b"int(0)\n" * 11 + b"int(5)\n\nWar", got=None, prefix="stdout byte 0, "):
    entry = str(Path(name).with_suffix(".php"))
    got = b"\nWarning: fopen(" + (ROOT + entry).encode() + b"): Fail" if got is None else got
    vm = f"vm {prefix}stock {stock!r}, got {got!r}"
    return dict(test=name, stock_exit=0, run="PASS", vm="FAIL", embedded="FAIL", status="FAIL",
                verdict="FAIL", expectations={"vm": "DIFFER", "embedded": "DIFFER"},
                reason=f"{vm} | {vm.replace('vm ', 'embedded ', 1)}")


class Classify(unittest.TestCase):
    def test_handle_only(self):
        self.assertEqual(classify(HANDLE), dict(kind="handle", opens=1, directory=False, closes=True,
                                                uses=[], unknown=[], extra=0))

    def test_reads_seeks_and_metadata_are_unproven(self):
        for call, kind in (("fread($fp, 10)", "bytes"), ("FGETS($fp)", "bytes"),
                           ("stream_get_contents($fp)", "bytes"), ("fseek($fp, 1)", "seek"),
                           ("rewind($fp)", "seek"), ("feof($fp)", "seek"), ("fstat($fp)", "metadata"),
                           ("stream_get_meta_data($fp)", "metadata"), ("new SplFileObject('x')", "class"),
                           ("include 'x.inc'", "path"), ("$_SERVER['SCRIPT_FILENAME']", "path")):
            with self.subTest(call):
                found = classify(HANDLE + call.encode() + b";\n")
                self.assertEqual((found["kind"], found["uses"]), ("unproven", [kind]))

    def test_other_magic_paths_are_unproven(self):
        for extra in (b"file_get_contents(__FILE__);", b"echo __FILE__;", b"echo __DIR__;",
                      b"$fp2 = fopen(__FILE__, 'r');", b"// fread($fp)"):
            with self.subTest(extra):
                self.assertEqual(classify(HANDLE + extra)["kind"], "unproven")

    def test_writable_or_missing_open_is_unproven(self):
        self.assertEqual(classify(HANDLE.replace(b'"r"', b'"r+"'))["kind"], "unproven")
        self.assertEqual(classify(b"<?php var_dump(1);")["kind"], "unproven")

    def test_names_that_contain_reader_names_are_not_reads(self):
        source = HANDLE + b"opendir(__DIR__); $file = 1; $o->fread(1); Foo::stat(); function fread_all() {}"
        self.assertEqual(classify(source)["kind"], "handle")

    def test_unlisted_calls_are_unproven(self):
        for call in (b"bzopen($fp, 'r');", b"is_resource($fp);"):
            with self.subTest(call):
                found = classify(HANDLE + call)
                self.assertEqual((found["kind"], found["uses"]), ("unproven", []))
                self.assertTrue(found["unknown"], found)

    def test_dynamic_calls_are_unproven(self):
        for call in (b"$f = 'fread'; $f($fp);", b"('fre' . 'ad')($fp);", b"eval('');"):
            with self.subTest(call):
                self.assertIn("dynamic", classify(HANDLE + call)["uses"])


class Pins(unittest.TestCase):
    def test_cases_are_pinned_manifest_paths(self):
        self.assertEqual(len(CASES), 20)
        self.assertLessEqual(set(CASES), set(audit.manifest()))
        counts = {kind: sum(c.output == kind for c in CASES.values()) for kind in ("value", "type", "id")}
        self.assertEqual(counts, {"value": 10, "type": 1, "id": 9})
        self.assertLessEqual(set(audit.STOCK_IDS), {n for n, c in CASES.items() if c.output == "id"})
        for name, case in CASES.items():
            self.assertEqual(case.output == "value", not case.lines, name)


class SyntheticSources(unittest.TestCase):
    def audit(self, source, expect=b"bool(true)\n", pin=None):
        name = "Zend/tests/008.phpt"
        data = b"--TEST--\nx\n--FILE--\n" + source + b"\n--EXPECT--\n" + expect
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / name
            path.parent.mkdir(parents=True)
            path.write_bytes(data)
            pins = {name: pin or hashlib.sha256(data).hexdigest()}
            with patch.object(audit, "manifest", lambda: pins), \
                    patch.dict(audit.CASES, {name: audit.Case("value", closes=True)}, clear=True):
                return audit.audit_sources(Path(root))

    def test_accepts_handle_only_file(self):
        self.assertEqual(self.audit(HANDLE)["Zend/tests/008.phpt"]["kind"], "handle")

    def test_rejects_changed_bytes_reads_and_printed_resources(self):
        for message, kwargs in (("hash", dict(source=HANDLE, pin="0" * 64)),
                                ("unproven", dict(source=HANDLE + b"fread($fp, 1);")),
                                ("close", dict(source=HANDLE.replace(b"fclose($fp);", b""))),
                                ("prints a resource", dict(source=HANDLE,
                                                           expect=b"resource(%d) of type (stream)\n"))):
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                self.audit(**kwargs)


class Rows(unittest.TestCase):
    def test_accepts_runtime_open_failure(self):
        self.assertEqual(check_row(row(), CASES[NAME]), dict(target_exit=0, stock_id=5))

    def test_truncated_entry_name(self):
        got = b"\nWarning: fopen(" + (ROOT + "Zend/tests/settype_i").encode()
        check_row(row(got=got), CASES[NAME])

    def test_exit_failure_shape(self):
        name = "Zend/tests/get_resource_id.phpt"
        data = row(name, stock=b"bool(true)\nbool(true)\n", prefix="exit 255 (stock 0), stdout byte 0, ")
        del data["expectations"]
        self.assertEqual(check_row(data, CASES[name])["target_exit"], 255)
        with self.assertRaisesRegex(ValueError, "expectation"):
            check_row(dict(data, expectations={"vm": "DIFFER", "embedded": "DIFFER"}), CASES[name])

    def test_rejects_other_failures(self):
        case = CASES[NAME]
        other = b"\nWarning: fopen(" + (ROOT + "Zend/tests/settype_bool.php").encode() + b"): Fail"
        bad = {
            "modes or verdict": row() | dict(vm="PASS"),
            "pack refused": row() | dict(pack_diagnostic="MATCH"),
            "targets differ": row() | dict(reason=row()["reason"].replace("embedded stdout byte 0",
                                                                          "embedded stdout byte 1")),
            "own entry": row(got=b"\nFatal error: x"),
            "own entry ": row(got=other),
            "failure shape": row(prefix="exit 255 (stock 0), stdout byte 0, "),
            "stock also": row(stock=b"\nWarning: fopen(x"),
            "resource number": row(stock=b"int(0)\n" * 11 + b"int(4)\n"),
        }
        for message, data in bad.items():
            with self.subTest(message), self.assertRaisesRegex(ValueError, message.strip()):
                check_row(data, case)

    def test_report_must_have_exactly_the_pinned_readers(self):
        names = sorted(audit.manifest())
        rows = [dict(test=name, reason="") for name in names]
        with self.assertRaisesRegex(ValueError, "fopen failures differ"):
            audit.audit_report(dict(baseline="sdk", results=rows))
        with self.assertRaisesRegex(ValueError, "relocatable"):
            audit.audit_report(dict(baseline="sdk", local=True, results=rows))


@unittest.skipUnless(os.environ.get("PHP_SRC"), "set PHP_SRC to audit the tagged files")
class Sources(unittest.TestCase):
    def test_pinned_files(self):
        found = audit.audit_sources(Path(os.environ["PHP_SRC"]))
        self.assertEqual({f["kind"] for f in found.values()}, {"handle"})


@unittest.skipUnless(os.environ.get("SCRIPT_READ_REPORT"), "set SCRIPT_READ_REPORT to check a private report")
class Report(unittest.TestCase):
    def test_private_report(self):
        report = json.loads(Path(os.environ["SCRIPT_READ_REPORT"]).read_bytes())
        self.assertEqual(len(audit.audit_report(report)), 20)


if __name__ == "__main__":
    unittest.main()
