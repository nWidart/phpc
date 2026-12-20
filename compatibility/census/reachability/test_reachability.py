"""Synthetic inputs and the frozen snapshot. No php-src checkout, PHP or PHPT execution."""
import copy
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import baseline
import reachability
from reachability import Case, Manifest, analyze, category, compile_signal, environment, primary
import candidates
import evidence
import scopes

SNAPSHOT = reachability.HERE / f"php-{reachability.VERSION}.reachability"


def phpt(expect, section=b"EXPECTF"):
    return b"--TEST--\nx\n--FILE--\n<?php\n--" + section + b"--\n" + expect + b"\n"


def records():
    lines = SNAPSHOT.read_text().splitlines()
    return lines[0].split(), [line.split() for line in lines[1:]]


ONE, LATER = "a" * 64, "b" * 64
CERTIFIED = [Case("Zend/tests/a0.phpt", "ready", (), True),
             Case("Zend/tests/a1.phpt", "ready", (), False),
             Case("Zend/tests/a2.phpt", "ready", (), False),
             Case("Zend/tests/a3.phpt", "review", ("section:SKIPIF",), False)]


def fixture():
    """A twelve-path release with one certified selection of four paths."""
    baseline = {
        "version": reachability.VERSION, "total": 12,
        "certificate": {
            "platform": "linux", "sdk": "sdk", "revision": "0" * 40,
            "registry": reachability.registry_digest({"one": ONE}), "paths": 4,
            "counts": {"pass": 2, "comparison_failure": 0, "matching_rejection": 0,
                       "expectation_only": 1, "xfail": 0, "diagnostic_only": 0, "skip": 0,
                       "unsupported": 0, "harness_error": 1, "unmeasured": 8},
            "selections": {"one": {"sha256": ONE, "paths": 4, "pass": 2,
                                   "expectation_only": 1, "harness_error": 1}},
            "evidence": {"expectation_only": {"relocated-length": 1},
                         "harness_error": {"compile-rejection": 1}},
            "compile_signal": {"flagged": 1, "flagged_rejection": 1, "unflagged_rejection": 0},
            "calibration": {"ready": {"paths": 2, "pass": 2}, "ready:signal": {"paths": 1, "pass": 0},
                            "review:sections": {"paths": 1, "pass": 0}},
        },
        "reported": {"later": {"sha256": LATER, "paths": 2, "pass": 1, "expectation_only": 0,
                               "compile_diagnostic": 1, "unsupported": 0}},
    }
    registered = {"one": {case.path for case in CERTIFIED}}
    pending = {"later": Manifest(LATER, frozenset({"Zend/tests/bug1.phpt", "Zend/tests/bug2.phpt"}))}
    cases = [Case("Zend/tests/b.phpt", "ready", (), True),
             Case("ext/standard/tests/file/c.phpt", "review", ("filesystem", "section:SKIPIF"), False),
             Case("ext/opcache/tests/d.phpt", "review", ("section:INI",), False),
             Case("ext/intl/tests/e.phpt", "blocked", ("extension:intl",), False),
             Case("ext/opcache/tests/f.phpt", "blocked",
                  ("ini:INI_directive_opcache.preload", "unsupported-section:CONFLICTS"), False),
             Case("Zend/tests/g.phpt", "blocked", ("unsupported-section:heredoc",), True)]
    claimed = [Case(path, "ready", (), False) for path in sorted(pending["later"].paths)]
    static = {case.path: case for case in CERTIFIED + claimed + cases}
    return baseline, registered, pending, static


def run(baseline, registered, pending, static, digests=None):
    digests = {"one": ONE, **(digests or {})}
    policies = {name: evidence.SELECTIONS["upstream"]._replace(sha256=digests.get(name, "f" * 64))
                for name in registered}
    with patch.dict(evidence.SELECTIONS, policies, clear=True):
        return analyze(12, baseline, registered, pending, static)


def lines_of(output, kind):
    return {line.split()[1]: line.split()[2:] for line in output if line.startswith(kind + " ")}


