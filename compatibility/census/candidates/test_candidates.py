"""Synthetic PHPT bytes and the frozen summary. No PHP installation or execution."""
import hashlib
from pathlib import Path
import re
import unittest
from unittest.mock import patch

import candidates
from candidates import classify, scope_of
import evidence
import inventory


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


class FrozenTests(unittest.TestCase):
    def test_denominators(self):
        header, groups = frozen()
        commit, total = inventory.RELEASES[candidates.VERSION]
        paths = set()
        for policy in evidence.SELECTIONS.values():
            paths.update(line.split("  ", 1)[1] for line in policy.manifest.read_text().splitlines())
        self.assertEqual(header, ["php-8.4.29", commit, "paths", str(total), "measured",
                                  str(len(paths)), "candidates", str(total - len(paths))])
        self.assertEqual(len(paths), 8073)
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
