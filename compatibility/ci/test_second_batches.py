"""Offline controls for the second-batch Linux probe. Synthetic reports, no PHP, Docker or Git.

Registering all twelve batches retired the probe. The run controls remove
the batches from the registry in memory, as it stood before registration,
so the historical probe and its frozen artifacts stay checked.
"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import hashlib
import inspect
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import second_batches as probe
from second_batches import evidence, reviewed
import scopes
from test_census import report as census_report, REVISION
import test_exceptions
import test_reviewed

phpt = probe.candidates.phpt
XFAIL = "ext/spl/tests/gh10519.phpt"
SECRET = "/host-secret"
PACK = f"vm pack exit 255, stdout b'\\nFatal error: in {SECRET}/case.php', stderr b''"
TRACES = probe.TRACES
TRACE = TRACES[0]


def unregistered():
    """The registry before the second batches were registered."""
    return patch.dict(evidence.SELECTIONS, {name: policy for name, policy in evidence.SELECTIONS.items()
                                            if name not in probe.BATCHES}, clear=True)


def staging(seed):
    """A staging directory shaped like the driver's: /tmp/phpt- and eight random characters."""
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789_"
    digest = hashlib.sha256(str(seed).encode()).digest()
    return "/tmp/phpt-" + "".join(alphabet[b % len(alphabet)] for b in digest[:8])


def staged(test, base):
    return f"{base}/work/{Path(test).with_suffix('.php')}"


def trace_output(test, base, stage, argument=None, location=None):
    """A Zend uncaught-error transcript whose stack frame cuts the file argument to 15 bytes, as PHP does."""
    entry = staged(test, base) if stage in ("stock", "run") else f"/__phpc__/{Path(test).with_suffix('.php').name}"
    argument = entry[:15] + "..." if argument is None else argument
    location = entry if location is None else location
    text = (f"PHP Fatal error:  Uncaught ErrorException: Undefined variable $id in {entry}:37\n"
            f"Stack trace:\n#0 {location}(37): env::errorHandler(2, 'Undefined varia...', '{argument}', 37)\n"
            f"#1 {{main}}\n  thrown in {entry} on line 37\n")
    return 255, text.encode(), b""


def traced(test, sha256, base):
    """A driver row of one truncated trace, with its plain and trace digests, and the glue's trace digests."""
    plain, traces = {}, {}
    for stage in probe.STAGES:
        output = trace_output(test, base, stage)
        plain[stage] = phpt.transcript_digest(output, base, sha256, stage)
        value, spans = phpt.trace_digest(output, base, sha256, stage, staged(test, base))
        traces[stage] = dict(sha256=value, spans=spans)
    row = dict(test=test, sha256=sha256, status="FAIL", stock_exit=255, run="PASS", vm="FAIL", embedded="FAIL",
               expectations=dict(vm="MATCH", embedded="MATCH"),
               reason=f"vm stdout byte 3, {SECRET} | embedded stdout byte 3, {SECRET}", transcripts=plain,
               traces={stage: value["sha256"] for stage, value in traces.items()})
    return row, traces


def pins(name):
    raw = (probe.targeted.ROOT / "compatibility/shards" / name / "php-8.4.29.sha256").read_text()
    return dict(line.split("  ", 1)[::-1] for line in raw.splitlines())


def digests(test, *stages):
    return {s: hashlib.sha256(f"{test} {s}".encode()).hexdigest() for s in stages}


def row(test, sha256, kind="pass"):
    """One driver row of a known shape, with transcript digests for the stages that ran."""
    result = shaped(test, sha256, kind)
    if test in evidence.EXTERNAL_SOURCES:
        result["source_sha256"] = evidence.EXTERNAL_SOURCES[test].sha256
    return result


def shaped(test, sha256, kind):
    if kind == "pass":
        return dict(test=test, sha256=sha256, status="PASS", stock_exit=0, run="PASS", vm="PASS",
                    embedded="PASS", transcripts=digests(test, *probe.STAGES))
    if kind == "pack":
        return dict(test=test, sha256=sha256, status="FAIL", stock_exit=255, run="PASS", vm="FAIL",
                    embedded="FAIL", pack_diagnostic="MATCH",
                    reason=f"{PACK} | {PACK.replace('vm pack ', 'embedded link ', 1)}",
                    transcripts=digests(test, "stock", "run"))
    if kind == "expectation":
        return dict(test=test, sha256=sha256, status="FAIL", stock_exit=0, run="PASS", vm="FAIL",
                    embedded="FAIL", expectations=dict(vm="MATCH", embedded="MATCH"),
                    reason=f"vm stdout byte 3, {SECRET} | embedded stdout byte 3, {SECRET}",
                    transcripts=digests(test, *probe.STAGES))
    if kind == "skip":
        return dict(test=test, sha256=sha256, status="SKIP", reason=f"skip {SECRET}/x")
    if kind == "refusal":
        return dict(test_reviewed.refused(test), test=test, sha256=sha256)
    if kind == "pattern":
        return dict(test_reviewed.matched(test), test=test, sha256=sha256)
    if kind == "known":
        return dict(test=test, sha256=sha256, status="FAIL", stock_exit=0, run="PASS", vm="FAIL", embedded="FAIL",
                    reason="vm stdout byte 40, expected b'a' | embedded stdout byte 40, expected b'a'",
                    transcripts=dict(zip(probe.STAGES, evidence.KNOWN_FAILURES[test].transcripts)))
    if kind == "unexecuted":
        return dict(test_exceptions.unexecuted(test), test=test, sha256=sha256)
    if kind == "xfail":
        return dict(test=test, sha256=sha256, status="FAIL", stock_exit=0, run="PASS", vm="PASS",
                    embedded="PASS", xfail=evidence.XFAILS[test].reason, stock_expectation="DIFFER",
                    reason=f"XFAIL {evidence.XFAILS[test].reason}", transcripts=digests(test, *probe.STAGES))
    raise AssertionError(kind)


def report(rows, **changes):
    """A Linux ARM64 driver report with transcript digests, as the probe requests."""
    data = census_report("zend-bugs-low", rows)
    runtime = dict(data["runtime"], machine="aarch64")
    data.update(runtime=runtime, sdk=dict(data["sdk"], version=probe.SDK, runtime=runtime),
                transcript_digests=True, timeout=30.0)
    data.update(changes)
    return json.dumps(data).encode()


