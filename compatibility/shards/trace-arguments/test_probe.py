"""Controls for the truncated trace argument diagnostic."""
import unittest

from probe import CASES, LIMIT, inspect, phpt, truncated

FRAMES = (b"#0 %s(%d): userErrorHandler(2, 'Undefined varia...', '%s', %d)\n"
          b"#1 %s(%d): GenerateError1('Test1')\n#2 %s(%d): GenerateError2('Test2')\n")
SHORT = b"/private/tmp/sAbCdEfGh/phpt-x/work/Zend/tests/bug29896.php"
MULTIBYTE = "/private/tmp/長AbCdE/phpt-x/work/Zend/tests/bug29896.php".encode()
VIRTUAL = b"/__phpc__/bug29896.php"


def trace(path, argument=None, line=11):
    argument = truncated(path) if argument is None else argument
    return FRAMES % (path, line, argument, line, path, 16, path, 19)


def check(path, stdout, code=0, stderr=b""):
    _, exit_code, count, fields, _ = CASES["Zend/tests/bug29896.phpt"]
    return inspect((code, stdout, stderr), exit_code, count, path, FRAMES % fields(path))


class TruncationTest(unittest.TestCase):
    def test_bytes_are_cut_before_escaping(self):
        self.assertEqual(truncated(SHORT), b"/private/tmp/sA...")
        self.assertEqual(truncated(VIRTUAL), b"/__phpc__/bug29...")
        # Fifteen bytes end inside the three-byte UTF-8 sequence for 長.
        self.assertEqual(truncated(MULTIBYTE), b"/private/tmp/\\xE9\\x95...")
        self.assertEqual(truncated(b"/a\\b\n"), b"/a\\\\b\\n")
        self.assertEqual(truncated(b"x" * LIMIT), b"x" * LIMIT)
        self.assertEqual(truncated(b"x" * (LIMIT + 1)), b"x" * LIMIT + b"...")

    def test_each_parent_and_virtual_path(self):
        for path in (SHORT, MULTIBYTE, VIRTUAL, b"/var/folders/37/T/long root/bug29896.php"):
            with self.subTest(path=path):
                self.assertEqual(check(path, trace(path)), [truncated(path).decode()])

    def test_driver_translation_cannot_repair_a_cut_prefix(self):
        root = b"/private/tmp/sAbCdEfGh/phpt-x/work/Zend/tests"
        stock = (0, trace(SHORT), b"")
        virtual = (0, trace(VIRTUAL), b"")
        check(VIRTUAL, virtual[1])
        with self.assertRaisesRegex(phpt.Failure, "stdout byte"):
            phpt.compare(stock, virtual, root.decode(), True)
        # The translated preview shows a longer physical prefix than stock.
        preview = phpt.VM_ROOT.sub(lambda _: root, virtual[1])
        self.assertIn(b"'" + root + b"/bug29...'", preview)
        # A virtual execution that printed the physical cut passes the driver
        # comparison, but fails at the virtual path.
        forged = (0, trace(VIRTUAL, truncated(SHORT)), b"")
        with self.assertRaisesRegex(ValueError, "truncated argument"):
            check(VIRTUAL, forged[1])

    def test_changed_paths(self):
        other = SHORT.replace(b"sAbCdEfGh", b"sAbCdEfGx")
        with self.assertRaisesRegex(ValueError, "unexpected transcript"):
            check(SHORT, trace(other))
        changed = SHORT.replace(b"/private/tmp/sA", b"/private/tmp/sB")
        with self.assertRaisesRegex(ValueError, "truncated argument"):
            check(SHORT, trace(SHORT, truncated(changed)))
        with self.assertRaisesRegex(ValueError, "truncated argument"):
            check(VIRTUAL, trace(VIRTUAL, b"/__phpc__/bug61..."))

    def test_wrong_truncation(self):
        wrong = [
            truncated(SHORT)[:-4] + b"...",            # 14 bytes
            SHORT[:LIMIT + 1] + b"...",                # 16 bytes
            SHORT,                                     # untruncated
            # Counted in characters: keep all of 長, raw or escaped.
            "/private/tmp/長AB".encode()[:LIMIT + 2] + b"...",
            b"/private/tmp/\\xE9\\x95\\xB7...",
            # Raw bytes, not escaped.
            MULTIBYTE[:LIMIT] + b"...",
        ]
        for path, argument in [(SHORT, a) for a in wrong[:3]] + [(MULTIBYTE, a) for a in wrong[3:]]:
            with self.subTest(argument=argument), self.assertRaisesRegex(ValueError, "truncated argument"):
                check(path, trace(path, argument))

    def test_ellipsis(self):
        cut = truncated(SHORT)[:-3]
        for argument in (cut, cut + b"..", cut + b"....", cut + b"\xe2\x80\xa6"):
            with self.subTest(argument=argument), self.assertRaisesRegex(ValueError, "truncated argument"):
                check(SHORT, trace(SHORT, argument))

    def test_line(self):
        with self.assertRaisesRegex(ValueError, "unexpected transcript"):
            check(SHORT, trace(SHORT, line=12))
        with self.assertRaisesRegex(ValueError, "unexpected transcript"):
            check(SHORT, trace(SHORT).replace(b"(16)", b"(17)"))

    def test_extra_output_exit_and_stderr(self):
        good = trace(VIRTUAL)
        for stdout in (b"\n" + good, good + b"\n", good.rstrip(b"\n"), good + b"#3 {main}\n"):
            with self.subTest(stdout=stdout), self.assertRaisesRegex(ValueError, "unexpected transcript"):
                check(VIRTUAL, stdout)
        doubled = good + good.splitlines(True)[0]
        with self.assertRaisesRegex(ValueError, "number of trace arguments"):
            check(VIRTUAL, doubled)
        with self.assertRaisesRegex(ValueError, "exit or stderr"):
            check(VIRTUAL, good, code=255)
        with self.assertRaisesRegex(ValueError, "exit or stderr"):
            check(VIRTUAL, good, stderr=b"Warning\n")


