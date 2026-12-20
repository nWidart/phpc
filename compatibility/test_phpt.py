"""Offline harness controls. Use real stock PHP and inject faults at the phpc boundary."""
import hashlib
import io
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import phpt

sys.path.insert(0, str(Path(__file__).resolve().parent / "ci"))
from compare import validate  # noqa: E402


CASE = """--TEST--
Control
--FILE--
<?php echo "answer=42\\n"; exit(17); ?>
--EXPECTF--
answer=%d
"""

# Only a test double. Keep a log outside the working directory to verify ordering.
FAKE = r'''#!/bin/sh
set -eu
echo "$1" >> "$0.log"
case "$1" in
    run)
        case "$2" in
            */digits.php) echo answer=43; exit 17 ;;
            */double.php|*/dirty.php) echo answer=43; exit 17 ;;
            */wrongrun.php) echo answer=42; exit 17 ;;
            */newline.php) printf 'answer=42'; exit 17 ;;
            */timeout.php) sleep 30 ;;
        esac
        exec php -n -f "$2" -- ;;
    standalone)
        test "$2" = "--embedded"
        if test "$3" = "--auto-extensions"; then
            test "$4 $5 $6 $7" = "--extension json --extension spl"
            echo selected >> "$0.log"
            echo "Selected PHP extensions: json, spl"
            shift 5
        fi
        test "$3" = "-d"
        test "$4" = "precision=5"
        case "${5##*/}" in
            linksame.php) echo answer=42; exit 255 ;;
            linkdiff.php) echo answer=41; exit 255 ;;
            linkerr.php) echo answer=42 >&2; exit 255 ;;
            linklate.php) printf '%0400d' 0 | tr 0 a; echo b; exit 255 ;;
            linkleft.php) touch "$6"; echo answer=42; exit 255 ;;
            linktemp.php) touch "$6.partial"; echo answer=42; exit 255 ;;
            linkcode.php) echo answer=42; exit 1 ;;
        esac
        cat > "$6" <<'END'
#!/bin/sh
test ! -e ok.php && test ! -e bad.php && test ! -e helper.inc || exit 42
echo answer=42
exit 17
END
        if test "${5##*/}" = bad.php; then sed 's/exit 17/exit 19/' "$6" > "$6.tmp"; mv "$6.tmp" "$6"; fi
        chmod +x "$6" ;;
    pack)
        if test "$2" = "--files"; then
            test "$5" = "--asset"
            case "$6" in input.txt|input.inc) ;; *) exit 88 ;; esac
            mkdir -p "$4/files"
            cp "$3" "$6" "$4/files/"
            touch should-disappear
            echo "$4" > "$4/packed-at"
            exit 0
        fi
        if test "$2" = "--local"; then
            shift
            mkdir "$3"
            echo "$2" > "$3/local"
            exit 0
        fi
        case "$2" in
            */same.php) echo answer=42; exit 255 ;;
            */diff.php) echo answer=41; exit 255 ;;
            */partial.php) mkdir "$3"; echo answer=42; exit 255 ;;
            */dangling.php) ln -s absent "$3"; echo answer=42; exit 255 ;;
            */wrongrun.php) echo answer=42; exit 255 ;;
            */packleft.php) touch "$3.partial"; echo answer=42; exit 255 ;;
            */packstray.php) touch stray; echo answer=42; exit 255 ;;
            */broken.php) echo 'no bundle' >&2; exit 8 ;;
        esac
        mkdir "$3"
        cp "$2" "$3"
        if test -f helper.inc; then cp helper.inc "$3/"; fi ;;
    exec)
        if test -f "$2/packed-at"; then
            test "$2" != "$(cat "$2/packed-at")"
            test ! -e should-disappear
            exec php -n -f "$2/files/asset.php" --
        fi
        if test -f "$2/local"; then
            entry=$(cat "$2/local")
            test -f "$entry"
            case "$entry" in
                */changed.php) echo /__phpc__/changed.php; exit 0 ;;
            esac
            exec php -n -f "$entry" --
        fi
        set -- "$2"/*.php
        test ! -e "./${1##*/}"
        case "$1" in
            */double.php) echo answer=bad; exit 17 ;;
            */status.php) echo answer=42; exit 0 ;;
            */noise.php) echo unexpected >&2 ;;
        esac
        exec php -n -f "$1" -- ;;
    *) exit 99 ;;
esac
'''