class ClassifyTests(unittest.TestCase):
    def test_blocker_categories(self):
        expected = {
            "extension:com_dotnet": "platform", "extension:mysqli": "service",
            "extension:zend_test": "test-extension", "extension:intl": "library-extension",
            "sapi:fpm": "sapi", "unsupported-section:POST": "sapi",
            "unsupported-section:EXPECTHEADERS": "sapi", "unsupported-section:CONFLICTS": "driver-section",
            "unsupported-section:heredoc": "driver-header", "unsupported-section:AaB03x": "driver-header",
            "driver:unknown_EXPECTF_placeholder": "driver-parse",
            "ini:INI_directive_phar.readonly": "ini", "env:ENV_variable_TZ": "env",
        }
        for reason, name in expected.items():
            with self.subTest(reason=reason):
                self.assertEqual(category(reason), name)
        with self.assertRaises(ValueError):
            category("network:x")

    def test_primary_blocker_is_the_most_expensive(self):
        self.assertEqual(primary(("ini:INI_directive_x", "extension:intl")), "library-extension")
        self.assertEqual(primary(("unsupported-section:CONFLICTS", "sapi:cgi")), "sapi")
        self.assertEqual(primary(("extension:mysqli", "extension:com_dotnet")), "platform")

    def test_review_environment_precedence(self):
        self.assertEqual(environment(("filesystem", "network", "section:INI")), "network")
        self.assertEqual(environment(("clock", "random")), "clock")
        self.assertEqual(environment(("section:SKIPIF",)), "sections")

    def test_compile_signal(self):
        flagged = [b"Fatal error: Cannot redeclare %s in %s on line %d",
                   b"\nDeprecated: x in %s on line %d\n\nFatal error: y in %s on line %d",
                   b"PHP Parse error: syntax error, unexpected end of file in %s on line %d"]
        plain = [b"1\nFatal error: y in %s on line %d",
                 b"Fatal error: Uncaught Exception: x in %s:%d\nStack trace:\n#0 {main}",
                 b"Fatal error: Allowed memory size of %d bytes exhausted",
                 b"Warning: x in %s on line %d", b""]
        for expect in flagged:
            self.assertTrue(compile_signal(phpt(expect)), expect)
        self.assertTrue(compile_signal(phpt(flagged[0], b"EXPECT")))
        for expect in plain:
            self.assertFalse(compile_signal(phpt(expect)), expect)
        self.assertFalse(compile_signal(b"--FILE--\n<?php\n"))


