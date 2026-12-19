from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import zend_dispatch as bench


class ZendDispatch(unittest.TestCase):
    def test_matched_builds_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            sdks = {name: Path(tmp) / name / "install" for name in ("clang", "call", "hybrid")}
            for name, sdk in sdks.items():
                sdk.mkdir(parents=True)
                (sdk.parent / "main").mkdir()
                (sdk.parent / "main/php_config.h").write_text("#define HAVE_FOO 1")
                tool = "Apple clang" if name == "clang" else "gcc"
                (sdk.parent / "config.log").write_text(f"{tool} version 16\n")
                flags = "'--disable-gcc-global-regs'\n" if name == "call" else ""
                (sdk.parent / "config.nice").write_text(f"{flags}'--prefix={sdk}'\nCFLAGS=-O2\n")
            self.assertEqual(bench.configuration(sdks)["call"], "gcc version 16")
            with self.assertRaisesRegex(ValueError, "distinct"):
                bench.configuration(dict(sdks, clang=sdks["call"]))
            for name, file, change in (
                ("hybrid", "main/php_config.h", "#define HAVE_FOO 0"),
                ("hybrid", "config.nice", "CFLAGS=-O3"),
                ("call", "config.nice", "CFLAGS=-O2"),
                ("call", "config.log", "gcc version 15"),
                ("clang", "config.log", "gcc version 16"),
            ):
                path = sdks[name].parent / file
                saved = path.read_text()
                path.write_text(change)
                with self.subTest(name=name, file=file), self.assertRaises(ValueError):
                    bench.configuration(sdks)
                path.write_text(saved)

    def test_cli_and_linked_code_must_agree(self):
        for hybrid, number, opcode, other in [(True, 4, "br", "blr"), (False, 1, "blr", "br")]:
            kind = f"mov w0, #0x{number}"
            loop = f"bl 0x10\n{opcode} x0\n{other} x1"
            with patch.object(bench, "instructions", side_effect=[kind, loop, loop]):
                self.assertEqual(bench.verify_vm("php", "app", hybrid)["kind"], number)
            for code in ([kind, loop, other + " x1"], [kind, ""], ["mov w0, #0x10"]):
                with patch.object(bench, "instructions", side_effect=code), self.assertRaises(ValueError):
                    bench.verify_vm("php", "app", hybrid)


if __name__ == "__main__":
    unittest.main()
