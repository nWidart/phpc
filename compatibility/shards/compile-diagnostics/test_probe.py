"""Synthetic controls for the compile-only diagnostic. No SDK or PHP needed."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import probe


NAME = next(iter(probe.LINES))
TEMPLATE = b"Fatal error: Synthetic error in %s on line %d"
SECTIONS = {"TEST": b"synthetic", "FILE": b"<?php\n", "EXPECTF": TEMPLATE}


def fatal(entry):
    return b"\n" + TEMPLATE % (os.fsencode(entry), 3) + b"\n"


class Diagnostics(unittest.TestCase):
    def simulate(self, mutate=None):
        calls = []

        def invoke(stage, command, root, timeout):
            calls.append(stage)
            entry = root / Path(NAME).with_suffix(".php").name
            self.assertEqual(entry.read_bytes(), SECTIONS["FILE"])
            stdout = fatal(entry)
            if stage == "lint":
                stdout += b"Errors parsing %s\n" % os.fsencode(entry)
            actual = (255, stdout, b"")
            return mutate(stage, command, actual) if mutate else actual

        with patch.object(probe.phpt, "invoke", invoke), patch.object(probe.phpt, "check_transcript") as check:
            result = probe.audit("phpc", NAME, SECTIONS, 3)
        check.assert_called_once()
        self.assertEqual(calls, ["stock", "lint", "run", "pack", "link"])
        return result

    def test_exact_rejection(self):
        row = self.simulate()
        self.assertEqual(row, dict(test=NAME, line=3, exit=255, lint="rejected",
                                   run="match", pack="match", link="match", artifacts=0))

    def test_exit_and_streams_checked_independently_at_each_stage(self):
        for stage in ("stock", "lint", "run", "pack", "link"):
            for component, change in (
                ("exit", lambda out: (1, out[1], b"")),
                ("stderr", lambda out: (255, out[1], b"toolchain error")),
                ("stdout", lambda out: (255, b"link failed\n", b"")),
                ("stdout", lambda out: (255, out[1].replace(b"line 3", b"line 8"), b"")),
                ("stdout", lambda out: (255, out[1].replace(b".php", b".inc"), b"")),
                ("stdout", lambda out: (255, out[1].rstrip(), b"")),
            ):
                with self.subTest(stage=stage, field=component):
                    with self.assertRaisesRegex(ValueError, f"{stage}: {component}"):
                        self.simulate(lambda s, _, out: change(out) if s == stage else out)

    def test_successful_lint_and_wrong_trailer_fail(self):
        for change in (lambda out: (0, b"No syntax errors detected\n", b""),
                       lambda out: (255, out[1].replace(b"Errors parsing", b"Error parsing"), b"")):
            with self.assertRaisesRegex(ValueError, "lint"):
                self.simulate(lambda s, _, out: change(out) if s == "lint" else out)

    def test_unrelated_exit_255_is_insufficient_even_if_identical(self):
        with self.assertRaisesRegex(ValueError, "stock: stdout"):
            self.simulate(lambda *_: (255, b"control\n", b""))

    def test_published_artifacts_including_broken_symlink_fail(self):
        for stage in ("pack", "link"):
            for publish in (Path.touch, Path.mkdir, lambda p: p.symlink_to("missing")):
                def mutate(s, command, out):
                    if s == stage:
                        publish(command[-1])
                    return out

                with self.subTest(stage=stage, publish=publish):
                    with self.assertRaisesRegex(ValueError, f"{stage}: artifact"):
                        self.simulate(mutate)

    def test_pack_failure_in_valid_control_does_not_count_as_rejection(self):
        with patch.object(probe.phpt, "invoke", return_value=(255, b"control\n", b"")):
            with self.assertRaisesRegex(probe.phpt.Failure, "pack exit 255"):
                probe.control("phpc")

    def test_paths_and_hashes_checked_before_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            data = b"--TEST--\nsynthetic\n--FILE--\n<?php\n--EXPECTF--\n" + TEMPLATE
            pins = {name: hashlib.sha256(data).hexdigest() for name in probe.LINES}
            for name in pins:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            with patch.object(probe.evidence, "inventory"), patch.object(probe.evidence, "reviewed", return_value=pins):
                self.assertEqual(probe.inputs(root)[NAME]["FILE"], SECTIONS["FILE"])
                entry = root / NAME
                entry.write_bytes(data + b"changed")
                with self.assertRaisesRegex(ValueError, "changed input"):
                    probe.inputs(root)
                entry.unlink()
                entry.symlink_to(root / list(pins)[1])
                with self.assertRaisesRegex(ValueError, "symlinked"):
                    probe.inputs(root)


if __name__ == "__main__":
    unittest.main()