class Controls(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "php-src"
        (self.root / "Zend/tests").mkdir(parents=True)
        self.tool = self.base / "phpc"
        self.tool.write_text(FAKE)
        self.tool.chmod(0o700)
        self.sdk = self.base / "sdk"
        (self.sdk / "bin").mkdir(parents=True)
        for name in ("php", "php-config"):
            (self.sdk / "bin" / name).symlink_to(shutil.which(name))
        for name in ("modules.tsv", "libphpc.a", "producer.o"):
            (self.sdk / name).write_bytes(name.encode())
        (self.sdk / "embedded.version").write_text("phpc-test-v2\n")

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, phpt.__file__, "--phpc", self.tool, "--json",
             "--php-src", self.root, *args],
            env=dict(os.environ, PHPC_EMBED_RUNTIME=str(self.sdk)),
            capture_output=True, timeout=15,
        )

    def suite(self, cases, code=1, *options):
        for name, body in cases.items():
            (self.root / name).write_text(body)
        proc = self.cli(*options, *cases)
        self.assertEqual(proc.returncode, code, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["summary"]["selected"], len(cases))
        for mode in phpt.modes("--embedded" in options):
            for status in ("PASS", "FAIL"):
                observed = sum(row.get(mode) == status for row in report["results"])
                self.assertEqual(report["modes"][mode][status], observed)
        rows = {r["test"]: r for r in report["results"]}
        self.assertEqual(list(rows), sorted(cases))
        return report["summary"], rows

    def test_fingerprints_are_bound_to_actual_inputs(self):
        (self.root / "ok.phpt").write_text(CASE + "--INI--\nprecision=5\n")
        raw = json.loads(self.cli("ok.phpt").stdout)
        self.assertNotIn("sdk", raw)
        runtime = raw["runtime"]
        self.assertEqual(runtime["php_sha256"], hashlib.sha256(Path(raw["php"]).read_bytes()).hexdigest())
        self.assertEqual(runtime["libraries"]["pcre"], subprocess.check_output(
            ["php", "-n", "-r", "echo PCRE_VERSION;"], text=True))
        self.assertIn("json", runtime["modules"])
        self.assertNotIn("php", runtime)
        self.assertEqual(raw["baseline"], "host")
        self.assertEqual(self.cli("--baseline", "sdk", "ok.phpt").returncode, 2)
        with patch.dict(os.environ, PHPC_COMPILER_REVISION="a" * 40):
            sdk = json.loads(self.cli("--embedded", "--baseline", "sdk", "ok.phpt").stdout)
        self.assertEqual(sdk["baseline"], "sdk")
        self.assertEqual(sdk["compiler_revision"], "a" * 40)
        self.assertEqual(sdk["runtime"], sdk["sdk"]["runtime"])
        with patch.dict(os.environ, PHPC_COMPILER_REVISION="not-a-commit"):
            self.assertEqual(self.cli("ok.phpt").returncode, 2)
        linked = json.loads(self.cli("--embedded", "ok.phpt").stdout)
        self.assertEqual(linked["sdk"]["runtime"], runtime)
        self.assertEqual(linked["sdk"]["version"], "phpc-test-v2")
        for key, name in (("registry", "modules.tsv"), ("libphpc", "libphpc.a"), ("producer", "producer.o")):
            self.assertEqual(linked["sdk"][key + "_sha256"], hashlib.sha256(name.encode()).hexdigest())
        self.assertNotIn("selected_extensions", linked["results"][0])
        (self.sdk / "libphpc.a").unlink()
        self.assertEqual(self.cli("--embedded", "ok.phpt").returncode, 2)

    def test_sdk_baseline_really_uses_the_sdk_cli_for_stock(self):
        (self.root / "ok.phpt").write_text(CASE + "--INI--\nprecision=5\n")
        wrapper = self.sdk / "bin/php"
        wrapper.unlink()
        wrapper.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >> "$0.log"\nexec "{phpt.php_executable()}" "$@"\n')
        wrapper.chmod(0o700)
        log = wrapper.with_suffix(".log")
        self.assertEqual(self.cli("--embedded", "ok.phpt").returncode, 0)
        self.assertNotIn("-f", log.read_text().splitlines())
        self.assertEqual(self.cli("--embedded", "--baseline", "sdk", "ok.phpt").returncode, 0)
        self.assertIn("-f", log.read_text().splitlines())

    def test_embedded_is_separate_and_runs_after_input_removal(self):
        (self.root / "helper.inc").write_text("<?php return 1;")
        case = CASE.replace("echo", "require __DIR__.'/helper.inc'; echo") + "--INI--\nprecision=5\n"
        _, rows = self.suite({"ok.phpt": case, "bad.phpt": case}, 1, "--embedded")
        self.assertEqual(rows["ok.phpt"]["embedded"], "PASS")
        self.assertEqual(rows["bad.phpt"]["embedded"], "FAIL")
        self.assertEqual(rows["bad.phpt"]["vm"], "PASS")

    def test_embed_passes_deduplicated_extensions_before_ini(self):
        case = CASE + "--EXTENSIONS--\nSPL\njson\nspl\n--INI--\nprecision=5\n"
        _, rows = self.suite({"ok.phpt": case}, 0, "--embedded", "--auto-extensions")
        self.assertEqual(rows["ok.phpt"]["embedded"], "PASS")
        self.assertEqual(rows["ok.phpt"]["selected_extensions"], ["json", "spl"])
        self.assertIn("selected", (self.base / "phpc.log").read_text().splitlines())
        self.assertEqual(self.cli("--auto-extensions", "ok.phpt").returncode, 2)
        self.tool.write_text(FAKE.replace("Selected PHP extensions:", "no registry:"))
        _, broken = self.suite({"ok.phpt": case}, 1, "--embedded", "--auto-extensions")
        self.assertEqual(broken["ok.phpt"]["embedded"], "FAIL")
        self.assertIn("extension selection", broken["ok.phpt"]["reason"])

    def test_embedded_limits_do_not_inherit_large_or_unlimited_opt_ins(self):
        cases = {f"limit{i}.phpt": CASE + f"--INI--\nmemory_limit={size}\n"
                 for i, size in enumerate(("1G", "2G", "-1", "016M"))}
        summary, rows = self.suite(cases, 1, "--embedded", "--allow-large-memory",
                                   "--allow-unlimited-memory")
        self.assertEqual(summary["UNSUPPORTED"], len(cases))
        for row in rows.values():
            self.assertIn("outside embedded runtime profile", row["reason"])
        self.assertEqual(self.cli("--embedded", "--zend-test", "module.so", "limit0.phpt").returncode, 2)

    def test_embedded_settings_reject_unsupported_values_before_linking(self):
        invalid = ["error_reporting=E_ALL", "error_reporting=2147483648", "zend.enable_gc=2",
                   "assert.exception=-1", "zend.exception_string_param_max_len=1000001",
                   "zend.exception_ignore_args=01", "precision=101", "short_open_tag=1"]
        cases = {f"setting{i}.phpt": CASE + f"--INI--\n{setting}\n"
                 for i, setting in enumerate(invalid)}
        counts, _ = self.suite(cases, 1, "--embedded")
        self.assertEqual(counts["UNSUPPORTED"], len(cases))
        self.assertFalse((self.base / "phpc.log").exists())

    def test_external_selection_and_denominator(self):
        (self.root / "unselected.phpt").write_text("invalid")
        summary, rows = self.suite({
            "Zend/tests/ok.phpt": CASE.replace("\n", "\r\n"),
            "wrong.phpt": CASE.replace("answer=%d", "other=%d"),
            "skip.phpt": CASE.replace("--FILE--", "--SKIPIF--\n<?php die('skip reason'); ?>\n--FILE--"),
            "ini.phpt": CASE + "--INI--\nauto_prepend_file=fixture.php\n",
            "missing.phpt": CASE + "--EXTENSIONS--\nimpossible_module\n",
        })
        self.assertEqual(summary, {"selected": 5, "PASS": 1, "FAIL": 1, "SKIP": 2, "UNSUPPORTED": 1})
        self.assertIn("stock EXPECTF mismatch", rows["wrong.phpt"]["reason"])
        self.assertIn("INI", rows["ini.phpt"]["reason"])
        self.assertEqual(rows["Zend/tests/ok.phpt"]["stock_exit"], 17)
        self.assertEqual((self.base / "phpc.log").read_text(), "run\npack\nexec\n")

    def test_differential_is_stricter_than_expectf(self):
        summary, rows = self.suite({name + ".phpt": CASE for name in
                                    ("digits", "newline", "status", "noise")})
        self.assertEqual(summary["FAIL"], 4)
        for name in ("digits", "newline"):
            row = rows[name + ".phpt"]
            self.assertEqual((row["run"], row["vm"]), ("FAIL", "PASS"))
            self.assertIn("stdout byte", row["reason"])
            self.assertEqual(row["verdict"], "EXPECTATION_MATCH")
            self.assertEqual(row["expectations"], {"run": "MATCH"})
        for name, reason in (("status", "exit 0 (stock 17)"), ("noise", "stderr byte")):
            row = rows[name + ".phpt"]
            self.assertEqual((row["run"], row["vm"]), ("PASS", "FAIL"))
            self.assertIn(reason, row["reason"])
            self.assertEqual(row["verdict"], "FAIL")
            self.assertNotIn("expectations", row)

    def test_candidate_oracle_is_independent_for_each_mode(self):
        _, rows = self.suite({"double.phpt": CASE})
        row = rows["double.phpt"]
        self.assertEqual(row["expectations"], {"run": "MATCH", "vm": "DIFFER"})
        self.assertEqual(row["verdict"], "FAIL")
        for kind, expected, verdict in (("EXPECT", "42", "FAIL"), ("EXPECTREGEX", "(42|43)", "EXPECTATION_MATCH")):
            fixture = CASE.replace("EXPECTF", kind).replace("%d", expected)
            _, rows = self.suite({"digits.phpt": fixture})
            self.assertEqual(rows["digits.phpt"]["verdict"], verdict)

    def test_xfail_requires_a_real_mismatch_and_exact_differential(self):
        xpass = CASE + "--XFAIL--\nknown issue\n"
        xfail = xpass.replace("answer=%d", "expected=%d")
        _, rows = self.suite({"ok.phpt": xfail, "fixed.phpt": xpass, "digits.phpt": xfail,
                              "invalid.phpt": xfail.replace("EXPECTF", "EXPECTREGEX").replace("expected=%d", "(")})
        self.assertEqual(rows["ok.phpt"]["verdict"], "XFAIL")
        self.assertEqual(rows["ok.phpt"]["stock_expectation"], "DIFFER")
        self.assertEqual(rows["ok.phpt"]["vm"], "PASS")
        self.assertEqual(rows["fixed.phpt"]["verdict"], "XPASS")
        self.assertEqual(rows["digits.phpt"]["verdict"], "FAIL")
        self.assertEqual(rows["invalid.phpt"]["verdict"], "FAIL")
        self.assertNotIn("vm", rows["invalid.phpt"])
        self.assertTrue(all(r["status"] == "FAIL" for r in rows.values()))

    def test_candidate_expectation_never_masks_cleanup_failure(self):
        # A separate working directory is reset between modes. The fake run
        # exits without creating the marker that a real PHP execution leaves.
        case = CASE.replace("echo", "touch('ran'); echo") + "--CLEAN--\n<?php if (!file_exists('ran')) exit(1); ?>"
        _, rows = self.suite({"dirty.phpt": case})
        row = rows["dirty.phpt"]
        self.assertIn("CLEAN exit 1", row["reason"])
        self.assertNotIn("expectations", row)
        self.assertEqual(row["verdict"], "FAIL")

    def test_pack_failure_blocks_exec(self):
        _, rows = self.suite({"broken.phpt": CASE})
        self.assertIn("pack exit 8", rows["broken.phpt"]["reason"])
        self.assertIn("no bundle", rows["broken.phpt"]["reason"])
        self.assertEqual((self.base / "phpc.log").read_text(), "run\npack\n")

    def test_pack_diagnostic_is_separate_from_vm_success(self):
        cases = {name + ".phpt": CASE.replace("exit(17)", "exit(255)")
                 for name in ("same", "diff", "partial", "wrongrun", "dangling")}
        counts, rows = self.suite(cases)
        self.assertEqual(counts["FAIL"], 5)
        self.assertEqual(rows["same.phpt"]["pack_diagnostic"], "MATCH")
        self.assertEqual(rows["same.phpt"]["verdict"], "EXPECTED_REJECTION")
        self.assertEqual(rows["wrongrun.phpt"]["pack_diagnostic"], "MATCH")
        self.assertTrue(all(row["verdict"] == "FAIL" for name, row in rows.items() if name != "same.phpt"))
        self.assertEqual(rows["diff.phpt"]["pack_diagnostic"], "DIFFER")
        self.assertNotIn("pack_diagnostic", rows["partial.phpt"])
        self.assertNotIn("pack_diagnostic", rows["dangling.phpt"])
        self.assertTrue(all(r["vm"] == "FAIL" for r in rows.values()))
        self.assertNotIn("exec", (self.base / "phpc.log").read_text())

    def test_link_diagnostic_needs_complete_raw_equality_and_no_output(self):
        refusal = CASE.replace("exit(17)", "exit(255)") + "--INI--\nprecision=5\n"
        late = ('--TEST--\nLate\n--FILE--\n<?php echo str_repeat("a", 401), "\\n"; exit(255); ?>\n'
                "--EXPECTF--\n%s\n--INI--\nprecision=5\n")
        cases = {f"link{name}.phpt": refusal for name in ("same", "diff", "err", "left", "temp", "code")}
        cases["linklate.phpt"] = late
        _, rows = self.suite(cases, 1, "--embedded", "--transcript-digests")
        self.assertFalse(any("pack_diagnostic" in row for row in rows.values()))
        self.assertEqual({name: row.get("link_diagnostic") for name, row in rows.items()},
                         {"linksame.phpt": "MATCH", "linkdiff.phpt": "DIFFER", "linkerr.phpt": "DIFFER",
                          "linklate.phpt": "DIFFER", "linkleft.phpt": None, "linktemp.phpt": None,
                          "linkcode.phpt": None})
        # The 300-byte previews of stock and link agree. Only the raw comparison differs.
        late_reason = rows["linklate.phpt"]["reason"].split(" | ")[-1]
        self.assertTrue(late_reason.startswith("embedded link exit 255, stdout b'" + "a" * 300 + "', "))
        for row in rows.values():
            # A refused link never executed, so it leaves no embedded digest or expectation.
            self.assertEqual((row["run"], row["vm"], row["embedded"]), ("PASS", "PASS", "FAIL"))
            self.assertNotIn("embedded", row["transcripts"])
            self.assertNotIn("embedded", row.get("expectations", {}))
            self.assertEqual(row["verdict"], "FAIL")

    def test_complete_evidence_pack_diagnostic_needs_no_leftovers(self):
        cases = {name + ".phpt": CASE.replace("exit(17)", "exit(255)")
                 for name in ("same", "packleft", "packstray")}
        _, plain = self.suite(cases)
        # Without complete evidence the earlier pack rule is unchanged.
        self.assertEqual({n: r.get("pack_diagnostic") for n, r in plain.items()},
                         {"same.phpt": "MATCH", "packleft.phpt": "MATCH", "packstray.phpt": "MATCH"})
        _, rows = self.suite(cases, 1, "--transcript-digests")
        self.assertEqual({n: r.get("pack_diagnostic") for n, r in rows.items()},
                         {"same.phpt": "MATCH", "packleft.phpt": None, "packstray.phpt": None})
        self.assertTrue(all(r["vm"] == "FAIL" and "vm" not in r["transcripts"] for r in rows.values()))

    def test_local_keeps_sources_and_compares_real_paths_exactly(self):
        case = """--TEST--
Print the entry path
--FILE--
<?php echo __FILE__, PHP_EOL; ?>
--EXPECTF--
%s.php
"""
        _, rows = self.suite({"changed.phpt": case, "ok.phpt": case}, 1, "--local")
        self.assertEqual(rows["ok.phpt"]["vm"], "PASS")
        self.assertEqual(rows["changed.phpt"]["vm"], "FAIL")
        self.assertIn("stdout byte", rows["changed.phpt"]["reason"])

    def test_deadline_and_continuation(self):
        # Leave time for unrelated PHP processes to start on busy runners.
        # The injected 30-second sleep must still hit the subprocess deadline.
        _, rows = self.suite({"timeout.phpt": CASE, "z.phpt": CASE}, 1, "--timeout", "3")
        self.assertIn("run timed out", rows["timeout.phpt"]["reason"])
        self.assertEqual(rows["timeout.phpt"]["vm"], "PASS")
        self.assertEqual(rows["z.phpt"]["status"], "PASS", rows["z.phpt"])

    def test_skipif_errors_are_failures(self):
        _, rows = self.suite({"bad.phpt": CASE.replace(
            "--FILE--", "--SKIPIF--\n<?php echo 'skip'; exit(2); ?>\n--FILE--")})
        self.assertIn("SKIPIF exit 2", rows["bad.phpt"]["reason"])

    def test_no_pass_is_not_success(self):
        summary, _ = self.suite({"unsupported.phpt": CASE + "--XFAIL--\n"})
        self.assertEqual(summary["UNSUPPORTED"], 1)
        self.suite({"ok.phpt": CASE}, 0)

    def test_reject_implicit_or_escaping_selections(self):
        outside = self.base / "outside.phpt"
        outside.write_text(CASE)
        (self.root / "link.phpt").symlink_to(outside)
        (self.root / "ok.phpt").write_text(CASE)
        for args in [(), ("link.phpt",), ("../outside.phpt",), (str(self.root / "ok.phpt"),),
                     ("ok.phpt", "./ok.phpt"), ("missing.phpt",)]:
            with self.subTest(args=args):
                self.assertEqual(self.cli(*args).returncode, 2)
        self.assertFalse((self.base / "phpc.log").exists())

    def test_unsupported_syntax(self):
        for text in [CASE + "--FILE--\n", CASE + "--EXPECT--\n", CASE.replace("%d", "%r.*"),
                     CASE.replace("%d", "%r.*%r%r"),
                     CASE.replace("--FILE--", "--FILE_EXTERNAL--"), "garbage"]:
            with self.assertRaises(phpt.Unsupported):
                phpt.parse(text.encode())

    def test_oracle_formats(self):
        for fmt, expected, actual in [
            ("EXPECT", b"1\n2", b"1\r\n2\n"),
            ("EXPECTF", b"%s/%d: %i %f %% [%x]", b"p/42: -2 1.2e+3 %% [ab]"),
            ("EXPECTREGEX", rb"yes|no", b"yes"),
        ]:
            phpt.check_expectation({fmt: expected}, actual, self.root, 3)
            with self.assertRaises(phpt.Failure):
                phpt.check_expectation({fmt: expected}, actual + b"!", self.root, 3)

    def test_fileeof_omits_trailing_line_breaks(self):
        sections = phpt.parse(CASE.replace("--FILE--", "--FILEEOF--").encode())
        self.assertTrue(sections["FILE"].endswith(b"?>"))
        with self.assertRaises(phpt.Unsupported):
            phpt.parse((CASE + "--FILEEOF--\n").encode())

    def test_ini_is_scoped_and_passed_through_phpc(self):
        body = CASE.replace('echo "answer=42\\n"', "echo 'answer=', ini_get('precision')")
        self.suite({"one.phpt": body.replace("%d", "5") + "--INI--\nprecision=5\n",
                    "two.phpt": body.replace("%d", "9") + "--INI--\nprecision=9\n"}, 0, "--jobs", "2")
        for option in ("extension=some.so", "precision=2;echo", "memory_limit=-1",
                       "memory_limit=257M", "error_reporting=${FOO}"):
            with self.assertRaises(phpt.Unsupported):
                phpt.ini_flags(option.encode())

    def test_zend_test_preflight_rejects_bad_modules(self):
        (self.root / "ok.phpt").write_text(CASE)
        module = self.base / "bad.so"
        module.write_bytes(b"invalid shared module")
        for path in (module, self.base, self.base / "absent.so"):
            with self.subTest(path=path):
                proc = self.cli("--zend-test", path, "ok.phpt")
                self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertFalse((self.base / "phpc.log").exists())
        # A clean exit without zend_test (e.g. another valid module) also fails.
        with patch.object(phpt, "checked", return_value=b""):
            with self.assertRaisesRegex(phpt.Failure, "did not load zend_test"):
                phpt.probe_zend_test(module, set(), 3)
        with patch.object(phpt, "invoke", return_value=(0, b"ok", b"startup warning")):
            with self.assertRaisesRegex(phpt.Failure, "startup warning"):
                phpt.probe_zend_test(module, set(), 3)

    def test_optional_extension_preflight(self):
        (self.root / "ok.phpt").write_text(CASE)
        bad = self.base / "invalid.so"
        bad.write_bytes(b"not a module")
        for args in (["--intl", bad], ["--intl", self.base], ["--embedded", "--opcache"],
                     ["--embedded", "--intl", bad]):
            proc = self.cli(*args, "ok.phpt")
            self.assertEqual(proc.returncode, 2, proc.stderr)
            if "--embedded" in args:
                self.assertIn(b"statically linked", proc.stderr)
        self.assertFalse((self.base / "phpc.log").exists())
        report = json.loads(self.cli("ok.phpt").stdout)
        for key in ("intl", "intl_sha256", "opcache", "opcache_sha256"):
            self.assertNotIn(key, report)
            self.assertNotIn(key, report["results"][0])
        for probe, loaded in ((phpt.probe_opcache, b"zend opcache"),
                              (lambda modules, t: phpt.probe_module("intl", bad, modules, t), b"intl")):
            with self.assertRaises(ValueError):
                probe({loaded}, 3)
            with patch.object(phpt, "invoke", return_value=(0, b"", b"")), self.assertRaises(phpt.Failure):
                probe(set(), 3)
            with patch.object(phpt, "invoke", return_value=(0, b"ok", b"startup warning")):
                with self.assertRaisesRegex(phpt.Failure, "startup warning"):
                    probe(set(), 3)

    def test_optional_modules_are_declared_and_identified_separately(self):
        intl, opcache = self.base / "intl.so", self.base / "opcache.so"
        intl.write_bytes(b"intl")
        opcache.write_bytes(b"opcache")
        names = {"both": "Intl\nOPcache", "plain": "", "intl": "intl", "opcache": "opcache",
                 "missing": "intl\nother", "blocked": "intl\n--INI--\nzend_test.quantity_value=42"}
        for name, requirements in names.items():
            case = CASE.replace("--EXPECTF--\nanswer=%d", "--EXPECT--\nanswer=42")
            case += "--SKIPIF--\n<?php ?>\n--CLEAN--\n<?php ?>\n--EXTENSIONS--\n" + requirements + "\n"
            (self.root / f"{name}.phpt").write_text(case)

        def check(stage, cmd, cwd, *args):
            if stage == "opcache probe":
                self.assertIn("zend_extension=opcache", cmd)
                return bytes(opcache)
            if stage == "intl probe":
                self.assertIn(f"extension={intl}", cmd)
                return b"ok"
            self.assertIn(stage, ("CLEAN", "SKIPIF"))
            name = cmd[-1].name.split(".")[0]
            self.assertEqual(f"extension={intl}" in cmd, name in ("intl", "both", "blocked"))
            self.assertEqual("zend_extension=opcache" in cmd, name in ("opcache", "both"))
            return b""

        argv = ["phpt.py", "--phpc", str(self.tool), "--local", "--php-src", str(self.root),
                "--json", "--opcache", "--intl", str(intl), *(f"{name}.phpt" for name in names)]
        with patch.object(sys, "argv", argv), patch.object(sys, "stdout", io.StringIO()) as output, \
                patch.object(phpt.fingerprint, "runtime", return_value=dict(php="php", version="8.4", modules={})), \
                patch.object(phpt, "checked", side_effect=check) as helpers, \
                patch.object(phpt, "invoke", return_value=(0, b"answer=42\n", b"")), \
                patch.object(phpt, "php_path", return_value=None) as wrappers:
            self.assertEqual(phpt.main(), 0)
        report = json.loads(output.getvalue())
        rows = {Path(r["test"]).stem: r for r in report["results"]}
        self.assertEqual(rows["blocked"]["status"], "UNSUPPORTED")
        self.assertEqual(rows["missing"]["reason"], "missing extensions [b'other']")
        self.assertEqual(sum(call.args[0] == "CLEAN" for call in helpers.call_args_list), 12)
        for module in (intl, opcache):
            key = module.stem
            self.assertEqual(report[key], str(module))
            self.assertEqual(report[key + "_sha256"], hashlib.sha256(module.read_bytes()).hexdigest())
            for name in ("both", key):
                self.assertIs(rows[name][key], True)
            for name in ("plain", "missing"):
                self.assertNotIn(key, rows[name])
        self.assertEqual(wrappers.call_count, 4)
        for call, name in zip(wrappers.call_args_list, ("both", "intl", "opcache", "plain")):
            flags = call.args[1]
            self.assertEqual(f"extension={intl}" in flags, name in ("intl", "both"))
            self.assertEqual("zend_extension=opcache" in flags, name in ("opcache", "both"))

    def test_opcache_file_protection_is_opt_in_and_exact(self):
        setting = b"opcache.file_update_protection=1"
        with self.assertRaises(phpt.Unsupported):
            phpt.ini_flags(setting)
        self.assertEqual(phpt.ini_flags(setting, opcache=True), ["-d", setting.decode()])
        for option in (setting + b"0", setting + b";", setting[:-1] + b"0", b"opcache.file_cache_only=0",
                       b"opcache.enable_cli=0", b"opcache.file_cache=/tmp", b"zend_extension=opcache"):
            with self.assertRaises(phpt.Unsupported):
                phpt.ini_flags(option, opcache=True)

    def test_inherited_descriptors_preserve_all_child_output(self):
        program = """import os
for fd in (1, 2):
    for data in (b'first', b'second'):
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, data)
"""
        self.assertEqual(phpt.invoke("rewind", [sys.executable, "-c", program], self.root, 10),
                         (0, b"firstsecond", b"firstsecond"))

    def test_opcache_wrapper_preserves_loader_and_application_options(self):
        echo = self.base / "echo-php"
        echo.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
        echo.chmod(0o700)
        setting = "opcache.file_update_protection="
        with patch.object(phpt, "php_executable", return_value=str(echo)):
            phpt.php_path(self.base, phpt.OPCACHE_FLAGS + ["-d", setting + "1"])
        for loader in ([], ["-d", "zend_extension=opcache", "-d", setting + "0"]):
            for flag in ("-r", "-f"):
                tail = [flag, "program", "--", "-r", "-f", "zend_extension=opcache", "a b", ""]
                args = subprocess.check_output([self.base / "bin/php", "-n", *loader, *tail],
                                               text=True).splitlines()
                self.assertEqual(args[-len(tail):], tail)
                flags = args[:-len(tail)]
                self.assertEqual(flags.count("zend_extension=opcache"), 1)
                self.assertIn("opcache.enable_cli=1", flags)
                last = [arg for arg in flags if arg.startswith(setting)][-1]
                self.assertEqual(last, setting + ("0" if loader and flag == "-r" else "1"))

    def test_zend_test_declaration_and_other_requirements(self):
        opts = SimpleNamespace(root=self.root, phpc=self.tool, files=False, local=True, timeout=3,
                               allow_unlimited_memory=False, allow_large_memory=False, runtime_includes=False,
                               zend_test=self.base / "zend_test.so")
        path = self.root / "example.phpt"
        path.write_text(CASE + "--EXTENSIONS--\nZend_Test\nother\n")
        extensions = {b"zend_test"}
        self.assertEqual(phpt.evaluate(path, opts, extensions)["reason"], "missing extensions [b'other']")
        path.write_text(CASE + "--INI--\nzend_test.quantity_value=42\n")
        self.assertEqual(phpt.evaluate(path, opts, extensions)["status"], "UNSUPPORTED")
        path.write_text(CASE + "--EXTENSIONS--\nZend_Test\n--SKIPIF--\n<?php echo 'skip'; ?>\n")
        with patch.object(phpt, "checked", return_value=b"skip") as helper:
            row = phpt.evaluate(path, opts, extensions)
        self.assertEqual(row["status"], "SKIP")
        self.assertTrue(row["zend_test"])
        self.assertIn(f"extension={opts.zend_test}", helper.call_args.args[1])

    def test_zend_test_ini_and_memory_opt_ins_are_separate(self):
        setting = b"zend_test.observer.enabled=1"
        with self.assertRaises(phpt.Unsupported):
            phpt.ini_flags(setting)
        self.assertEqual(phpt.ini_flags(setting, zend_test=True), ["-d", setting.decode()])
        for directive in (b"extension=bad.so", b"zend_extension=bad.so", b"zend_test.unknown=1",
                          b"zend_test.quantity_value=1;bad", b"memory_limit=-1", b"memory_limit=3G"):
            with self.assertRaises(phpt.Unsupported):
                phpt.ini_flags(directive, zend_test=True, allow_large=True)
        for limit in ("memory_limit=1G", "memory_limit=2G"):
            with self.assertRaises(phpt.Unsupported):
                phpt.ini_flags(limit.encode(), zend_test=True, allow_unlimited=True)
            self.assertEqual(phpt.ini_flags(limit.encode(), allow_large=True), ["-d", limit])

    def test_resource_heavy_is_serial_and_memory_is_independent(self):
        body = CASE.replace("--FILE--", """--SKIPIF--
<?php if (getenv('RUN_RESOURCE_HEAVY_TESTS') !== '1' || getenv('USE_ZEND_ALLOC') !== '1') die('skip'); ?>
--FILE--""")
        for args in (("--jobs", "2"), ("--embedded",)):
            self.assertEqual(self.cli("--resource-heavy", *args).returncode, 2)
        self.suite({"heavy.phpt": body}, 0, "--resource-heavy")
        value = b"memory_limit=2100M"
        for kwargs in ({"resource_heavy": True}, {"allow_large": True}):
            with self.assertRaises(phpt.Unsupported):
                phpt.ini_flags(value, **kwargs)
        self.assertEqual(phpt.ini_flags(value, allow_large=True, resource_heavy=True), ["-d", value.decode()])
        with self.assertRaises(phpt.Unsupported):
            phpt.ini_flags(b"memory_limit=2101M", allow_large=True, resource_heavy=True)

    def test_pack_probes_keep_module_without_observer_output(self):
        echo = self.base / "echo-php"
        echo.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
        echo.chmod(0o700)
        module = "extension=/trusted path/zend_test.so"
        observer = "zend_test.observer.enabled=1"
        with patch.object(phpt, "php_executable", return_value=str(echo)):
            phpt.php_path(self.base, ["-d", module, "-d", observer, "-d", "zend_test.observer.show_output=1"])
        for flag in ("-r", "-f"):
            args = subprocess.check_output([self.base / "bin/php", "-n", flag], text=True).splitlines()
            self.assertIn(module, args)
            self.assertIn(observer, args)
            self.assertIn("zend_test.observer.show_output=" + ("0" if flag == "-r" else "1"), args)

    def test_cleanup_must_succeed_in_every_mode(self):
        log = self.base / "clean.log"
        case = CASE + f"--CLEAN--\n<?php file_put_contents('{log}', 'x', FILE_APPEND); ?>\n"
        self.suite({"cleanup.phpt": case}, 0)
        self.assertEqual(log.read_text(), "xxx")
        _, rows = self.suite({"error.phpt": CASE + "--CLEAN--\n<?php exit(9); ?>\n"})
        self.assertIn("CLEAN exit 9", rows["error.phpt"]["reason"])

    def test_clean_error_does_not_hide_a_timeout(self):
        case = CASE.replace("echo", "sleep(20); echo") + "--CLEAN--\n<?php exit(8); ?>\n"
        _, rows = self.suite({"both.phpt": case}, 1, "--timeout", "1")
        self.assertIn("stock timed out", rows["both.phpt"]["reason"])
        self.assertIn("CLEAN exit 8", rows["both.phpt"]["reason"])

    def test_clean_error_does_not_hide_a_differential(self):
        # The fake run changes a digit. Fail cleanup only after stock has finished.
        mark = self.base / "cleaned"
        case = CASE + f"--CLEAN--\n<?php if (file_exists('{mark}')) exit(3); touch('{mark}'); ?>\n"
        _, rows = self.suite({"digits.phpt": case})
        self.assertIn("run stdout byte", rows["digits.phpt"]["reason"])
        self.assertIn("CLEAN exit 3", rows["digits.phpt"]["reason"])

    def test_inc_files_stay_in_the_test_directory(self):
        (self.root / "sub").mkdir()
        (self.root / "sub/a.inc").write_text("<?php include __DIR__ . '/b.inc';")
        (self.root / "sub/b.inc").write_text("<?php require_once __DIR__ . '/a.inc'; include 'c.inc';")
        (self.root / "sub/c.inc").write_text("<?php echo 2;")
        (self.root / "plain.inc").write_text("<?php echo 1;")
        (self.root / "other.inc").write_text("not selected")
        files, modules = phpt.fixtures(self.root / "x.phpt",
            b"<?php require 'plain.inc'; include_once __DIR__ . '/sub/a.inc';")
        self.assertEqual(set(map(str, files)), {"plain.inc", "sub/a.inc", "sub/b.inc", "sub/c.inc"})
        self.assertEqual(modules, ["sub/a.inc", "sub/b.inc"])
        outside = self.base / "outside.inc"
        outside.write_text("outside")
        (self.root / "link.inc").symlink_to(outside)
        for name in ("../outside.inc", "link.inc"):
            with self.assertRaises(phpt.Unsupported):
                phpt.fixtures(self.root / "x.phpt", f"<?php include '{name}';".encode())
        (self.root / "x").symlink_to(self.base, target_is_directory=True)
        with self.assertRaisesRegex(phpt.Unsupported, "symlinked include directory"):
            phpt.fixtures(self.root / "x.phpt", b"<?php set_include_path(__DIR__.'/x');")

    def test_expectf_literal_bytes_and_token_boundaries(self):
        for pattern, actual, wrong in [
            (b"%%", b"%%", b"%"),
            (b"%%e", b"%" + os.fsencode(os.sep), b"%e"),
            (b"%%d", b"%42", b"%d"),
            (b"%%%d", b"%%42", b"%42"),
            (b"%%r[A-Z]+%r%%", b"%AB%%", b"%AB%"),
            (b"a/\x01%d", b"a/\x0142", b"a/\x0242"),
            (b"%r\x01+%%\\/%d%r", b"\x01\x01%%/42", b"\x01%/42"),
        ]:
            with self.subTest(pattern=pattern):
                sections = phpt.parse(CASE.encode().replace(b"answer=%d", pattern))
                phpt.check_expectation(sections, actual, self.root, 3)
                with self.assertRaises(phpt.ExpectationMismatch):
                    phpt.check_expectation(sections, wrong, self.root, 3)

    def test_expectf_unknown_percent_sequences_are_literal(self):
        # PHP 8.4.29 run-tests.php leaves sequences outside its placeholder table as text.
        for pattern, actual, wrong in [
            (b"%%q", b"%%q", b"%%x"),
            (b'"%n$" index in %s:%d', b'"%n$" index in a.php:3', b'"1$" index in a.php:3'),
            (b"%E6 -> %C3", b"%E6 -> %C3", b"\xe6 -> \xc3"),
            (b"%E6 -> %C3%A6", b"%E6 -> %C3 anything 6", b"%E6 -> %C4%A6"),
            (b'"%b" %X %12', b'"%b" %X %12', b'"b" %X %12'),
            (b"%Q%r[0-9]+%r", b"%Q42", b"Q42"),
        ]:
            with self.subTest(pattern=pattern):
                sections = phpt.parse(CASE.encode().replace(b"answer=%d", pattern))
                phpt.check_expectation(sections, actual, self.root, 3)
                with self.assertRaises(phpt.ExpectationMismatch):
                    phpt.check_expectation(sections, wrong, self.root, 3)

    def test_expectf_float_matches_php_8_4_29(self):
        fmt = {"EXPECTF": b"%f"}
        for good in (b"1", b"-1.5", b".5", b"+2.25e-3", b"7E10"):
            with self.subTest(good=good):
                phpt.check_expectation(fmt, good, self.root, 3)
        for bad in (b"1.", b"1.e5", b".", b"-", b"1.5e"):
            with self.subTest(bad=bad), self.assertRaises(phpt.ExpectationMismatch):
                phpt.check_expectation(fmt, bad, self.root, 3)

    def test_expectf_raw_regions_and_nul(self):
        fmt = {"EXPECTF": rb"literal. %r[A-Z]{2}%r%0%d"}
        phpt.check_expectation(fmt, b"literal. AB\x004", self.root, 3)
        for bad in (b"literal! AB\x004", b"literal. A\x004", b"literal. AB4"):
            with self.assertRaises(phpt.Failure):
                phpt.check_expectation(fmt, bad, self.root, 3)

    def test_explicit_language_selection_and_paths(self):
        (self.root / "tests/lang").mkdir(parents=True)
        for folder in ("Zend/tests", "tests/lang"):
            (self.root / folder / "path.phpt").write_text(
                CASE.replace('echo "answer=42\\n"', 'echo __DIR__')
                    .replace("answer=%d", "%s/" + folder))
        (self.root / "unrelated.phpt").write_text("bad")
        proc = self.cli("--language", "--local")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(json.loads(proc.stdout)["summary"]["PASS"], 2)
        self.assertEqual(self.cli("--language", "unrelated.phpt").returncode, 2)
        self.assertEqual(self.cli("--local", "--files", "unrelated.phpt").returncode, 2)

    def test_file_backed_bundle_is_moved_and_sources_removed(self):
        (self.root / "input.txt").write_text("42")
        case = CASE.replace('echo "answer=42\\n"', '''echo "answer=", file_get_contents(__DIR__ . '/input.txt'), "\\n"''')
        self.suite({"asset.phpt": case}, 0, "--files")
        self.assertEqual((self.base / "phpc.log").read_text(), "run\npack\nexec\n")

    def test_runtime_includes_require_physical_files_and_travel_as_assets(self):
        (self.root / "input.inc").write_text('<?php echo "answer=42\\n";')
        case = CASE.replace('echo "answer=42\\n"', "require __DIR__ . '/input.inc'")
        (self.root / "asset.phpt").write_text(case)
        proc = self.cli("--files", "--runtime-includes", "asset.phpt")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertTrue(json.loads(proc.stdout)["runtime_includes"])
        self.assertEqual(self.cli("--runtime-includes", "asset.phpt").returncode, 2)

    def test_external_source_is_hashed_and_confined(self):
        case = "--TEST--\nexternal\n--FILE_EXTERNAL--\nexternal.inc\n--EXPECT--\n42\n"
        source = self.root / "external.inc"
        source.write_bytes(b"<?php echo 42;")
        _, rows = self.suite({"external.phpt": case}, 0)
        self.assertEqual(rows["external.phpt"]["source_sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
        (self.root / "symlink.inc").symlink_to(source)
        for name in ("../external.inc", "/tmp/file.php", "symlink.inc", "missing.inc"):
            with self.assertRaises(phpt.Unsupported):
                phpt.parse(case.replace("external.inc", name).encode(), self.root / "external.phpt")

    def test_env_is_scoped_and_loader_configuration_is_rejected(self):
        case = CASE.replace('echo "answer=42\\n"', '''echo "answer=", getenv("PHPT_NUMBER"), "\\n"''')
        self.suite({f"{n}.phpt": case.replace("%d", str(n)) + f"--ENV--\nPHPT_NUMBER={n}\n"
                    for n in (41, 42)}, 0, "--jobs", "2")
        for key in ("PATH", "DYLD_INSERT_LIBRARIES", "PHPRC", "PHP_INI_SCAN_DIR"):
            with self.assertRaises(phpt.Unsupported):
                phpt.case_environment((key + "=oops").encode())

    def test_ini_forms_and_explicit_memory_override(self):
        self.assertEqual(phpt.ini_flags(b'# comment\nvariables_order="egpcs"\nerror_log='),
                         ["-d", "variables_order=egpcs", "-d", "error_log="])
        self.assertEqual(phpt.ini_flags(b"memory_limit=-1", allow_unlimited=True),
                         ["-d", "memory_limit=-1"])
        for directive in (b"opcache.enable_cli=0", b"open_basedir=/", b"auto_prepend_file=../x.inc",
                          b"opcache.file_cache=/tmp", b"disable_functions=x;echo"):
            with self.assertRaises(phpt.Unsupported):
                phpt.ini_flags(directive, self.root)

    def test_prepend_staging_uses_the_validated_ini_value(self):
        source = self.root / "init.inc"
        source.write_bytes(b'<?php echo "started ";')
        case = CASE.replace("answer=%d", "started answer=%d") + (
            '--INI--\n  auto_prepend_file = "{PWD}/init.inc"\n')
        _, rows = self.suite({"quoted.phpt": case}, 0, "--local")
        self.assertEqual(rows["quoted.phpt"]["fixtures"],
                         {"init.inc": hashlib.sha256(source.read_bytes()).hexdigest()})
        source.unlink()
        source.symlink_to(self.root / "quoted.phpt")
        _, rows = self.suite({"quoted.phpt": case})
        self.assertEqual(rows["quoted.phpt"]["status"], "UNSUPPORTED")

    def test_stderr_oracle_and_term_signal_transcript(self):
        case = CASE.replace('echo "answer=42\\n"', 'fwrite(STDERR, "answer=42\\n")')
        case = case.replace("exit(17)", "exit(137)") + "\nTermsig=9\n"
        self.suite({"signal.phpt": case}, 0)
        _, rows = self.suite({"wrong.phpt": case.replace("Termsig=9", "Termsig=8")})
        self.assertIn("stock EXPECTF mismatch", rows["wrong.phpt"]["reason"])

    def test_literal_percent_and_unknown_format(self):
        case = CASE.replace("answer=", "50% = ")
        self.suite({"literal.phpt": case}, 0)
        sections = phpt.parse(CASE.replace("%d", "%Q").encode())
        phpt.check_expectation(sections, b"answer=%Q", self.root, 3)
        with self.assertRaises(phpt.ExpectationMismatch):
            phpt.check_expectation(sections, b"answer=42", self.root, 3)

    def test_transcript_digests_cover_complete_streams_and_failed_modes(self):
        path = CASE.replace("exit(17)", 'echo __FILE__, "\\n"; exit(17)').replace("answer=%d", "answer=%d\n%s")
        cases = {"path.phpt": path, "status.phpt": CASE, "broken.phpt": CASE, "timeout.phpt": CASE}
        _, plain = self.suite(cases, 1, "--timeout", "3")
        self.assertFalse(any("transcripts" in row for row in plain.values()))
        runs = []
        for _ in range(2):
            proc = self.cli("--transcript-digests", "--timeout", "3", *cases)
            report = json.loads(proc.stdout)
            self.assertIs(report["transcript_digests"], True)
            runs.append(validate(report))
        first, second = runs
        # Each run stages under a new random directory. Only that root is replaced.
        self.assertEqual({n: r["transcripts"] for n, r in first.items()},
                         {n: r["transcripts"] for n, r in second.items()})
        self.assertEqual(first["path.phpt"]["vm"], "FAIL")
        self.assertEqual(set(first["path.phpt"]["transcripts"]), {"stock", "run", "vm"})
        self.assertEqual(set(first["broken.phpt"]["transcripts"]), {"stock", "run"})
        self.assertEqual(set(first["timeout.phpt"]["transcripts"]), {"stock", "vm"})
        status = first["status.phpt"]
        self.assertEqual(status["transcripts"]["vm"], phpt.transcript_digest(
            (0, b"answer=42\n", b""), "/unrelated", status["sha256"], "vm"))
        self.assertNotEqual(status["transcripts"]["vm"], status["transcripts"]["stock"])

    def test_transcript_digest_framing_and_exact_root(self):
        def digest(outcome, base="/tmp/phpt-x", stage="vm"):
            return phpt.transcript_digest(outcome, base, "a" * 64, stage)

        same = digest((0, b"/tmp/phpt-x/f.php\n", b""))
        self.assertEqual(same, digest((0, b"/var/phpt-y/f.php\n", b""), "/var/phpt-y"))
        for other in [digest((0, b"/tmp/phpt-x/f.php", b"")), digest((0, b"/tmp/phpt-xy/f.php\n", b"")),
                      digest((0, b"/tmp/phpt-x/f.php\n", b""), stage="embedded"),
                      digest((255, b"/tmp/phpt-x/f.php\n", b"")),
                      digest((0, b"/tmp/phpt-x/f.php", b"\n")),
                      digest((0, b"/tmp/phpt-x/f.php\n", b""), "/tmp/phpt-y")]:
            self.assertNotEqual(same, other)
        self.assertNotEqual(phpt.transcript_digest((0, b"", b""), "/r", "b" * 64, "vm"),
                            digest((0, b"", b""), "/r"))

    def test_only_exact_vm_roots_are_mapped(self):
        def check(want, got, vm=True):
            phpt.compare((0, want, b""), (0, got, b""), Path("/work"), vm)

        check(b"/work\n/work/f.php:4", b"/__phpc__\n/__phpc__/f.php:4")
        with self.assertRaises(phpt.Failure):
            check(b"/work/f.php", b"/__phpc__/f.php", False)
        for want, got in [(b"/work/f.php", b"/other/f.php"),
                          (b"/work/x", b"/__phpc__/y"),
                          (b"/work:2", b"/__phpc__:3"),
                          (b"/work2", b"/__phpc__2"),
                          (b"/other/work", b"/other/__phpc__")]:
            with self.assertRaises(phpt.Failure):
                check(want, got)


class RefusalDiagnosticTests(unittest.TestCase):
    """The refused pack and link comparison itself. These controls need no PHP."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        (self.base / "work").mkdir()
        (self.base / "work" / "entry.php").write_text("<?php")
        self.binary = self.base / "application"
        self.bundle = self.base / "test.vm"
        self.stock = (255, b"\nFatal error: " + b"x" * 400 + b"\n", b"")

    def diagnostic(self, linked, before=None, output=None):
        before = phpt.tree(self.base) if before is None else before
        return phpt.refusal_diagnostic(linked, self.stock, output or self.binary, before, self.base)

    def test_complete_streams_decide(self):
        self.assertEqual(self.diagnostic(self.stock), "MATCH")
        code, out, err = self.stock
        late = (code, out[:-2] + b"y\n", err)
        self.assertEqual(late[1][:300], out[:300])
        for label, linked in {
            "after the preview": late,
            "trailing byte": (code, out + b"\n", err),
            "stderr": (code, out, b"\n"),
            "streams swapped": (code, err, out),
        }.items():
            with self.subTest(label):
                self.assertEqual(self.diagnostic(linked), "DIFFER")

    def test_only_a_clean_refusal_is_compared(self):
        code, out, err = self.stock
        self.assertIsNone(self.diagnostic((1, out, err)))
        self.assertIsNone(self.diagnostic((0, out, err)))
        self.assertIsNone(self.diagnostic((255, b"", b"")))
        before = phpt.tree(self.base)
        for name in ("application", "application.partial", "work/leftover", "work/nested/deep"):
            target = self.base / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"")
            with self.subTest(name):
                self.assertIsNone(self.diagnostic(self.stock, before))
            target.unlink()
            if target.parent.name == "nested":
                target.parent.rmdir()
        # A dangling link is still output.
        self.binary.symlink_to(self.base / "absent")
        self.assertIsNone(self.diagnostic(self.stock, before))
        self.binary.unlink()
        self.assertEqual(self.diagnostic(self.stock, before), "MATCH")

    def test_pack_leftovers_block_a_match(self):
        before = phpt.tree(self.base)
        self.assertEqual(self.diagnostic(self.stock, before, self.bundle), "MATCH")
        for name in ("test.vm", "test.vm.partial", "work/leftover", "stray"):
            target = self.base / name
            target.write_bytes(b"")
            with self.subTest(name):
                self.assertIsNone(self.diagnostic(self.stock, before, self.bundle))
            target.unlink()
        # A removed name is a change too.
        (self.base / "work" / "entry.php").unlink()
        self.assertIsNone(self.diagnostic(self.stock, before, self.bundle))

    def test_unreadable_tree_fails_closed(self):
        def walk(top, onerror=None, **kwargs):
            yield str(top), ["work"], []
            onerror(PermissionError(13, "denied", str(top) + "/work"))

        before = phpt.tree(self.base)
        with patch.object(phpt.os, "walk", side_effect=walk):
            with self.assertRaises(PermissionError):
                phpt.tree(self.base)
            self.assertIsNone(phpt.snapshot(self.base))
            self.assertIsNone(self.diagnostic(self.stock, before, self.bundle))
        self.assertIsNone(phpt.refusal_diagnostic(self.stock, self.stock, self.bundle, None, self.base))
        if os.geteuid() != 0:
            locked = self.base / "work" / "locked"
            locked.mkdir()
            locked.chmod(0)
            self.addCleanup(locked.chmod, 0o700)
            self.assertIsNone(phpt.snapshot(self.base))


if __name__ == "__main__":
    unittest.main()
