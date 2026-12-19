"""Make sure the driver rejects mismatches without a compiler, SDK or Composer."""

import json
import unittest

import check


def probe(readable, skip=None):
    return json.dumps({name: readable for name in check.PROBED if name != skip}).encode()


class DriverTest(unittest.TestCase):
    def test_run_comparison_checks_each_channel(self):
        check.compare_run("same", check.QUOTE, check.QUOTE)
        status, stdout, stderr = check.QUOTE
        for changed in [(0, stdout, stderr), (status, stdout + b"x", stderr), (status, stdout, b"")]:
            with self.subTest(changed=changed), self.assertRaises(check.Mismatch):
                check.compare_run("changed", check.QUOTE, changed)

    def test_trace_is_split_from_application_stderr(self):
        stderr = (b"phpc_vm main.php\nphpc_native_0 native\nAcme\\Invoice\\Invoice::remove()\n"
                  b"phpc_vm src/Pricing.php\nphpc_native_0 fallback\n")
        self.assertEqual(check.split_trace(stderr), (
            ["main.php", "src/Pricing.php"],
            ["phpc_native_0 native", "phpc_native_0 fallback"],
            b"Acme\\Invoice\\Invoice::remove()\n",
        ))

    def test_inventory_requires_every_module_and_the_expected_readability(self):
        check.check_inventory("stock", probe(True), readable=True)
        check.check_inventory("moved", probe(False), readable=False)
        for output, readable in [(probe(True), False), (probe(False), True),
                                 (probe(False, skip="main.php"), False)]:
            with self.subTest(readable=readable), self.assertRaises(check.Mismatch):
                check.check_inventory("changed", output, readable)

    def test_a_probe_matching_stock_requires_an_update(self):
        kind, stock, status, failure = check.PROBES["config-data"]
        moved = (status, failure + b"Fatal error", b"")
        check.check_moved_probe("config-data", kind, stock, status, failure, moved)
        for changed in [stock, (0, moved[1], b""), (status, b"Other\n", b""),
                        (status, moved[1], b"stderr")]:
            with self.subTest(changed=changed), self.assertRaises(check.Mismatch):
                check.check_moved_probe("config-data", kind, stock, status, failure, changed)


if __name__ == "__main__":
    unittest.main()
