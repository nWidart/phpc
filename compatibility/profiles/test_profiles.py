"""Offline checks for profile selection, SAPI adapters and the loader."""
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest

import run
import check
import phpt
import special


class Profiles(unittest.TestCase):
    def test_incomplete_or_duplicate_reports(self):
        manifest = run.manifest("8.4.29")
        name = next(iter(manifest))
        profile, sha = manifest[name]
        row = dict(test=name, sha256=sha, status="PASS", verdict="PASS", run="PASS",
                   vm="PASS", stock_exit=0)
        report = dict(profile=profile, environment=dict(version="8.4.29"), local=True, results=[row])
        with self.assertRaisesRegex(ValueError, "missing 93"):
            check.combine([report])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            check.combine([report, report])
        del row["vm"]
        with self.assertRaisesRegex(ValueError, "incomplete comparison"):
            check.combine([report])

    def test_inventory(self):
        for version, total in (("8.3.38", 45), ("8.4.29", 49)):
            manifest = run.manifest(version)
            self.assertEqual(len(manifest), total)
            self.assertEqual(sum(p == "int32" for p, _ in manifest.values()), 32)
        with self.assertRaises(ValueError):
            run.manifest("8.5.0")

    def test_wrong_abi(self):
        with self.assertRaises(ValueError):
            run.check_build("int32", {"int_size": 8})
        with self.assertRaises(ValueError):
            run.check_build("debug", {"debug": 1, "modules": ["readline"]})
        with self.assertRaises(ValueError):
            run.check_build("linux", {"os": "Darwin", "int_size": 8})

    def test_wrong_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "tests/lang").mkdir(parents=True)
            (root / "tests/lang/bug30638.phpt").write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "unreviewed"):
                run.selection(root, "8.3.38", "linux")

    def test_multipart(self):
        body = b"--abc\nfield\n--abc--\n"
        data = (b"--TEST--\nform\n--POST_RAW--\nContent-type: multipart/form-data, boundary=abc\n\n"
                + body + b"--FILE--\n<?php ?>\n--EXPECT--\n")
        with self.assertRaises(phpt.Unsupported):
            phpt.parse(data)
        env, sent = special.request(phpt.parse(data, extra={"POST_RAW"}))
        self.assertEqual(sent, body)
        self.assertEqual(env["CONTENT_LENGTH"], str(len(body)))
        with self.assertRaises(phpt.Unsupported):
            phpt.parse(data.replace(b"--abc--", b"--INVALID--"), extra={"POST_RAW"})

    def test_wrong_or_missing_header(self):
        for output in (b"no headers", b"Type: text/html\r\n\r\nok"):
            with self.assertRaises(phpt.Failure):
                special.response(output, b"Type: text/plain")

    def exercise(self, profile, body, expected="PASS"):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            path = base / "control.phpt"
            path.write_bytes(b"--TEST--\nSAPI control\n" + body)
            options = SimpleNamespace(phpc=run.HERE.parents[1] / "target/release/phpc",
                                      timeout=30, profile=profile, sapi=None)
            if profile in ("phpdbg", "cgi"):
                version = phpt.checked("version", phpt.PHP + ["-r", "echo PHP_VERSION;"], base, 10)
                run.setup_sapi(options, base, version.decode())
            row = {}
            status, reason = special.evaluate(path, options, row)
            self.assertEqual(status, expected, reason)
            self.assertEqual(row["run"], "PASS")
            if expected == "UNSUPPORTED":
                self.assertNotIn("vm", row)
            else:
                self.assertEqual(row["vm"], "PASS")
            return row

    @unittest.skipUnless(shutil.which("php-cgi"), "requires php-cgi")
    def test_real_cgi(self):
        self.exercise("cgi", b"""--GET--
q=hello
--FILE--
<?php header('X-Probe: ok'); echo PHP_SAPI, '/', $_GET['q']; ?>
--EXPECTHEADERS--
X-Probe: ok
--EXPECT--
cgi-fcgi/hello
""")

    @unittest.skipUnless(shutil.which("phpdbg"), "requires phpdbg")
    def test_real_debugger(self):
        row = self.exercise("phpdbg", b"""--PHPDBG--
run
quit
--FILE--
<?php
echo PHP_SAPI, PHP_EOL;
?>
--EXPECTF--
[Successful compilation of %scontrol.php]
prompt> phpdbg
[Script ended normally]
prompt>
""")
        self.assertEqual(row["source_control"], "PASS")

    def test_disabled_opcache_does_not_count_as_vm(self):
        self.exercise("opcache", b"""--INI--
opcache.enable_cli=0
--FILE--
<?php echo ini_get("opcache.enable_cli"); ?>
--EXPECT--
0
""", "UNSUPPORTED")

    def test_shared_cache_application_override(self):
        self.exercise("opcache", b"""--INI--
opcache.enable_cli=1
opcache.file_cache_only=0
--FILE--
<?php echo ini_get("opcache.file_cache_only"), (int) opcache_get_status(false)["opcache_enabled"]; ?>
--EXPECT--
01
""")


if __name__ == "__main__":
    unittest.main()
