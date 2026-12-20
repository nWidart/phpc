"""Synthetic PHPT bytes and the frozen summary. No PHP installation or execution."""
from collections import Counter
import hashlib
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import candidates
from candidates import classify, scope_of
import evidence
import inventory
import scopes


def phpt(body=b"--FILE--\n<?php echo 1;\n--EXPECT--\n1\n", extra=b""):
    return b"--TEST--\nsynthetic\n" + extra + body


def frozen():
    text = (candidates.HERE / f"php-{candidates.VERSION}.candidates").read_text()
    header, *lines = text.splitlines()
    groups = {}
    for line in lines:
        kind, name, *fields = line.split()
        groups.setdefault(kind, {})[name] = fields
    return header.split(), groups


def counts(fields):
    return {key: int(value) for key, value in zip(fields, fields[1:]) if value.isdigit()}


class ClassifyTests(unittest.TestCase):
    def test_plain_program_is_ready(self):
        self.assertEqual(classify("Zend/tests/a.phpt", phpt()), ("ready", ()))

    def test_literal_expectf_percent_text_is_ready(self):
        # PHP 8.4.29 run-tests.php matches unknown percent sequences literally.
        source = phpt(b'--FILE--\n<?php echo "%n$ %E6 %X";\n--EXPECTF--\n%n$ %E6 %X\n')
        self.assertEqual(classify("Zend/tests/a.phpt", source), ("ready", ()))

    def test_review_flags_sections_and_environment_access(self):
        source = phpt(b"--FILE--\n<?php include __DIR__ . '/x.inc'; mt_rand(); sleep(1);\n"
                      b"--EXPECT--\n\n", b"--SKIPIF--\n<?php\n--INI--\nprecision=14\n")
        self.assertEqual(classify("Zend/tests/a.phpt", source),
                         ("review", ("clock", "filesystem", "include", "random",
                                     "section:INI", "section:SKIPIF")))
        external = b"--TEST--\nx\n--FILE_EXTERNAL--\nx.inc\n--EXPECT--\n\n"
        self.assertEqual(classify("tests/a.phpt", external), ("review", ("section:FILE_EXTERNAL",)))

    def test_blockers_follow_the_driver_and_sdk_profile(self):
        cases = {
            ("ext/intl/tests/a.phpt", phpt()): "extension:intl",
            ("sapi/fpm/tests/a.phpt", phpt()): "sapi:fpm",
            ("Zend/tests/a.phpt", phpt(extra=b"--EXTENSIONS--\nzend_test\n")): "extension:zend_test",
            ("Zend/tests/a.phpt", phpt(extra=b"--SKIPIF--\n<?php if (!extension_loaded('gmp')) die('skip');\n")):
                "extension:gmp",
            ("Zend/tests/a.phpt", phpt(extra=b"--POST--\na=1\n")): "unsupported-section:POST",
            ("Zend/tests/a.phpt", phpt(extra=b"--INI--\nphar.readonly=0\n")):
                "ini:INI_directive_phar.readonly",
            ("Zend/tests/a.phpt", phpt(extra=b"--ENV--\nPATH=/\n")): "env:ENV_variable_PATH",
            ("Zend/tests/a.phpt", phpt(b"--FILE--\n<?php\n")): "driver:need_FILE_and_exactly_one_expectation",
            ("Zend/tests/a.phpt", phpt(b"--FILE--\n<?php\n--EXPECTF--\n%r.*\n")):
                "driver:unclosed_EXPECTF_r",
        }
        for (path, data), expected in cases.items():
            with self.subTest(expected=expected):
                tier, reasons = classify(path, data)
                self.assertEqual(tier, "blocked")
                self.assertIn(expected, reasons)
                self.assertTrue(all(re.fullmatch(r"[A-Za-z0-9_.:+=-]+", r) for r in reasons))
        self.assertEqual(classify("ext/standard/tests/a.phpt", phpt(extra=b"--EXTENSIONS--\nmbstring\n")),
                         ("ready", ()))


