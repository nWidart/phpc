"""Offline negative controls for the reviewed extension selection."""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import check


class Selection(unittest.TestCase):
    def test_only_complete_reviewed_regular_files_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "fixtures"
            shutil.copytree(check.HERE / "fixtures", root)
            manifest = root.parent / "fixtures.sha256"
            original = (check.HERE / manifest.name).read_text()
            manifest.write_text(original)
            self.assertEqual(len(check.reviewed(root, manifest)), 6)
            first, rest = original.split("\n", 1)
            for invalid in [rest, original + first + "\n", original.replace(first.split()[1], "../other.phpt")]:
                manifest.write_text(invalid)
                with self.assertRaises(ValueError):
                    check.reviewed(root, manifest)
            manifest.write_text(original)
            test = root / first.split()[1]
            test.write_text("changed")
            with self.assertRaisesRegex(ValueError, "unreviewed"):
                check.reviewed(root, manifest)
            test.unlink()
            test.symlink_to(check.HERE / "fixtures" / test.name)
            with self.assertRaisesRegex(ValueError, "unsafe"):
                check.reviewed(root, manifest)

    @patch.object(check, "validate")
    def test_missing_prerequisites_and_missing_transitive_extensions(self, validate):
        # The comparator covers the report schema. Isolate selection policy here.
        name = "xml-reader.phpt"
        row = dict(status="SKIP", verdict="SKIP", reason="missing extensions", sha256="d" * 64)
        validate.return_value = {name: row}
        report = dict(runtime={}, local=False, files=False, baseline="sdk", auto_extensions=True,
                      modes={"embedded": {}}, version="8.4.29", verdicts={})
        with redirect_stderr(StringIO()) as log:
            def accepted():
                return check.check(report, {name: row["sha256"]}, "auto")
            self.assertFalse(accepted())
            self.assertIn("SKIP missing extensions", log.getvalue())
            row.update(status="PASS", verdict="PASS", stock_exit=0, selected_extensions=["xmlreader", "libxml"])
            with self.assertRaisesRegex(ValueError, "dom"):
                accepted()
            row["selected_extensions"].append("dom")
            self.assertTrue(accepted())
            with self.assertRaisesRegex(ValueError, "selection changed"):
                check.check(report, {name: "a" * 64}, "auto")
            report["baseline"] = "host"
            with self.assertRaisesRegex(ValueError, "runtime"):
                accepted()


if __name__ == "__main__":
    unittest.main()