class BaselineTests(unittest.TestCase):
    def write(self, baseline):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        self.addCleanup(Path(handle.name).unlink)
        with handle:
            json.dump(baseline, handle)
        return Path(handle.name)

    def test_committed_baseline_is_consistent(self):
        baseline = reachability.load_baseline()
        certificate = baseline["certificate"]
        self.assertEqual(certificate["revision"], "689127725e18514f96c1ed70bf07851709516e98")
        self.assertEqual((certificate["counts"]["pass"], certificate["paths"], baseline["total"]),
                         (8731, 9580, 21720))
        self.assertEqual(certificate["counts"]["unmeasured"], 12140)
        self.assertEqual(certificate["evidence"]["harness_error"],
                         {"compile-refusal": 257, "compile-rejection": 465,
                          "halt-compiler-payload": 1, "invalid-utf8": 5})
        self.assertEqual(certificate["selections"].keys(), evidence.SELECTIONS.keys())
        for name, row in certificate["selections"].items():
            self.assertEqual(row["sha256"], evidence.SELECTIONS[name].sha256, name)
            self.assertEqual(row["paths"], evidence.SELECTIONS[name].size - 8 * (name == "stdlib"), name)
        self.assertEqual(baseline["reported"], {})

    def test_reviewed_exceptions_match_their_tables(self):
        groups = reachability.load_baseline()["certificate"]["evidence"]
        self.assertEqual(groups["harness_error"]["compile-refusal"], len(evidence.REFUSALS))
        self.assertEqual(groups["comparison_failure"]["known-failure"], len(evidence.KNOWN_FAILURES))
        self.assertEqual(groups["expectation_only"]["staged-path-digest"], len(evidence.EXPECTATION_ONLY))
        self.assertEqual(groups["xfail"]["upstream-xfail"], len(evidence.XFAILS))
        self.assertEqual(groups["diagnostic_only"]["unseeded"], len(evidence.UNSEEDED))
        self.assertEqual(groups["skip"]["reviewed-unexecuted"] + groups["unsupported"]["reviewed-unexecuted"],
                         len(baseline.reviewed.UNEXECUTED))
        rejections = (groups["harness_error"]["compile-rejection"] + groups["harness_error"]["invalid-utf8"]
                      + groups["harness_error"]["halt-compiler-payload"])
        self.assertEqual(rejections, len(baseline.reviewed.REJECTIONS))
        dumps = sum(count for name, count in groups["expectation_only"].items()
                    if name != "staged-path-digest")
        self.assertEqual(dumps, len(baseline.reviewed.DUMPS))

    def test_inconsistent_counts_are_refused(self):
        base = json.loads(reachability.BASELINE.read_text())
        edits = {
            "counts": lambda b: b["certificate"]["counts"].update({"pass": 1}),
            "outcome": lambda b: b["certificate"]["counts"].pop("xfail"),
            "row": lambda b: b["certificate"]["selections"]["upstream"].update({"pass": 89}),
            "zero": lambda b: b["certificate"]["selections"]["upstream"].update({"skip": 0}),
            "manifest": lambda b: b["certificate"]["selections"]["upstream"].update({"sha256": "x"}),
            "registry": lambda b: b["certificate"]["selections"]["upstream"].update({"sha256": "c" * 64}),
            "revision": lambda b: b["certificate"].update(revision="689127725e"),
            "evidence": lambda b: b["certificate"]["evidence"]["harness_error"].update(
                {"halt-compiler-payload": 2}),
            "uncovered": lambda b: b["certificate"]["evidence"].pop("xfail"),
            "signal": lambda b: b["certificate"]["compile_signal"].update(flagged_rejection=0),
            "calibration-pass": lambda b: b["certificate"]["calibration"]["ready"].update({"pass": 0}),
            "reported": lambda b: b["reported"].update(
                {"x": {"sha256": "c" * 64, "paths": 2, "pass": 1, "expectation_only": 0,
                       "compile_diagnostic": 0, "unsupported": 0}}),
        }
        for name, edit in edits.items():
            with self.subTest(name=name):
                changed = copy.deepcopy(base)
                edit(changed)
                with self.assertRaises((ValueError, KeyError)):
                    reachability.load_baseline(self.write(changed))


class BuildTests(unittest.TestCase):
    """The sanitized baseline from a synthetic certified census."""

    def census(self):
        rows = [dict(test=case.path, selection="one", outcome=outcome, unexpected=False)
                for case, outcome in zip(CERTIFIED, ("harness_error", "pass", "pass", "expectation_only"))]
        counts = {key: 0 for key in reachability.OUTCOMES}
        counts.update({"pass": 2, "expectation_only": 1, "harness_error": 1})
        counts["unmeasured"] = 8
        return {"commit": evidence.RELEASES[reachability.VERSION][0], "sdk": "sdk",
                "selections": ["one"], "counts": counts, "results": rows}

    def build(self, data, static, reviewed_paths):
        verified = {"revision": "0" * 40}
        policy = evidence.SELECTIONS["upstream"]._replace(sha256=ONE)
        patches = [patch.object(baseline.certify, "certificate", lambda d, r: verified),
                   patch.dict(evidence.RELEASES, {reachability.VERSION: (data["commit"], 12)}),
                   patch.dict(evidence.SELECTIONS, {"one": policy}, clear=True),
                   patch.object(baseline.reviewed, "REJECTIONS", reviewed_paths["rejection"]),
                   patch.object(baseline.reviewed, "PATH_LENGTH_DUMPS", reviewed_paths["dump"]),
                   patch.object(baseline.reviewed, "DUMPS", reviewed_paths["dump"])]
        for name in ("KNOWN_FAILURES", "EXPECTATION_ONLY", "REFUSALS", "XFAILS", "UNSEEDED"):
            patches.append(patch.object(evidence, name, {}))
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        return baseline.build(data, verified, static)

    def test_build_reproduces_the_fixture(self):
        expected, _, _, static = fixture()
        expected["reported"] = {}
        built = self.build(self.census(), static, {"rejection": {"Zend/tests/a0.phpt"},
                                                   "dump": {"Zend/tests/a3.phpt": 0}})
        self.assertEqual(built, expected)
        self.assertNotIn("results", json.dumps(built))

    def test_unreviewed_non_pass_is_refused(self):
        _, _, _, static = fixture()
        with self.assertRaises(ValueError):
            self.build(self.census(), static, {"rejection": set(), "dump": {"Zend/tests/a3.phpt": 0}})

    def test_certificate_mismatch_is_refused(self):
        _, _, _, static = fixture()
        with patch.object(baseline.certify, "certificate", lambda d, r: {"revision": "1" * 40}):
            with self.assertRaises(ValueError):
                baseline.build(self.census(), {"revision": "0" * 40}, static)

    @unittest.skipUnless(os.environ.get("PHPC_REACHABILITY_EVIDENCE"),
                         "set PHPC_REACHABILITY_EVIDENCE to the private certified census")
    def test_private_census_reproduces_the_committed_baseline(self):
        root = Path(os.environ["PHPC_REACHABILITY_EVIDENCE"])
        data = evidence.decode((root / "census.json").read_bytes())
        verified = evidence.decode((root / "verified.json").read_bytes())
        _, _, _, static = reachability.collect(root / "php-src")
        built = json.dumps(baseline.build(data, verified, static), indent=2) + "\n"
        self.assertEqual(built, reachability.BASELINE.read_text())


