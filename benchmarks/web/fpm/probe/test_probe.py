"""Functional controls only. No SDK, application sources or benchmark run required."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from spans import ROW, SCHEMA, decode, validate, validate_window

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
PREVIOUS = "d109236864c85ed88f14243d83a1ddd8f3f683f1"
IMAGE = "rust:1.99-bookworm@sha256:e6f2cff35d0f309acf8433b4f05878ed77092602c5065cc81801177da0bb3a9c"
STREAM = [1, 4, 30, 44, 40, 50, 20, 15, 1, 1, 2, 2]
LEGACY = STREAM[:10] + [0, 1]
RAW = STREAM[:7] + [0, 1, 0, 0, 2]
SAMPLE = ("cart", 200, "ok", 1, 50)


class ProbeTest(unittest.TestCase):
    def test_linked_loaders(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            for version in ("previous", "current"):
                fixture = Path("tests/fixtures/embedded_loader.c")
                loader = Path("experiments/embedded/load.inc")
                for path in (fixture, loader):
                    (root / version / path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / fixture, root / version / fixture)
                if version == "previous":
                    source = subprocess.check_output(["git", "show", f"{PREVIOUS}:{loader}"], cwd=ROOT)
                else:
                    source = (ROOT / loader).read_bytes()
                (root / version / loader).write_bytes(source)
            subprocess.run(["docker", "run", "--rm", "--network=none", "--cpus=1",
                            "-v", f"{root}:/fixtures:ro", "-v", f"{HERE}:/probe:ro",
                            "-e", "PYTHONPATH=/probe", "-w", "/tmp", IMAGE, "sh", "-ec",
                            "cp -r /fixtures/* /probe/tests/*.c .; python3 -B /probe/tests/check.py"],
                           check=True, timeout=120)

    def test_schema_boundary_and_controls(self):
        self.assertEqual(validate(LEGACY[:10], "cart", False, 1), "uncompress")
        self.assertEqual(validate(LEGACY, "cart", False, SCHEMA), "uncompress")
        self.assertEqual(validate(STREAM, "cart", False, SCHEMA), "inflate")
        self.assertEqual(validate(RAW, "cart", True, SCHEMA), "inflate")
        for record, raw, schema in [(STREAM, False, 1), (LEGACY[:10], False, SCHEMA),
                                    (STREAM, False, 3), (RAW, False, SCHEMA), (STREAM, True, SCHEMA)]:
            with self.subTest(record=record, schema=schema), self.assertRaises(AssertionError):
                validate(record, "cart", raw, schema)

    def test_missing_mismatched_and_double_counted_hooks(self):
        for record, index, value in [(STREAM, 11, 0), (STREAM, 11, 1), (LEGACY, 11, 2),
                                     (STREAM, 10, 1), (STREAM, 9, 2), (STREAM, 8, 0),
                                     (STREAM, 7, 0), (STREAM, 7, 21), (RAW, 7, 1), (RAW, 10, 1)]:
            with self.subTest(index=index, value=value), self.assertRaises(AssertionError):
                validate(record[:index] + [value] + record[index+1:], "cart", record is RAW, SCHEMA)
        row = dict(server="timed", results=[(1, [SAMPLE, SAMPLE], "ok")])
        with self.assertRaisesRegex(AssertionError, "mixed loader hooks"):
            validate_window([STREAM, LEGACY], row, SCHEMA)

    def test_wire_header_and_request_alignment(self):
        data = bytearray(8192 * ROW.size)
        ROW.pack_into(data, 0, SCHEMA, *([0] * 11))
        for index in range(1, 9):
            ROW.pack_into(data, index * ROW.size, *STREAM)
        row = dict(server="timed", results=[(1, [SAMPLE], "ok")])
        self.assertEqual(decode(data, row, ("cart",)), [tuple(STREAM)])
        for index in (0, 1, 7, 8):
            broken = data.copy()
            ROW.pack_into(broken, index * ROW.size, *([0] * 12))
            with self.subTest(index=index), self.assertRaises(AssertionError):
                decode(broken, row, ("cart",))


if __name__ == "__main__":
    unittest.main()