class Runner:
    """Stands in for the census runner and records each call."""

    def __init__(self, special=None, broken=None, traces=None):
        self.special = special or {}
        self.broken = broken or {}
        # Edits to each trace repeat's rows and trace digests, by repeat number.
        self.traces = traces or {}
        self.calls = []

    def __call__(self, name, paths, directory, revision, policy=None, extra=(), stderr=None, driver=None):
        self.calls.append(dict(name=name, paths=paths, policy=policy, extra=extra, stderr=stderr, driver=driver))
        # Every container stages in a new random directory.
        base = staging(len(self.calls))
        if name == "traces":
            repeat = sum(call["name"] == "traces" for call in self.calls)
            rows, traces = [], {}
            for path in paths:
                rows.append(traced(path, self.pins[path], base)[0])
                traces[path] = traced(path, self.pins[path], base)[1]
            self.traces.get(repeat, lambda rows, traces: None)(rows, traces)
            if name in self.broken:
                return self.broken[name](name, paths)
            return json.dumps(dict(json.loads(report(rows, compiler_revision=revision)),
                                   trace_transcripts=traces)).encode()
        if name in self.broken:
            return self.broken[name](name, paths)
        manifest = pins(name)
        rows = [traced(p, manifest[p], base)[0] if p in TRACES else row(p, manifest[p], self.special.get(p, "pass"))
                for p in paths]
        return report(rows, compiler_revision=revision)

    @property
    def pins(self):
        return {**pins("zend-bugs-low-2"), **pins("zend-bugs-high-2")}


class Probe(unittest.TestCase):
    def setUp(self):
        registry = unregistered()
        registry.start()
        self.addCleanup(registry.stop)
        self.manifests = {name: pins(name) for name in probe.BATCHES}
        self.special = {XFAIL: "xfail"}
        low = sorted(self.manifests["zend-bugs-low-2"])
        self.special.update({low[0]: "pack", low[1]: "expectation", low[2]: "skip"})
        verify = patch.object(probe, "verify", return_value=self.manifests)
        stage = patch.object(probe, "stage")
        verify.start()
        stage.start()
        self.addCleanup(verify.stop)
        self.addCleanup(stage.stop)

    def execute(self, runner=None):
        runner = runner or Runner(self.special)
        data = probe.initial(REVISION, list(probe.INPUTS))
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            probe.execute(data, Path("/nonexistent"), Path("/nonexistent"), runner)
        data["seconds"] = 1.5
        self.assertNotIn(SECRET, out.getvalue())
        return data, runner

    def complete(self):
        if not hasattr(Probe, "_complete"):
            Probe._complete = self.execute()[0]
        return deepcopy(Probe._complete)


class PinTests(unittest.TestCase):
    def test_reviewed_batches_are_pinned_and_registered(self):
        self.assertEqual(set(probe.BATCHES), set(scopes.SECOND_BATCHES))
        self.assertEqual(sum(size for size, _ in probe.BATCHES.values()), probe.CASES)
        policies = probe.policies()
        paths = set()
        for name, (size, sha256) in probe.BATCHES.items():
            raw = policies[name].manifest.read_bytes()
            self.assertEqual((len(raw.splitlines()), hashlib.sha256(raw).hexdigest()), (size, sha256))
            registered = evidence.SELECTIONS[name]
            self.assertEqual((registered.manifest, registered.size, registered.sha256, registered.scopes),
                             (policies[name].manifest, size, sha256, policies[name].scopes))
            self.assertEqual((policies[name].jobs, policies[name].timeout), ((1,), 30))
            paths.update(pins(name))
            # Each review README states the digest the probe pins.
            readme = (probe.targeted.ROOT / "compatibility/shards" / name / "README.md").read_text()
            self.assertIn(sha256, readme)
        self.assertEqual(len(paths), probe.CASES)

    def test_macos_baseline_matches_the_450_blockers(self):
        outcomes, unexpected = {}, {}
        for name, (counts, surprises, assignment) in probe.MACOS.items():
            self.assertEqual(sum(counts.values()), probe.BATCHES[name][0])
            self.assertTrue(probe.digest(assignment))
            for key, value in counts.items():
                outcomes[key] = outcomes.get(key, 0) + value
                self.assertLessEqual(surprises.get(key, 0), value)
            for key, value in surprises.items():
                unexpected[key] = unexpected.get(key, 0) + value
        self.assertEqual(probe.MACOS.keys(), probe.BATCHES.keys())
        # The totals #451 reports for the same twelve macOS reports.
        self.assertEqual({k: outcomes[k] for k in sorted(outcomes)},
                         {"comparison_failure": 20, "diagnostic_only": 3, "expectation_only": 28,
                          "harness_error": 257, "pass": 1194, "skip": 3, "unsupported": 1, "xfail": 1})
        self.assertEqual(unexpected, {"harness_error": 257, "expectation_only": 28, "comparison_failure": 20,
                                      "skip": 3, "unsupported": 1})

    @unittest.skipUnless(os.environ.get("PHPC_SECOND_BATCH_REPORTS"),
                         "set PHPC_SECOND_BATCH_REPORTS to the private macOS review reports")
    def test_macos_baseline_matches_private_reports(self):
        directory = Path(os.environ["PHPC_SECOND_BATCH_REPORTS"])
        for name, (counts, surprises, assignment) in probe.MACOS.items():
            with self.subTest(name=name):
                rows = probe.validate(evidence.decode((directory / f"{name}.json").read_bytes()))
                cases = []
                for path in sorted(rows):
                    outcome = evidence.classify(rows[path])
                    cases.append(dict(test=path, outcome=outcome,
                                      unexpected=not reviewed.accepted(rows[path], outcome)))
                self.assertEqual({k: v for k, v in probe.outcome_counts(cases).items() if v}, counts)
                self.assertEqual({k: v for k, v in probe.outcome_counts(cases, True).items() if v}, surprises)
                self.assertEqual(probe.assignment(cases), assignment)