class AnalyzeTests(unittest.TestCase):
    def test_every_path_lands_once(self):
        output = run(*fixture())
        paths = lines_of(output, "path")
        self.assertEqual(sum(int(fields[0]) for fields in paths.values()), 12)
        self.assertEqual(paths["strict-pass"][0], "2")
        self.assertEqual(paths["certified-harness-error:compile-rejection"][0], "1")
        self.assertEqual(paths["certified-expectation-only:relocated-length"][0], "1")
        self.assertEqual(paths["pending:compile-diagnostic"][0], "1")
        self.assertEqual(paths["static-review:filesystem"][0], "1")
        self.assertEqual(paths["static-review:sections"][0], "1")
        self.assertEqual(paths["static-blocked:driver-header"][0], "1")
        self.assertEqual(paths["static-blocked:ini"][0], "1")
        self.assertEqual(paths["static-blocked:library-extension"][0], "1")

    def test_bounds_are_separate_from_scenarios(self):
        output = run(*fixture())
        bound, reported = lines_of(output, "bound"), lines_of(output, "reported")
        scenario = lines_of(output, "scenario")
        # Only the certified compile rejection is rigorous. The pending one is reported.
        self.assertEqual(bound["strict-max"][0], "11")
        self.assertEqual(reported["strict-max"][0], "10")
        # Static tiers remove three blocked paths in a scenario only.
        self.assertEqual(scenario["strict-max-if-static-blocked-stay"][0], "7")
        self.assertEqual(scenario["compile-signal-unmeasured"],
                         ["2", "static-open", "1", "expected-rejections", "2", "static-open-expected", "1"])
        self.assertEqual(scenario["strict-max-if-signal"][0], "8")
        self.assertEqual(scenario["compile-signal"][:2], ["certified", "1"])

    def test_no_credit_outcomes_lower_the_bound(self):
        baseline_, registered, pending, static = fixture()
        certificate = baseline_["certificate"]
        certificate["counts"].update(expectation_only=0, xfail=1)
        certificate["selections"]["one"].pop("expectation_only")
        certificate["selections"]["one"]["xfail"] = 1
        certificate["evidence"] = {"xfail": {"upstream-xfail": 1},
                                   "harness_error": {"invalid-utf8": 1}}
        certificate["compile_signal"].update(flagged_rejection=0)
        output = run(baseline_, registered, pending, static)
        bound = lines_of(output, "bound")
        # A phpc refusal of a valid script is fixable. An upstream XFAIL never earns credit.
        self.assertEqual((bound["certified-compile-rejections"], bound["certified-no-credit"]),
                         (["0"], ["1"]))
        self.assertEqual(bound["strict-max"][0], "11")
        self.assertIn("plan certified-fixable 1 harness-error 1\n", output)

    def test_calibration_is_bound_to_certified_classes(self):
        baseline_, registered, pending, static = fixture()
        static["Zend/tests/a1.phpt"] = static["Zend/tests/a1.phpt"]._replace(tier="review",
                                                                             reasons=("clock",))
        with self.assertRaises(ValueError):
            run(baseline_, registered, pending, static)
        output = run(*fixture())
        self.assertIn("calibration ready certified 2 pass 2 100.000000%\n", output)

    def test_plan_and_batches(self):
        output = run(*fixture())
        self.assertIn("plan target 10860 90500.000000% strict-now 2 needs 10858\n", output)
        self.assertIn("plan certified-fixable 1 expectation-only 1\n", output)
        # Only the unsignaled INI review case is eligible, and it is unscoped.
        self.assertIn("plan scope-batches 0 paths 0 estimate 0\n", output)
        self.assertIn("plan unscoped-eligible paths 1 estimate 0\n", output)

    def test_unlocks_accumulate_from_the_cheapest_category(self):
        output = run(*fixture())
        unlock = {line.split()[2]: line.split()[3:] for line in output
                  if line.startswith("static-unlock category")}
        self.assertEqual(unlock["driver-header"], ["primary", "1", "sole", "1", "cumulative", "1"])
        self.assertEqual(unlock["ini"], ["primary", "1", "sole", "0", "cumulative", "2"])
        self.assertEqual(unlock["platform"][-1], "3")
        self.assertIn("static-unlock reason extension:intl library-extension sole 1\n", output)

    def test_registry_growth_is_reported_not_refused(self):
        baseline_, registered, pending, static = fixture()
        registered["new"] = {"Zend/tests/bug1.phpt"}
        pending = {"later": Manifest("c" * 64, frozenset({"Zend/tests/bug2.phpt"}))}
        paths = lines_of(run(baseline_, registered, pending, static), "path")
        self.assertEqual(paths["registered-uncertified"][0], "1")
        self.assertEqual(paths["pending:unreported"][0], "1")
        self.assertEqual(paths["pending:pass"][0], "0")

    def test_same_size_certified_substitution_is_refused(self):
        baseline_, registered, pending, static = fixture()
        with self.assertRaises(ValueError):
            run(baseline_, registered, pending, static, {"one": "c" * 64})
        with self.assertRaises(ValueError):
            run(baseline_, {"other": registered["one"]}, pending, static)
        registered["one"] = set(sorted(registered["one"])[:3])
        with self.assertRaises(ValueError):
            run(baseline_, registered, pending, static)

    def test_same_size_pending_substitution_earns_no_reported_result(self):
        baseline_, registered, pending, static = fixture()
        changed = {"later": pending["later"]._replace(sha256="c" * 64)}
        output = run(baseline_, registered, changed, static)
        paths = lines_of(output, "path")
        self.assertEqual((paths["pending:unreported"][0], paths["pending:pass"][0]), ("2", "0"))
        self.assertIn(f"input pending later paths 2 sha256 {'c' * 64} reported no\n", output)
        before = lines_of(run(*fixture()), "input")["all"]
        self.assertNotEqual(lines_of(output, "input")["all"], before)

    def test_partition_mismatch_is_refused(self):
        baseline_, registered, pending, static = fixture()
        del static["Zend/tests/b.phpt"]
        with self.assertRaises(ValueError):
            run(baseline_, registered, pending, static)


