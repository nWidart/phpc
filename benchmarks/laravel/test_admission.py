"""Offline checks for independent arrivals and overload accounting."""
import os
import struct
import unittest
from unittest.mock import patch

from admission import MESSAGE, dispatch_budget, emit, schedule, verify


class AdmissionTest(unittest.TestCase):
    def test_matched_schedule(self):
        plan = schedule(8, 21, 17)
        self.assertEqual(len(plan), 21)
        self.assertEqual(plan, schedule(8, 21, 17))
        self.assertNotEqual(plan, schedule(8, 21, 18))
        self.assertEqual(sorted(plan[:8]), list(range(8)))
        self.assertEqual(sorted(plan[8:16]), list(range(8)))

    def test_saturated_pipe_does_not_block_or_replay(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)
        plan = schedule(64, 18000, 0)
        # Freeze the consumer for the entire burst. The writer must finish.
        dropped = emit(writer, plan, 14000, len(plan))
        self.assertGreater(dropped, 0)
        self.assertFalse(os.get_blocking(writer))
        self.assertEqual(len(os.read(reader, 8)), 8)
        for i in range(len(plan) - dropped):
            seq, client, _ = MESSAGE.unpack(os.read(reader, MESSAGE.size))
            self.assertEqual((seq, client), (i, plan[i]))

    def test_late_slots_keep_their_original_deadline(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)
        # First slot starts 2.5 ms late, still 0.5 ms late for the next burst.
        with patch("admission.clock", side_effect=[0] + [12_500_000] * 8):
            self.assertEqual(emit(writer, [0, 1, 2, 3], 1000, 2), 0)
        self.assertEqual(struct.unpack("<Q", os.read(reader, 8)), (10_000_000,))
        for i in range(4):
            self.assertEqual(MESSAGE.unpack(os.read(reader, MESSAGE.size)), (i, i, 12_500_000))

    def test_lost_or_misclassified_job_fails(self):
        row = dict(expired=0, deadline_rejected=0, transfers=0, policy="fixed", dispatch_us=0,
                   received=9, dropped=1, stale=1, busy=1, full=1, validated=6,
                   per_worker=[3, 3], steps=[1] * 6, peak=4, within_2ms=5,
                   scheduled_ns={"over_2ms": 1})
        verify(row, 10, 2, 1)
        timed = dict(row, policy="shared", dispatch_us=1500, transfers=5, busy=0, full=0,
                     expired=1, deadline_rejected=1)
        verify(timed, 10, 2, 1)
        adaptive = dict(timed, policy="memory", dispatch_us=dispatch_budget("adaptive"),
                        adaptive_budget_ns={"p50": 1200000, "max": 1500000})
        verify(adaptive, 10, 2, 1)
        for invalid in ({"p50": 400000, "max": 1200000}, {"p50": 1500000, "max": 1600001}):
            with self.assertRaises(ValueError):
                verify(dict(adaptive, adaptive_budget_ns=invalid), 10, 2, 1)
        for override in (dict(dispatch_us=0), dict(policy="file"), dict(transfers=6), dict(expired=0)):
            with self.assertRaises(ValueError):
                verify({**timed, **override}, 10, 2, 1)
        for key in ("received", "dropped", "busy", "full", "validated", "within_2ms", "peak"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify({**row, key: row[key] + 1}, 10, 2, 1)


if __name__ == "__main__":
    unittest.main()