class ScopeTests(unittest.TestCase):
    def test_first_match_partition(self):
        expected = {
            "Zend/tests/bug59999.phpt": "zend-bugs-low",
            "Zend/tests/bug60000_2.phpt": "zend-bugs-high",
            "Zend/tests/bug_debug.phpt": "zend-direct-a-e",
            "Zend/tests/traits/bug55214.phpt": "zend-features-n-z",
            "Zend/tests/gh10014.phpt": "zend-gh-issues",
            "Zend/tests/foreach_005.phpt": "zend-direct-f-z",
            "Zend/tests/type_declarations/a.phpt": "zend-type-declarations",
            "Zend/tests/attributes/a.phpt": "zend-features-a-m",
            "ext/standard/tests/array/bug1.phpt": "array-extra",
            "ext/standard/tests/array/sub/a.phpt": "array-extra",
            "ext/standard/tests/strings/a.phpt": "strings-extra",
            "ext/standard/tests/math/a.phpt": "standard-values",
            "ext/standard/tests/file/a.phpt": "unscoped",
            "ext/json/tests/a.phpt": "core-extensions",
            "tests/lang/a.phpt": "php-language",
            "sapi/cli/tests/a.phpt": "unscoped",
        }
        for path, name in expected.items():
            with self.subTest(path=path):
                self.assertEqual(scope_of(path), name)

    def test_scope_definitions(self):
        names = [scope.name for scope in candidates.SCOPES]
        self.assertEqual(len(names), len(set(names)))
        self.assertNotIn("unscoped", names)
        self.assertEqual({s.issue: s.name for s in candidates.SCOPES if s.issue != "-"},
                         {"#315": "zend-bugs-low", "#316": "zend-bugs-high",
                          "#317": "array-extra", "#318": "strings-extra"})
        for scope in candidates.SCOPES:
            self.assertTrue(scope.prefixes and all(p.endswith("/") for p in scope.prefixes))
            # Each scope supplied one registered selection limited to its pool.
            policy = evidence.SELECTIONS[scope.name]
            self.assertEqual(policy.scopes, scope.prefixes)
            self.assertIn(scope.name, evidence.SCOPED)


class InputTests(unittest.TestCase):
    def test_blob_bytes_must_match_pins(self):
        data = phpt()
        pins = {"Zend/tests/a.phpt": hashlib.sha256(data).hexdigest()}
        batch = b"0" * 40 + b" blob %d\n" % len(data) + data + b"\n"
        with patch.object(inventory, "git", return_value=batch):
            self.assertEqual(list(candidates.blobs(".", pins, list(pins))), [("Zend/tests/a.phpt", data)])
        for bad in (batch.replace(b"echo 1", b"echo 2"), batch + b"extra", batch[:-1]):
            with patch.object(inventory, "git", return_value=bad), self.assertRaises(ValueError):
                list(candidates.blobs(".", pins, list(pins)))

    def test_summary_requires_partition_and_is_stable(self):
        commit, total = inventory.RELEASES[candidates.VERSION]
        pins = {f"Zend/tests/{i}.phpt": "a" * 64 for i in range(total)}
        claimed = set(list(pins)[:10])
        rows = [candidates.Candidate(p, pins[p], "ready", ()) for p in sorted(set(pins) - claimed)]
        text = candidates.summary(pins, claimed, rows)
        self.assertTrue(text.startswith(f"php-8.4.29 {commit} paths {total} measured 10 ".encode()))
        self.assertEqual(text, candidates.summary(pins, claimed, rows))
        with self.assertRaisesRegex(ValueError, "partition"):
            candidates.summary(pins, claimed, rows[1:])