class ScopeTests(unittest.TestCase):
    def test_only_probe_inputs_triggered_while_unregistered(self):
        with unregistered():
            for path in probe.INPUTS:
                self.assertEqual(probe.scope([path, "README.md"]), (True, "probe-input"))
            for paths in ([], ["compatibility/phpt.py"], ["compatibility/ci/reviewed.py"], ["src/vfs.c"],
                          ["compatibility/shards/zend-bugs-low-2/php-8.4.29.sha256"],
                          ["compatibility/ci/second-batches.md"], [".github/workflows/targeted.yml"]):
                self.assertEqual(probe.scope(paths), (False, "no-probe-input"), paths)

    def test_registration_retires_the_probe_and_partial_registration_fails(self):
        # The real registry holds all twelve batches, so the probe never runs.
        for paths in (probe.INPUTS, []):
            self.assertEqual(probe.scope(paths), (False, "registered"))
        # A forced run refuses before it stages or executes anything.
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.json"
            with patch("sys.argv", ["second_batches.py", "run", tmp, REVISION, str(output)]), \
                    patch.object(probe.targeted, "changes", return_value=("b" * 40, "c" * 40, list(probe.INPUTS))), \
                    patch.object(probe, "execute") as execute, redirect_stdout(io.StringIO()), \
                    redirect_stderr(io.StringIO()):
                self.assertEqual(probe.main(), 1)
            data = json.loads(output.read_text())
        execute.assert_not_called()
        self.assertEqual((data["status"], data["reason"], data["registered"]), ("error", "setup", False))
        before = {name: policy for name, policy in evidence.SELECTIONS.items() if name not in probe.BATCHES}
        partial = dict(before, **{"spl-extra-2": None})
        with self.assertRaisesRegex(ValueError, "some second batches are registered"):
            probe.scope(probe.INPUTS, partial)

    def test_workflow_triggers_only_on_probe_changes(self):
        text = (probe.targeted.ROOT / ".github/workflows/second-batches.yml").read_text()
        trigger = text.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
        self.assertEqual(trigger.split("paths:\n", 1)[0].split(), ["pull_request:"])
        paths = [line.strip()[3:-1] for line in trigger.splitlines() if line.strip().startswith("- '")]
        self.assertEqual(paths, list(probe.INPUTS))
        for step in ("Stage tracked", "Build the census", "Measure", "Publish"):
            block = text.split(step, 1)[1].split("- name:", 1)[0].split("- uses:", 1)[0]
            self.assertIn("steps.scope.outputs.run == 'true'", block, step)
        self.assertIn("cache-from: type=gha,scope=phpc-embedded-arm64-v1", text)
        self.assertNotIn("cache-to", text)
        self.assertIn("::notice title=Second-batch probe skipped::", text)


class RunnerTests(unittest.TestCase):
    def test_runner_keeps_census_policy_and_discards_stderr_only_when_asked(self):
        policy = probe.policies()["spl-extra-2"]
        raw = report([row(p, h) for p, h in sorted(pins("spl-extra-2").items())
                      if p != XFAIL] + [row(XFAIL, pins("spl-extra-2")[XFAIL], "xfail")])
        done = subprocess.CompletedProcess([], 1, stdout=raw)
        with patch.object(reviewed.subprocess, "run", return_value=done) as run, redirect_stdout(io.StringIO()):
            reviewed.run_selection("spl-extra-2", ["a.phpt"], Path("/cases"), REVISION, policy=policy,
                                   extra=("--transcript-digests",), stderr=subprocess.DEVNULL)
            command = run.call_args.args[0]
            self.assertEqual(command[command.index("--jobs"):], ["--jobs", "1", "--timeout", "30", "--json",
                                                                 "--transcript-digests", "a.phpt"])
            self.assertIs(run.call_args.kwargs["stderr"], subprocess.DEVNULL)
            self.assertIn("--embedded", command)
            self.assertIn("--network", command)
            # Registered selections keep their command and log unchanged.
            reviewed.run_selection("zend-bugs-low", ["a.phpt"], Path("/cases"), REVISION)
            command = run.call_args.args[0]
            self.assertEqual(command[-2:], ["--json", "a.phpt"])
            self.assertIsNone(run.call_args.kwargs["stderr"])
            self.assertEqual(command[command.index("python3"):command.index("--php-src")],
                             ["python3", "-B", "compatibility/phpt.py"])
            # The trace repeats replace only the driver's Python arguments, in the same container.
            driver = probe.trace_driver({"0" * 64: TRACE})
            reviewed.run_selection("traces", [TRACE], Path("/cases"), REVISION, policy=policy,
                                   extra=("--transcript-digests",), stderr=subprocess.DEVNULL, driver=driver)
            traced_command = run.call_args.args[0]
            start = traced_command.index("python3")
            self.assertEqual(traced_command[start:traced_command.index("--php-src")], ["python3", "-B", *driver])
            self.assertEqual(traced_command[:start], command[:start])


