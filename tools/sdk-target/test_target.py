"""Offline regression tests. Set PHPC_TEST_SDK to also exercise a trusted SDK."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import relocate
import target


class TargetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = self.root / "sdk.json"

    def test_rejects_mismatched_sdk_before_running_tools(self):
        for field, value, reason in [
            ("arch", "x86_64", "architecture"),
            ("platform", "linux", "platform"),
            ("php_abi", "zts", "ABI"),
            ("phpc", "/private/version", "compiler version"),
            ("extensions", ["path/leak"], "registry"),
        ]:
            with self.subTest(field=field):
                data = dict(format=3, platform="darwin", arch="aarch64",
                            php_abi="8.4.29-20240924-nts-no-debug", phpc="0.1.0")
                data[field] = value
                self.manifest.write_text(json.dumps(data))
                with self.assertRaisesRegex(target.CheckError, reason):
                    target.identity(self.root, "darwin", "aarch64")

    def test_missing_and_modified_inputs(self):
        compiler = self.root / "bin/phpc"
        compiler.parent.mkdir()
        compiler.write_text("original")
        expected = target.digest(compiler)
        compiler.unlink()
        self.manifest.write_text(json.dumps(dict(
            format=3, platform="linux", arch="aarch64", phpc="0.1.0",
            php_abi="8.4.29-20240924-nts-no-debug", extensions=["date"],
            sha256={"bin/phpc": expected})))
        with self.assertRaisesRegex(target.CheckError, "missing SDK input phpc"):
            target.identity(self.root, "linux", "aarch64")
        compiler.write_text("changed")
        with self.assertRaisesRegex(target.CheckError, "digest mismatch for phpc"):
            target.identity(self.root, "linux", "aarch64")

    def test_missing_tools_have_path_free_diagnostics(self):
        self.manifest.write_text("{}")
        for tool in ("cc", "composer", target.INSPECTOR[sys.platform]):
            attempt = subprocess.run([sys.executable, "-B", target.__file__, self.root],
                                     env={"PATH": str(self.root)}, capture_output=True, text=True)
            self.assertNotEqual(attempt.returncode, 0)
            self.assertEqual(attempt.stdout, "")
            self.assertEqual(attempt.stderr, f"sdk-target: missing prerequisite: {tool}\n")
            (self.root / tool).touch(mode=0o755)

    def test_compiler_failure_suppresses_stderr(self):
        command = [sys.executable, "-c", "import sys; sys.exit('cannot find -l/private/name')"]
        with self.assertRaisesRegex(target.CheckError, r"^build failed \(missing link library\)$"):
            target.run(command, self.root, {}, "build failed")

    def test_binary_architecture_is_independent_of_manifest(self):
        binary = self.root / "app"
        binary.write_bytes(b"\x7fELF\x02\x01" + bytes(10) + b"\x03\0\x3e\0")
        target.check_arch(binary, "linux", "x86_64", True)
        with self.assertRaisesRegex(target.CheckError, "architecture"):
            target.check_arch(binary, "linux", "aarch64", True)
        binary.write_bytes(b"\xcf\xfa\xed\xfe\x07\0\0\x01" + bytes(12))
        with self.assertRaisesRegex(target.CheckError, "architecture"):
            target.check_arch(binary, "darwin", "aarch64")

    def test_otool_separates_loader_from_libraries(self):
        result = target.library_names("""
Load command 1
      cmd LC_LOAD_DYLINKER
     name /usr/lib/dyld (offset 12)
Load command 2
      cmd LC_BUILD_VERSION
    minos 13.2
Load command 3
      cmd LC_LOAD_DYLIB
     name /private/build dir/libz.1.dylib (offset 24)
""", "darwin")
        self.assertEqual(result, dict(loader="dyld", macos_minimum="13.2",
                                      direct_libraries=["libz.1.dylib"]))

    def test_readelf_omits_search_paths(self):
        result = target.library_names("""
      [Requesting program interpreter: /lib64/ld-linux-x86-64.so.2]
 0x0001 (NEEDED)             Shared library: [libz.so.1]
 0x0001 (NEEDED)             Shared library: [/private/build/libc.so.6]
 0x001d (RUNPATH)            Library runpath: [/private/build]
""", "linux")
        self.assertEqual(result, dict(loader="ld-linux-x86-64.so.2", macos_minimum=None,
                                      direct_libraries=["libc.so.6", "libz.so.1"]))
        with self.assertRaises(target.CheckError):
            target.library_names("(NEEDED) malformed", "linux")

    def test_deployment_requires_actual_result_and_loaded_extensions(self):
        app = self.root / "composer"
        app.touch()
        sdk = dict(platform="linux", arch="aarch64", php_abi="8.4.29-20240924-nts-no-debug",
                   extensions=["sqlite3", "curl"])
        modules = ["Core", "phpc", "Zend OPcache", "SQLite3"]
        with patch.object(target, "inspect", return_value={}), patch.object(target, "run") as run:
            for answer, loaded in [(41, modules), (42, modules[:-1]), (42, modules + ["foreign"])]:
                run.return_value = json.dumps([answer, "8.4.29", False, False, loaded])
                with self.assertRaises(target.CheckError):
                    target.deploy(app, sdk)
            run.return_value = json.dumps([42, "8.4.29", False, False, modules])
            observed = target.deploy(app, sdk)
            self.assertNotIn("curl", observed["extensions"])
            self.assertEqual(run.call_args.args[2], {"PATH": ""})

    def test_validate_entire_bundle_before_execution_and_compare_registry(self):
        info = dict(schema_version=1, sdk=dict(platform="linux", arch="aarch64"), deployment={})
        for name in ("simple", "composer"):
            binary = self.root / name
            binary.write_bytes(b"\x7fELF\x02\x01" + bytes(10) + b"\x03\0\xb7\0")
            info["deployment"][name] = dict(sha256=target.digest(binary), extensions=["sqlite3"])
        (self.root / "target.json").write_text(json.dumps(info))
        with patch.object(target, "host", return_value=("linux", "aarch64")), \
                patch.object(target, "execute", return_value=[]) as execute:
            original = binary.read_bytes()
            binary.write_bytes(original + b"changed")
            with self.assertRaisesRegex(target.CheckError, "changed composer executable"):
                relocate.verify(self.root)
            execute.assert_not_called()
            binary.write_bytes(original)
            with self.assertRaisesRegex(target.CheckError, "changed simple extension registry"):
                relocate.verify(self.root)

    @unittest.skipUnless(os.getenv("PHPC_TEST_SDK"), "set PHPC_TEST_SDK for native builds")
    def test_real_sdk(self):
        sdk = Path(os.environ["PHPC_TEST_SDK"])
        original = target.digest(sdk / "sdk.json")
        report = target.report(sdk, [sdk / "bin/phpc"])
        self.assertEqual(original, target.digest(sdk / "sdk.json"))
        self.assertEqual(original, report["sdk"]["manifest_sha256"])
        self.assertNotIn("/", json.dumps(report))
        self.assertIn("sqlite3", report["build"]["link_libraries"])
        self.assertIn("sqlite3", report["deployment"]["composer"]["extensions"])
        self.assertNotEqual(report["deployment"]["simple"]["sha256"],
                            report["deployment"]["composer"]["sha256"])
        artifact, = report["unbound_artifacts"]
        self.assertEqual(artifact["sha256"], report["sdk"]["phpc_sha256"])
        self.assertIsNone(artifact["sdk"])
        self.assertIsNone(artifact["extensions"])


if __name__ == "__main__":
    unittest.main()
