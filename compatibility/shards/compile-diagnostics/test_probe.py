"""Synthetic controls for the compile-only diagnostic. No SDK or PHP needed."""
from collections import Counter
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
SYNTHETIC = probe.original(SECTIONS, 3)
REDECLARE = "Zend/tests/function_redecl.phpt"
WARNING = "Zend/tests/magic_methods_008.phpt"
# The driver keeps only this many bytes of a rejected link transcript.
PREVIEW = 300


class Diagnostics(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name).resolve()

    def simulate(self, mutate=None, template=SYNTHETIC, name=NAME, stock=None):
        calls = []

        def invoke(stage, command, root, timeout):
            calls.append(stage)
            entry = root / Path(name).with_suffix(".php").name
            self.assertEqual(entry.read_bytes(), SECTIONS["FILE"])
            self.assertIn(entry, command)
            stdout = os.fsencode((stock or template).replace(probe.ENTRY, str(entry)))
            if stage == "lint":
                stdout += b"Errors parsing %s\n" % os.fsencode(entry)
            actual = (255, stdout, b"")
            return mutate(stage, command, actual) if mutate else actual

        with patch.object(probe.phpt, "invoke", invoke), patch.object(probe.phpt, "check_transcript") as check:
            result = probe.audit("phpc", name, "zend-calls", SECTIONS, template, self.scratch)
        check.assert_called_once()
        self.assertEqual(calls, ["stock", "lint", "run", "pack", "link"])
        self.assertEqual(list(self.scratch.iterdir()), [])
        return result

    def test_exact_rejection(self):
        row = self.simulate()
        self.assertEqual(row, dict(test=NAME, selection="zend-calls", kind="Fatal error", line=3,
                                   exit=255, lint="rejected", run="match", pack="match",
                                   link="match", artifacts=0))

    def test_original_template_pins_line_and_kind(self):
        self.assertEqual(SYNTHETIC, f"\nFatal error: Synthetic error in {probe.ENTRY} on line 3\n")
        fixed = dict(SECTIONS, EXPECTF=TEMPLATE.replace(b"%d", b"3"))
        self.assertEqual(probe.original(fixed, 3), SYNTHETIC)
        with self.assertRaisesRegex(ValueError, "pinned line"):
            probe.original(dict(SECTIONS, EXPECTF=TEMPLATE.replace(b"%d", b"8")), 3)
        parse = probe.original(dict(SECTIONS, EXPECTF=TEMPLATE.replace(b"Fatal", b"Parse")), 3)
        self.assertEqual(self.simulate(template=parse)["kind"], "Parse error")
        with self.assertRaisesRegex(ValueError, "stock: stdout"):
            self.simulate(template=parse, stock=SYNTHETIC)
        with self.assertRaisesRegex(ValueError, "unexpected diagnostic"):
            probe.original(dict(SECTIONS, EXPECTF=TEMPLATE.replace(b"Fatal error", b"Warning")), 3)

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

    def test_lint_trailer_is_exact(self):
        for change in (lambda out: (0, b"No syntax errors detected\n", b""),
                       lambda out: (255, out[1].replace(b"Errors parsing", b"Error parsing"), b""),
                       lambda out: (255, out[1].rpartition(b"Errors parsing")[0], b""),
                       lambda out: (255, out[1].replace(b".php\n", b".inc\n"), b""),
                       lambda out: (255, out[1] + out[1].rpartition(b"\n\n")[2], b"")):
            with self.assertRaisesRegex(ValueError, "lint"):
                self.simulate(lambda s, _, out: change(out) if s == "lint" else out)

    def test_unrelated_exit_255_is_insufficient_even_if_identical(self):
        with self.assertRaisesRegex(ValueError, "stock: stdout"):
            self.simulate(lambda *_: (255, b"control\n", b""))

    def test_changes_past_the_ci_preview_are_detected(self):
        template = f"\nFatal error: {'x' * PREVIEW} in {probe.ENTRY} on line 3\n"
        for stage in ("run", "pack", "link"):
            for change in (lambda out: out[:-2] + b"4\n", lambda out: out + b"\n",
                           lambda out: out[:-1]):
                def mutate(s, _, out):
                    if s != stage:
                        return out
                    changed = change(out[1])
                    self.assertEqual(changed[:PREVIEW], out[1][:PREVIEW])
                    return 255, changed, b""

                with self.subTest(stage=stage), self.assertRaisesRegex(ValueError, f"{stage}: stdout"):
                    self.simulate(mutate, template=template)

    def test_wrong_repeated_locations_fail(self):
        templates = probe.extended()
        for name, line, swaps in (
            (REDECLARE, 3, ((b".php:2)", b".php:3)"), (b".php on line 3", b".php on line 2"))),
            (WARNING, 8, ((b".php on line 8\n\n", b".php on line 7\n\n"),
                          (b".php on line 8\n", b".php on line 9\n"))),
        ):
            template = templates[name]
            self.assertEqual(self.simulate(template=template, name=name)["line"], line)
            entry = os.fsencode(Path(name).with_suffix(".php").name)
            changes = [lambda out, old=old, new=new: out.replace(old, new, 1) for old, new in swaps]
            # Move only the first or only the second staged filename.
            changes.append(lambda out: out.replace(entry, b"other.php", 1))
            changes.append(lambda out: out[::-1].replace(entry[::-1], b"other.php"[::-1], 1)[::-1])
            for stage in ("stock", "lint", "run", "pack", "link"):
                for index, change in enumerate(changes):
                    def mutate(s, _, out):
                        return (255, change(out[1]), b"") if s == stage else out

                    with self.subTest(name=name, stage=stage, change=index):
                        with self.assertRaisesRegex(ValueError, f"{stage}: stdout"):
                            self.simulate(mutate, template=template, name=name)

    def test_published_or_residual_paths_fail(self):
        for stage in ("run", "pack", "link"):
            for publish in (Path.touch, Path.mkdir, lambda p: p.symlink_to("missing")):
                for where in ("destination", "sibling", "scratch"):
                    def mutate(s, command, out):
                        if s == stage:
                            target = Path(command[-1]) if stage != "run" else Path(command[-1]).parent / "x"
                            if where == "sibling":
                                target = target.with_name("intermediate.o")
                            elif where == "scratch":
                                target = self.scratch / "phpc-build"
                            publish(target)
                        return out

                    expected = "artifact" if where == "destination" and stage != "run" else "residual"
                    with self.subTest(stage=stage, publish=publish, where=where):
                        with self.assertRaisesRegex(ValueError, f"{stage}: {expected}"):
                            self.simulate(mutate)
                    for path in self.scratch.iterdir():
                        path.unlink() if path.is_symlink() or path.is_file() else os.rmdir(path)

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
                    probe.control("phpc", self.scratch)
                    self.assertEqual(calls, ["lint", "stock", "run", "pack", "link", "exec", "embedded"])
                else:
                    with self.assertRaises((ValueError, probe.phpt.Failure)):
                        probe.control("phpc", self.scratch)
                    self.assertEqual(calls[-1], failure)

    def test_impostor_printing_a_diagnostic_is_rejected_by_lint(self):
        def run(lint):
            calls = []

            def invoke(stage, command, root, *_):
                calls.append(stage)
                entry = root / "impostor.php"
                stdout = b"\nFatal error: Impostor in %s on line 1\n" % os.fsencode(entry)
                if stage == "lint":
                    return lint(entry, stdout)
                return 255, stdout, b""

            with patch.object(probe.phpt, "invoke", invoke), patch.object(probe.phpt, "check_transcript"):
                probe.impostor("phpc", self.scratch)
            return calls

        accepted = lambda entry, _: (0, b"No syntax errors detected in %s\n" % os.fsencode(entry), b"")
        self.assertEqual(run(accepted), ["lint", "stock", "lint"])
        rejected = lambda entry, out: (255, out + b"Errors parsing %s\n" % os.fsencode(entry), b"")
        for lint in (rejected, lambda *_: (0, b"", b""), lambda entry, _: (1, b"", b"")):
            with self.assertRaisesRegex(ValueError, "lint impostor"):
                run(lint)
        calls = iter([accepted, rejected])
        with self.assertRaisesRegex(ValueError, "impostor accepted"):
            run(lambda *args: next(calls)(*args))

    def test_diagnostics_belong_to_their_reviewed_manifests(self):
        owners = {}
        for group in ("zend-calls", "zend-objects", *probe.CHECKPOINT):
            manifest = probe.evidence.SELECTIONS[group].manifest
            inventory = {}
            for row in manifest.read_text().splitlines():
                digest, name = row.split("  ")
                inventory[name] = digest
            for name in probe.evidence.reviewed(group, probe.VERSION, inventory):
                owners.setdefault(name, []).append(group)
        for group, lines in (("zend-calls", probe.CALL_LINES), ("zend-objects", probe.OBJECT_LINES)):
            self.assertTrue(all(owners[name] == [group] for name in lines))
        extended = probe.extended()
        self.assertTrue(all(len(owners[name]) == 1 for name in extended))
        self.assertEqual(Counter(owners[name][0] for name in extended), {
            "property-hooks": 58, "zend-invocation": 47, "zend-names": 31, "class-semantics": 29,
            "zend-dimensions": 22, "trait-composition": 14, "language-values": 12})
        self.assertFalse(extended.keys() & (probe.CALL_LINES.keys() | probe.OBJECT_LINES.keys()))

    def test_extended_table_is_frozen(self):
        table = probe.extended()
        self.assertEqual(len(table), 213)
        self.assertEqual(Counter(template.count(probe.ENTRY) for template in table.values()),
                         {1: 211, 2: 2})
        self.assertEqual(probe.DIAGNOSTIC.findall(table[REDECLARE]), [("Fatal error", "3")])
        self.assertEqual(probe.DIAGNOSTIC.findall(table[WARNING]),
                         [("Warning", "8"), ("Fatal error", "8")])
        name, (kind, line, message) = next(iter(probe.reviewed.COMPILE_ERRORS.items()))
        for errors, multi in (({**probe.reviewed.COMPILE_ERRORS, name: (kind, line + 1, message)}, None),
                              ({k: v for k, v in probe.reviewed.COMPILE_ERRORS.items() if k != name}, None),
                              (None, {REDECLARE: probe.reviewed.MULTI_LOCATION[REDECLARE]})):
            with patch.object(probe.reviewed, "COMPILE_ERRORS", errors or probe.reviewed.COMPILE_ERRORS), \
                    patch.object(probe.reviewed, "MULTI_LOCATION", multi or probe.reviewed.MULTI_LOCATION):
                with self.assertRaisesRegex(ValueError, "changed extended"):
                    probe.extended()

    def test_paths_and_hashes_checked_before_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            data = b"--TEST--\nsynthetic\n--FILE--\n<?php\n--EXPECTF--\n" + TEMPLATE
            digest = hashlib.sha256(data).hexdigest()
            groups = {"zend-calls": dict.fromkeys(probe.CALL_LINES, digest),
                      "zend-objects": dict.fromkeys(probe.OBJECT_LINES, digest),
                      **{group: {} for group in probe.CHECKPOINT}}
            extended = list(probe.extended())
            for index, name in enumerate(extended):
                groups[probe.CHECKPOINT[index % len(probe.CHECKPOINT)]][name] = digest
            for pins in groups.values():
                for name in pins:
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)

            def reviewed(group, version, inventory):
                return groups[group]

            with patch.object(probe.evidence, "inventory"), patch.object(probe.evidence, "reviewed", reviewed):
                cases = probe.inputs(root)
                self.assertEqual(len(cases), 32 + 213)
                self.assertEqual([name for name, *_ in cases],
                                 [*probe.CALL_LINES, *probe.OBJECT_LINES, *extended])
                self.assertTrue(all(sections["FILE"] == SECTIONS["FILE"] for _, _, sections, _ in cases))
                self.assertEqual(cases[0][3], SYNTHETIC)
                self.assertEqual(cases[-1][3], probe.extended()[extended[-1]])
                for group in ("zend-objects", "zend-calls", probe.CHECKPOINT[0]):
                    name = next(reversed(groups[group]))
                    entry = root / name
                    entry.write_bytes(data + b"changed")
                    with self.assertRaisesRegex(ValueError, "changed input"):
                        probe.inputs(root)
                    entry.unlink()
                    entry.symlink_to(root / next(iter(groups[group])))
                    with self.assertRaisesRegex(ValueError, "symlinked"):
                        probe.inputs(root)
                    entry.unlink()
                    entry.write_bytes(data)
                misplaced = next(iter(groups["zend-objects"]))
                groups["zend-calls"][misplaced] = groups["zend-objects"].pop(misplaced)
                with self.assertRaisesRegex(ValueError, "unreviewed"):
                    probe.inputs(root)
                groups["zend-objects"][misplaced] = groups["zend-calls"].pop(misplaced)
                name = extended[0]
                groups[probe.CHECKPOINT[1]][name] = digest
                with self.assertRaisesRegex(ValueError, "ambiguous"):
                    probe.inputs(root)
                del groups[probe.CHECKPOINT[1]][name], groups[probe.CHECKPOINT[0]][name]
                with self.assertRaisesRegex(ValueError, "unreviewed"):
                    probe.inputs(root)


if __name__ == "__main__":
    unittest.main()