class ExecuteTests(Probe):
    def test_complete_run_keeps_every_outcome_without_credit_or_private_text(self):
        data, runner = self.execute()
        probe.check_public(data)
        self.assertEqual(data["status"], "complete")
        self.assertEqual([c["name"] for c in runner.calls][:2], ["zend-bugs-low-2", "zend-bugs-high-2"])
        self.assertEqual([c["name"] for c in runner.calls][-2:], ["traces", "traces"])
        for call in runner.calls:
            self.assertEqual((call["extra"], call["stderr"]), (("--transcript-digests",), subprocess.DEVNULL))
            if call["name"] == "traces":
                self.assertEqual((call["paths"], call["policy"]), (list(TRACES), probe.policies()["zend-bugs-low-2"]))
                self.assertEqual(json.loads(call["driver"][2]), {runner.pins[p]: p for p in TRACES})
            else:
                self.assertEqual(call["paths"], sorted(self.manifests[call["name"]]))
                self.assertIsNone(call["driver"])
        counts = data["counts"]
        self.assertEqual(counts["cases"], 1507)
        self.assertEqual({k: v for k, v in counts["outcomes"].items() if v},
                         {"pass": 1495, "harness_error": 1, "expectation_only": 6, "skip": 1, "xfail": 1,
                          "diagnostic_only": 3})
        self.assertEqual({k: v for k, v in counts["unexpected"].items() if v},
                         {"harness_error": 1, "expectation_only": 6, "skip": 1})
        self.assertEqual(counts["pack_match"]["harness_error"], 1)
        # The synthetic pack refusal has no link diagnostic and no reviewed digests.
        self.assertEqual(sum(counts["link_match"].values()), 0)
        self.assertEqual(data["review"], dict(refusal=dict(cases=257, verified=0), expectation=dict(cases=23, verified=0),
                                              unexecuted=dict(cases=4, verified=0),
                                              known_failure=dict(cases=20, verified=0),
                                              trace=dict(cases=5, verified=5)))
        # Two new staging directories: the plain stock digests differ, the trace digests repeat.
        first, second = (run["cases"] for run in data["traces"]["runs"])
        for one, two in zip(first, second):
            self.assertNotEqual(one["transcripts"]["stock"], two["transcripts"]["stock"])
            self.assertEqual(one["traces"], two["traces"])
            self.assertEqual(one["spans"], probe.TRACE_SPANS)
        self.assertEqual(data["traces"]["repeated"], dict.fromkeys(TRACES, True))
        self.assertEqual((counts["credited"], data["credit"], data["registered"]), (0, "none", False))
        self.assertEqual(counts["digests"], dict(stock=1506, run=1506, vm=1505, embedded=1505))
        cases = {c["test"]: c for c in data["cases"]}
        low = sorted(self.manifests["zend-bugs-low-2"])
        self.assertEqual((cases[low[0]]["outcome"], cases[low[0]]["pack_diagnostic"], cases[low[0]]["stock_exit"],
                          cases[low[0]]["transcripts"]["vm"]), ("harness_error", "MATCH", 255, None))
        self.assertEqual(cases[low[1]]["expectations"], dict(run=None, vm="MATCH", embedded="MATCH"))
        self.assertEqual((cases[low[2]]["status"], cases[low[2]]["transcripts"]),
                         ("SKIP", dict.fromkeys(probe.STAGES)))
        self.assertEqual((cases[XFAIL]["outcome"], cases[XFAIL]["xfail"], cases[XFAIL]["unexpected"]),
                         ("xfail", True, False))
        text = json.dumps(data)
        # The report's php, phpc and root paths start with /private/ in test_census.
        for private in (SECRET, "/private/php", "/private/src", "stdout b", "XFAIL The fix", "reason", "skip "):
            self.assertNotIn(private, text)
        # The synthetic batches differ from the macOS review, and the summary says so.
        self.assertEqual(data["batches"]["date-extra-2"]["matches_macos"],
                         dict(outcomes=True, unexpected=True, assignment=True))
        self.assertEqual(data["batches"]["zend-bugs-low-2"]["matches_macos"],
                         dict(outcomes=False, unexpected=False, assignment=False))

    def test_a_failed_batch_keeps_the_others_and_fails_the_run(self):
        def crash(name, paths):
            raise ValueError(f"{SECRET}/driver exit 2")

        def mixed(name, paths):
            manifest = pins(name)
            return report([row(p, manifest[p]) for p in paths], phpc_sha256="c" * 64)

        def short(name, paths):
            manifest = pins(name)
            return report([row(p, manifest[p]) for p in paths[1:]])

        for broken, status in ((crash, "driver"), (mixed, "identity"), (short, "evidence")):
            with self.subTest(status=status):
                data, _ = self.execute(Runner(self.special, {"dom-extra-2": broken}))
                probe.check_public(data)
                self.assertEqual((data["status"], data["batches"]["dom-extra-2"]["status"]),
                                 ("incomplete", status))
                self.assertEqual(data["counts"]["cases"], 1507 - 160)
                self.assertIsNone(data["batches"]["dom-extra-2"]["matches_macos"])
                self.assertNotIn(SECRET, json.dumps(data))

    def test_driver_trace_digests_belong_only_to_the_truncated_traces(self):
        def batch(edit):
            def broken(name, paths):
                manifest, base = pins(name), staging(name)
                rows = [traced(p, manifest[p], base)[0] if p in TRACES else row(p, manifest[p]) for p in paths]
                edit(rows)
                return report(rows)
            return broken

        other = next(p for p in sorted(pins("zend-bugs-low-2")) if p not in TRACES and p not in self.special)
        variants = {
            "missing": lambda rows: next(r for r in rows if r["test"] == TRACE).pop("traces"),
            "ordinary row": lambda rows: next(r for r in rows if r["test"] == other).update(
                traces=digests(other, *probe.STAGES)),
            "extra stage": lambda rows: next(r for r in rows if r["test"] == TRACE)["transcripts"].pop("vm"),
        }
        for label, edit in variants.items():
            with self.subTest(label):
                data, _ = self.execute(Runner(self.special, {"zend-bugs-low-2": batch(edit)}))
                self.assertEqual((data["status"], data["batches"]["zend-bugs-low-2"]["status"]),
                                 ("incomplete", "evidence"))
        # Neither digest enters the published row hash.
        data = self.complete()
        case = next(c for c in data["cases"] if c["test"] == TRACE)
        driver = traced(TRACE, pins("zend-bugs-low-2")[TRACE], staging(1))[0]
        plain = {k: v for k, v in driver.items() if k not in ("transcripts", "traces")}
        self.assertEqual(case["row_sha256"], probe.fingerprint(dict(plain, verdict="EXPECTATION_MATCH")))

    def test_reports_outside_the_census_profile_are_rejected(self):
        def changed(**changes):
            def run(name, paths):
                manifest = pins(name)
                return report([row(p, manifest[p]) for p in paths], **changes)
            return run

        def without_digests(name, paths):
            manifest = pins(name)
            data = json.loads(report([row(p, manifest[p]) for p in paths]))
            del data["transcript_digests"]
            for item in data["results"]:
                del item["transcripts"]
            return json.dumps(data).encode()

        def pass_without_digest(name, paths):
            manifest = pins(name)
            rows = [row(p, manifest[p]) for p in paths]
            del rows[0]["transcripts"]["vm"]
            return report(rows)

        def darwin(name, paths):
            manifest = pins(name)
            data = json.loads(report([row(p, manifest[p]) for p in paths]))
            data["runtime"]["os"] = data["sdk"]["runtime"]["os"] = "Darwin"
            data["sdk"]["version"] = "phpc-8.4.29-darwin-aarch64-v2"
            return json.dumps(data).encode()

        def unreviewed_source(name, paths):
            manifest = pins(name)
            rows = [row(p, manifest[p]) for p in paths]
            rows[0]["source_sha256"] = "d" * 64
            return report(rows)

        for broken in (changed(jobs=2), changed(timeout=45.0), changed(compiler_revision="e" * 40),
                       changed(baseline="host"), without_digests, pass_without_digest, darwin,
                       unreviewed_source, lambda name, paths: b"{not json"):
            with self.subTest(broken=broken):
                data, _ = self.execute(Runner(self.special, {"date-extra-2": broken}))
                probe.check_public(data)
                self.assertEqual(data["batches"]["date-extra-2"]["status"], "evidence")
                self.assertEqual(data["status"], "incomplete")

    def test_no_evidence_is_an_error_with_a_fixed_reason(self):
        def crash(name, paths):
            raise ValueError(SECRET)

        runner = Runner(self.special, dict.fromkeys(probe.BATCHES, crash))
        data = probe.initial(REVISION, [])
        with self.assertRaises(ValueError), redirect_stdout(io.StringIO()):
            probe.execute(data, Path("/nonexistent"), Path("/nonexistent"), runner)
        self.assertEqual(data["reason"], "driver")
        public = dict(probe.errored(data), seconds=0)
        probe.check_public(public)
        self.assertNotIn(SECRET, json.dumps(public))


