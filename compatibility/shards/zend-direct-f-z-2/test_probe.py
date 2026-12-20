"""Offline controls for the Linux source-read probe. Nothing here runs PHP, phpc or Docker."""
import copy
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import probe
from probe import INPUTS, MODES, PINS, STAGES, check_public, exits, identity, relevant, sanitize, summarize
from test_transcripts import SYNTHETIC, digests, report, row, transcripts
from transcripts import manifest

REVISION = "a" * 40


def linux(rows, **fields):
    data = report(rows, compiler_revision=REVISION, jobs=2, timeout=45, **fields)
    runtime = dict(data["runtime"], os="Linux", machine="aarch64")
    data["runtime"] = runtime
    data["sdk"] = dict(data["sdk"], version=probe.SDK, runtime=runtime)
    return data


def summary(data, pins=SYNTHETIC):
    cases = {name: manifest()[name] for name in PINS}
    public = dict(schema=1, kind="source-read-probe", revision=REVISION, status="error",
                  scope=["compatibility/shards/zend-direct-f-z-2/probe.py"],
                  manifest_sha256=hashlib.sha256(probe.MANIFEST.read_bytes()).hexdigest(),
                  php_release=dict(tag="php-8.4.29", commit=probe.evidence.RELEASES["8.4.29"][0]),
                  identity=identity(data, REVISION), credit="none", cases=[], counts={})
    summarize(public, sanitize(data, REVISION, cases, pins))
    public["seconds"] = 1.5
    return check_public(public, pins)


def rows():
    result = [row(name) for name in PINS]
    for item in result:
        if item["test"] in ("Zend/tests/017.phpt", "Zend/tests/get_resource_id.phpt"):
            item["reason"] = ("vm exit 255 (stock 0), stdout byte 0, stock b'', got b'' | "
                              "embedded exit 255 (stock 0), stdout byte 0, stock b'', got b''")
            # The driver checks the expectation only when the exit matches stock.
            del item["expectations"]
    return result


class Scope(unittest.TestCase):
    def test_only_probe_inputs_trigger_it(self):
        inside = ["compatibility/shards/zend-direct-f-z-2/probe.py",
                  "compatibility/shards/zend-direct-f-z-2/transcripts.py",
                  "compatibility/shards/zend-direct-f-z-2/php-8.4.29.sha256", *sorted(INPUTS)]
        outside = ["compatibility/shards/zend-direct-f-z-2/README.md", "compatibility/shards/other/probe.py",
                   "src/vm.c", "src/parser/tables.rs", "tests/vm.rs", "compatibility/ci/reviewed.py",
                   ".github/workflows/compatibility.yml", "docs.md"]
        self.assertEqual(relevant(inside + outside), sorted(inside))
        self.assertEqual(relevant(outside), [])

    def test_driver_receives_the_flag_after_the_targeted_profile(self):
        output = json.dumps(dict(summary=dict(FAIL=1, PASS=0)))
        with patch.object(probe.targeted.subprocess, "run") as run, \
                patch.object(probe.targeted.evidence, "decode", return_value=dict(summary=dict(FAIL=1, PASS=0))):
            run.return_value.returncode = 1
            run.return_value.stdout = output.encode()
            probe.targeted.run("probe", ["Zend/tests/008.phpt"], Path("/cases"), REVISION, "image",
                               extra=("--transcript-digests",))
            command = run.call_args[0][0]
            self.assertEqual(command[-6:], ["--json", "--baseline", "sdk", "--embedded",
                                            "--transcript-digests", "Zend/tests/008.phpt"])
            self.assertIn("--network", command)
            # The targeted sample itself is unchanged.
            probe.targeted.run("run-vm", ["Zend/tests/008.phpt"], Path("/cases"), REVISION, "image")
            self.assertEqual(run.call_args[0][0][-2:], ["--json", "Zend/tests/008.phpt"])


