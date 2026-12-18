"""Negative controls for the secondary runtime checks."""
import unittest

from audit import verify


def ok(data):
    return 0, data, b""


def fatal(data):
    return 255, data, b""


class Audit(unittest.TestCase):
    def test_inventory_allows_only_the_two_known_counts(self):
        stock = ok(b"int(62)\nint(0)\nint(27)\n")
        verify("017", stock, ok(b"int(64)\nint(1)\nint(27)\n"))
        for bad in (b"int(65)\nint(1)\nint(27)\n", b"int(64)\nint(1)\nint(28)\n"):
            with self.assertRaises(ValueError):
                verify("017", stock, ok(bad))

    def test_peaks_must_be_consistent(self):
        data = b"int(100)\nint(200)\nint(105)\nbool(true)\n"
        verify("memory_get_peak_usage", ok(data), ok(data))
        for bad in (data.replace(b"105", b"10"), data.replace(b"105", b"201"),
                    data.replace(b"true", b"false"), data + b"\n"):
            with self.assertRaises(ValueError):
                verify("memory_get_peak_usage", ok(data), ok(bad))

    def test_dynamic_limit_alone_may_vary(self):
        message = (b"\nFatal error: Allowed memory size of 88507720 bytes exhausted "
                   b"(tried to allocate 33570816 bytes) in /x.php on line 7\n")
        stock = fatal(message)
        verify("oom_unserialize_007", stock, fatal(message.replace(b"88507720", b"88507520")))
        for old, new in ((b"88507720", b"12"), (b"33570816", b"1234"),
                         (b"line 7", b"line 8"), (b"/x.php", b"/y.php")):
            with self.assertRaises(ValueError):
                verify("oom_unserialize_007", stock, fatal(message.replace(old, new)))

    def test_fiber_fatal_requires_exact_output_and_exit(self):
        stock = fatal(b"fatal line 13")
        verify("gh19983", stock, stock)
        for bad in (fatal(b"fatal line 16"), ok(stock[1]), (255, stock[1], b"noise")):
            with self.assertRaises(ValueError):
                verify("gh19983", stock, bad)


if __name__ == "__main__":
    unittest.main()