class MainTests(Probe):
    def run_main(self, *, changes=None, execute=None):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.json"
            argv = ["second_batches.py", "run", tmp, REVISION, str(output)]
            out, err = io.StringIO(), io.StringIO()
            change = changes or (lambda revision: ("b" * 40, "c" * 40, list(probe.INPUTS)))
            with patch("sys.argv", argv), patch.object(probe.targeted, "changes", side_effect=change), \
                    patch.object(probe, "execute", side_effect=execute), redirect_stdout(out), redirect_stderr(err):
                code = probe.main()
            return code, json.loads(output.read_text()), out.getvalue() + err.getvalue()

    def test_errors_publish_and_log_only_a_fixed_reason(self):
        def leak(data, repo, directory):
            data["reason"] = "stage"
            raise ValueError(f"{SECRET}/php-src/Zend/tests/x.phpt")

        def bad_merge(revision):
            raise ValueError(f"{SECRET} not a merge")

        for kwargs, reason in ((dict(execute=leak), "stage"), (dict(changes=bad_merge), "setup"),
                               (dict(changes=lambda r: ("b" * 40, "c" * 40, ["src/vfs.c"])), "setup")):
            with self.subTest(reason=reason):
                code, data, log = self.run_main(**kwargs)
                self.assertEqual((code, data["status"], data["reason"]), (1, "error", reason))
                self.assertIn(probe.REASONS[reason], log)
                self.assertNotIn(SECRET, log + json.dumps(data))
                probe.check_public(data)

    def test_complete_run_exits_zero_and_logs_counts_only(self):
        complete = {k: v for k, v in self.complete().items() if k != "seconds"}

        def run(data, repo, directory):
            del data["reason"]
            data.update(deepcopy(complete))

        code, data, log = self.run_main(execute=run)
        self.assertEqual((code, data["status"]), (0, "complete"))
        self.assertNotIn(SECRET, log)


class PublicSchemaTests(Probe):
    def rejects(self, edit):
        data = self.complete()
        edit(data)
        with self.assertRaises(ValueError):
            probe.check_public(data)

    def test_valid_summary_round_trips(self):
        data = self.complete()
        self.assertEqual(probe.check_public(json.loads(json.dumps(data))), data)

    def test_forged_or_extra_fields_are_rejected(self):
        low = sorted(pins("zend-bugs-low-2"))

        def case(data, test):
            return next(c for c in data["cases"] if c["test"] == test)

        edits = [
            lambda d: d.update(credit="strict"),
            lambda d: d.update(registered=True),
            lambda d: d.update(reason="x"),
            lambda d: d.update(kind="census"),
            lambda d: d.update(revision="A" * 40),
            lambda d: d["policy"].update(jobs=2),
            lambda d: d["scope"].append("src/vfs.c"),
            lambda d: d["identity"]["sdk"].update(version="phpc-8.4.29-darwin-aarch64-v2"),
            lambda d: d["identity"]["runtime"].update(os="Darwin"),
            lambda d: d["counts"].update(credited=1),
            lambda d: d["counts"]["outcomes"].update(skip=0),
            lambda d: d["counts"]["unexpected"].update(harness_error=0),
            lambda d: d["counts"]["pack_match"].update(harness_error=0),
            lambda d: d["counts"]["digests"].update(vm=1507),
            lambda d: d["batches"]["zend-bugs-low-2"].update(cases=159),
            lambda d: d["batches"]["zend-bugs-low-2"].update(status="driver"),
            lambda d: d["batches"]["zend-bugs-low-2"].update(manifest_sha256="0" * 64),
            lambda d: d["batches"]["zend-bugs-low-2"].update(assignment_sha256="0" * 64),
            lambda d: d["batches"]["zend-bugs-low-2"]["matches_macos"].update(assignment=True),
            lambda d: d["batches"]["zend-bugs-low-2"]["macos"]["outcomes"].update(skip=9),
            lambda d: d.update(status="incomplete"),
            lambda d: d["cases"].pop(),
            lambda d: d["cases"].append(deepcopy(d["cases"][0])),
            lambda d: d["cases"].reverse(),
            lambda d: case(d, low[0]).update(reason="vm pack exit 255"),
            lambda d: case(d, low[0]).update(unexpected=False),
            lambda d: case(d, low[0]).update(outcome="pass"),
            lambda d: case(d, low[0]).update(sha256="0" * 64),
            lambda d: case(d, low[0]).update(batch="zend-bugs-high-2"),
            lambda d: case(d, low[0])["transcripts"].update(vm="1" * 64),
            lambda d: case(d, low[1]).update(stock_exit=256),
            lambda d: case(d, low[1])["modes"].update(run="FAIL"),
            lambda d: case(d, low[1])["expectations"].update(vm="maybe"),
            lambda d: case(d, low[2])["transcripts"].update(run="1" * 64),
            lambda d: case(d, low[2])["modes"].update(run="PASS"),
            lambda d: case(d, low[3])["transcripts"].update(embedded=None),
            lambda d: case(d, low[3]).update(verdict="pass with spaces"),
            lambda d: case(d, low[3]).update(row_sha256="x"),
            lambda d: case(d, XFAIL).update(outcome="pass"),
            lambda d: case(d, XFAIL).update(xfail="The fix for this was bad"),
        ]
        for index, edit in enumerate(edits):
            with self.subTest(index=index):
                self.rejects(edit)

    def test_error_summaries_hold_no_cases_or_identity(self):
        data = probe.errored(probe.initial(REVISION, []))
        data["seconds"] = 0
        probe.check_public(deepcopy(data))
        for edit in (lambda d: d.update(reason="free text"), lambda d: d.update(identity={}),
                     lambda d: d["cases"].append({}), lambda d: d["counts"].update(cases=1),
                     lambda d: d["batches"]["spl-extra-2"].update(status="ok")):
            broken = deepcopy(data)
            edit(broken)
            with self.assertRaises(ValueError):
                probe.check_public(broken)