class Summary(unittest.TestCase):
    def test_reviewed_failures_stay_failures_without_free_text(self):
        data = summary(linux(rows()))
        self.assertEqual(data["status"], "complete")
        counts = data["counts"]
        self.assertEqual((counts["cases"], counts["complete"], counts["strict_pass"], counts["credited"]),
                         (20, 20, 0, 0))
        self.assertEqual(counts["status"], dict(PASS=0, FAIL=20, SKIP=0, UNSUPPORTED=0))
        self.assertEqual(counts["modes"]["run"], dict(PASS=20, FAIL=0))
        self.assertEqual(counts["modes"]["embedded"], dict(PASS=0, FAIL=20))
        self.assertEqual(counts["macos_pin"], {s: 20 for s in STAGES})
        cases = {c["test"]: c for c in data["cases"]}
        self.assertEqual(cases["Zend/tests/017.phpt"]["exits"], dict(stock=0, run=0, vm=255, embedded=255))
        self.assertEqual(cases["Zend/tests/008.phpt"]["exits"], dict(stock=0, run=0, vm=0, embedded=0))
        raw = json.dumps(data)
        for leak in ("reason", "stdout", "stock b", "/__phpc__", "/private", "/sdk/", "/bin/phpc", "/src",
                     "expectations", "accepted", "reviewed_failure"):
            self.assertNotIn(leak, raw)

    def test_macos_pins_are_compared_not_required(self):
        data = summary(linux(rows()), PINS)
        self.assertEqual(data["status"], "complete")
        self.assertEqual(data["counts"]["macos_pin"], {s: 0 for s in STAGES})
        self.assertEqual(data["counts"]["status"]["FAIL"], 20)

    def test_missing_mode_evidence_is_incomplete(self):
        items = rows()
        name = "Zend/tests/offset_null.phpt"
        target = next(r for r in items if r["test"] == name)
        del target["transcripts"]["embedded"]
        target["expectations"] = dict(vm="DIFFER")
        target["reason"] = "vm stdout byte 0, stock b'', got b'' | embedded timed out after 45s"
        data = summary(linux(items))
        self.assertEqual(data["status"], "incomplete")
        case = next(c for c in data["cases"] if c["test"] == name)
        self.assertEqual((case["complete"], case["transcripts"]["embedded"], case["exits"]["embedded"],
                          case["macos_pin"]["embedded"]), (False, None, None, None))
        self.assertEqual(data["counts"]["complete"], 19)

    def test_genuine_pass_is_counted_without_credit(self):
        items = rows()
        name = "Zend/tests/offset_bool.phpt"
        target = next(r for r in items if r["test"] == name)
        del target["expectations"], target["reason"]
        target.update(status="PASS", verdict="PASS", vm="PASS", embedded="PASS",
                      transcripts=digests(name, dict(transcripts(name), vm=(0, b"ok", b""),
                                                     embedded=(0, b"ok", b""))))
        data = summary(linux(items))
        self.assertEqual((data["counts"]["strict_pass"], data["counts"]["credited"]), (1, 0))
        self.assertEqual(data["counts"]["macos_pin"]["vm"], 19)

    def test_exit_forms(self):
        name = "Zend/tests/019.phpt"
        base = row(name)
        self.assertEqual(exits(base)["vm"], 0)
        for reason, code in (("vm exit 3 (stock 0), stderr byte 0, x", 3), ("vm exit 255 (stock 0)", 255),
                             ("vm CLEAN output b''", None), ("vm exit 3x", None),
                             ("embedded exit 9 (stock 0)", None)):
            with self.subTest(reason=reason):
                self.assertEqual(exits(dict(base, reason=reason + " | run x"))["vm"], code)
        with self.assertRaisesRegex(ValueError, "inconsistent stock exit"):
            exits(dict(base, reason="vm exit 3 (stock 1)"))

    def test_report_profile_and_coverage(self):
        cases = {name: manifest()[name] for name in PINS}
        good = linux(rows())

        def rejects(data, message, revision=REVISION, covered=cases):
            with self.assertRaisesRegex(ValueError, message):
                identity(data, revision)
                sanitize(data, revision, covered, SYNTHETIC)

        darwin = copy.deepcopy(good)
        darwin["runtime"]["os"] = "Darwin"
        darwin["sdk"]["runtime"] = darwin["runtime"]
        rejects(darwin, "wrong SDK or platform")
        rejects(dict(good, sdk=dict(good["sdk"], version="phpc-8.4.29-darwin-aarch64-v2")), "wrong SDK")
        rejects(good, "unexpected driver profile", revision="b" * 40)
        for field, value in (("local", True), ("jobs", 1), ("timeout", 30), ("auto_extensions", True)):
            with self.subTest(field=field):
                rejects(dict(good, **{field: value}), "unexpected driver profile")
        plain = linux([{k: v for k, v in r.items() if k != "transcripts"} for r in rows()])
        del plain["transcript_digests"]
        rejects(plain, "unexpected driver profile")
        missing = linux(rows()[1:])
        rejects(missing, "exactly the pinned paths")
        changed = rows()
        changed[0]["sha256"] = "0" * 64
        rejects(linux(changed), "test hash differs|exactly")


