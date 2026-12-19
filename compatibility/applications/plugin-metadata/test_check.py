"""Guard the public metadata boundary without a compiler or SDK."""

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import check


class MetadataTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.app = Path(scratch.name)
        check.stage(self.app)
        self.names = self.app / "names.php"

    def test_only_declared_names_are_emitted(self):
        self.assertEqual(self.names.read_bytes(), (
            b"<?php\nreturn [\n"
            b"    'fixture.php' => 'Fixture greeting',\n"
            b"    'edge.php' => 'Edge',\n"
            b"];\n"
        ))

    def test_invalid_declaration_stops_generation(self):
        self.names.unlink()
        for path, name in [
            ("fixture.php", "Stale"),
            ("missing.php", "Missing"),
            ("malformed.php", "Fixture greeting"),
            ("empty.php", ""),
            ("split.php", "Cut"),
            ("split.php", "Cutoff"),
            ("late.php", "Late"),
            ("body.php", "Body marker"),
            ("../plugin/fixture.php", "Fixture greeting"),
        ]:
            with self.subTest(path=path, name=name):
                with self.assertRaises(ValueError):
                    check.write_names(self.app, {"edge.php": "Edge", path: name})
                self.assertFalse(self.names.exists())

    def test_matching_name_with_a_quote_cannot_be_interpolated(self):
        path = self.app / "plugin/fixture.php"
        path.write_bytes(path.read_bytes().replace(b"Fixture greeting", b"Bob's plugin"))
        with self.assertRaisesRegex(ValueError, "invalid public declaration"):
            check.write_names(self.app, {"fixture.php": "Bob's plugin"})

    def test_header_must_fit_in_first_8192_bytes(self):
        path = self.app / "plugin/edge.php"
        data = path.read_bytes()
        self.assertEqual(data.index(b"*/") + 2, 8192)
        path.write_bytes(data.replace(b"/**\n", b"/**\n ", 1))
        with self.assertRaisesRegex(ValueError, "public header mismatch"):
            check.write_names(self.app, check.PUBLIC)

    def test_failed_activation_requires_exact_diagnostics_and_empty_state(self):
        state = self.app / "state"
        state.mkdir()
        warning = check.WARNING.format("fixture.php").encode()
        expected = (5, warning, check.MISSING)

        def verify(*result):
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], *result)):
                check.request([], state, "raw", "fixture.php", "activate", expected, False)

        verify(*expected)
        for result in [(0, warning, check.MISSING), (5, b"", check.MISSING),
                       (5, warning, check.MISSING.rstrip())]:
            with self.subTest(result=result), self.assertRaises(ValueError):
                verify(*result)
        (state / "active").write_bytes(b"fixture.php:!")
        with self.assertRaisesRegex(ValueError, "activation state"):
            verify(*expected)


if __name__ == "__main__":
    unittest.main()
