"""Controls for the separate filename diagnostic and the strict comparator."""
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from probe import CASES, audit, inspect, phpt


def dump(value, size=None):
    return b'string(%d) "%s"\n' % (len(value) if size is None else size, value)


class FilenameTest(unittest.TestCase):
    def test_strict_difference_survives_logical_match(self):
        root = Path("/long root/長")
        physical = bytes(root / "test.php")
        virtual = b"/__phpc__/test.php"
        stock = (0, dump(physical), b"")
        candidate = (0, dump(virtual), b"")
        inspect(stock, 0, dump(physical))
        inspect(candidate, 0, dump(virtual))
        with self.assertRaisesRegex(phpt.Failure, "stdout byte"):
            phpt.compare(stock, candidate, root, True)

        # A forged physical count matches after the driver's root translation.
        forged = (0, dump(virtual, len(physical)), b"")
        phpt.compare(stock, forged, root, True)
        with self.assertRaisesRegex(ValueError, "byte length"):
            inspect(forged, 0, dump(virtual))

    def test_trace_length_is_checked_in_bytes(self):
        name = "/tmp/長/file with spaces.php"
        path = name.encode()
        with self.assertRaisesRegex(ValueError, "byte length"):
            inspect((0, dump(path) + dump(path, len(name)), b""), 0, dump(path) * 2)

    def test_bad_literal_count_fails_even_if_template_agrees(self):
        stdout = dump(b"/test.php") + dump(b"test", 5)
        with self.assertRaisesRegex(ValueError, "byte length"):
            inspect((0, stdout, b""), 0, stdout)

    def test_wrong_root_with_same_basename_and_length(self):
        with self.assertRaisesRegex(ValueError, "unexpected transcript"):
            inspect((0, dump(b"/other/a.php"), b""), 0, dump(b"/right/a.php"))

    def test_fatal_exit_and_stderr(self):
        stdout = dump(b"/test.php")
        inspect((255, stdout, b""), 255, stdout)
        for exit_code, stderr in ((0, b""), (255, b"warning")):
            with self.assertRaisesRegex(ValueError, "exit or stderr"):
                inspect((exit_code, stdout, stderr), 255, stdout)

    def test_closure_name_and_file(self):
        _, fields = CASES["Zend/tests/closure_034.phpt"]
        path = "/長/file.php".encode()
        # Synthetic template with the same slots as the pinned dump.
        template = b'#%d\nstring(%d) "{closure:%s:%d}"\nstring(%d) "%s"\nline %d\n'
        expected = template % fields(path)
        name = b"{closure:" + path + b":3}"
        actual = b"#1\n" + dump(name) + dump(path) + b"line 3\n"
        self.assertEqual(inspect((0, actual, b""), 0, expected), [len(name), len(path)])
        for changed in (dump(name, len(path)), dump(name, len(name.decode())),
                        dump(name.replace(b"file", b"else")), dump(name.replace(b":3}", b":4}"))):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                inspect((0, actual.replace(dump(name), changed), b""), 0, expected)

    def test_nested_closure_in_static(self):
        _, fields = CASES["Zend/tests/call_user_func_003.phpt"]
        path = "/長 parent/call_user_func_003.php".encode()
        # Same slots as the pinned EXPECTF, without the unchanged indentation.
        template = (b'string(3) "OK!"\n#%d\nstring(%d) "{closure:%s:%d}"\nstring(%d) "%s"\nint(%d)\n'
                    b'#%d\nstring(%d) "{closure:%s:%d}"\nstring(%d) "%s"\nint(%d)\n')
        expected = template % fields(path)
        outer = b"{closure:" + path + b":3}"
        inner = b"{closure:" + outer + b":7}"
        actual = (dump(b"OK!") + b"#1\n" + dump(outer) + dump(path) + b"int(3)\n"
                  + b"#2\n" + dump(inner) + dump(path) + b"int(7)\n")
        self.assertEqual(inspect((0, actual, b""), 0, expected),
                         [3, len(outer), len(path), len(inner), len(path)])
        self.assertEqual(len(inner) - len(outer), 12)
        flat = b"{closure:" + path + b":7}"
        changed = [
            # Changed lengths, including a character count for UTF-8 bytes.
            (dump(outer), dump(outer, len(outer) + 1)),
            (dump(inner), dump(inner, len(outer))),
            (dump(inner), dump(inner, len(inner.decode()))),
            # Wrong names: an unnested inner name, swapped or renamed parents.
            (dump(inner), dump(flat)),
            (dump(inner), dump(b"{closure:" + outer.replace(b":3}", b":4}") + b":7}")),
            (dump(outer), dump(outer.replace(b"call_user", b"call_uber"))),
            (b"#2\n" + dump(inner) + dump(path), b"#2\n" + dump(inner) + dump(path.replace(b"parent", b"Parent"))),
            # Object IDs and lines.
            (b"#2\n", b"#3\n"),
            (b"int(7)\n", b"int(8)\n"),
        ]
        for old, new in changed:
            with self.subTest(new=new), self.assertRaises(ValueError):
                inspect((0, actual.replace(old, new, 1), b""), 0, expected)
        for extra in (actual + b"\n", actual + dump(inner), b"Warning\n" + actual, actual.rstrip()):
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, "unexpected transcript"):
                inspect((0, extra, b""), 0, expected)
        with self.assertRaisesRegex(ValueError, "exit or stderr"):
            inspect((0, actual, b"Deprecated\n"), 0, expected)

    def test_parameter_closure_keeps_literal_line(self):
        _, fields = CASES["Zend/tests/closure_066.phpt"]
        path = b"/__phpc__/closure_066.php"
        template = (b'#1\nstring(%d) "{closure:%s:2}"\nstring(%d) "%s"\nint(%d)\n'
                    b'string(10) "<required>"\n')
        expected = template % fields(path)
        name = b"{closure:" + path + b":2}"
        actual = b"#1\n" + dump(name) + dump(path) + b"int(2)\n" + dump(b"<required>")
        self.assertEqual(inspect((0, actual, b""), 0, expected), [37, 25, 10])
        for old, new in ((dump(name), dump(name, 90)), (dump(path), dump(path, 78)),
                         (dump(name), dump(name.replace(b"066", b"065"))), (b"int(2)", b"int(3)"),
                         (dump(b"<required>"), dump(b"<optional>")),
                         (dump(b"<required>"), dump(b"<required>") + dump(b"<required>"))):
            with self.subTest(new=new), self.assertRaises(ValueError):
                inspect((0, actual.replace(old, new, 1), b""), 0, expected)

    def test_backtrace_oracle_checks_every_site_and_keeps_strict_results(self):
        case = "Zend/tests/named_params/backtrace.phpt"
        virtual = b"/__phpc__/backtrace.php"
        work = Path(tempfile.gettempdir()).resolve() / "phpt-example/work"
        physical = bytes(work / Path(case).with_suffix(".php"))

        def trace(path):
            return (dump(path) + dump(b"test") + b"frame " + path + b"\n" + dump(path)
                    + b"throw " + path + b":6\ntrace " + path + b"(10)\n")

        def run_case(path, options, extensions, result, observations):
            result.update(stock_exit=0, run="PASS", vm="FAIL", embedded="FAIL",
                          expectations={"vm": "MATCH", "embedded": "MATCH"})
            observations.update(stock=(0, trace(physical), b""), run=(0, trace(physical), b""),
                                exec=(0, trace(virtual), b""), embedded=(0, candidate, b""))
            return "FAIL", "stdout byte"

        with tempfile.TemporaryDirectory() as tmp, patch.object(phpt, "run_case", run_case):
            options = SimpleNamespace(root=Path(tmp), files=False, embedded=True)
            path = options.root / case
            path.parent.mkdir(parents=True)
            path.write_bytes(b'--TEST--\nsynthetic\n--FILE--\n--EXPECTF--\n'
                             b'string(%d) "%s"\nstring(4) "test"\nframe %s\n'
                             b'string(%d) "%s"\nthrow %s:%d\ntrace %s(%d)\n')
            candidate = good = trace(virtual)
            row = audit(options, path, CASES[case], None)
            self.assertEqual((row["strict"], row["verdict"]), ("FAIL", "EXPECTATION_MATCH"))
            self.assertEqual(row["diagnosis"], "path representation")
            self.assertEqual(row["raw_equal"], dict(stock=True, run=True, exec=False, embedded=False))
            self.assertEqual(row["dump_bytes"]["exec"], [len(virtual), 4, len(virtual)])
            for site in re.finditer(re.escape(virtual), good):
                candidate = good[:site.start()] + b"/__phpc__/backother.php" + good[site.end():]
                with self.subTest(site=site.start()), self.assertRaisesRegex(ValueError, "unexpected transcript"):
                    audit(options, path, CASES[case], None)
            for candidate in (good.replace(b"test", b"best"), good.replace(b"(4)", b"(5)"),
                              good.replace(b"(10)", b"(11)"), good + b"\n", good + dump(virtual),
                              good.replace(dump(virtual), b"", 1), good.rstrip()):
                with self.subTest(candidate=candidate), self.assertRaisesRegex(ValueError, "embedded:"):
                    audit(options, path, CASES[case], None)


if __name__ == "__main__":
    unittest.main()