class Public(unittest.TestCase):
    def rejects(self, data, message="invalid|inconsistent|differ|missing|credit"):
        with self.assertRaisesRegex(ValueError, message):
            check_public(data, SYNTHETIC)

    def mutate(self, good, edit):
        data = copy.deepcopy(good)
        edit(data)
        return data

    def test_derived_fields_are_recomputed_from_stage_evidence(self):
        good = summary(linux(rows()))
        check_public(copy.deepcopy(good), SYNTHETIC)
        other = "f" * 64
        name = good["cases"][0]["test"]
        edits = {
            # A digest that no longer equals the pin while macos_pin still says it does.
            "digest swapped": lambda d: d["cases"][0]["transcripts"].update(vm=other),
            "pin claimed false": lambda d: d["cases"][0]["macos_pin"].update(stock=False),
            "pin claimed for missing digest": lambda d: d["cases"][0]["transcripts"].update(embedded=None),
            "missing exit kept complete": lambda d: d["cases"][0]["exits"].update(vm=None),
            "missing digest kept complete": lambda d: (d["cases"][0]["transcripts"].update(vm=None),
                                                       d["cases"][0]["macos_pin"].update(vm=None)),
            "missing mode kept complete": lambda d: d["cases"][0]["modes"].update(vm=None),
            "complete denied": lambda d: d["cases"][0].update(complete=False),
            "pass with failed mode": lambda d: d["cases"][0].update(status="PASS"),
            "fail without failed mode": lambda d: d["cases"][0]["modes"].update(vm="PASS", embedded="PASS")
            or d["cases"][0].update(status="SKIP"),
            "duplicate case": lambda d: d["cases"].__setitem__(1, copy.deepcopy(d["cases"][0])),
            "extra case": lambda d: d["cases"].append(dict(d["cases"][0], test="Zend/tests/unpinned.phpt")),
            "no cases": lambda d: (d["cases"].clear(), d.update(counts=dict(cases=0))),
            "error with cases": lambda d: d.update(status="error"),
        }
        for label, edit in edits.items():
            with self.subTest(label, case=name):
                self.rejects(self.mutate(good, edit))

    def test_unknown_exit_makes_the_run_incomplete(self):
        items = rows()
        name = "Zend/tests/017.phpt"
        target = next(r for r in items if r["test"] == name)
        target["reason"] = "vm CLEAN output b'x' | embedded exit 255 (stock 0), stdout byte 0"
        data = summary(linux(items))
        case = next(c for c in data["cases"] if c["test"] == name)
        self.assertEqual((case["exits"]["vm"], case["transcripts"]["vm"] is not None, case["complete"]),
                         (None, True, False))
        self.assertEqual((data["status"], data["counts"]["complete"]), ("incomplete", 19))
        # A forged completeness claim is rejected.
        forged = self.mutate(data, lambda d: next(c for c in d["cases"] if c["test"] == name)
                             .update(complete=True))
        self.rejects(forged, "inconsistent completeness")

    def test_schema_is_closed(self):
        good = summary(linux(rows()))
        case = good["cases"][0]
        edits = [
            lambda d: d.update(note="free text"),
            lambda d: d["cases"][0].update(reason="vm stdout byte 0"),
            lambda d: d["cases"][0].update(verdict="fail: /tmp/x"),
            lambda d: d["cases"][0]["transcripts"].update(vm="/__phpc__/x"),
            lambda d: d["cases"][0]["exits"].update(vm=300),
            lambda d: d["cases"][0]["exits"].update(vm=True),
            lambda d: d["cases"][0]["modes"].update(vm="SKIP"),
            lambda d: d["cases"][0].update(sha256="0" * 64),
            lambda d: d["cases"][0]["macos_pin"].update(vm=None),
            lambda d: d["counts"].update(credited=1),
            lambda d: d["counts"]["status"].update(FAIL=19),
            lambda d: d.update(status="ok"),
            lambda d: d.update(credit="strict"),
            lambda d: d.update(scope=["/home/runner/work/x"]),
            lambda d: d["identity"]["runtime"].update(path="/usr/bin/php"),
            lambda d: d["identity"]["sdk"].update(version="phpc-test-v2"),
            lambda d: d["identity"].update(compiler_revision="b" * 40),
            lambda d: d.update(revision="main"),
            lambda d: d["cases"].pop(),
            lambda d: d["cases"].reverse(),
        ]
        for index, edit in enumerate(edits):
            data = copy.deepcopy(good)
            edit(data)
            with self.subTest(index=index):
                self.rejects(data)
        self.assertEqual(case["status"], "FAIL")

    def test_error_carries_only_a_fixed_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "probe.json"
            argv = ["probe.py", "run", str(Path(tmp) / "missing-php-src"), REVISION, str(output)]
            paths = ["compatibility/shards/zend-direct-f-z-2/probe.py"]
            with patch.object(sys, "argv", argv), patch.object(sys, "stderr", io.StringIO()) as log, \
                    patch.object(sys, "stdout", io.StringIO()), \
                    patch.object(probe.targeted, "changes", return_value=("b" * 40, "c" * 40, paths)):
                self.assertEqual(probe.main(), 1)
            data = check_public(json.loads(output.read_text()))
            self.assertEqual((data["status"], data["reason"], data["cases"], data["identity"]),
                             ("error", "setup", [], None))
            self.assertNotIn("missing-php-src", output.read_text())
            self.assertNotIn("missing-php-src", log.getvalue())
            self.assertEqual(log.getvalue(), "source-read probe error: setup or release verification failed\n")
            bad = dict(data, reason="No such file: /tmp/x")
            self.rejects(bad, "invalid error reason")