class TraceDigestTests(unittest.TestCase):
    """Only PHP's 15-byte cut of the staged file argument, in a verified frame, stops a digest changing."""
    SHA = "0" * 64

    def digests(self, base, stage="stock", **changes):
        output = trace_output(TRACE, base, stage, **changes)
        return (phpt.transcript_digest(output, base, self.SHA, stage),
                phpt.trace_digest(output, base, self.SHA, stage, staged(TRACE, base)))

    def test_a_verified_cut_repeats_across_staging_directories(self):
        one, two = staging("one"), staging("two")
        self.assertNotEqual(one[:15], two[:15])
        for stage in ("stock", "run"):
            plain_one, (trace_one, spans) = self.digests(one, stage)
            plain_two, (trace_two, _) = self.digests(two, stage)
            # The plain digest keeps five random characters, the trace digest does not.
            self.assertNotEqual(plain_one, plain_two)
            self.assertEqual((trace_one, spans), (trace_two, 1))
        for stage in ("vm", "embedded"):
            # The targets print the virtual path: both digests repeat and nothing is cut.
            plain_one, (trace_one, spans) = self.digests(one, stage)
            self.assertEqual((plain_one, trace_one, spans), (self.digests(two, stage)[0], self.digests(two, stage)[1][0], 0))
        # Trace digests are framed apart from plain ones, so the two never coincide.
        self.assertNotEqual(self.digests(one, "vm")[0], self.digests(one, "vm")[1][0])

    def test_changed_suffixes_wrong_files_and_unrelated_strings_are_not_cut(self):
        one, two = staging("one"), staging("two")
        other = "{base}/work/Zend/tests/bug41210.php"
        variants = {
            "sixteen bytes": dict(argument="{e16}..."),
            "fourteen bytes": dict(argument="{e14}..."),
            "two dots": dict(argument="{e15}.."),
            "four dots": dict(argument="{e15}...."),
            "longer suffix": dict(argument="{e15}...x"),
            "whole path": dict(argument="{entry}"),
            "wrong file": dict(location=other),
            "unstaged file": dict(location="/srv/Zend/tests/bug41209.php"),
            "other staging": dict(argument="{o15}..."),
        }
        for label, change in variants.items():
            with self.subTest(label):
                def fill(base, value):
                    entry, foreign = staged(TRACE, base), staged(TRACE, staging("foreign" + base))
                    return value.format(entry=entry, e16=entry[:16], e14=entry[:14], e15=entry[:15],
                                        o15=foreign[:15], base=base)
                first, second = (
                    phpt.trace_digest(
                        trace_output(TRACE, base, "stock", **{k: fill(base, v) for k, v in change.items()}),
                        base, self.SHA, "stock", staged(TRACE, base))
                    for base in (one, two))
                self.assertEqual(first[1], 0)
                if label not in ("unstaged file", "whole path"):
                    # Without a verified cut the random characters stay in the hash. A whole
                    # staged path holds the full staging directory, which both digests split out.
                    self.assertNotEqual(first[0], second[0])
        # The cut text outside a stack frame is an unrelated string and stays as it is.
        for base in (one, two):
            code, stdout, stderr = trace_output(TRACE, base, "stock")
            line = f"'{staged(TRACE, base)[:15]}...', 37)\n".encode()
            self.assertEqual(phpt.trace_spans(line + stdout, staged(TRACE, base).encode()),
                             [(m + len(line), m + len(line) + 15) for m in [stdout.index(b"'/tmp/phpt-") + 1]])
        echo = lambda base: (255, f"{staged(TRACE, base)[:15]}...\n".encode(), b"")
        self.assertNotEqual(phpt.trace_digest(echo(one), one, self.SHA, "stock", staged(TRACE, one)),
                            phpt.trace_digest(echo(two), two, self.SHA, "stock", staged(TRACE, two)))

    def test_any_other_byte_changes_the_trace_digest(self):
        base = staging("one")
        code, stdout, stderr = trace_output(TRACE, base, "stock")
        original = phpt.trace_digest((code, stdout, stderr), base, self.SHA, "stock", staged(TRACE, base))
        drifted = [
            (code, stdout.replace(b"(37)", b"(38)"), stderr),
            (code, stdout.replace(b"...', 37)", b"', 37)"), stderr),
            (code, stdout.replace(b"#1 {main}", b"#1 {main} "), stderr),
            (code, stdout, b"x"),
            (254, stdout, stderr),
            (code, stdout + stdout, stderr),
        ]
        for output in drifted:
            self.assertNotEqual(phpt.trace_digest(output, base, self.SHA, "stock", staged(TRACE, base)), original)
        for label, args in {"hash": ("1" * 64, "stock"), "stage": (self.SHA, "run")}.items():
            with self.subTest(label):
                self.assertNotEqual(phpt.trace_digest((code, stdout, stderr), base, *args, staged(TRACE, base)),
                                    original)
        # The cut moved into stderr is still a new transcript.
        moved = phpt.trace_digest((code, b"", stdout), base, self.SHA, "stock", staged(TRACE, base))
        self.assertEqual(moved[1], 1)
        self.assertNotEqual(moved[0], original[0])
        with self.assertRaisesRegex(ValueError, "outside the staging directory"):
            phpt.trace_digest((code, stdout, stderr), base, self.SHA, "stock", "/srv/Zend/tests/bug41209.php")

    def test_container_driver_records_trace_digests_beside_unchanged_ones(self):
        # A stand-in for compatibility.phpt: the real digest functions and a main() that hashes each stage.
        stub = "\n".join([
            "import hashlib, json, os, re, sys",
            inspect.getsource(phpt.transcript_digest),
            inspect.getsource(phpt.trace_spans),
            inspect.getsource(phpt.trace_digest),
            "def main():",
            "    test, sha, base = sys.argv[-3:]",
            "    rows = []",
            "    for stage in ('stock', 'run', 'vm', 'embedded'):",
            "        output = OUTPUTS[stage]",
            "        rows.append(transcript_digest(output, base, sha, stage))",
            "    transcript_digest((0, b'', b''), base, '1' * 64, 'stock')",
            "    print(json.dumps(dict(results=rows, argv=sys.argv)))",
            "    return 1",
        ])
        base = staging("one")
        outputs = {stage: trace_output(TRACE, base, stage) for stage in probe.STAGES}
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "compatibility"
            package.mkdir()
            (package / "__init__.py").write_text("")
            (package / "phpt.py").write_text(f"OUTPUTS = {outputs!r}\n{stub}\n")
            driver = probe.trace_driver({self.SHA: TRACE})
            done = subprocess.run([sys.executable, "-B", *driver, "--json", TRACE, self.SHA, base], cwd=tmp,
                                  capture_output=True, check=False)
        self.assertEqual(done.returncode, 1, done.stderr)
        data = json.loads(done.stdout)
        self.assertEqual(data["argv"], ["compatibility/phpt.py", "--json", TRACE, self.SHA, base])
        self.assertEqual(data["results"], [phpt.transcript_digest(outputs[s], base, self.SHA, s) for s in probe.STAGES])
        expected = {}
        for stage in probe.STAGES:
            value, spans = phpt.trace_digest(outputs[stage], base, self.SHA, stage, staged(TRACE, base))
            expected[stage] = dict(sha256=value, spans=spans)
        # Only the listed PHPT hash gains trace digests.
        self.assertEqual(data["trace_transcripts"], {TRACE: expected})


