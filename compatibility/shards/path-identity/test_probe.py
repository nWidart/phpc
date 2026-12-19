"""Controls for the separate filename diagnostic and the strict comparator."""
from pathlib import Path
import unittest

from probe import inspect, phpt


def dump(path, size=None):
    return b'string(%d) "%s"\n' % (len(path) if size is None else size, path)


class FilenameTest(unittest.TestCase):
    def test_strict_difference_survives_logical_match(self):
        root = Path("/long root/長")
        physical = bytes(root / "test.php")
        virtual = b"/__phpc__/test.php"
        stock = (0, dump(physical), b"")
        candidate = (0, dump(virtual), b"")
        self.assertEqual(inspect(stock, physical, 1), inspect(candidate, virtual, 1))
        with self.assertRaisesRegex(phpt.Failure, "stdout byte"):
            phpt.compare(stock, candidate, root, True)

        # A forged physical count would match after the driver's root translation.
        forged = (0, dump(virtual, len(physical)), b"")
        with self.assertRaisesRegex(ValueError, "byte length"):
            inspect(forged, virtual, 1)

    def test_trace_length_is_checked_in_bytes(self):
        name = "/tmp/長/file with spaces.php"
        path = name.encode()
        with self.assertRaisesRegex(ValueError, "byte length"):
            inspect((0, dump(path) + dump(path, len(name)), b""), path, 2)

    def test_same_size_wrong_name(self):
        with self.assertRaisesRegex(ValueError, "wrong filename"):
            inspect((0, dump(b"/other/a.php"), b""), b"/right/a.php", 1)

    def test_unrelated_fields_remain_significant(self):
        path = b"/__phpc__/test.php"
        first = inspect((0, dump(path) + dump(b"x"), b""), path, 1)
        second = inspect((0, dump(path) + dump(b"x", 2), b""), path, 1)
        self.assertNotEqual(first, second)
        with self.assertRaisesRegex(ValueError, "missing or extra"):
            inspect((0, dump(path), b""), path, 2)


if __name__ == "__main__":
    unittest.main()
