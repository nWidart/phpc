"""Offline harness controls. Use real stock PHP and inject faults at the phpc boundary."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import phpt


CASE = """--TEST--
Control
--FILE--
<?php echo "answer=42\\n"; exit(17); ?>
--EXPECTF--
answer=%d
"""

# Only a test double. Keep a log outside the working directory to verify ordering.
FAKE = r'''#!/bin/sh
set -eu
echo "$1" >> "$0.log"
case "$1" in
    run)
        case "$2" in
            */digits.php) echo answer=43; exit 17 ;;
            */newline.php) printf 'answer=42'; exit 17 ;;
            */timeout.php) sleep 30 ;;
        esac
        exec php -n -f "$2" -- ;;
    pack)
        case "$2" in
            */broken.php) echo 'no bundle' >&2; exit 8 ;;
        esac
        mkdir "$3"
        cp "$2" "$3" ;;
    exec)
        set -- "$2"/*.php
        test ! -e "./${1##*/}"
        case "$1" in
            */status.php) echo answer=42; exit 0 ;;
            */noise.php) echo unexpected >&2 ;;
        esac
        exec php -n -f "$1" -- ;;
    *) exit 99 ;;
esac
'''


class Controls(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "php-src"
        (self.root / "Zend/tests").mkdir(parents=True)
        self.tool = self.base / "phpc"
        self.tool.write_text(FAKE)
        self.tool.chmod(0o700)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, phpt.__file__, "--phpc", self.tool, "--json",
             "--php-src", self.root, *args],
            capture_output=True, timeout=15,
        )

    def suite(self, cases, code=1, *options):
        for name, body in cases.items():
            (self.root / name).write_text(body)
        proc = self.cli(*options, *cases)
        self.assertEqual(proc.returncode, code, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["summary"]["selected"], len(cases))
        rows = {r["test"]: r for r in report["results"]}
        self.assertEqual(list(rows), sorted(cases))
        return report["summary"], rows

    def test_external_selection_and_denominator(self):
        (self.root / "unselected.phpt").write_text("invalid")
        summary, rows = self.suite({
            "Zend/tests/ok.phpt": CASE.replace("\n", "\r\n"),
            "wrong.phpt": CASE.replace("answer=%d", "other=%d"),
            "skip.phpt": CASE.replace("--FILE--", "--SKIPIF--\n<?php die('skip reason'); ?>\n--FILE--"),
            "ini.phpt": CASE + "--INI--\nprecision=3\n",
            "missing.phpt": CASE + "--EXTENSIONS--\nimpossible_module\n",
        })
        self.assertEqual(summary, {"selected": 5, "PASS": 1, "FAIL": 1, "SKIP": 2, "UNSUPPORTED": 1})
        self.assertIn("stock EXPECTF mismatch", rows["wrong.phpt"]["reason"])
        self.assertIn("INI", rows["ini.phpt"]["reason"])
        self.assertEqual(rows["Zend/tests/ok.phpt"]["stock_exit"], 17)
        self.assertEqual((self.base / "phpc.log").read_text(), "run\npack\nexec\n")

    def test_differential_is_stricter_than_expectf(self):
        summary, rows = self.suite({name + ".phpt": CASE for name in
                                    ("digits", "newline", "status", "noise")})
        self.assertEqual(summary["FAIL"], 4)
        for name in ("digits", "newline"):
            row = rows[name + ".phpt"]
            self.assertEqual((row["run"], row["vm"]), ("FAIL", "PASS"))
            self.assertIn("stdout byte", row["reason"])
        for name, reason in (("status", "exit 0 (stock 17)"), ("noise", "stderr byte")):
            row = rows[name + ".phpt"]
            self.assertEqual((row["run"], row["vm"]), ("PASS", "FAIL"))
            self.assertIn(reason, row["reason"])

    def test_pack_failure_blocks_exec(self):
        _, rows = self.suite({"broken.phpt": CASE})
        self.assertIn("pack exit 8", rows["broken.phpt"]["reason"])
        self.assertIn("no bundle", rows["broken.phpt"]["reason"])
        self.assertEqual((self.base / "phpc.log").read_text(), "run\npack\n")

    def test_deadline_and_continuation(self):
        _, rows = self.suite({"timeout.phpt": CASE, "z.phpt": CASE}, 1, "--timeout", "1")
        self.assertIn("run timed out", rows["timeout.phpt"]["reason"])
        self.assertEqual(rows["timeout.phpt"]["vm"], "PASS")
        self.assertEqual(rows["z.phpt"]["status"], "PASS")

    def test_skipif_errors_are_failures(self):
        _, rows = self.suite({"bad.phpt": CASE.replace(
            "--FILE--", "--SKIPIF--\n<?php echo 'skip'; exit(2); ?>\n--FILE--")})
        self.assertIn("SKIPIF exit 2", rows["bad.phpt"]["reason"])

    def test_no_pass_is_not_success(self):
        summary, _ = self.suite({"unsupported.phpt": CASE + "--CLEAN--\n"})
        self.assertEqual(summary["UNSUPPORTED"], 1)
        self.suite({"ok.phpt": CASE}, 0)

    def test_reject_implicit_or_escaping_selections(self):
        outside = self.base / "outside.phpt"
        outside.write_text(CASE)
        (self.root / "link.phpt").symlink_to(outside)
        (self.root / "ok.phpt").write_text(CASE)
        for args in [(), ("link.phpt",), ("../outside.phpt",), (str(self.root / "ok.phpt"),),
                     ("ok.phpt", "./ok.phpt"), ("missing.phpt",)]:
            with self.subTest(args=args):
                self.assertEqual(self.cli(*args).returncode, 2)
        self.assertFalse((self.base / "phpc.log").exists())

    def test_unsupported_syntax(self):
        for text in [CASE + "--FILE--\n", CASE + "--EXPECT--\n", CASE.replace("%d", "%r.*%r"),
                     CASE.replace("--FILE--", "--FILE_EXTERNAL--"), "garbage"]:
            with self.assertRaises(phpt.Unsupported):
                phpt.parse(text.encode())

    def test_oracle_formats(self):
        for fmt, expected, actual in [
            ("EXPECT", b"1\n2", b"1\r\n2\n"),
            ("EXPECTF", b"%s/%d: %i %f %% [%x]", b"p/42: -2 1.2e+3 % [ab]"),
            ("EXPECTREGEX", rb"yes|no", b"yes"),
        ]:
            phpt.check_expectation({fmt: expected}, actual, self.root, 3)
            with self.assertRaises(phpt.Failure):
                phpt.check_expectation({fmt: expected}, actual + b"!", self.root, 3)

    def test_only_exact_vm_roots_are_mapped(self):
        def check(want, got, vm=True):
            phpt.compare((0, want, b""), (0, got, b""), Path("/work"), vm)

        check(b"/work\n/work/f.php:4", b"/__phpc__\n/__phpc__/f.php:4")
        with self.assertRaises(phpt.Failure):
            check(b"/work/f.php", b"/__phpc__/f.php", False)
        for want, got in [(b"/work/f.php", b"/other/f.php"),
                          (b"/work/x", b"/__phpc__/y"),
                          (b"/work:2", b"/__phpc__:3"),
                          (b"/work2", b"/__phpc__2"),
                          (b"/other/work", b"/other/__phpc__")]:
            with self.assertRaises(phpt.Failure):
                check(want, got)


if __name__ == "__main__":
    unittest.main()