class BatchTests(unittest.TestCase):
    def test_proposals_are_disjoint_ordered_and_capped(self):
        cases = [Case(f"Zend/tests/type_declarations/r{i:03}.phpt", "ready", (), False) for i in range(170)]
        cases += [Case("Zend/tests/type_declarations/s.phpt", "review", ("section:SKIPIF",), False),
                  Case("Zend/tests/type_declarations/n.phpt", "review", ("network",), False),
                  Case("Zend/tests/type_declarations/x.phpt", "ready", (), True),
                  Case("Zend/tests/type_declarations/m.phpt", "review", ("memory",), False),
                  Case("ext/opcache/tests/o.phpt", "ready", (), False)]
        registered = {"zend-type-declarations": set(), "zend-type-declarations-2": set()}
        proposals = reachability.batches(cases, registered)
        self.assertEqual([(name, scope, len(members)) for name, scope, members in proposals],
                         [("zend-type-declarations-3", "zend-type-declarations", 160),
                          ("zend-type-declarations-4", "zend-type-declarations", 12)])
        # Ready first, then the least environment-dependent review flags.
        self.assertEqual([case.path.rsplit("/", 1)[1] for case in proposals[1][2][-2:]],
                         ["s.phpt", "m.phpt"])
        paths = [case.path for _, _, members in proposals for case in members]
        self.assertEqual(len(paths), len(set(paths)))
        names = {case.path for _, _, members in proposals for case in members}
        self.assertFalse(names & {"Zend/tests/type_declarations/n.phpt",
                                  "Zend/tests/type_declarations/x.phpt", "ext/opcache/tests/o.phpt"})
        self.assertEqual(reachability.proposal("zend-type-declarations-4", cases, registered),
                         sorted(case.path for case in proposals[1][2]))
        with self.assertRaises(ValueError):
            reachability.proposal("zend-type-declarations-5", cases, registered)
        self.assertEqual(reachability.batches(cases, {})[0][0], "zend-type-declarations")
        # Every proposed name is a canonical numbered batch that its scope owns.
        for name, scope, _ in proposals:
            self.assertEqual(scopes.owner(name), scope)