def exact_rows():
    """Every reviewed Linux exception as its exact driver row."""
    special = {XFAIL: "xfail"}
    special.update(dict.fromkeys(evidence.REFUSALS, "refusal"))
    special.update(dict.fromkeys(evidence.EXPECTATION_ONLY, "pattern"))
    special.update(dict.fromkeys(evidence.KNOWN_FAILURES, "known"))
    special.update(dict.fromkeys(reviewed.LINUX_UNEXECUTED, "unexecuted"))
    return special


class ReviewTests(Probe):
    def setUp(self):
        super().setUp()
        self.special = exact_rows()

    def reviewed_run(self):
        if not hasattr(ReviewTests, "_reviewed"):
            ReviewTests._reviewed = self.execute()[0]
        return deepcopy(ReviewTests._reviewed)

    def test_every_reviewed_exception_is_verified_without_changing_outcomes_or_credit(self):
        data = self.reviewed_run()
        probe.check_public(data)
        self.assertEqual(data["status"], "complete")
        self.assertEqual(data["review"], {name: dict(cases=n, verified=n) for name, n in
                                          dict(probe.REVIEW_COUNTS, trace=5).items()})
        counts = data["counts"]
        # The frozen #450 classes: 257 refusals, 28 expectation-only, 20 failures, 3 skips, 1 unsupported.
        self.assertEqual({k: v for k, v in counts["unexpected"].items() if v},
                         {"harness_error": 257, "expectation_only": 28, "comparison_failure": 20, "skip": 3,
                          "unsupported": 1})
        self.assertEqual((counts["pack_match"]["harness_error"], counts["link_match"]["harness_error"]), (257, 257))
        self.assertEqual((counts["credited"], counts["strict_pass"]), (0, 1194))
        for case in data["cases"]:
            self.assertEqual(case["verified"], case["review"] is not None)
        text = json.dumps(data)
        for private in (SECRET, "Cannot redeclare", "INI directive", "Argon2", "stdout b"):
            self.assertNotIn(private, text)

    def test_private_rows_without_exact_evidence_are_not_verified(self):
        refusal = sorted(evidence.REFUSALS)[0]
        pattern = sorted(evidence.EXPECTATION_ONLY)[0]
        known = sorted(evidence.KNOWN_FAILURES)[0]
        skipped = sorted(reviewed.LINUX_UNEXECUTED)[0]

        def edit(path, change):
            def apply(rows):
                for item in rows:
                    if item["test"] == path:
                        change(item)
            return apply

        variants = {
            "no link": (refusal, lambda r: r.pop("link_diagnostic")),
            "link differs": (refusal, lambda r: r.update(link_diagnostic="DIFFER")),
            "stock digest": (refusal, lambda r: r["transcripts"].update(stock="1" * 64)),
            "pattern digest": (pattern, lambda r: r["transcripts"].update(vm="1" * 64)),
            "known digest": (known, lambda r: r["transcripts"].update(embedded="1" * 64)),
            "reason": (skipped, lambda r: r.update(reason=r["reason"] + ".")),
        }
        for label, (path, change) in variants.items():
            with self.subTest(label):
                batch = next(n for n in probe.BATCHES if path in self.manifests[n])
                runner = Runner(self.special)
                original = runner.__call__

                def tampered(name, paths, *args, _path=path, _change=change, **kwargs):
                    raw = original(name, paths, *args, **kwargs)
                    if name != batch:
                        return raw
                    data = json.loads(raw)
                    edit(_path, _change)(data["results"])
                    return json.dumps(data).encode()

                data, _ = self.execute(tampered)
                probe.check_public(data)
                case = next(c for c in data["cases"] if c["test"] == path)
                self.assertFalse(case["verified"])
                self.assertTrue(case["unexpected"])

    def test_forged_review_evidence_is_rejected(self):
        refusal = sorted(evidence.REFUSALS)[0]
        pattern = sorted(evidence.EXPECTATION_ONLY)[0]
        known = sorted(evidence.KNOWN_FAILURES)[0]
        skipped = sorted(reviewed.LINUX_UNEXECUTED)[0]
        plain = sorted(set(pins("date-extra-2")))[0]

        def case(data, test):
            return next(c for c in data["cases"] if c["test"] == test)

        edits = [
            lambda d: case(d, refusal).update(link_diagnostic="DIFFER"),
            lambda d: case(d, refusal).update(link_diagnostic=None),
            lambda d: case(d, refusal)["transcripts"].update(run="1" * 64),
            lambda d: case(d, refusal).update(review="expectation"),
            lambda d: case(d, refusal).update(verified=1),
            lambda d: case(d, pattern)["transcripts"].update(stock="1" * 64),
            lambda d: case(d, pattern).update(stock_exit=1),
            lambda d: case(d, known)["transcripts"].update(vm="1" * 64),
            lambda d: case(d, skipped).update(row_sha256="1" * 64),
            lambda d: case(d, plain).update(verified=True),
            lambda d: case(d, plain).update(review="refusal"),
            lambda d: case(d, plain).update(link_diagnostic="MATCH"),
            lambda d: d["review"]["refusal"].update(verified=256),
            lambda d: d["review"]["trace"].update(verified=4),
            lambda d: d["counts"]["link_match"].update(harness_error=0),
            lambda d: d.update(review=None),
        ]
        for index, change in enumerate(edits):
            with self.subTest(index=index):
                data = self.reviewed_run()
                change(data)
                with self.assertRaises(ValueError):
                    probe.check_public(data)


