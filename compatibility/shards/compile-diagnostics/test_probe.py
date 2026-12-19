"""Synthetic controls for the compile-only diagnostic. No SDK or PHP needed."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import probe


NAME = next(iter(probe.CALL_LINES))
TEMPLATE = b"Fatal error: Synthetic error in %s on line %d"
SECTIONS = {"TEST": b"synthetic", "FILE": b"<?php\n", "EXPECTF": TEMPLATE}


class Diagnostics(unittest.TestCase):
    def simulate(self, mutate=None, template=TEMPLATE, kind=b"Fatal error"):
        calls = []

        def invoke(stage, command, root, timeout):
            calls.append(stage)
            entry = root / Path(NAME).with_suffix(".php").name
            self.assertEqual(entry.read_bytes(), SECTIONS["FILE"])
            self.assertIn(entry, command)
            stdout = b"\n%s: Synthetic error in %s on line 3\n" % (kind, os.fsencode(entry))
            if stage == "lint":
                stdout += b"Errors parsing %s\n" % os.fsencode(entry)
            actual = (255, stdout, b"")
            return mutate(stage, command, actual) if mutate else actual

        with patch.object(probe.phpt, "invoke", invoke), patch.object(probe.phpt, "check_transcript") as check:
            result = probe.audit("phpc", NAME, dict(SECTIONS, EXPECTF=template), 3)
        check.assert_called_once()
        self.assertEqual(calls, ["stock", "lint", "run", "pack", "link"])
        return result

    def test_exact_rejection(self):
        row = self.simulate()
        self.assertEqual(row, dict(test=NAME, kind="Fatal error", line=3, exit=255, lint="rejected",
                                   run="match", pack="match", link="match", artifacts=0))

    def test_literal_line_and_parse_error(self):
        fixed = TEMPLATE.replace(b"%d", b"3")
        self.assertEqual(self.simulate(template=fixed)["line"], 3)
        with self.assertRaisesRegex(ValueError, "pinned line"):
            self.simulate(template=TEMPLATE.replace(b"%d", b"8"))
        parse = TEMPLATE.replace(b"Fatal", b"Parse")
        self.assertEqual(self.simulate(template=parse, kind=b"Parse error")["kind"], "Parse error")
        with self.assertRaisesRegex(ValueError, "stock: stdout"):
            self.simulate(template=parse)
        with self.assertRaisesRegex(ValueError, "unexpected diagnostic"):
            self.simulate(template=TEMPLATE.replace(b"Fatal error", b"Warning"), kind=b"Warning")

    def test_exit_and_streams_checked_independently_at_each_stage(self):
        for stage in ("stock", "lint", "run", "pack", "link"):
            for component, change in (
                ("exit", lambda out: (1, out[1], b"")),
                ("stderr", lambda out: (255, out[1], b"toolchain error")),
                ("stdout", lambda out: (255, b"link failed\n", b"")),
                ("stdout", lambda out: (255, out[1].replace(b"Synthetic", b"Other"), b"")),
                ("stdout", lambda out: (255, out[1].replace(b"Fatal", b"Parse"), b"")),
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

    def test_valid_exit_255_requires_successful_builds_and_execution_without_source(self):
        for failure in (None, "lint", "pack", "link", "exec", "embedded"):
            calls = []

            def invoke(stage, command, root, *_):
                calls.append(stage)
                entry = root / "valid.php"
                self.assertEqual(entry.exists(), stage not in ("exec", "embedded"))
                if stage == failure:
                    return 255, b"", b""
                if stage == "lint":
                    return 0, b"No syntax errors detected in %s\n" % os.fsencode(entry), b""
                if stage in ("pack", "link"):
                    return 0, b"", b""
                return 255, b"control\n", b""

            with self.subTest(failure=failure), patch.object(probe.phpt, "invoke", invoke):
                if failure is None:
                    probe.control("phpc")
                    self.assertEqual(calls, ["lint", "stock", "run", "pack", "link", "exec", "embedded"])
                else:
                    with self.assertRaises((ValueError, probe.phpt.Failure)):
                        probe.control("phpc")
                    self.assertEqual(calls[-1], failure)

    def test_diagnostics_belong_to_their_reviewed_manifests(self):
        for group, lines in (("zend-calls", probe.CALL_LINES), ("zend-objects", probe.OBJECT_LINES)):
            manifest = probe.evidence.SELECTIONS[group].manifest
            inventory = {}
            for row in manifest.read_text().splitlines():
                digest, name = row.split("  ")
                inventory[name] = digest
            pins = probe.evidence.reviewed(group, probe.VERSION, inventory)
            self.assertTrue(lines.keys() <= pins.keys())

    def test_paths_and_hashes_checked_before_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            data = b"--TEST--\nsynthetic\n--FILE--\n<?php\n--EXPECTF--\n" + TEMPLATE
            digest = hashlib.sha256(data).hexdigest()
            calls = dict.fromkeys(probe.CALL_LINES, digest)
            objects = dict.fromkeys(probe.OBJECT_LINES, digest)
            for name in calls | objects:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)

            def reviewed(group, version, inventory):
                return {"zend-calls": calls, "zend-objects": objects}[group]

            with patch.object(probe.evidence, "inventory"), patch.object(probe.evidence, "reviewed", reviewed):
                cases = probe.inputs(root)
                self.assertEqual((len(calls), len(objects), len(cases)), (6, 26, 32))
                self.assertEqual({name for name, _, _ in cases}, calls.keys() | objects.keys())
                self.assertTrue(all(sections["FILE"] == SECTIONS["FILE"] for _, sections, _ in cases))
                for pins in (objects, calls):
                    name = next(reversed(pins))
                    entry = root / name
                    entry.write_bytes(data + b"changed")
                    with self.assertRaisesRegex(ValueError, "changed input"):
                        probe.inputs(root)
                    entry.unlink()
                    entry.symlink_to(root / next(iter(pins)))
                    with self.assertRaisesRegex(ValueError, "symlinked"):
                        probe.inputs(root)
                    entry.unlink()
                    entry.write_bytes(data)
                misplaced = next(iter(objects))
                calls[misplaced] = objects.pop(misplaced)
                with self.assertRaisesRegex(ValueError, "unreviewed"):
                    probe.inputs(root)


if __name__ == "__main__":
    unittest.main()
