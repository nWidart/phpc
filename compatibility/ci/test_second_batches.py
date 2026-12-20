"""Offline controls for the second-batch Linux probe. Synthetic reports, no PHP, Docker or Git."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import second_batches as probe
from second_batches import evidence, reviewed
import scopes
from test_census import report as census_report, REVISION

XFAIL = "ext/spl/tests/gh10519.phpt"
SECRET = "/host-secret"
PACK = f"vm pack exit 255, stdout b'\\nFatal error: in {SECRET}/case.php', stderr b''"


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

    def __init__(self, special=None, broken=None):
        self.special = special or {}
        self.broken = broken or {}
        self.calls = []

    def __call__(self, name, paths, directory, revision, policy=None, extra=(), stderr=None):
        self.calls.append(dict(name=name, paths=paths, policy=policy, extra=extra, stderr=stderr))
        if name in self.broken:
            return self.broken[name](name, paths)
        manifest = pins(name)
        rows = [row(p, manifest[p], self.special.get(p, "pass")) for p in paths]
        return report(rows, compiler_revision=revision)


class Probe(unittest.TestCase):
    def setUp(self):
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
    def test_reviewed_batches_are_pinned_and_unregistered(self):
        self.assertEqual(set(probe.BATCHES), set(scopes.SECOND_BATCHES))
        self.assertEqual(sum(size for size, _ in probe.BATCHES.values()), probe.CASES)
        policies = probe.policies()
        paths = set()
        for name, (size, sha256) in probe.BATCHES.items():
            raw = policies[name].manifest.read_bytes()
            self.assertEqual((len(raw.splitlines()), hashlib.sha256(raw).hexdigest()), (size, sha256))
            self.assertNotIn(name, evidence.SELECTIONS)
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
    def test_only_probe_inputs_trigger_while_unregistered(self):
        for path in probe.INPUTS:
            self.assertEqual(probe.scope([path, "README.md"]), (True, "probe-input"))
        for paths in ([], ["compatibility/phpt.py"], ["compatibility/ci/reviewed.py"], ["src/vfs.c"],
                      ["compatibility/shards/zend-bugs-low-2/php-8.4.29.sha256"],
                      ["compatibility/ci/second-batches.md"], [".github/workflows/targeted.yml"]):
            self.assertEqual(probe.scope(paths), (False, "no-probe-input"), paths)

    def test_registration_retires_the_probe_and_partial_registration_fails(self):
        everything = dict(evidence.SELECTIONS, **dict.fromkeys(probe.BATCHES))
        self.assertEqual(probe.scope(probe.INPUTS, everything), (False, "registered"))
        partial = dict(evidence.SELECTIONS, **{"spl-extra-2": None})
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


class ExecuteTests(Probe):
    def test_complete_run_keeps_every_outcome_without_credit_or_private_text(self):
        data, runner = self.execute()
        probe.check_public(data)
        self.assertEqual(data["status"], "complete")
        self.assertEqual([c["name"] for c in runner.calls][:2], ["zend-bugs-low-2", "zend-bugs-high-2"])
        for call in runner.calls:
            self.assertEqual((call["extra"], call["stderr"]), (("--transcript-digests",), subprocess.DEVNULL))
            self.assertEqual(call["paths"], sorted(self.manifests[call["name"]]))
        counts = data["counts"]
        self.assertEqual(counts["cases"], 1507)
        self.assertEqual({k: v for k, v in counts["outcomes"].items() if v},
                         {"pass": 1500, "harness_error": 1, "expectation_only": 1, "skip": 1, "xfail": 1,
                          "diagnostic_only": 3})
        self.assertEqual({k: v for k, v in counts["unexpected"].items() if v},
                         {"harness_error": 1, "expectation_only": 1, "skip": 1})
        self.assertEqual(counts["pack_match"]["harness_error"], 1)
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


if __name__ == "__main__":
    unittest.main()