class TraceRepeatTests(Probe):
    def repeat(self, edits=None, broken=None):
        data, _ = self.execute(Runner(self.special, broken, edits))
        probe.check_public(data)
        return data

    def test_drift_or_incomplete_repeats_are_not_verified(self):
        def change(field, stage, value, path=TRACE):
            def edit(rows, traces):
                if field == "traces":
                    # Real drift changes the driver's trace digest and the glue's alike.
                    traces[path][stage]["sha256"] = value
                    next(r for r in rows if r["test"] == path)["traces"][stage] = value
                elif field == "spans":
                    traces[path][stage]["spans"] = value
                else:
                    next(r for r in rows if r["test"] == path)["transcripts"][stage] = value
            return edit

        variants = {
            "stock trace drift": {2: change("traces", "stock", "1" * 64)},
            "run trace drift": {1: change("traces", "run", "1" * 64)},
            "target trace drift": {2: change("traces", "vm", "1" * 64)},
            "no span": {1: change("spans", "stock", 0)},
            "two spans": {2: change("spans", "run", 2)},
            "target span": {1: change("spans", "embedded", 1)},
            "target digest": {2: change("transcripts", "embedded", "1" * 64)},
        }
        for label, edits in variants.items():
            with self.subTest(label):
                data = self.repeat(edits)
                self.assertEqual(data["status"], "complete")
                self.assertFalse(data["traces"]["repeated"][TRACE])
                self.assertEqual(data["review"]["trace"], dict(cases=5, verified=4))

    def test_a_failed_repeat_keeps_the_batches_and_fails_the_run(self):
        def crash(name, paths):
            raise ValueError(SECRET)

        def no_traces(rows, traces):
            traces.clear()
            traces[TRACE] = {}

        def extra_stage(rows, traces):
            traces[TRACE]["link"] = dict(sha256="1" * 64, spans=0)

        def unlisted(rows, traces):
            traces["Zend/tests/bug39944.phpt"] = {}

        def disagree(rows, traces):
            # The glue calls the driver's own trace digest, so any disagreement is broken evidence.
            traces[TRACE]["stock"]["sha256"] = "1" * 64

        def unrecorded(rows, traces):
            next(r for r in rows if r["test"] == TRACE).pop("traces")

        def foreign(rows, traces):
            row = next(r for r in rows if r["test"] == TRACE)
            row["test"], row["sha256"] = "Zend/tests/bug39944.phpt", "0" * 64

        for label, (edits, broken, status) in {
                "driver": (None, {"traces": crash}, "driver"),
                "missing": ({1: no_traces}, None, "evidence"),
                "stage": ({1: extra_stage}, None, "evidence"),
                "unlisted": ({1: unlisted}, None, "evidence"),
                "disagree": ({2: disagree}, None, "evidence"),
                "unrecorded": ({1: unrecorded}, None, "evidence"),
                "foreign": ({2: foreign}, None, "evidence")}.items():
            with self.subTest(label):
                data = self.repeat(edits, broken)
                self.assertEqual(data["status"], "incomplete")
                self.assertIn(status, [run["status"] for run in data["traces"]["runs"]])
                self.assertEqual(data["counts"]["cases"], 1507)
                self.assertNotIn(SECRET, json.dumps(data))
                if label != "driver":
                    self.assertFalse(any(data["traces"]["repeated"].values()))

    def test_forged_trace_evidence_is_rejected(self):
        def trace_case(data, index=0, test=TRACE):
            return next(c for c in data["traces"]["runs"][index]["cases"] if c["test"] == test)

        edits = [
            lambda d: d["traces"]["repeated"].update({TRACE: False}),
            lambda d: d["traces"]["runs"].pop(),
            lambda d: d["traces"]["runs"][0].update(status="driver"),
            lambda d: d["traces"]["runs"][0]["cases"].pop(),
            lambda d: d["traces"].update(tests=list(TRACES[1:])),
            lambda d: trace_case(d)["traces"].update(stock=None),
            lambda d: trace_case(d)["traces"].update(stock="x"),
            lambda d: trace_case(d)["spans"].update(run=-1),
            lambda d: trace_case(d).update(sha256="0" * 64),
            lambda d: trace_case(d).update(reason="vm stdout byte 3"),
            lambda d: trace_case(d, 1)["traces"].update(run="1" * 64),
            lambda d: d["policy"].update(trace_repeats=3),
        ]
        for index, change in enumerate(edits):
            with self.subTest(index=index):
                data = self.complete()
                change(data)
                with self.assertRaises(ValueError):
                    probe.check_public(data)


class FrozenSchemaTests(Probe):
    """The #453 artifact predates link, review and trace evidence. It still validates as schema 1."""

    def frozen(self):
        data = self.complete()
        data["schema"] = probe.FROZEN_SCHEMA
        del data["policy"]["trace_repeats"], data["traces"], data["review"], data["counts"]["link_match"]
        for case in data["cases"]:
            del case["link_diagnostic"], case["review"], case["verified"]
        return data

    def test_frozen_summaries_still_validate(self):
        probe.check_public(self.frozen())
        error = probe.errored(probe.initial(REVISION, []))
        error.update(schema=probe.FROZEN_SCHEMA, seconds=0)
        del error["policy"]["trace_repeats"], error["traces"], error["review"]
        probe.check_public(error)

    def test_frozen_summaries_cannot_mix_in_new_fields(self):
        edits = [
            lambda d: d.update(schema=3),
            lambda d: d.update(review={}),
            lambda d: d["policy"].update(trace_repeats=2),
            lambda d: d["cases"][0].update(link_diagnostic=None),
            lambda d: d["counts"].update(link_match={}),
            lambda d: d["cases"][0].update(outcome="skip"),
        ]
        for index, change in enumerate(edits):
            with self.subTest(index=index):
                data = self.frozen()
                change(data)
                with self.assertRaises(ValueError):
                    probe.check_public(data)

    @unittest.skipUnless(os.environ.get("PHPC_SECOND_BATCH_PROBE"),
                         "set PHPC_SECOND_BATCH_PROBE to the private #453 second-batches.json")
    def test_the_453_artifact_still_validates(self):
        data = probe.check_public(json.loads(Path(os.environ["PHPC_SECOND_BATCH_PROBE"]).read_bytes()))
        self.assertEqual((data["schema"], data["status"], data["counts"]["cases"]), (1, "complete", 1507))


if __name__ == "__main__":
    unittest.main()