class SecondBatchTests(unittest.TestCase):
    """The pre-registration check of numbered batches against synthetic pools.

    All twelve second batches are registered now. These tests remove them from
    the registry in memory, as it stood before registration, to keep the check
    that admitted them. The same check admits later numbered batches.
    """

    def setUp(self):
        registry = patch.dict(evidence.SELECTIONS, {
            name: policy for name, policy in evidence.SELECTIONS.items() if name not in scopes.SECOND_BATCHES},
            clear=True)
        registry.start()
        self.addCleanup(registry.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        paths = ["Zend/tests/bug1.phpt", "Zend/tests/bug2.phpt", "Zend/tests/bug3.phpt",
                 "Zend/tests/bug60001.phpt", "ext/date/tests/a.phpt", "Zend/tests/bug4.phpt"]
        self.pins = {path: hashlib.sha256(path.encode()).hexdigest() for path in paths}
        # bug4 is already measured, so it is no longer a candidate.
        self.candidates = [candidates.Candidate(path, self.pins[path], tier, ())
                           for path, tier in zip(paths[:5], ("ready", "review", "ready", "ready", "blocked"))]

    def policy(self, name, *paths, size=None, pins=None):
        raw = "".join(f"{(pins or self.pins)[path]}  {path}\n" for path in paths).encode()
        manifest = self.tmp / f"{name}.sha256"
        manifest.write_bytes(raw)
        return candidates.batch_policy(name, str(manifest), str(size or len(paths)),
                                       hashlib.sha256(raw).hexdigest())

    def consume(self, **batches):
        return candidates.consume(self.pins, self.candidates, batches).decode()

    def test_numbered_names_own_their_original_scope(self):
        names = {scope.name for scope in scopes.SCOPES}
        for scope in scopes.SCOPES:
            self.assertEqual(scopes.owner(scope.name), scope.name)
            self.assertIsNone(scopes.batch(scope.name))
        # The frozen second batches keep their owners.
        self.assertEqual(len(scopes.SECOND_BATCHES), 12)
        for name, scope in scopes.SECOND_BATCHES.items():
            self.assertEqual((name, scopes.owner(name)), (scope + "-2", scope))
            self.assertIn(scope, names)
        for name, scope in (("zend-bugs-low-3", "zend-bugs-low"), ("strings-extra-2", "strings-extra"),
                            ("zend-direct-a-e-9", "zend-direct-a-e"), ("xml-family-10", "xml-family"),
                            ("zend-features-a-m-3", "zend-features-a-m"), ("date-extra-160", "date-extra")):
            with self.subTest(name=name):
                self.assertEqual((scopes.batch(name), scopes.owner(name)), (scope, scope))
                self.assertEqual(evidence.scoped(name, 1, "0" * 64).scopes, evidence.SELECTIONS[scope].scopes)
                self.assertEqual(evidence.scoped(name, 1, "0" * 64).manifest.parent.name, name)
        for name in ("zend-bugs-low-1", "zend-bugs-low-0", "zend-bugs-low-02", "zend-bugs-low-2-2",
                     "zend-bugs-low2", "zend-bugs-low-", "zend-bugs-low--2", "zend-bugs-low-+2",
                     "zend-bugs-low- 2", "zend-bugs-low-2 ", "zend-bugs-low-2\n", "zend-bugs-low-\u0663",
                     "zend-bugs-low-\uff12", "zend-bugs-low-2a", "zend-bugs-low-x", "Zend-bugs-low-2",
                     "zend-bugs-lo-2", "upstream-2", "zend-calls-2", "unscoped-2", "all-2", "-2",
                     "zend-calls", "unscoped", ""):
            with self.subTest(name=name):
                self.assertIsNone(scopes.owner(name))
                with self.assertRaisesRegex(ValueError, "no candidate scope owns"):
                    evidence.scoped(name, 1, "0" * 64)
                with self.assertRaisesRegex(ValueError, "unknown numbered batch"):
                    candidates.batch_policy(name, "x", "1", "0" * 64)

    def test_ambiguous_scope_names_are_refused(self):
        self.assertEqual(scopes.names(scopes.SCOPES), scopes.NAMES)
        for names in (("a", "a"), ("a", "a-2"), ("a-b", "a-b-10"), ("a-1",)):
            with self.subTest(names=names), self.assertRaisesRegex(ValueError, "must not end in a number"):
                scopes.names([scopes.Scope(name, "-", ("x/",)) for name in names])

    def test_batches_consume_their_pools_without_registration(self):
        text = self.consume(**{"zend-bugs-low-2": self.policy(
            "zend-bugs-low-2", "Zend/tests/bug1.phpt", "Zend/tests/bug2.phpt")})
        sha = self.policy("zend-bugs-low-2", "Zend/tests/bug1.phpt", "Zend/tests/bug2.phpt").sha256
        self.assertEqual(text, f"batch zend-bugs-low-2 scope zend-bugs-low cases 2 ready 1 review 1 "
                               f"blocked 0 sha256 {sha}\n"
                               "scope zend-bugs-low pool 3 consumed 2 remaining 1\n"
                               "candidates 5 consumed 2 remaining 3\n")
        self.assertNotIn("zend-bugs-low-2", evidence.SELECTIONS)

    def test_each_scope_consumes_the_union_of_its_batches(self):
        batches = {"zend-bugs-low-2": self.policy("zend-bugs-low-2", "Zend/tests/bug1.phpt"),
                   "zend-bugs-low-3": self.policy("zend-bugs-low-3", "Zend/tests/bug3.phpt"),
                   "date-extra-2": self.policy("date-extra-2", "ext/date/tests/a.phpt")}
        lines = self.consume(**batches).splitlines()
        self.assertIn("batch zend-bugs-low-3 scope zend-bugs-low cases 1 ready 1 review 0 blocked 0 "
                      f"sha256 {batches['zend-bugs-low-3'].sha256}", lines)
        self.assertEqual(lines[-3:], ["scope zend-bugs-low pool 3 consumed 2 remaining 1",
                                      "scope date-extra pool 1 consumed 1 remaining 0",
                                      "candidates 5 consumed 3 remaining 2"])
        batches["zend-bugs-low-3"] = self.policy("zend-bugs-low-3", "Zend/tests/bug1.phpt")
        with self.assertRaisesRegex(ValueError, "overlapping batch zend-bugs-low-3"):
            self.consume(**batches)

    def test_later_batches_follow_first_match_and_registration(self):
        # The first-match rule sends bug60001 to zend-bugs-high, whatever the batch number.
        with self.assertRaisesRegex(ValueError, "out-of-scope pin for zend-bugs-low-4"):
            self.consume(**{"zend-bugs-low-4": self.policy("zend-bugs-low-4", "Zend/tests/bug60001.phpt")})
        with self.assertRaisesRegex(ValueError, "out-of-scope pin for date-extra-3"):
            self.consume(**{"date-extra-3": self.policy("date-extra-3", "Zend/tests/bug1.phpt")})
        text = self.consume(**{"zend-bugs-high-3": self.policy("zend-bugs-high-3", "Zend/tests/bug60001.phpt")})
        self.assertIn("scope zend-bugs-high pool 1 consumed 1 remaining 0\n", text)
        # Once registered, a numbered batch's pins are measured, so no later batch can claim them.
        policy = self.policy("zend-bugs-low-3", "Zend/tests/bug1.phpt")
        with patch.dict(evidence.SELECTIONS, {"zend-bugs-low-3": policy}):
            with self.assertRaisesRegex(ValueError, "not an unregistered numbered batch"):
                self.consume(**{"zend-bugs-low-3": policy})

    def test_batches_reject_scope_pin_count_and_pool_changes(self):
        altered = dict(self.pins, **{"Zend/tests/bug1.phpt": "f" * 64})
        cases = (
            # The first-match rule sends bug60001 to zend-bugs-high.
            ((dict(), "Zend/tests/bug60001.phpt"), "out-of-scope pin"),
            ((dict(), "ext/date/tests/a.phpt"), "out-of-scope pin"),
            ((dict(), "Zend/tests/bug4.phpt"), "not a remaining candidate"),
            ((dict(pins=altered), "Zend/tests/bug1.phpt"), "invalid reviewed pin"),
            ((dict(), "Zend/tests/bug1.phpt", "Zend/tests/bug1.phpt"), "invalid reviewed pin"),
            ((dict(size=2), "Zend/tests/bug1.phpt"), "incomplete reviewed manifest"),
        )
        for (options, *paths), error in cases:
            with self.subTest(paths=paths, error=error), self.assertRaisesRegex(ValueError, error):
                self.consume(**{"zend-bugs-low-2": self.policy("zend-bugs-low-2", *paths, **options)})
        policy = self.policy("zend-bugs-low-2", "Zend/tests/bug1.phpt")
        policy.manifest.write_bytes(policy.manifest.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "changed manifest"):
            self.consume(**{"zend-bugs-low-2": policy})
        for size, sha256 in (("0", "0" * 64), ("01", "0" * 64), ("x", "0" * 64), ("1", "0" * 63),
                             ("1", "A" * 64)):
            with self.subTest(size=size, sha256=sha256), self.assertRaisesRegex(ValueError, "case count"):
                candidates.batch_policy("zend-bugs-low-2", "x", size, sha256)

    def test_registered_selections_are_not_batches(self):
        policy = self.policy("zend-bugs-low-2", "Zend/tests/bug1.phpt")
        with patch.dict(evidence.SELECTIONS, {"zend-bugs-low-2": policy}):
            with self.assertRaisesRegex(ValueError, "not an unregistered numbered batch"):
                self.consume(**{"zend-bugs-low-2": policy})
        with self.assertRaisesRegex(ValueError, "not an unregistered numbered batch"):
            self.consume(**{"zend-bugs-low": policy})


class FrozenTests(unittest.TestCase):
    def test_denominators(self):
        header, groups = frozen()
        commit, total = inventory.RELEASES[candidates.VERSION]
        paths = set()
        for policy in evidence.SELECTIONS.values():
            paths.update(line.split("  ", 1)[1] for line in policy.manifest.read_text().splitlines())
        self.assertEqual(header, ["php-8.4.29", commit, "paths", str(total), "measured",
                                  str(len(paths)), "candidates", str(total - len(paths))])
        # 60 first selections (8,073 paths) and twelve second batches (1,507 paths).
        self.assertEqual((len(evidence.SELECTIONS), len(paths), total - len(paths)), (72, 9580, 12140))
        self.assertLessEqual(set(scopes.SECOND_BATCHES), evidence.SELECTIONS.keys())
        # The numbered rule leaves every registered owner as before: 19 scope
        # selections, the twelve second batches and 41 selections without a scope.
        owners = {name: scopes.owner(name) for name in evidence.SELECTIONS}
        self.assertEqual(owners, {name: name if name in scopes.NAMES else scopes.SECOND_BATCHES.get(name)
                                  for name in evidence.SELECTIONS})
        self.assertEqual(Counter(map(bool, owners.values())), Counter({True: 31, False: 41}))
        remaining = int(header[-1])
        self.assertEqual(sum(counts(f)["pool"] for f in groups["scope"].values()), remaining)
        self.assertEqual(sum(counts(f)["candidates"] for f in groups["suite"].values()), remaining)
        self.assertEqual(list(groups["scope"]), [s.name for s in candidates.SCOPES] + ["unscoped"])
        for fields in list(groups["scope"].values()) + list(groups["suite"].values()):
            c = counts(fields)
            self.assertEqual(c["ready"] + c["review"] + c["blocked"], c.get("pool", c.get("candidates")))

    def test_registered_scope_selections_left_their_pools(self):
        _, groups = frozen()
        for name, fields in groups["scope"].items():
            if name == "unscoped":
                continue
            policy = evidence.SELECTIONS[name]
            pins = [line.split("  ", 1)[1] for line in policy.manifest.read_text().splitlines()]
            self.assertEqual(len(pins), policy.size)
            self.assertTrue(all(scope_of(path) == name for path in pins), name)
            self.assertGreater(counts(fields)["pool"], 0)


if __name__ == "__main__":
    unittest.main()