class PendingTests(unittest.TestCase):
    def test_manifests_are_checked_against_the_release(self):
        pins = {"Zend/tests/a.phpt": "1" * 64, "Zend/tests/b.phpt": "2" * 64}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "later" / f"php-{reachability.VERSION}.sha256"
            manifest.parent.mkdir()
            registered_manifest = root / "known" / manifest.name
            registered_manifest.parent.mkdir()
            registered_manifest.write_text(f"{'2' * 64}  Zend/tests/b.phpt\n")
            policy = evidence.SELECTIONS["upstream"]._replace(manifest=registered_manifest)
            with patch.object(reachability, "SHARDS", root), \
                    patch.dict(evidence.SELECTIONS, {"known": policy}, clear=True):
                manifest.write_text(f"{'1' * 64}  Zend/tests/a.phpt\n")
                text = f"{'1' * 64}  Zend/tests/a.phpt\n"
                self.assertEqual(reachability.pending_manifests(pins, {"known": {"Zend/tests/b.phpt"}}),
                                 {"later": Manifest(hashlib.sha256(text.encode()).hexdigest(),
                                                    frozenset({"Zend/tests/a.phpt"}))})
                for text in (f"{'3' * 64}  Zend/tests/a.phpt\n", f"{'2' * 64}  Zend/tests/b.phpt\n", ""):
                    manifest.write_text(text)
                    with self.assertRaises(ValueError):
                        reachability.pending_manifests(pins, {"known": {"Zend/tests/b.phpt"}})


