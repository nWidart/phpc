"""Small checks for the benchmark driver, independent of the PHP build."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
import batch


class CheckoutDriver(unittest.TestCase):
    def test_metadata_and_replay_are_separate(self):
        # Cross a full cycle of carts, including a partial final trace block.
        count = 71
        clean, expected, rows = batch.fixture(count)
        for escaped in (False, True):
            payload, output, total = batch.fixture(count, 7, escaped)
            self.assertEqual((output, total), (expected, rows))
            traces = []
            for i, (src, record) in enumerate(zip(clean.splitlines(), payload.splitlines(),
                                                  strict=True), 1):
                order = json.loads(src)
                if i % 7 == 0:
                    order["note"] = "gift"
                self.assertEqual(json.loads(record), order)
                self.assertEqual(b"\\u006eote" in record, escaped and i % 7 == 0)
                traces.append(b"phpc_native_2 fallback\nphpc_native_1 native\n"
                              if escaped and i % 7 == 0 else b"phpc_native_2 native\n")
            self.assertEqual(batch.trace_for("plain_decoder", count, 7, escaped), b"".join(traces))
            responses = b"".join(b"phpc_native_3 native\n" if t == batch.DECODE_TRACE
                                 else b"phpc_native_3 fallback\n" + t for t in traces)
            for variant in ("plain_native", "jit_native", "standalone"):
                self.assertEqual(batch.trace_for(variant, count, 7, escaped), responses)

    def test_each_transport_restarts_and_drains_output_concurrently(self):
        data = bytes(range(256)) * 4097
        echo = [sys.executable, "-c", "import shutil,sys; "
                "shutil.copyfileobj(sys.stdin.buffer,sys.stdout.buffer)"]
        with tempfile.TemporaryDirectory() as tmp:
            for mode in ("file", "pipe", "bulk"):
                staged = batch.stage_input(mode, Path(tmp) / "stdin", data)
                for _ in range(2):
                    batch.launch(echo, os.environ, staged, data)
                with self.assertRaises(ValueError):
                    batch.launch(echo, os.environ, staged, data, b"wrong trace")

    def test_early_exit_cannot_silently_truncate_bulk_input(self):
        with self.assertRaises(ValueError):
            batch.launch([sys.executable, "-c", "pass"], os.environ,
                         batch.BulkPipe(b"x" * 4_000_000), b"")


if __name__ == "__main__":
    unittest.main()
