"""Offline negative controls for the runtime experiments."""
import unittest

from probe import check_growth, inventory


class Probe(unittest.TestCase):
    def test_inventory_detects_same_count_substitution(self):
        rows = {"stock": b'[["Core"],[]]',
                "warm": b'[["Core","Zend OPcache"],["Zend OPcache"]]',
                "vm": b'[["phpc","Core","Zend OPcache"],["Zend OPcache"]]'}
        self.assertEqual(inventory(rows), {"stock": [1, 0], "warm": [2, 1], "vm": [3, 1]})
        for stage, name in (("warm", b"Core"), ("vm", b"phpc"), ("vm", b"Zend OPcache")):
            with self.assertRaises(ValueError):
                inventory({**rows, stage: rows[stage].replace(name, b"other")})

    def test_growth_detects_release_reset_and_cross_runtime_differences(self):
        stock = b"[10,10,10,0]"
        self.assertEqual(check_growth({"stock": stock, "vm": stock}), [10, 10, 10, 0])
        for bad in (b"[10,9,10,0]", b"[10,10,0,0]", b"[10,10,10,1]", b"[9,9,9,0]", b"[0,0,0,0]"):
            with self.assertRaises(ValueError):
                check_growth({"stock": stock, "vm": bad})


if __name__ == "__main__":
    unittest.main()
