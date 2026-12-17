"""Small checks for the benchmark driver, independent of the PHP build."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
import batch
import fallback


class CheckoutDriver(unittest.TestCase):
    def test_escaped_metadata_replays_only_on_the_historical_decoder(self):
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
            self.assertEqual(batch.trace_for("previous_decoder", count, 7, escaped), b"".join(traces))
            self.assertEqual(batch.trace_for("plain_decoder", count, 7, escaped),
                             b"phpc_native_2 native\n" * count)
            for variant in ("plain_native", "jit_native", "standalone"):
                self.assertEqual(batch.trace_for(variant, count, 7, escaped),
                                 b"phpc_native_3 native\n" * count)

    def test_late_duplicates_price_the_last_discount_and_trace_only_misses(self):
        payload, _, _ = batch.fixture(15)
        records, expected, old, new = fallback.duplicates(payload, 7)
        for i, (src, record, result) in enumerate(zip(
                payload.splitlines(), records.splitlines(), expected.splitlines(), strict=True), 1):
            order = json.loads(src)
            if i % 7 == 0:
                self.assertTrue(record.startswith(src[:-1] + b',"discount_percent":'))
                self.assertNotEqual(json.loads(record)["discount_percent"], order["discount_percent"])
            else:
                self.assertEqual(record, src)
            self.assertEqual(json.loads(result), {"total_cents": batch.total(json.loads(record))})
        for trace, miss in ((old, b"fallback"), (new, b"replay")):
            replay = (b"phpc_native_3 fallback\nphpc_native_2 " + miss +
                      b"\nphpc_native_1 native\n")
            self.assertEqual(trace, (batch.FUSED_TRACE * 6 + replay) * 2 + batch.FUSED_TRACE)

    def test_duplicate_controls_check_final_values_errors_and_exit_codes(self):
        count = 15
        cases = list(fallback.duplicate_fixtures(count))
        self.assertEqual(len(cases), 7)
        for name, data, output, old, new, duplicates, status in cases:
            with self.subTest(case=name):
                self.assertEqual(len(output.splitlines()), count)
                self.assertEqual(len(data.splitlines()), count)
                if name in ("early_invalid", "duplicate_invalid"):
                    self.assertEqual(status, 1)
                    self.assertEqual(old, new)
                    self.assertEqual(new, b"phpc_native_3 fallback\nphpc_native_2 replay\n" * count)
                else:
                    self.assertEqual(status, 0)
                    self.assertEqual(old.count(fallback.REPLAY), duplicates)
                    self.assertEqual(new, batch.FUSED_TRACE * count)
                for i, (src, result) in enumerate(zip(data.splitlines(), output.splitlines()), 1):
                    order = json.loads(src)
                    if status:
                        self.assertEqual(json.loads(result)["line"], i)
                        if name == "early_invalid":
                            self.assertEqual(order["items"][0]["quantity"], 0)
                        else:
                            self.assertEqual(order["discount_percent"], -1)
                    else:
                        self.assertEqual(json.loads(result), {"total_cents": batch.total(order)})

        fail = [sys.executable, "-c", "raise SystemExit(1)"]
        batch.launch(fail, os.environ, b"", b"", status=1)
        with self.assertRaises(ValueError):
            batch.launch(fail, os.environ, b"", b"")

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