class Logs(unittest.TestCase):
    SECRET = "/home/runner/work/secret/Zend/tests/017.php: stdout b'resource(5)'"

    def run_main(self, **patches):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "probe.json"
            argv = ["probe.py", "run", tmp, REVISION, str(output)]
            paths = ["compatibility/shards/zend-direct-f-z-2/probe.py"]
            with patch.object(sys, "argv", argv), patch.object(sys, "stderr", io.StringIO()) as err, \
                    patch.object(sys, "stdout", io.StringIO()) as out, \
                    patch.object(probe.targeted, "changes", return_value=("b" * 40, "c" * 40, paths)), \
                    patch.object(probe, "stage", return_value={n: manifest()[n] for n in PINS}), \
                    patch.object(probe.targeted, "run", **patches) as run:
                code = probe.main()
            return code, json.loads(output.read_text()), err.getvalue() + out.getvalue(), run

    def test_raw_errors_never_reach_the_log_or_artifact(self):
        for error in (ValueError(self.SECRET), OSError(self.SECRET), RuntimeError(self.SECRET),
                      KeyError(self.SECRET)):
            with self.subTest(error=type(error).__name__):
                code, data, log, _ = self.run_main(side_effect=error)
                self.assertEqual((code, data["status"], data["reason"]), (1, "error", "driver"))
                for text in (log, json.dumps(data)):
                    self.assertNotIn("secret", text)
                    self.assertNotIn("resource(5)", text)
                self.assertIn("source-read probe error: driver failed", log)

    def test_driver_stderr_stays_private_and_targeted_keeps_its_log(self):
        code, data, log, run = self.run_main(return_value=linux(rows()))
        self.assertEqual((code, data["status"]), (0, "complete"))
        self.assertIs(run.call_args.kwargs["stderr"], subprocess.DEVNULL)
        self.assertEqual(run.call_args.kwargs["extra"], ("--transcript-digests",))
        self.assertNotIn("/sdk/", log)
        with patch.object(probe.targeted.subprocess, "run") as driver, \
                patch.object(probe.targeted.evidence, "decode", return_value=dict(summary=dict(FAIL=1, PASS=0))):
            driver.return_value.returncode = 1
            probe.targeted.run("run-vm", ["Zend/tests/008.phpt"], Path("/cases"), REVISION, "image")
            self.assertIsNone(driver.call_args.kwargs["stderr"])


class Staging(unittest.TestCase):
    def test_stage_copies_only_verified_pins(self):
        sources = manifest()
        names = sorted(PINS)[:2]
        pins = {name: PINS[name] for name in names}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            src, dest = root / "php-src", root / "cases"
            dest.mkdir()
            release = dict(sources)
            for name in names:
                (src / name).parent.mkdir(parents=True, exist_ok=True)
                (src / name).write_bytes(b"x")
                release[name] = sources[name] = hashlib.sha256(b"x").hexdigest()
            with patch.object(probe, "manifest", return_value=sources), \
                    patch.object(probe.evidence, "inventory", return_value=release) as inventory:
                self.assertEqual(probe.stage(src, dest, pins), {n: sources[n] for n in names})
                inventory.assert_called_once_with(src, "8.4.29")
                self.assertEqual(sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*.phpt")), names)
                (src / names[0]).write_bytes(b"y")
                with self.assertRaisesRegex(ValueError, "changed PHPT"):
                    probe.stage(src, root / "again", pins)
                (src / names[0]).unlink()
                (src / names[0]).symlink_to(src / names[1])
                with self.assertRaisesRegex(ValueError, "unsafe path"):
                    probe.stage(src, root / "again", pins)
                (src / names[0]).unlink()
                (src / names[0]).write_bytes(b"x")
                release[names[1]] = "0" * 64
                with self.assertRaisesRegex(ValueError, "release pin differs"):
                    probe.stage(src, root / "again", pins)


if __name__ == "__main__":
    unittest.main()