class TemplateTest(unittest.TestCase):
    """Fill the other two pinned templates and confirm every argument slot."""

    def render(self, name, path):
        _, code, count, fields, _ = CASES[name]
        template = TEMPLATES[name]
        stdout = template % fields(path)
        self.assertEqual(stdout.count(b"'" + truncated(path) + b"'"), count)
        return inspect((code, stdout, b""), code, count, path, stdout)

    def test_fatal_traces(self):
        for name in TEMPLATES:
            for path in (VIRTUAL.replace(b"bug29896", name[11:19].encode()),
                         MULTIBYTE.replace(b"bug29896", name[11:19].encode())):
                with self.subTest(name=name, path=path):
                    self.assertEqual(len(self.render(name, path)), CASES[name][2])


# Shapes of the pinned EXPECTF sections, shortened but with the same slots.
TEMPLATES = {
    "Zend/tests/bug61767.phpt": (
        b"in %sbug61767.php:%d\n#0 %s(%d): {closure:%s:%d}(2, 'Undefined varia...', '%s', 13)\n"
        b"thrown in %sbug61767.php on line %d\n[message] => in %s:%d\n"
        b"#0 %s(%d): {closure:%s:%d}(2, 'Undefined varia...', '%s', 13)\n"
        b"[file] => %sbug61767.php\n[line] => %d\n"),
    "Zend/tests/bug64960.phpt": (
        b"in %sbug64960.php on line 3\nin %s on line %d\nin %s on line %d\n%sbug64960.php:19\n"
        b"#0 [internal function]: {closure:%s:%d}(8, 'ob_end_clean():...', '%s', 9)\n"
        b"#1 %sbug64960.php(9): ob_end_clean()\nthrown in %sbug64960.php on line 19\n"),
}


if __name__ == "__main__":
    unittest.main()
