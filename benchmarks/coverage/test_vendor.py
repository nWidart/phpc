"""Accounting and attribution controls for vendor.py."""
from pathlib import Path
import tempfile
import unittest

import vendor


class Timing(unittest.TestCase):
    def test_strict_trace_accounting(self):
        root = Path("/app")
        row = b"timing\t/app/vendor/a.php\t12\tN\\A::get\t3\t12\t10\t1\n"
        key = ("vendor/a.php", 12, "N\\A::get")
        expected = {key: 3}
        self.assertEqual(vendor.timings(row, root, expected), {key: (3, 12, 10, True)})
        for bad in [b"", row * 2, row + b"Warning\n", row.replace(b"/app/", b"/other/"),
                    row.replace(b"vendor", b".."), row.replace(b"\t3\t", b"\t2\t"),
                    row.replace(b"\t10\t", b"\t13\t"), row.replace(b"\t1\n", b"\t2\n")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                vendor.timings(bad, root, expected)

    def test_match_exact_location_and_preserve_uncertainty(self):
        row = dict(function="N\\A::price", line=4)
        skip = dict(function="price", line=4, reason="unsupported_body")
        name = row["function"]
        self.assertEqual(vendor.classify([row], 4, name), "candidate")
        self.assertEqual(vendor.classify([skip], 4, name), "unsupported_body")
        self.assertEqual(vendor.classify([row, skip], 4, name), "ambiguous")
        self.assertEqual(vendor.classify([row], 5, name), "unmatched")
        self.assertEqual(vendor.classify([row], 4, "B::price"), "unmatched")
        self.assertEqual(vendor.classify([], 4, "N\\A::{closure}"), "closure")

    def test_real_observer_recursion_exceptions_and_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            timer = root / "timer.so"
            vendor.compile_observer(timer, vendor.HERE / "vendor_time.c")
            entry = root / "control.php"
            entry.write_text("""<?php declare(strict_types=1);
function recurse(int $n): int {
    if (!$n) throw new Exception;
    return recurse($n - 1);
}
function work(int $limit): int {
    $sum = 0;
    for ($i = 0; $i < $limit; ++$i) { $sum += $i; }
    return $sum;
}
function outer() {
    try { recurse(3); } catch (Exception $e) {}
    echo work(20000);
}
outer();
""")
            result = vendor.run([*vendor.extensions(timer), entry])
            self.assertEqual(result.stdout, b"199990000")
            counts = {("control.php", 2, "recurse"): 4, ("control.php", 6, "work"): 1,
                      ("control.php", 11, "outer"): 1}
            rows = {k[2]: v for k, v in vendor.timings(result.stderr, root, counts).items()}
            self.assertTrue(rows["work"][3])
            self.assertFalse(rows["recurse"][3])
            self.assertGreater(rows["work"][2], 0)
            self.assertEqual(rows["outer"][1], sum(row[2] for row in rows.values()))
            compiler = vendor.HERE.parents[1] / "target/release/phpc"
            if compiler.is_file():
                self.assertEqual(vendor.classify(vendor.inspect(compiler, entry), 6, "work"), "candidate")
            entry.write_text("<?php function gen() { yield 1; } foreach (gen() as $v) {}")
            result = vendor.run([*vendor.extensions(timer), entry])
            self.assertIn(b"invalid or unsupported", result.stderr)


if __name__ == "__main__":
    unittest.main()