class SnapshotTests(unittest.TestCase):
    def test_snapshot_partitions_the_release(self):
        header, rows = records()
        total = int(header[3])
        paths = {row[1]: int(row[2]) for row in rows if row[0] == "path"}
        self.assertEqual(sum(paths.values()), total)
        values = {(row[0], row[1]): int(row[2]) for row in rows
                  if row[0] in ("bound", "reported", "scenario") and row[2].isdigit()}
        rejections = values["bound", "certified-compile-rejections"]
        self.assertEqual(rejections, sum(count for name, count in paths.items()
                                         if name.split(":")[-1] in reachability.REJECTION_GROUPS))
        no_credit = values["bound", "certified-no-credit"]
        never = ("certified-xfail:", "certified-diagnostic-only:")
        self.assertEqual(no_credit, sum(count for name, count in paths.items() if name.startswith(never)))
        self.assertEqual(values["bound", "strict-max"], total - rejections - no_credit)
        certified = sum(count for name, count in paths.items()
                        if name == "strict-pass" or name.startswith("certified-"))
        self.assertEqual(certified - values["bound", "strict-now"] - rejections - no_credit,
                         int(next(row for row in rows if row[:2] == ["plan", "certified-fixable"])[2]))
        self.assertEqual(values["reported", "strict-max"], values["bound", "strict-max"]
                         - values["reported", "compile-rejections"] - values["reported", "driver-refusals"])
        blocked = sum(count for name, count in paths.items() if name.startswith("static-blocked:"))
        self.assertEqual(values["scenario", "strict-max-if-static-blocked-stay"],
                         values["reported", "strict-max"] - blocked)
        unlocks = [row for row in rows if row[:2] == ["static-unlock", "category"]]
        self.assertEqual([row[2] for row in unlocks], list(reachability.CATEGORIES))
        self.assertEqual(int(unlocks[-1][-1]), blocked)
        for row in unlocks:
            self.assertEqual(int(row[4]), paths["static-blocked:" + row[2]])
        suites = [row for row in rows if row[0] == "suite"]
        self.assertEqual(sum(int(row[3]) for row in suites), total)
        scopes = [row[1] for row in rows if row[0] == "scope"]
        self.assertEqual(scopes, [scope.name for scope in candidates.SCOPES])

    def test_snapshot_batches_cover_each_scope_once(self):
        _, rows = records()
        eligible = {row[1]: int(row[-1]) for row in rows if row[0] == "scope"}
        batches = [row for row in rows if row[0] == "batch"]
        taken = Counter()
        for row in batches:
            fields = dict(zip(row[2::2], row[3::2]))
            self.assertLessEqual(int(fields["paths"]), reachability.BATCH)
            self.assertEqual(int(fields["paths"]), int(fields["ready"]) + int(fields["review"]))
            taken[fields["scope"]] += int(fields["paths"])
        self.assertEqual(taken, +Counter(eligible))
        self.assertEqual(len({row[1] for row in batches}), len(batches))
        plan = {row[1]: row[2:] for row in rows if row[0] == "plan"}
        self.assertEqual(plan["scope-batches"][:3], [str(len(batches)), "paths", str(sum(taken.values()))])
        self.assertEqual(int(plan["scope-batches"][-1]), int(dict(zip(batches[-1][2::2],
                                                                      batches[-1][3::2]))["cumulative"]))
        self.assertEqual(int(plan["target"][-1]),
                         reachability.TARGET - int(next(row for row in rows if row[1] == "strict-now")[2]))

    def test_snapshot_batches_are_owned(self):
        _, rows = records()
        batches = {row[1]: dict(zip(row[2::2], row[3::2])) for row in rows if row[0] == "batch"}
        self.assertEqual(len(batches), 23)
        for name, fields in batches.items():
            self.assertEqual((fields["owner"], scopes.owner(name)), ("yes", fields["scope"]), name)
            self.assertNotIn(name, evidence.SELECTIONS)
        # The recommended next batch: 160 ready Zend language tests, bound to their path list.
        first = batches["zend-features-a-m-3"]
        self.assertEqual((first["scope"], first["paths"], first["ready"], first["review"], first["sha256"]),
                         ("zend-features-a-m", "160", "160", "0",
                          "ea3f6ce472dcb5c8fc41a93ee8d06e8d7683c6c2de78cb240021a732ba81dfec"))

    def test_snapshot_identifies_its_inputs(self):
        baseline = reachability.load_baseline()
        _, rows = records()
        certificate = next(row for row in rows if row[0] == "certificate")
        self.assertEqual(certificate[2], baseline["certificate"]["revision"])
        canonical = json.dumps(baseline, sort_keys=True, separators=(",", ":")).encode()
        inputs = [line for line in SNAPSHOT.read_text().splitlines(keepends=True)
                  if line.startswith("input ")]
        self.assertEqual(inputs[0].split()[-1], hashlib.sha256(canonical).hexdigest())
        self.assertEqual(inputs[-1].split()[-1], hashlib.sha256("".join(inputs[:-1]).encode()).hexdigest())
        pending = {line.split()[2]: line.split()[6] for line in inputs if line.startswith("input pending")}
        for name, digest in pending.items():
            self.assertEqual(baseline["reported"][name]["sha256"], digest, name)
        paths = {row[1]: int(row[2]) for row in rows if row[0] == "path"}
        self.assertEqual(paths["strict-pass"], baseline["certificate"]["counts"]["pass"])
        calibration = next(row for row in rows if row[:2] == ["scenario", "compile-signal"])
        flagged = str(baseline["certificate"]["compile_signal"]["flagged"])
        self.assertEqual((calibration[3], calibration[5]), (flagged, flagged))


if __name__ == "__main__":
    unittest.main()
