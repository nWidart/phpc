"""Synthetic Git inputs and driver reports. No PHP installation or execution."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import evidence
import inventory
from verdicts import totals, verdict


VERSION = "8.4.29"
REVISION = "a" * 40
COMPILER = "b" * 64


class InventoryTests(unittest.TestCase):
    def test_git_object_identity_and_count(self):
        blob = b"synthetic\0\n"
        oid = hashlib.sha1(b"blob %d\0" % len(blob) + blob).hexdigest().encode()
        record = b"100755 blob " + oid + b"\tsapi/cli/a.phpt\0"
        tree = record + record.replace(b"sapi/cli", b"ext/json") + b"ignore.php\0"
        batch = (oid + b" blob %d\n" % len(blob) + blob + b"\n") * 2
        tag = REVISION.encode()
        with patch.dict(inventory.RELEASES, {VERSION: (REVISION, 2)}):
            with patch.object(inventory, "git", side_effect=[tag, tree, batch]):
                pins = inventory.scan(".", VERSION)
                digest = hashlib.sha256(blob).hexdigest()
                self.assertEqual(pins, {"sapi/cli/a.phpt": digest, "ext/json/a.phpt": digest})
            for bad in ([b"0" * 40], [tag, record], [tag, record * 2],
                        [tag, tree.replace(b"100755", b"120000")],
                        [tag, tree, batch.replace(blob, b"X" * len(blob))],
                        [tag, tree, batch[:-1]]):
                with patch.object(inventory, "git", side_effect=bad), self.assertRaises(ValueError):
                    inventory.scan(".", VERSION)

    def test_shards_are_stable_complete_and_bound_to_paths(self):
        paths = ["sapi/fpm/x.phpt", "ext/a/a.phpt", "ext/b/a.phpt", "Zend/z.phpt"]
        paths.extend(f"tests/{i:03}.phpt" for i in range(257))
        pins = dict.fromkeys(paths, COMPILER)
        shards = dict(inventory.shards(pins))
        self.assertEqual(list(shards), ["Zend/001", "ext/a/001", "ext/b/001",
                                       "sapi/fpm/001", "tests/001", "tests/002"])
        self.assertEqual(len(shards["tests/001"].splitlines()), 256)
        self.assertEqual(shards["tests/002"], f"{COMPILER}  tests/256.phpt\n".encode())
        self.assertEqual(shards, dict(inventory.shards(dict(reversed(list(pins.items()))))))
        with tempfile.TemporaryDirectory() as tmp, patch.object(inventory, "HERE", Path(tmp)):
            (Path(tmp) / f"php-{VERSION}.shards").write_bytes(inventory.manifest(VERSION, pins))
            with patch.object(inventory, "scan", return_value=pins):
                self.assertEqual(inventory.inventory(".", VERSION), pins)
                pins["tests/other.phpt"] = pins.pop("tests/256.phpt")
                with self.assertRaisesRegex(ValueError, "frozen"):
                    inventory.inventory(".", VERSION)

    def test_release_digest_reads_one_regular_blob(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            def git(*args):
                return subprocess.run(["git", "-C", tmp, "-c", "user.name=t", "-c", "user.email=t@t",
                                       *args], check=True, capture_output=True).stdout
            git("init", "-q")
            (repo / "Zend/tests").mkdir(parents=True)
            (repo / "Zend/tests/a.inc").write_bytes(b"<?php")
            (repo / "Zend/tests/link.inc").symlink_to("a.inc")
            git("add", "-A")
            git("commit", "-qm", "x")
            commit = git("rev-parse", "HEAD").decode().strip()
            (repo / "Zend/tests/a.inc").write_bytes(b"edited")
            with patch.dict(inventory.RELEASES, {VERSION: (commit, 1)}):
                self.assertEqual(inventory.release_digest(tmp, VERSION, "Zend/tests/a.inc"),
                                 hashlib.sha256(b"<?php").hexdigest())
                for bad in ("Zend/tests", "Zend/tests/missing.inc", "Zend/tests/link.inc",
                            "Zend/tests/*.inc", "Zend/tests/../tests/a.inc", "/Zend/tests/a.inc",
                            "Zend//tests/a.inc", "Zend/tests/a.inc\n"):
                    with self.subTest(path=bad), self.assertRaises((ValueError, subprocess.CalledProcessError)):
                        inventory.release_digest(tmp, VERSION, bad)

    def test_frozen_release_totals(self):
        for version, (commit, count) in inventory.RELEASES.items():
            header, *lines = (inventory.HERE / f"php-{version}.shards").read_text().splitlines()
            self.assertEqual(header, f"php-{version} {commit} {count}")
            self.assertEqual(sum(int(line.split()[1]) for line in lines), count)
            self.assertEqual(len({line.split()[2] for line in lines}), len(lines))


def report(name, rows):
    def counts(field, *keys):
        return {key: sum(r.get(field) == key for r in rows) for key in keys}

    runtime = dict(version=VERSION, os="Linux", machine="x86_64", int_size=8, zts=False,
                   debug=False, modules={"core": VERSION}, libraries={"pcre": "10", "timezone": "1"},
                   php_sha256="1" * 64, php_config_sha256="2" * 64, opcache_sha256="3" * 64)
    sdk = dict(version=f"phpc-{VERSION}-linux-x86_64-v2", runtime=runtime,
               libphpc_sha256="4" * 64, registry_sha256="5" * 64, producer_sha256="6" * 64)
    return dict(php="/private/php", phpc="/private/phpc", root="/private/src", version=VERSION,
                phpc_sha256=COMPILER, compiler_revision=REVISION, runtime=runtime, sdk=sdk,
                local=False, files=False, baseline="sdk", auto_extensions=False,
                jobs=1, timeout=evidence.SELECTIONS[name].timeout, allow_unlimited_memory=False,
                results=[dict(row, verdict=verdict(row)) for row in rows], verdicts=totals(rows),
                modes={m: counts(m, "PASS", "FAIL") for m in evidence.MODES},
                pack_diagnostics=counts("pack_diagnostic", "MATCH", "DIFFER"),
                summary=dict(selected=len(rows), **counts("status", "PASS", "FAIL", "SKIP", "UNSUPPORTED")))


def encode(data):
    return json.dumps(data).encode()


class RegisteredSelectionTests(unittest.TestCase):
    def setUp(self):
        # Use the registered manifests with synthetic outcomes. Only the real
        # import needs a local Git tag to verify the release bytes.
        self.pins = {}
        for policy in evidence.SELECTIONS.values():
            for line in policy.manifest.read_text().splitlines():
                digest, path = line.split("  ", 1)
                self.pins[path] = digest
        self.manifests = evidence.reviewed_manifests(VERSION, self.pins, evidence.SELECTIONS)
        stub = patch.object(evidence, "inventory", return_value=self.pins)
        stub.start()
        self.addCleanup(stub.stop)

    def rows(self, name):
        return [dict(test=path, sha256=digest, status="PASS", stock_exit=0,
                     run="PASS", vm="PASS", embedded="PASS")
                for path, digest in self.manifests[name].items()]

    def test_registered_manifests_are_pinned_and_disjoint(self):
        self.assertEqual(set(self.manifests), set(evidence.SELECTIONS))
        self.assertEqual(sum(map(len, self.manifests.values())) - len(self.pins), 8)

    def test_reviewed_external_source_row(self):
        path = "Zend/tests/php_tag_only.phpt"
        external = evidence.external_source(path)
        self.assertEqual(external.path, "Zend/tests/php_tag_only.inc")
        self.assertEqual(external.sha256, hashlib.sha256(b"<?php").hexdigest())
        row = dict(test=path, sha256=external.phpt_sha256, source_sha256=external.sha256,
                   status="PASS", stock_exit=0, run="PASS", vm="PASS", embedded="PASS")
        self.assertEqual(evidence.classify(row), "pass")
        for bad in (dict(source_sha256="e" * 64), dict(sha256="e" * 64), dict(source_sha256=None)):
            with self.subTest(edit=bad), self.assertRaisesRegex(ValueError, "external source"):
                evidence.classify(dict(row, **bad))
        missing = dict(row)
        del missing["source_sha256"]
        with self.assertRaisesRegex(ValueError, "external source"):
            evidence.classify(missing)
        # Unsupported or skipped runs still need the reviewed dependency.
        with self.assertRaisesRegex(ValueError, "external source"):
            evidence.classify(dict(test=path, sha256=external.phpt_sha256, status="UNSUPPORTED",
                                   reason="missing or symlinked FILE_EXTERNAL"))
        other = self.rows("stdlib")[0]
        with self.assertRaisesRegex(ValueError, "unreviewed external source"):
            evidence.classify(dict(other, source_sha256=external.sha256))
        for unsafe in ("Zend/tests/../php_tag_only.inc", "Zend/php_tag_only.inc",
                       "Zend/tests/sub/php_tag_only.inc", "Zend/tests/php_tag_only.txt"):
            with self.subTest(path=unsafe), patch.dict(evidence.EXTERNAL_SOURCES, {
                    path: external._replace(path=unsafe)}), self.assertRaisesRegex(ValueError, "unsafe"):
                evidence.classify(row)

    def test_import_binds_external_source_to_the_release(self):
        rows = self.rows("stdlib")
        path, digest = rows[0]["test"], rows[0]["sha256"]
        source = "e" * 64
        sibling = path.rpartition("/")[0] + "/source.inc"
        rows[0]["source_sha256"] = source
        trusted = {path: evidence.External(digest, sibling, source)}
        with patch.dict(evidence.EXTERNAL_SOURCES, trusted, clear=True), \
                patch.object(evidence, "release_digest", return_value=source) as release:
            result = evidence.census(VERSION, ".", REVISION, {"stdlib": encode(report("stdlib", rows))})
            self.assertEqual(result["counts"]["pass"], len(rows))
            release.assert_called_once_with(".", VERSION, sibling)
            release.return_value = "f" * 64
            with self.assertRaisesRegex(ValueError, "differs from php-8.4.29"):
                evidence.census(VERSION, ".", REVISION, {"stdlib": encode(report("stdlib", rows))})
            release.return_value = source
            for edit in (dict(source_sha256="f" * 64), dict(source_sha256=source.upper())):
                bad = deepcopy(rows)
                bad[0].update(edit)
                with self.subTest(edit=edit), self.assertRaises(ValueError):
                    evidence.census(VERSION, ".", REVISION, {"stdlib": encode(report("stdlib", bad))})
            bad = deepcopy(rows)
            del bad[0]["source_sha256"]
            with self.assertRaisesRegex(ValueError, "missing or changed external source"):
                evidence.census(VERSION, ".", REVISION, {"stdlib": encode(report("stdlib", bad))})
            bad = deepcopy(rows)
            bad[1]["source_sha256"] = source
            with self.assertRaisesRegex(ValueError, "unreviewed external source"):
                evidence.census(VERSION, ".", REVISION, {"stdlib": encode(report("stdlib", bad))})

    def test_reviewed_php_84_selections_require_complete_reports(self):
        policies = {
            "zend-calls": (100, ("Zend/tests/",)),
            "standard-array": (100, ("ext/standard/tests/array/",)),
            "standard-strings": (100, ("ext/standard/tests/strings/",)),
            "zend-objects": (100, ("Zend/tests/",)),
            "date-values": (86, ("ext/date/tests/",)),
            "language-classes": (149, ("tests/lang/", "tests/classes/")),
            "reflection-symbols": (103, ("ext/reflection/tests/",)),
            "spl-collections": (150, ("ext/spl/tests/",)),
            "standard-math": (57, ("ext/standard/tests/math/",)),
            "bcmath-values": (117, ("ext/bcmath/tests/",)),
            "array-functions": (139, ("ext/standard/tests/array/",)),
            "dom-modern": (145, ("ext/dom/tests/modern/",)),
            "json-filter": (150, ("ext/json/tests/", "ext/filter/tests/")),
            "object-serialization": (87, ("ext/standard/tests/serialize/", "ext/standard/tests/class_object/")),
            "reflection-members": (125, ("ext/reflection/tests/",)),
            "regular-expressions": (136, ("ext/pcre/tests/", "ext/ctype/tests/")),
            "simple-xml": (140, ("ext/simplexml/tests/", "ext/xml/tests/", "ext/xmlreader/tests/", "ext/xmlwriter/tests/")),
            "spl-interfaces": (120, ("ext/spl/tests/",)),
            "string-functions": (153, ("ext/standard/tests/strings/",)),
            "unicode-text": (146, ("ext/mbstring/tests/", "ext/iconv/tests/")),
            "zend-enums": (144, ("Zend/tests/enum/", "Zend/tests/attributes/")),
            "zend-exceptions": (135, ("Zend/tests/try/", "Zend/tests/exception/", "Zend/tests/exceptions/", "Zend/tests/")),
            "zend-generators": (156, ("Zend/tests/generators/", "Zend/tests/fibers/")),
            "zend-types": (148, ("Zend/tests/type_declarations/", "Zend/tests/return_types/")),
            "array-transforms": (160, ("ext/standard/tests/array/",)),
            "class-semantics": (148, ("tests/classes/",)),
            "date-arithmetic": (124, ("ext/date/tests/",)),
            "dom-nodes": (140, ("ext/dom/tests/",)),
            "language-values": (140, ("tests/lang/", "tests/output/")),
            "lazy-objects": (142, ("Zend/tests/lazy_objects/",)),
            "property-hooks": (147, ("Zend/tests/property_hooks/", "Zend/tests/asymmetric_visibility/")),
            "reflection-api": (136, ("ext/reflection/tests/",)),
            "spl-iterators": (142, ("ext/spl/tests/",)),
            "sqlite-values": (74, ("ext/sqlite3/tests/", "ext/pdo_sqlite/tests/")),
            "string-formats": (148, ("ext/standard/tests/strings/",)),
            "trait-composition": (151, ("Zend/tests/traits/", "Zend/tests/attributes/override/")),
            "zend-dimensions": (145, ("Zend/tests/",)),
            "zend-invocation": (148, ("Zend/tests/",)),
            "zend-names": (145, ("Zend/tests/",)),
            "zend-bugs-low": (160, ("Zend/tests/",)),
            "zend-bugs-high": (160, ("Zend/tests/",)),
            "array-extra": (160, ("ext/standard/tests/array/",)),
            "strings-extra": (143, ("ext/standard/tests/strings/",)),
            "zend-gh-issues": (160, ("Zend/tests/",)),
            "zend-direct-a-e": (160, ("Zend/tests/",)),
            "zend-direct-f-z": (160, ("Zend/tests/",)),
            "zend-type-declarations": (157, ("Zend/tests/type_declarations/",)),
            "zend-features-a-m": (147, ("Zend/tests/",)),
            "zend-features-n-z": (154, ("Zend/tests/",)),
            "php-language": (157, ("tests/",)),
            "standard-general": (98, ("ext/standard/tests/general_functions/",)),
            "standard-values": (160, tuple(f"ext/standard/tests/{name}/" for name in (
                "math", "serialize", "url", "password", "class_object", "versioning", "crypt"))),
            "date-extra": (132, ("ext/date/tests/",)),
            "spl-extra": (160, ("ext/spl/tests/",)),
            "dom-extra": (160, ("ext/dom/tests/",)),
            "mbstring-values": (147, ("ext/mbstring/tests/",)),
            "core-extensions": (138, tuple(f"ext/{name}/tests/" for name in (
                "reflection", "hash", "tokenizer", "ctype", "json", "bcmath", "random", "filter"))),
            "xml-family": (138, tuple(f"ext/{name}/tests/" for name in (
                "simplexml", "xml", "xmlreader", "xmlwriter", "libxml"))),
        }
        # Each second batch inherits the prefixes of its original scope.
        policies.update({f"{name}-2": (size, policies[name][1]) for name, size in (
            ("zend-bugs-low", 160), ("zend-bugs-high", 160), ("array-extra", 123), ("zend-direct-f-z", 160),
            ("zend-type-declarations", 143), ("zend-features-a-m", 160), ("zend-features-n-z", 160),
            ("standard-values", 48), ("date-extra", 44), ("spl-extra", 29), ("dom-extra", 160),
            ("core-extensions", 160))})
        self.assertEqual(policies.keys(), self.manifests.keys() - evidence.LEGACY)
        for name, (size, scopes) in policies.items():
            policy = evidence.SELECTIONS[name]
            self.assertEqual((policy.size, policy.scopes, policy.jobs, policy.timeout),
                             (size, scopes, (1,), 30))
            rows = self.rows(name)
            for bad in (rows[:-1], [dict(rows[0], sha256=COMPILER), *rows[1:]]):
                with self.subTest(name=name, size=len(bad)), self.assertRaisesRegex(
                        ValueError, "complete reviewed selection"):
                    evidence.census(VERSION, ".", REVISION, {name: encode(report(name, bad))})

    def test_scopes_exclude_siblings_and_unrelated_files_even_with_valid_pins(self):
        for name, path in (
                ("language-classes", "tests/basic/test.phpt"),
                ("language-classes", "tests/language/test.phpt"),
                ("language-classes", "tests/classes2/test.phpt"),
                ("dom-nodes", "ext/dom/tests/modern/001.phpt"),
                ("zend-dimensions", "Zend/tests/array/nested_key.phpt"),
                ("zend-dimensions", "Zend/tests/call.phpt"),
                ("zend-invocation", "Zend/tests/call_with_offset.phpt"),
                ("zend-names", "Zend/tests/ns_function.phpt"),
                ("zend-names", "Zend/tests/other.phpt"),
                ("zend-exceptions", "Zend/tests/unrelated.phpt"),
                ("zend-exceptions", "Zend/tests/other/throw.phpt"),
                ("zend-exceptions", "Zend/tests/try/nested/catch.phpt"),
                # Each scope selection keeps the first-match rule of its pool.
                ("zend-bugs-low", "Zend/tests/bug60000.phpt"),
                ("zend-bugs-high", "Zend/tests/bug59999.phpt"),
                ("zend-bugs-high", "Zend/tests/gh60000.phpt"),
                ("zend-gh-issues", "Zend/tests/bug12.phpt"),
                ("zend-direct-a-e", "Zend/tests/gh12.phpt"),
                ("zend-direct-a-e", "Zend/tests/foo.phpt"),
                ("zend-direct-f-z", "Zend/tests/abc.phpt"),
                ("zend-direct-f-z", "Zend/tests/sub/foo.phpt"),
                ("zend-features-a-m", "Zend/tests/foo.phpt"),
                ("zend-features-a-m", "Zend/tests/type_declarations/a.phpt"),
                ("zend-features-n-z", "Zend/tests/match/a.phpt"),
                ("php-language", "testsuite/a.phpt"),
                ("standard-values", "ext/standard/tests/array/a.phpt"),
                ("core-extensions", "ext/random/tests2/a.phpt"),
                ("xml-family", "ext/dom/tests/a.phpt")):
            policy = evidence.SELECTIONS[name]
            with self.subTest(path=path), tempfile.TemporaryDirectory() as tmp:
                manifest = Path(tmp) / "pins"
                raw = f"{COMPILER}  {path}\n".encode()
                manifest.write_bytes(raw)
                altered = policy._replace(manifest=manifest, size=1, sha256=hashlib.sha256(raw).hexdigest())
                with patch.dict(evidence.SELECTIONS, {name: altered}):
                    with self.assertRaisesRegex(ValueError, "out-of-scope"):
                        evidence.reviewed(name, VERSION, {path: COMPILER})

    def test_second_batches_keep_their_original_scope_rule(self):
        for name, inside, outside in (
                ("zend-bugs-low-2", "Zend/tests/bug59999.phpt", "Zend/tests/bug60000.phpt"),
                ("zend-features-a-m-2", "Zend/tests/attributes/a.phpt", "Zend/tests/foo.phpt"),
                ("standard-values-2", "ext/standard/tests/math/a.phpt", "ext/standard/tests/array/a.phpt")):
            for path in (inside, outside):
                with self.subTest(name=name, path=path), tempfile.TemporaryDirectory() as tmp:
                    manifest = Path(tmp) / "pins"
                    raw = f"{COMPILER}  {path}\n".encode()
                    manifest.write_bytes(raw)
                    policy = evidence.scoped(name, 1, hashlib.sha256(raw).hexdigest())._replace(
                        manifest=manifest)
                    if path == inside:
                        self.assertEqual(evidence.reviewed(name, VERSION, {path: COMPILER}, policy),
                                         {path: COMPILER})
                    else:
                        with self.assertRaisesRegex(ValueError, "out-of-scope"):
                            evidence.reviewed(name, VERSION, {path: COMPILER}, policy)

    def test_a_registered_second_batch_cannot_reclaim_its_first_batch(self):
        path, digest = next(iter(self.manifests["zend-bugs-low"].items()))
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "pins"
            raw = f"{digest}  {path}\n".encode()
            manifest.write_bytes(raw)
            policy = evidence.scoped("zend-bugs-low-2", 1, hashlib.sha256(raw).hexdigest())
            with patch.dict(evidence.SELECTIONS, {"zend-bugs-low-2": policy._replace(manifest=manifest)}):
                with self.assertRaisesRegex(ValueError, "overlapping selection zend-bugs-low-2"):
                    evidence.reviewed_manifests(VERSION, self.pins, {"zend-bugs-low-2": b""})

    def test_objects_cannot_claim_calls_even_without_a_calls_report(self):
        calls = evidence.SELECTIONS["zend-calls"]
        rows = self.rows("zend-calls")
        reports = {"zend-objects": encode(report("zend-objects", rows))}
        with self.assertRaisesRegex(ValueError, "complete reviewed selection"):
            evidence.census(VERSION, ".", REVISION, reports)
        # Even a newly approved digest cannot override an existing owner's pins.
        with patch.dict(evidence.SELECTIONS, {"zend-objects": calls}):
            with self.assertRaisesRegex(ValueError, "overlapping selection zend-objects"):
                evidence.census(VERSION, ".", REVISION, reports)

    def test_strings_and_objects_must_share_build_identity(self):
        strings = report("standard-strings", self.rows("standard-strings"))
        objects = report("zend-objects", self.rows("zend-objects"))
        for edit, error in ((dict(compiler_revision="c" * 40), "revision mismatch"),
                            (dict(phpc_sha256="d" * 64), "mixed compiler"),
                            (dict(sdk=dict(objects["sdk"], registry_sha256="e" * 64)), "mixed compiler")):
            with self.subTest(field=next(iter(edit))), self.assertRaisesRegex(ValueError, error):
                evidence.census(VERSION, ".", REVISION, {
                    "standard-strings": encode(strings), "zend-objects": encode(dict(objects, **edit))})

    def test_four_and_six_reports_keep_compile_failures_out_of_tested_agreement(self):
        reports = {}
        for name in ("upstream", "stdlib", "zend-calls", "standard-array",
                     "standard-strings", "zend-objects"):
            rows = self.rows(name)
            if name in ("zend-calls", "zend-objects"):
                rows[0].update(status="FAIL", stock_exit=255, vm="FAIL", embedded="FAIL",
                               pack_diagnostic="MATCH",
                               reason="vm pack exit 255, ... | embedded link exit 255, ...")
            if name == "standard-array":
                rows[0].update(status="FAIL", vm="FAIL", embedded="FAIL",
                               expectations={"vm": "MATCH", "embedded": "MATCH"},
                               reason="vm stdout byte 1, ... | embedded stdout byte 1, ...")
            data = report(name, rows)
            if name in evidence.LEGACY:
                data["compiler_revision"] = None
            reports[name] = encode(data)
        four = {k: v for k, v in reports.items() if k not in ("standard-strings", "zend-objects")}
        for batch, errors, tested in ((four, 1, 345), (reports, 2, 544)):
            with self.subTest(selections=len(batch)):
                hashes = {k: hashlib.sha256(v).hexdigest() for k, v in batch.items()}
                provenance = dict(compiler_revision=REVISION, phpc_sha256=COMPILER,
                                  source="build log", reports=hashes)
                result = evidence.census(VERSION, ".", REVISION, batch, provenance)
                self.assertEqual(result["counts"]["harness_error"], errors)
                self.assertEqual(result["counts"]["expectation_only"], 1)
                self.assertEqual(result["tested_agreement"], evidence.ratio(tested - 1, tested))


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.pins = {"sapi/cli/unmeasured.phpt": COMPILER}
        self.rows = {}
        # Keep the original overlap and denominator fixtures stable as selections grow.
        legacy = {key: evidence.SELECTIONS[key] for key in evidence.LEGACY}
        registry = patch.dict(evidence.SELECTIONS, legacy, clear=True)
        registry.start()
        self.addCleanup(registry.stop)
        for name, (path, *_) in legacy.items():
            rows = []
            for line in path.read_text().splitlines():
                digest, test = line.split("  ", 1)
                self.pins[test] = digest
                rows.append(dict(test=test, sha256=digest, status="PASS", stock_exit=0,
                                 run="PASS", vm="PASS", embedded="PASS"))
            self.rows[name] = rows
        stub = patch.object(evidence, "inventory", return_value=self.pins)
        stub.start()
        self.addCleanup(stub.stop)

    def run_import(self, **reports):
        return evidence.census(VERSION, ".", REVISION, {k: encode(v) for k, v in reports.items()})

    def register(self, name, *paths, scopes=("Zend/tests/",)):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        manifest = Path(tmp.name) / "php-8.4.29.sha256"
        for path in paths:
            self.pins.setdefault(path, COMPILER)
        raw = "".join(f"{self.pins[path]}  {path}\n" for path in paths).encode()
        manifest.write_bytes(raw)
        evidence.SELECTIONS[name] = evidence.Selection(
            manifest, len(paths), 30, (1,), hashlib.sha256(raw).hexdigest(), scopes)
        return report(name, [dict(test=path, sha256=self.pins[path], status="PASS", stock_exit=0,
                                  run="PASS", vm="PASS", embedded="PASS") for path in paths])

    def xfail_rows(self):
        """A reviewed upstream XFAIL beside one ordinary pass, as the driver reports them."""
        path = "ext/spl/tests/gh10519.phpt"
        xfail = evidence.XFAILS[path]
        self.pins[path] = xfail.phpt_sha256
        data = self.register("new", path, "ext/spl/tests/other.phpt", scopes=("ext/spl/tests/",))
        rows = [{k: v for k, v in row.items() if k != "verdict"} for row in data["results"]]
        rows[0].update(status="FAIL", reason=f"XFAIL {xfail.reason}", xfail=xfail.reason,
                       stock_expectation="DIFFER")
        return report("new", rows)

    def import_rows(self, rows):
        return self.run_import(new=report("new", [{k: v for k, v in row.items() if k != "verdict"}
                                                  for row in rows]))

    def test_reviewed_upstream_xfail_is_distinct_from_strict_passes(self):
        data = self.xfail_rows()
        row = data["results"][0]
        self.assertEqual(row["verdict"], "XFAIL")
        self.assertEqual(evidence.classify(row), "xfail")
        baseline = {k: report(k, rows) for k, rows in self.rows.items()}
        before = self.run_import(**baseline)
        after = self.run_import(new=data, **baseline)
        self.assertEqual(after["counts"]["xfail"], 1)
        self.assertEqual(after["counts"]["pass"], before["counts"]["pass"] + 1)
        self.assertEqual(after["verified_coverage"]["matches"], before["verified_coverage"]["matches"] + 1)
        self.assertEqual(after["tested_agreement"], evidence.ratio(147, 147))
        self.assertEqual(before["counts"]["xfail"], 0)

    def test_upstream_xfail_cannot_be_invented_or_contradicted(self):
        data = self.xfail_rows()
        row = data["results"][0]
        other = data["results"][1]
        claim = dict(xfail="The fix for this was bad", stock_expectation="DIFFER")
        for edit in (dict(xfail="Another reason"), dict(xfail=" The fix for this was bad"),
                     dict(stock_expectation="MATCH", verdict="XPASS"), dict(reason="XFAIL changed"),
                     dict(sha256="e" * 64), dict(status="PASS", verdict="PASS"),
                     dict(verdict="PASS"), dict(verdict="FAIL"), dict(expectations={"vm": "MATCH"}),
                     dict(pack_diagnostic="DIFFER")):
            with self.subTest(edit=edit), self.assertRaisesRegex(ValueError, "XFAIL"):
                evidence.classify(dict(row, **edit))
        for key in ("xfail", "stock_expectation"):
            bad = dict(row)
            del bad[key]
            with self.subTest(missing=key), self.assertRaisesRegex(ValueError, "XFAIL"):
                evidence.classify(bad)
        # A strict pass for the reviewed XFAIL contradicts pinned stock behavior.
        strict = {k: v for k, v in row.items() if k not in ("xfail", "stock_expectation", "reason")}
        with self.assertRaisesRegex(ValueError, "XFAIL"):
            evidence.classify(dict(strict, status="PASS", verdict="PASS"))
        with self.assertRaisesRegex(ValueError, "unreviewed XFAIL"):
            evidence.classify(dict(other, status="FAIL", reason="XFAIL The fix for this was bad",
                                   verdict="XFAIL", **claim))
        with self.assertRaisesRegex(ValueError, "XFAIL"):
            evidence.classify(dict(test=row["test"], sha256=row["sha256"], status="FAIL",
                                   reason="stock EXPECT mismatch", **claim))
        # The full import also rejects an XPASS and an unreviewed claim.
        xpass = deepcopy(data["results"])
        xpass[0].update(stock_expectation="MATCH", reason="XPASS The fix for this was bad")
        with self.assertRaisesRegex(ValueError, "XFAIL"):
            self.import_rows(xpass)
        invented = deepcopy(data["results"])
        invented[1].update(status="FAIL", reason="XFAIL invented", xfail="invented",
                           stock_expectation="DIFFER")
        with self.assertRaisesRegex(ValueError, "unreviewed XFAIL"):
            self.import_rows(invented)
        with patch.dict(evidence.XFAILS, clear=True), self.assertRaisesRegex(ValueError, "unreviewed XFAIL"):
            self.run_import(new=data)

    def test_upstream_xfail_keeps_mode_failures_and_incomplete_runs(self):
        rows = self.xfail_rows()["results"]
        rows[0].update(vm="FAIL", embedded="FAIL",
                       reason="vm exit 1 (stock 0) | embedded stdout byte 3, stock ...")
        self.assertEqual(self.import_rows(rows)["counts"]["comparison_failure"], 1)
        rows[0].update(embedded="PASS", reason="vm exec timed out after 30s")
        result = self.import_rows(rows)
        self.assertEqual((result["counts"]["harness_error"], result["counts"]["xfail"]), (1, 0))
        path, digest = rows[0]["test"], rows[0]["sha256"]
        for status, outcome in (("SKIP", "skip"), ("UNSUPPORTED", "unsupported"), ("FAIL", "harness_error")):
            rows[0] = dict(test=path, sha256=digest, status=status, reason="stock EXPECT failed")
            with self.subTest(status=status):
                self.assertEqual(self.import_rows(rows)["counts"][outcome], 1)

    def unseeded_rows(self):
        """The three reviewed unseeded transcripts beside one ordinary pass.

        bug46587 and getFloat_error keep the shape of the core-extensions-2
        rows. lcg_value_deprecation agrees by chance in every mode.
        """
        bug, lcg, flt = evidence.UNSEEDED
        for path in (bug, lcg, flt):
            self.pins[path] = evidence.UNSEEDED[path].phpt_sha256
        data = self.register("new", bug, lcg, flt, "ext/random/tests/other.phpt", scopes=("ext/random/tests/",))
        rows = [{k: v for k, v in row.items() if k != "verdict"} for row in data["results"]]
        rows[0].update(status="FAIL", run="FAIL", vm="FAIL", embedded="FAIL",
                       expectations=dict.fromkeys(evidence.MODES, "MATCH"),
                       reason="run stdout byte 4, stock b'int(3)', got b'int(8)' | "
                              "vm stdout byte 4, stock b'int(3)', got b'int(4)' | "
                              "embedded stdout byte 4, stock b'int(3)', got b'int(4)'")
        rows[2].update(status="FAIL", vm="FAIL", expectations={"vm": "MATCH"},
                       reason="vm stdout byte 536, stock b'float(1)', got b'float(1.0000000000000002)'")
        return rows

    def test_unseeded_transcripts_never_earn_strict_credit(self):
        rows = self.unseeded_rows()
        baseline = {k: report(k, r) for k, r in self.rows.items()}
        before = self.run_import(**baseline)
        after = self.run_import(new=report("new", rows), **baseline)
        self.assertEqual([evidence.classify(dict(row, verdict=verdict(row))) for row in rows],
                         ["diagnostic_only"] * 3 + ["pass"])
        self.assertEqual(after["counts"]["diagnostic_only"], 3)
        self.assertEqual(after["counts"]["pass"], before["counts"]["pass"] + 1)
        self.assertEqual(after["counts"]["expectation_only"], 0)
        self.assertEqual(after["verified_coverage"]["matches"], before["verified_coverage"]["matches"] + 1)
        self.assertEqual(after["tested_agreement"], evidence.ratio(147, 147))
        self.assertEqual(before["counts"]["diagnostic_only"], 0)
        # A chance match in every mode still earns nothing.
        for index in range(3):
            path, digest = rows[index]["test"], rows[index]["sha256"]
            chance = dict(test=path, sha256=digest, status="PASS", stock_exit=0, verdict="PASS",
                          run="PASS", vm="PASS", embedded="PASS")
            with self.subTest(path=path):
                self.assertEqual(evidence.classify(chance), "diagnostic_only")

    def test_unseeded_transcripts_keep_real_failures_and_incomplete_runs(self):
        rows = self.unseeded_rows()
        path, digest = rows[0]["test"], rows[0]["sha256"]
        stdout = "vm stdout byte 4, stock b'int(3)', got b'int(9)'"
        for edit, outcome in (
                # A missed expectation, an exit change and a stderr change are real failures.
                (dict(vm="FAIL", expectations={"vm": "DIFFER"}, reason=stdout), "comparison_failure"),
                (dict(vm="FAIL", reason="vm exit 1 (stock 0)"), "comparison_failure"),
                (dict(vm="FAIL", reason="vm stderr byte 0, stock b'', got b'x'"), "comparison_failure"),
                # A timeout or a pack failure does not establish a comparison.
                (dict(vm="FAIL", expectations={"vm": "MATCH"}, reason=f"{stdout} | vm exec timed out"),
                 "harness_error"),
                (dict(vm="FAIL", reason="vm exec timed out after 30s"), "harness_error"),
                (dict(vm="FAIL", embedded="FAIL", pack_diagnostic="DIFFER",
                      reason="vm pack exit 255, ... | embedded link exit 255, ..."), "harness_error")):
            row = dict(test=path, sha256=digest, status="FAIL", stock_exit=0,
                       run="PASS", vm="PASS", embedded="PASS")
            row.update(edit)
            with self.subTest(edit=edit):
                self.assertEqual(evidence.classify(dict(row, verdict=verdict(row))), outcome)
                result = self.import_rows([row, *rows[1:]])
                self.assertEqual((result["counts"][outcome], result["counts"]["diagnostic_only"]), (1, 2))
        for status, outcome in (("SKIP", "skip"), ("UNSUPPORTED", "unsupported"), ("FAIL", "harness_error")):
            row = dict(test=path, sha256=digest, status=status, reason="stock EXPECT failed")
            with self.subTest(status=status):
                self.assertEqual(self.import_rows([row, *rows[1:]])["counts"][outcome], 1)

    def test_unseeded_evidence_cannot_be_invented_or_relabeled(self):
        rows = [dict(row, verdict=verdict(row)) for row in self.unseeded_rows()]
        row = rows[0]
        for edit in (dict(sha256="e" * 64), dict(expectations={"run": "MATCH", "vm": "MATCH"}),
                     dict(expectations={**row["expectations"], "extra": "MATCH"}),
                     dict(reason=row["reason"].replace("vm stdout", "vm stderr")),
                     # An expectation claim for a mode that reproduced stock.
                     dict(run="PASS", reason=row["reason"].partition(" | ")[2])):
            with self.subTest(edit=edit), self.assertRaisesRegex(ValueError, "unseeded"):
                evidence.classify(dict(row, **edit))
        # The census rejects a strict pass claim for a changed PHPT too.
        with self.assertRaisesRegex(ValueError, "changed unseeded PHPT"):
            evidence.classify(dict(rows[1], sha256="e" * 64))
        # An unseeded path cannot claim a reviewed upstream XFAIL.
        with self.assertRaisesRegex(ValueError, "unreviewed XFAIL"):
            evidence.classify(dict(row, xfail="random", stock_expectation="DIFFER"))
        # Without review, the same rows are ordinary strict outcomes.
        with patch.dict(evidence.UNSEEDED, clear=True):
            self.assertEqual([evidence.classify(r) for r in rows],
                             ["expectation_only", "pass", "expectation_only", "pass"])

    def test_shard_ownership_includes_unreported_selections(self):
        path = self.rows["upstream"][0]["test"]
        duplicate = self.register("new", path)
        with self.assertRaisesRegex(ValueError, "overlapping"):
            self.run_import(new=duplicate)
        data = self.register("new", "Zend/tests/other.phpt")
        self.register("second", "Zend/tests/other.phpt")
        with self.assertRaisesRegex(ValueError, "overlapping"):
            self.run_import(new=data)

    def test_shard_identity_scope_and_policy(self):
        data = self.register("new", "Zend/tests/other.phpt", "Zend/tests/last.phpt")
        with self.assertRaisesRegex(ValueError, "reviewed reports"):
            self.run_import(unknown=data)
        with self.assertRaisesRegex(ValueError, "requires PHP 8.4.29"):
            evidence.census("8.3.38", ".", REVISION, {"new": encode(data)})
        for bad in (dict(data, jobs=2), dict(data, timeout=45),
                    report("new", data["results"][:1])):
            with self.assertRaises(ValueError):
                self.run_import(new=bad)
        policy = evidence.SELECTIONS["new"]
        for edit in (dict(size=3), dict(scopes=("Zend/tests",)), dict(scopes=())):
            evidence.SELECTIONS["new"] = policy._replace(**edit)
            with self.assertRaises(ValueError):
                self.run_import(new=data)
        evidence.SELECTIONS["new"] = policy
        policy.manifest.write_bytes(policy.manifest.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "changed manifest"):
            self.run_import(new=data)

    def test_new_shard_adds_evidence_only_for_reported_paths(self):
        data = self.register("new", "Zend/tests/other.phpt")
        self.register("second", "Zend/tests/deferred.phpt")
        baseline = {k: report(k, rows) for k, rows in self.rows.items()}
        before = self.run_import(**baseline)
        after = self.run_import(new=data, **baseline)
        self.assertEqual(before["verified_coverage"]["total"], after["verified_coverage"]["total"])
        self.assertEqual(after["counts"]["pass"], before["counts"]["pass"] + 1)
        self.assertEqual(after["counts"]["unmeasured"], 2)
        self.assertEqual(after["selections"], ["new", "stdlib", "upstream"])
        with self.assertRaisesRegex(ValueError, "mixed"):
            self.run_import(new=dict(data, phpc_sha256="e" * 64), **baseline)

    def test_exact_overlap_is_idempotent_conflicts_fail(self):
        upstream = report("upstream", self.rows["upstream"])
        stdlib = report("stdlib", self.rows["stdlib"])
        result = self.run_import(upstream=upstream, stdlib=stdlib)
        self.assertEqual(result["counts"]["pass"], 146)
        self.assertEqual(result["counts"]["unmeasured"], 1)
        self.assertNotIn("/private", json.dumps(result))
        self.assertEqual(self.run_import(stdlib=stdlib, upstream=upstream), result)
        overlap = {r["test"] for r in upstream["results"]}
        next(r for r in stdlib["results"] if r["test"] in overlap)["stock_exit"] = 255
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.run_import(upstream=upstream, stdlib=stdlib)

    def test_partition_and_denominators(self):
        rows = self.rows["stdlib"]
        rows[0].update(status="FAIL", embedded="FAIL", reason="embedded exit 1 (stock 0)")
        rows[1].update(status="FAIL", vm="FAIL", stock_exit=255, pack_diagnostic="MATCH",
                       reason="vm pack exit 255, stdout ...")
        rows[2].update(status="FAIL", vm="FAIL", expectations={"vm": "MATCH"},
                       reason="vm stdout byte 3, stock ...")
        for i, status in enumerate(("SKIP", "UNSUPPORTED", "FAIL"), 3):
            rows[i] = dict(test=rows[i]["test"], sha256=rows[i]["sha256"], status=status,
                           reason="stock EXPECT mismatch" if status == "FAIL" else "unavailable")
        rows[6].update(status="FAIL", vm="FAIL", reason="vm exec timed out after 45s")
        rows[7].update(stock_exit=255)  # A verified nonzero exit is still strict agreement.
        result = self.run_import(stdlib=report("stdlib", rows))
        self.assertEqual(result["counts"], {
            "pass": 57, "comparison_failure": 1, "matching_rejection": 1, "expectation_only": 1,
            "xfail": 0, "diagnostic_only": 0, "skip": 1, "unsupported": 1, "harness_error": 2, "unmeasured": 83})
        self.assertEqual(result["verified_coverage"]["total"], 147)
        self.assertEqual(result["tested_agreement"]["total"], 59)
        self.assertEqual(result["tested_agreement"]["matches"], 57)
        self.assertIsNone(evidence.ratio(0, 0)["percent"])

    def test_incomplete_or_contradictory_evidence(self):
        data = report("stdlib", self.rows["stdlib"])
        for key in ("run", "vm", "embedded", "stock_exit", "verdict", "sha256", "test"):
            bad = deepcopy(data)
            del bad["results"][0][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.run_import(stdlib=bad)
        for edit in (dict(vm="FAIL"), dict(stock_exit=True), dict(test="../bad.phpt"),
                     dict(sha256=COMPILER), dict(reason="vm pack exit 255"), dict(pack="PASS"),
                     dict(fixtures={}), dict(stock_expectation="DIFFER"), dict(expectations={})):
            bad = deepcopy(data)
            bad["results"][0].update(edit)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.run_import(stdlib=bad)
        rows = self.rows["stdlib"]
        for invalid in (rows[:-1], [rows[1], *rows[1:]], [*rows, self.rows["upstream"][0]]):
            with self.assertRaises(ValueError):
                self.run_import(stdlib=report("stdlib", invalid))
        with self.assertRaises(ValueError):
            evidence.decode(b'{"results":[{"vm":"FAIL","vm":"PASS"}]}')

    def test_packing_cannot_substitute_for_execution(self):
        rows = self.rows["stdlib"]
        rows[0].pop("vm")
        rows[0]["pack"] = "PASS"
        with self.assertRaises(ValueError):
            self.run_import(stdlib=report("stdlib", rows))
        rows[0].pop("pack")
        rows[0].update(vm="FAIL", status="FAIL", reason="vm pack exit 1, stdout ...")
        result = self.run_import(stdlib=report("stdlib", rows))
        self.assertEqual(result["counts"]["harness_error"], 1)
        self.assertEqual(result["tested_agreement"]["total"], 63)

    def test_no_completed_comparisons(self):
        rows = [dict(test=r["test"], sha256=r["sha256"], status="SKIP", reason="skip")
                for r in self.rows["stdlib"]]
        result = self.run_import(stdlib=report("stdlib", rows))
        self.assertEqual(result["verified_coverage"], dict(matches=0, total=147, percent=0))
        self.assertEqual(result["tested_agreement"], dict(matches=0, total=0, percent=None))

    def test_identity_and_fingerprint_guards(self):
        upstream = report("upstream", self.rows["upstream"])
        data = report("stdlib", self.rows["stdlib"])
        for key in ("runtime", "sdk", "phpc_sha256", "compiler_revision", "modes", "summary", "verdicts"):
            bad = deepcopy(data)
            del bad[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.run_import(stdlib=bad)
        for edit in (dict(baseline="host"), dict(timeout=30), dict(jobs=2), dict(version="8.3.38"),
                     dict(auto_extensions=True), dict(compiler_revision="c" * 40),
                     dict(phpc_sha256="d" * 64), dict(sdk=dict(data["sdk"], registry_sha256="e" * 64)),
                     dict(summary=dict(data["summary"], FAIL=False)), dict(resource_env={})):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.run_import(upstream=upstream, stdlib=dict(data, **edit))
        data["runtime"]["libraries"]["pcre"] = "11"
        with self.assertRaisesRegex(ValueError, "mixed"):
            self.run_import(upstream=upstream, stdlib=data)
        data["sdk"]["version"] = f"phpc-{VERSION}-darwin-aarch64-v2"
        with self.assertRaisesRegex(ValueError, "SDK identity"):
            self.run_import(stdlib=data)

    def test_null_revision_requires_bound_external_provenance(self):
        data = report("stdlib", self.rows["stdlib"])
        data["compiler_revision"] = None
        raw = encode(data)
        provenance = dict(compiler_revision=REVISION, phpc_sha256=COMPILER, source="build log",
                          reports={"stdlib": hashlib.sha256(raw).hexdigest()})
        args = VERSION, ".", REVISION, {"stdlib": raw}
        self.assertEqual(evidence.census(*args, provenance)["provenance"], "external")
        for bad in (None, {}, dict(provenance, source=" "), dict(provenance, reports={}),
                    dict(provenance, compiler_revision="b" * 40), dict(provenance, phpc_sha256="c" * 64)):
            with self.assertRaises(ValueError):
                evidence.census(*args, bad)
        with self.assertRaises(ValueError):
            evidence.census(VERSION, ".", REVISION, {"stdlib": raw + b" "}, provenance)
        other = encode(dict(data, compiler_revision="d" * 40))
        provenance["reports"]["stdlib"] = hashlib.sha256(other).hexdigest()
        with self.assertRaisesRegex(ValueError, "revision mismatch"):
            evidence.census(VERSION, ".", REVISION, {"stdlib": other}, provenance)


if __name__ == "__main__":
    unittest.main()
