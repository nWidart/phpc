from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import arena_loader as bench


class ArenaLoader(unittest.TestCase):
    def test_first_launch_and_traces_precede_balanced_repeats(self):
        calls = []

        def launch(root, name, side, secret, trace=False):
            calls.append(trace)
            return b"phpc_vm entry.php\n" if trace else [10, 20]

        with patch.object(bench, "verify"), patch.object(bench, "launch", launch), \
                patch.object(bench, "inspect", return_value=({b"entry.php": True}, {})):
            rows = list(bench.measure(None, 4))
        count = len(bench.PAIRS) * 2
        self.assertEqual(calls, [False] * count + [True] * count + [False] * (count * 8))
        for name in bench.PAIRS:
            samples = [r for r in rows if r.get("pair") == name and "phase" in r]
            self.assertEqual([r["phase"] for r in samples], ["first"] + ["A"] * 4 + ["B"] * 4)
            orders = [tuple(r["samples_ns_rss_bytes"]) for r in samples[1:]]
            self.assertEqual(orders[:4].count(bench.SIDES), 2)
            self.assertEqual(orders[4:], [order[::-1] for order in orders[:4]])

    def test_rejects_mislabeled_raw_and_compressed_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, stored in (("literal-compressed", 10), ("literal-raw", 5)):
                pair = root / "pairs" / name
                pair.mkdir(parents=True)
                (pair / "images.bin").write_bytes(b"x" * stored)
                (pair / "images.h").write_text('{"\\x61", 0, %d, 10, 0},\n' % stored)
                with self.assertRaisesRegex(ValueError, "unexpected module storage"):
                    bench.inspect(root, name)

    def test_traces_must_match_across_loaders_and_storage_modes(self):
        with patch.object(bench, "verify"), \
                patch.object(bench, "inspect", return_value=({b"a": True, b"b": True}, {})), \
                patch.object(bench, "launch", side_effect=[[1, 1]] * (2 * len(bench.PAIRS)) +
                             [b"phpc_vm a\n"] * 3 + [b"phpc_vm b\n"]):
            with self.assertRaisesRegex(ValueError, "traces differ"):
                list(bench.measure(None, 2))
