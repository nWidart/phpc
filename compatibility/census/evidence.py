"""Count strict agreement for reviewed PHPT reports against one complete release."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import NamedTuple

from inventory import HERE, RELEASES, inventory, release_digest
from scopes import SCOPES, owner, scope_of

sys.path.insert(0, str(HERE.parent / "ci"))
from compare import hazards, require, validate


class External(NamedTuple):
    """A reviewed FILE_EXTERNAL dependency, bound to the PHPT bytes that name it."""
    phpt_sha256: str
    path: str
    sha256: str


class Xfail(NamedTuple):
    """A reviewed upstream XFAIL, bound to the PHPT bytes that declare it."""
    phpt_sha256: str
    reason: str


class Selection(NamedTuple):
    manifest: Path
    size: int
    timeout: int
    jobs: tuple[int, ...]
    sha256: str
    scopes: tuple[str, ...] = ()


def scoped(name, size, sha256):
    """A selection reviewed from one candidate scope, limited to that scope's paths.

    The name is the scope's own or one of its exact second batches in scopes.py.
    """
    scope = next((scope for scope in SCOPES if scope.name == owner(name)), None)
    require(scope is not None, f"no candidate scope owns {name}")
    return Selection(HERE.parent / f"shards/{name}/php-8.4.29.sha256", size, 30, (1,), sha256,
                     scope.prefixes)


# This trusted list is independent of the reports. Never discover selections by
# scanning a directory or take the expected manifest hash from the input.
SELECTIONS = {
    "upstream": Selection(HERE.parent / "upstream/php-8.4.29.sha256", 90, 30, (1, 2),
                          "562a0e9efaa11565cd21d24f42b31e5573789d5da5282c91981ba62c50cf9fe7"),
    "stdlib": Selection(HERE.parent / "stdlib/upstream.sha256", 64, 45, (1,),
                        "114ebcd8daca1f33a3aea9daa8c4e147346bf78d5da849572f6e5f32c3c15135"),
    "zend-calls": Selection(
        HERE.parent / "shards/zend-calls/php-8.4.29.sha256", 100, 30, (1,),
        "ea421befb694dfbd413e2b54c6f639e53d446e9f295c44c22dae4fcf30ef8866", ("Zend/tests/",)),
    "standard-array": Selection(
        HERE.parent / "shards/standard-array/php-8.4.29.sha256", 100, 30, (1,),
        "24bf3246db1bd66da5f1fc6294a5f25c72dfd00a16a9d0f802741736e6f06b9f",
        ("ext/standard/tests/array/",)),
    "standard-strings": Selection(
        HERE.parent / "shards/standard-strings/php-8.4.29.sha256", 100, 30, (1,),
        "dd5554f88f0f45bd84355e2cec299654fbdbf3617c418bd464e46cb3667dbc03",
        ("ext/standard/tests/strings/",)),
    "zend-objects": Selection(
        HERE.parent / "shards/zend-objects/php-8.4.29.sha256", 100, 30, (1,),
        "17c6533344b78507b27918c89a206dcc558198e8e47a7102963d946a0858d5a3", ("Zend/tests/",)),
    "date-values": Selection(
        HERE.parent / "shards/date-values/php-8.4.29.sha256", 86, 30, (1,),
        "fde106e844e1c3433e414740efa526452d688f9d55917179cb5fb9b1626eda35", ("ext/date/tests/",)),
    "language-classes": Selection(
        HERE.parent / "shards/language-classes/php-8.4.29.sha256", 149, 30, (1,),
        "53171ebc0579b97707785a539ae1dcff95dea809af7e6c5281db57252c58b04f",
        ("tests/lang/", "tests/classes/")),
    "reflection-symbols": Selection(
        HERE.parent / "shards/reflection-symbols/php-8.4.29.sha256", 103, 30, (1,),
        "f19f03e7b23eebba0bbbcc5548399e656d36b1ab13f6f83ac93fe6a14b265781",
        ("ext/reflection/tests/",)),
    "spl-collections": Selection(
        HERE.parent / "shards/spl-collections/php-8.4.29.sha256", 150, 30, (1,),
        "10d8adf58be17d1718af3a6704606f124a92a3abec32af0517679f4c2e6d8b4b", ("ext/spl/tests/",)),
    "standard-math": Selection(
        HERE.parent / "shards/standard-math/php-8.4.29.sha256", 57, 30, (1,),
        "2a52a3b699984b55ea62d2d84cc978740216a27f07ab26013a2969ac82a71497",
        ("ext/standard/tests/math/",)),
    "bcmath-values": Selection(
        HERE.parent / "shards/bcmath-values/php-8.4.29.sha256", 117, 30, (1,),
        "b9bd8cc171d45155be03c4417c6cc44255c86ac5fd004b17645fb959f343ee3f",
        ("ext/bcmath/tests/",)),
    "array-functions": Selection(
        HERE.parent / "shards/array-functions/php-8.4.29.sha256", 139, 30, (1,),
        "8251d05d6fb8512c7bc6732dc9bb8d9596fb724520a3defbd85bb1f5fd7586c7",
        ("ext/standard/tests/array/",)),
    "dom-modern": Selection(
        HERE.parent / "shards/dom-modern/php-8.4.29.sha256", 145, 30, (1,),
        "5c36d454f2981923127a746df8d66dba0d10fca8c6e896d5c6177d039c51dbcb",
        ("ext/dom/tests/modern/",)),
    "json-filter": Selection(
        HERE.parent / "shards/json-filter/php-8.4.29.sha256", 150, 30, (1,),
        "24be01c8b4626d4e2da35a43a8d4072cceddf65178f7c0ba5253382f14270775",
        ("ext/json/tests/", "ext/filter/tests/")),
    "object-serialization": Selection(
        HERE.parent / "shards/object-serialization/php-8.4.29.sha256", 87, 30, (1,),
        "7f193f8a30bdde851e3dfdb9242131fa9977b924d21c2b0012a0872f93882701",
        ("ext/standard/tests/serialize/", "ext/standard/tests/class_object/")),
    "reflection-members": Selection(
        HERE.parent / "shards/reflection-members/php-8.4.29.sha256", 125, 30, (1,),
        "fdb6b221d69cb8dbe994c216ac9528a6833b1e08bb924c7a8774dcb275a10510",
        ("ext/reflection/tests/",)),
    "regular-expressions": Selection(
        HERE.parent / "shards/regular-expressions/php-8.4.29.sha256", 136, 30, (1,),
        "151afe6d8711897f74a29a2a7cd860ba6a3da829590065b6314186d1195bd5b6",
        ("ext/pcre/tests/", "ext/ctype/tests/")),
    "simple-xml": Selection(
        HERE.parent / "shards/simple-xml/php-8.4.29.sha256", 140, 30, (1,),
        "51d3026b032553f41c47fd1f601e14394117bb456ce8a99c8110b2236de129d0",
        ("ext/simplexml/tests/", "ext/xml/tests/", "ext/xmlreader/tests/", "ext/xmlwriter/tests/")),
    "spl-interfaces": Selection(
        HERE.parent / "shards/spl-interfaces/php-8.4.29.sha256", 120, 30, (1,),
        "3d251caa260ebdfb11d145a4eb094bc403e428af79430881d593fce12e1e420f",
        ("ext/spl/tests/",)),
    "string-functions": Selection(
        HERE.parent / "shards/string-functions/php-8.4.29.sha256", 153, 30, (1,),
        "601887c530fe19c6836edb5989445a73fa12b50b090a490aa90e50871c131464",
        ("ext/standard/tests/strings/",)),
    "unicode-text": Selection(
        HERE.parent / "shards/unicode-text/php-8.4.29.sha256", 146, 30, (1,),
        "a6e6f854e347c4b7c3a2d81401781aa1c8fd337bf7f39e4e2bfa4227c7d9f95f",
        ("ext/mbstring/tests/", "ext/iconv/tests/")),
    "zend-enums": Selection(
        HERE.parent / "shards/zend-enums/php-8.4.29.sha256", 144, 30, (1,),
        "2981783df9e6269353472ad8ea2fbffba53f315d4677dba3af18ffae3efcb78d",
        ("Zend/tests/enum/", "Zend/tests/attributes/")),
    "zend-exceptions": Selection(
        HERE.parent / "shards/zend-exceptions/php-8.4.29.sha256", 135, 30, (1,),
        "dfe5834e9cc7b836c6ed317bc21a0f6096ac0c95ad625cd4fd7b291273c3ca3f",
        ("Zend/tests/try/", "Zend/tests/exception/", "Zend/tests/exceptions/", "Zend/tests/")),
    "zend-generators": Selection(
        HERE.parent / "shards/zend-generators/php-8.4.29.sha256", 156, 30, (1,),
        "2710d426666dd5ae8cbdffbb6cdef08b11ab5f4b5474ff23d8b8ddee8c1ff0ac",
        ("Zend/tests/generators/", "Zend/tests/fibers/")),
    "zend-types": Selection(
        HERE.parent / "shards/zend-types/php-8.4.29.sha256", 148, 30, (1,),
        "750b73d4be59153966184b6a35e82606152b4438f7afa8d4d63085cb5f2e7e4d",
        ("Zend/tests/type_declarations/", "Zend/tests/return_types/")),
    "array-transforms": Selection(
        HERE.parent / "shards/array-transforms/php-8.4.29.sha256", 160, 30, (1,),
        "9faa43e1e62e2bd431cc5e968133d3b8de4c8323779a661980ebb7694f3b19d5",
        ("ext/standard/tests/array/",)),
    "class-semantics": Selection(
        HERE.parent / "shards/class-semantics/php-8.4.29.sha256", 148, 30, (1,),
        "b76132f6f4ef3f616a413a1f9a1b07ab14aebae96d1a03bb1aada67318fc5e1a",
        ("tests/classes/",)),
    "date-arithmetic": Selection(
        HERE.parent / "shards/date-arithmetic/php-8.4.29.sha256", 124, 30, (1,),
        "a6355db49e0fbe3350d9a3e5cd4d8f7c626730cdfaf2dbf494fca8ec194b91ac",
        ("ext/date/tests/",)),
    "dom-nodes": Selection(
        HERE.parent / "shards/dom-nodes/php-8.4.29.sha256", 140, 30, (1,),
        "36a7b2c164761a0a1c428d7d246ce41ff6ba5932fc83e14f80105c361ad7d015",
        ("ext/dom/tests/",)),
    "language-values": Selection(
        HERE.parent / "shards/language-values/php-8.4.29.sha256", 140, 30, (1,),
        "0a4d79cab2cfda88c5542b6cdacc5f9fdc1b95edae8c38e209e9ac2fb7a9aa42",
        ("tests/lang/", "tests/output/")),
    "lazy-objects": Selection(
        HERE.parent / "shards/lazy-objects/php-8.4.29.sha256", 142, 30, (1,),
        "ebe84fb83a41ee33c26aed093893facac282e1d06cd372dcd758b76470244357",
        ("Zend/tests/lazy_objects/",)),
    "property-hooks": Selection(
        HERE.parent / "shards/property-hooks/php-8.4.29.sha256", 147, 30, (1,),
        "e4eafadc71e8c1b6a3655f12938eb9574bc2f2a1ebe6af66c0b3cfc95ecba577",
        ("Zend/tests/property_hooks/", "Zend/tests/asymmetric_visibility/")),
    "reflection-api": Selection(
        HERE.parent / "shards/reflection-api/php-8.4.29.sha256", 136, 30, (1,),
        "520ba255431e76612b5f8a0231280af9dc87a90538102d6e60fa9d954146ccd3",
        ("ext/reflection/tests/",)),
    "spl-iterators": Selection(
        HERE.parent / "shards/spl-iterators/php-8.4.29.sha256", 142, 30, (1,),
        "d528db455c38b2417c738b6ed928685b21e37e745b9644f1a6c5c53a6d0fbaf5",
        ("ext/spl/tests/",)),
    "sqlite-values": Selection(
        HERE.parent / "shards/sqlite-values/php-8.4.29.sha256", 74, 30, (1,),
        "0ebf544b240ea8281ff91ef0629dc50910d6361d017f224478acb6e02fdc1fe6",
        ("ext/sqlite3/tests/", "ext/pdo_sqlite/tests/")),
    "string-formats": Selection(
        HERE.parent / "shards/string-formats/php-8.4.29.sha256", 148, 30, (1,),
        "7d0c0cab90e8c9e476fd1332c4ba111f6341e00f7d3275a81b797ebe9a07a931",
        ("ext/standard/tests/strings/",)),
    "trait-composition": Selection(
        HERE.parent / "shards/trait-composition/php-8.4.29.sha256", 151, 30, (1,),
        "310c07817e9ccb70fda525d078007d8e91ab18191d61b8c02f8376f81aa53def",
        ("Zend/tests/traits/", "Zend/tests/attributes/override/")),
    "zend-dimensions": Selection(
        HERE.parent / "shards/zend-dimensions/php-8.4.29.sha256", 145, 30, (1,),
        "9a57d99a5eb69e240ca8c4d68bd719c314363633c22b743e876ac55938c6a429",
        ("Zend/tests/",)),
    "zend-invocation": Selection(
        HERE.parent / "shards/zend-invocation/php-8.4.29.sha256", 148, 30, (1,),
        "f45601fd8010d122c3b5d2666209d83adb49021f1a985366ee624e8b6381f1b1",
        ("Zend/tests/",)),
    "zend-names": Selection(
        HERE.parent / "shards/zend-names/php-8.4.29.sha256", 145, 30, (1,),
        "817a00252e3fcef9857113123411e3a9b0fb5042c2ba446960725632e7d4d1c8",
        ("Zend/tests/",)),
    # Each later selection was reviewed from the candidate scope of the same name.
    **{name: scoped(name, size, sha256) for name, size, sha256 in (
        ("zend-bugs-low", 160, "6038658dd2f39926006eabfc8c1320c95a642a5822738937042dfa283fe3a1c1"),
        ("zend-bugs-high", 160, "a06c02a6c51b09f08017eaadbcf85242055b59ae82f4beec1e45ac5ad32464ce"),
        ("array-extra", 160, "61a787271128900959330202256ec9749de3e3b78e299973fd1915d4dc67700e"),
        ("strings-extra", 143, "b6b40b3634f1d6b210ff900c2b9f7341914405cd25de0823067749ce828bf6a2"),
        ("zend-gh-issues", 160, "21a11c8a1c416e1f7869a79325bbbb065a1bded7c79b8288b304d0e95c03aeff"),
        ("zend-direct-a-e", 160, "5ee6c861bab11d9b1f193c2bd7e8228b5cbeeac7a79522b58707910801d32e66"),
        ("zend-direct-f-z", 160, "159b7b0cf94249e3e3c1dd7cdf0a6dca7c052ba7c1bf76cf9c4da427b5126360"),
        ("zend-type-declarations", 157, "e734cbc72ba2913640a39d5f09352d341c8e51dd2c3fe401eb70619cab6b5e08"),
        ("zend-features-a-m", 147, "5aa1b9c60ae5836678265e825575f542de57de29e64e99f2ba61fd9dea308d1f"),
        ("zend-features-n-z", 154, "36707a40ab0cde929428c29b7d2f9267c948032044e47bb0bc9b0bb53865de95"),
        ("php-language", 157, "86b8c9492e941dddb6e7494dce2e20da1ed22d943704d7ae3db8e3e65a45c098"),
        ("standard-general", 98, "6268d3a4f2890ecfa904dfe617546e5f9ad041942ee366ae780610a787d8d245"),
        ("standard-values", 160, "17ea859fa54af8bd09d0b7477c12f933c2e7c30530136acf9a6bb1637672cc2b"),
        ("date-extra", 132, "ae2041d651337219196d211d1830b6e44f63b8a7b1032e9bb914b211725f6436"),
        ("spl-extra", 160, "2396c23c332e72b700f77aa378c8458aea7e0c7747076fda51793b0b55277067"),
        ("dom-extra", 160, "6dd987576fdb7cdc204cd0640a22ad3c52ca79652ae8fe3b8708c9b6ff267b8b"),
        ("mbstring-values", 147, "cddb69b9d524f4f88017e1c9f84d22627f5600ad6af63a44746ca1292b5d0994"),
        ("core-extensions", 138, "ad16afd6c40cc73fc4a59a1a1c6c987597c847f56a26eab34fe9c45a31c1da34"),
        ("xml-family", 138, "fd2034cc8cd15ab720a0cb008ab3b76d9fb5e2424b5eaa244a6ae2766e3aed05"),
    )},
}
# These three selections partition direct children of Zend/tests in priority
# order. An invocation mentioning an offset belongs to the first group.
ZEND_TOPICS = {
    "zend-dimensions": r"array|offset|assign|isset|unset|list|foreach|key|dim",
    "zend-invocation": r"function|arg|call|closure|variadic|param|reference|method|ref_",
    "zend-names": r"^(ns_|namespace|const|use_|lsb_|self_)",
}
# Each entry was reviewed against the release blob and a clean checkout. A row
# for one of these PHPTs must record exactly this source hash. Every other row
# must record none. Never add an entry without reviewing both files.
EXTERNAL_SOURCES = {
    "Zend/tests/php_tag_only.phpt": External(
        "05f9f4a715cb3487b2a655bad9269366030bfd30f610446a9482e1aa6dbe976d",
        "Zend/tests/php_tag_only.inc",
        "fe5bcb54c56e0b9f456a060364dd28b2248f3a0e21c168d4ce9d009b73e83e3c"),
}
# Each entry was reviewed against the release blob. Stock PHP fails the PHPT's
# own expectation, as its XFAIL section declares. A row for one of these PHPTs
# must carry exactly this reason once stock completes. Every other row must
# carry none. An XFAIL never counts as a strict pass, even when every mode
# reproduces stock. Never add an entry without reviewing the release PHPT.
XFAILS = {
    "ext/spl/tests/gh10519.phpt": Xfail(
        "9f37b3e8b147b25aee1d43f139bac600a204f1ec91fc9d3d51c1a49cef0349ff",
        "The fix for this was bad"),
}


class Unseeded(NamedTuple):
    """A reviewed PHPT that prints a value from an unseeded engine, bound to its bytes."""
    phpt_sha256: str
    value: str


# Each entry was reviewed against the release blob. The PHPT prints a value
# from an unseeded engine, and its EXPECTF accepts any such value. Agreement
# between transcripts is chance, so these paths never earn strict credit.
# A completed comparison is diagnostic only when stock and every mode met the
# PHPT expectation with the same exit status and stderr. Every other result
# keeps its ordinary outcome. Never add an entry without reviewing the PHPT.
UNSEEDED = {
    "ext/random/tests/01_functions/bug46587.phpt": Unseeded(
        "230a4b1c170546a6813bd63b4118d434bec9e8218c296ebc92988ea1b51828bd",
        "mt_rand(3, 8)"),
    "ext/random/tests/01_functions/lcg_value_deprecation.phpt": Unseeded(
        "4dfa9141f627d05f034d6d95f861d970ca531d3c7c8d9920b6e68c7478a36814",
        "lcg_value()"),
    "ext/random/tests/03_randomizer/methods/getFloat_error.phpt": Unseeded(
        "babfedc83e9991d049af5c234ef6bb2cfc4f58b174d7187e7b6934a92812956d",
        "Randomizer::getFloat(1.0, 1.0 + PHP_FLOAT_EPSILON) on the default secure engine"),
}
LEGACY = {"upstream", "stdlib"}
SCOPED = {scope.name for scope in SCOPES}
MODES = ("run", "vm", "embedded")
OUTCOMES = ("pass", "comparison_failure", "matching_rejection", "expectation_only",
            "xfail", "diagnostic_only", "skip", "unsupported", "harness_error")
REPORT_FIELDS = set("""
    local files auto_extensions php version runtime baseline phpc compiler_revision
    phpc_sha256 root timeout results sdk summary verdicts jobs allow_unlimited_memory
    pack_diagnostics modes
""".split())
ROW_FIELDS = {"test", "sha256", "status", "reason", "verdict", "stock_exit",
              "expectations", "pack_diagnostic", "xfail", "stock_expectation", *MODES}


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate JSON key")
    return result


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique)


def reviewed(name, version, pins, policy=None):
    """Check a manifest against its trusted policy and the release pins.

    Pass `policy` only to check a reviewed selection before registration.
    """
    policy = policy or SELECTIONS[name]
    require(name == "stdlib" or version == "8.4.29", f"{name} requires PHP 8.4.29")
    raw = policy.manifest.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == policy.sha256, f"changed manifest for {name}")
    scope = owner(name)
    expected = {}
    for line in raw.decode().splitlines():
        digest, path = line.split("  ", 1)
        require(path not in expected and pins.get(path) == digest, "invalid reviewed pin")
        if name not in LEGACY:
            require(all(prefix.endswith("/") for prefix in policy.scopes)
                    and path.startswith(policy.scopes),
                    f"out-of-scope pin for {name}: {path}")
        if name in ZEND_TOPICS:
            parent, _, filename = path.rpartition("/")
            topic = next((topic for topic, pattern in ZEND_TOPICS.items()
                          if re.search(pattern, filename, re.I)), None)
            require(parent == "Zend/tests" and topic == name, f"out-of-scope pin for {name}: {path}")
        if scope:
            require(scope_of(path) == scope, f"out-of-scope pin for {name}: {path}")
        if name == "dom-nodes":
            require(path.rpartition("/")[0] == "ext/dom/tests", f"out-of-scope pin for {name}: {path}")
        if name == "zend-exceptions":
            parent, _, filename = path.rpartition("/")
            require(parent + "/" in policy.scopes
                    and (parent != "Zend/tests" or re.search("exception|throw|catch|finally", filename, re.I)),
                    f"out-of-scope pin for {name}: {path}")
        expected[path] = digest
    require(len(expected) == policy.size > 0, "incomplete reviewed manifest")
    return expected


def reviewed_manifests(version, pins, reports):
    if reports.keys() <= LEGACY:
        return {name: reviewed(name, version, pins) for name in reports}

    # Check ownership even when the other owner's report was omitted. Only
    # the original two selections share cases, frozen by their manifest hashes.
    manifests = {name: reviewed(name, version, pins) for name in SELECTIONS}
    claimed = set(manifests["upstream"]) | set(manifests["stdlib"])
    for name in sorted(manifests.keys() - LEGACY):
        for path in manifests[name]:
            require(path not in claimed, f"overlapping selection {name}: {path}")
            claimed.add(path)
    return manifests


def validate_report(report, name, version, expected, policy=None):
    """Check one driver report. Pass `policy` only for a reviewed batch before registration."""
    require(isinstance(report, dict) and report.keys() == REPORT_FIELDS, "unexpected report schema")
    rows = validate(report)
    require(report["version"] == version and report["baseline"] == "sdk"
            and not any(report[k] for k in ("local", "files", "auto_extensions", "allow_unlimited_memory"))
            and set(report["modes"]) == set(MODES), "expected SDK baseline and full embedded registry")
    sdk = report["sdk"]
    runtime = report["runtime"]
    machine = "aarch64" if runtime["machine"] == "arm64" else runtime["machine"]
    target = f"{runtime['os'].lower()}-{machine}"
    require(sdk.keys() == {"version", "runtime", "libphpc_sha256", "registry_sha256", "producer_sha256"}
            and re.fullmatch("[a-z0-9_]+-[a-z0-9_]+", target)
            and sdk["version"] == f"phpc-{version}-{target}-v2",
            "expected matching v2 SDK identity")
    policy = policy or SELECTIONS[name]
    require(report["timeout"] == policy.timeout and report["jobs"] in policy.jobs,
            "unexpected scheduling policy")
    totals = [report[k] for k in ("summary", "verdicts", "pack_diagnostics")]
    require(all(type(n) is int for group in [*totals, *report["modes"].values()] for n in group.values()),
            "expected integer totals")
    require({path: row["sha256"] for path, row in rows.items()} == expected,
            "report does not match the complete reviewed selection")
    return rows


def external_source(path):
    """The reviewed dependency of one PHPT, beside it in the same directory."""
    external = EXTERNAL_SOURCES[path]
    parent, _, name = external.path.rpartition("/")
    require(parent == path.rpartition("/")[0] and path.endswith(".phpt")
            and re.fullmatch(r"[A-Za-z0-9_.-]+[.](?:php|inc)", name) is not None,
            f"unsafe external source for {path}")
    return external


def upstream_xfail(row):
    """Check reviewed XFAIL evidence. True when it replaces a strict comparison."""
    path = row.get("test")
    if path not in XFAILS:
        require("xfail" not in row and "stock_expectation" not in row,
                f"unreviewed XFAIL for {path}")
        return False
    xfail = XFAILS[path]
    require(row.get("sha256") == xfail.phpt_sha256, f"changed XFAIL PHPT {path}")
    if "stock_exit" not in row:
        # Stock did not complete, so the driver could not test the expectation.
        require("xfail" not in row and "stock_expectation" not in row,
                f"XFAIL evidence without stock for {path}")
        return False
    # Pinned stock PHP still fails the expectation. An XPASS contradicts the review.
    require(row.get("xfail") == xfail.reason and row.get("stock_expectation") == "DIFFER"
            and "expectations" not in row, f"missing or changed upstream XFAIL for {path}")
    # A failed mode stays an ordinary failure with the same reason checks.
    failed = any(row.get(mode) == "FAIL" for mode in MODES)
    require(row.get("status") == "FAIL" and row.get("verdict") == ("FAIL" if failed else "XFAIL"),
            f"contradictory XFAIL for {path}")
    if failed:
        return False
    require(row.get("reason") == f"XFAIL {xfail.reason}"
            and all(row.get(mode) == "PASS" for mode in MODES) and "pack_diagnostic" not in row,
            f"contradictory XFAIL for {path}")
    return True


def unseeded_diagnostic(row, outcome):
    """Check a reviewed unseeded transcript. True when it replaces a strict outcome."""
    path = row.get("test")
    if path not in UNSEEDED:
        return False
    require(row.get("sha256") == UNSEEDED[path].phpt_sha256, f"changed unseeded PHPT {path}")
    if outcome not in ("pass", "expectation_only"):
        # Skips, incomplete runs and real differences keep their ordinary outcome.
        return False
    # Stock met the expectation before any mode ran. A passing mode reproduced
    # stock exactly. Each failing mode must meet the expectation independently,
    # with only a stdout difference, so an exit or stderr change stays a failure.
    failed = [mode for mode in MODES if row[mode] == "FAIL"]
    require(all(row[mode] in ("PASS", "FAIL") for mode in MODES)
            and row.get("expectations", {}) == dict.fromkeys(failed, "MATCH")
            and "pack_diagnostic" not in row
            and all(re.match(rf"{mode} stdout byte \d+,", part)
                    for mode, part in zip(failed, row.get("reason", "").split(" | "))),
            f"contradictory unseeded diagnostic for {path}")
    return True


def classify(row):
    """Return the census outcome, after checking the row against reviewed exceptions."""
    outcome = strict_outcome(row)
    # A chance match on an unseeded value never earns strict credit.
    return "diagnostic_only" if unseeded_diagnostic(row, outcome) else outcome


def strict_outcome(row):
    # Fixture dependencies are not supported. Only reviewed FILE_EXTERNAL cases
    # may record a source, and only its exact hash. Only reviewed upstream
    # XFAIL cases may record an XFAIL, and only its exact reason.
    require(row.keys() <= ROW_FIELDS | {"source_sha256"}, "unexpected result fields")
    path = row.get("test")
    if path in EXTERNAL_SOURCES:
        external = external_source(path)
        require(row.get("sha256") == external.phpt_sha256
                and row.get("source_sha256") == external.sha256,
                f"missing or changed external source for {path}")
    else:
        require("source_sha256" not in row, f"unreviewed external source for {path}")
    if upstream_xfail(row):
        # Every mode reproduced stock, but stock missed the PHPT expectation.
        return "xfail"
    if row["status"] == "PASS":
        # compare.validate requires stock_exit and strict PASS in every mode.
        require("reason" not in row and "expectations" not in row, "contradictory pass")
        return "pass"
    require(row["reason"].strip(), "missing failure or skip reason")
    if row["status"] in ("SKIP", "UNSUPPORTED"):
        require("expectations" not in row, "unexpected comparison")
        return row["status"].lower()
    if "stock_exit" not in row:
        require("expectations" not in row, "missing stock evidence")
        return "harness_error"

    failed = [mode for mode in MODES if row[mode] == "FAIL"]
    parts = row["reason"].split(" | ")
    for mode in failed:
        require(any(part.startswith(mode + " ") for part in parts), "missing mode failure reason")
    if "pack_diagnostic" in row:
        require(any(part.startswith("vm pack exit 255,") for part in parts), "missing pack rejection")
    if any(hazards(row)):
        return "harness_error"
    if row["verdict"] == "EXPECTED_REJECTION":
        return "matching_rejection"
    # A timeout, link or cleanup failure does not establish a behavioral comparison.
    if len(parts) != len(failed) or any(
            not re.match(rf"{mode} (exit \d+ \(stock \d+\)|(?:stdout|stderr) byte \d+,)", part)
            for mode, part in zip(failed, parts)):
        return "harness_error"
    return "expectation_only" if row["verdict"] == "EXPECTATION_MATCH" else "comparison_failure"


def ratio(matches, total):
    return dict(matches=matches, total=total,
                percent=round(100 * matches / total, 6) if total else None)


def summarize(pins, outcomes):
    counts = Counter(outcomes.values())
    buckets = {key: counts[key] for key in OUTCOMES}
    buckets["unmeasured"] = len(pins) - len(outcomes)
    # An upstream XFAIL or an unseeded diagnostic is neither a strict pass nor
    # a tested comparison.
    tested = counts["pass"] + counts["comparison_failure"] + counts["expectation_only"]
    return dict(counts=buckets, verified_coverage=ratio(counts["pass"], len(pins)),
                tested_agreement=ratio(counts["pass"], tested))


def census(version, repo, revision, reports, provenance=None):
    require(re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", revision), "expected full compiler revision")
    require(reports and reports.keys() <= SELECTIONS.keys(), "expected reviewed reports")
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in reports.items()}
    if provenance is not None:
        require(isinstance(provenance, dict) and provenance.get("reports") == hashes
                and provenance.get("compiler_revision") == revision
                and isinstance(provenance.get("source"), str) and provenance["source"].strip(),
                "invalid provenance or report digest")

    pins = inventory(repo, version)
    manifests = reviewed_manifests(version, pins, reports)
    identity = None
    rows = {}
    outcomes = {}
    for name, raw in reports.items():
        report = decode(raw)
        results = validate_report(report, name, version, manifests[name])
        recorded = report["compiler_revision"]
        if provenance is not None:
            require(provenance.get("phpc_sha256") == report["phpc_sha256"], "wrong compiler digest")
        require(recorded == revision or (recorded is None and provenance is not None),
                "compiler revision mismatch or missing provenance")
        # validate() already requires runtime == sdk.runtime for this baseline.
        current = (report["phpc_sha256"], report["sdk"])
        require(identity is None or identity == current, "mixed compiler or SDK fingerprints")
        identity = current
        for path, row in results.items():
            require(path not in rows or rows[path] == row, f"conflicting evidence for {path}")
            rows[path] = row
            outcomes[path] = classify(row)

    # Bind each recorded dependency to the release, not only to the report.
    for path in rows.keys() & EXTERNAL_SOURCES.keys():
        external = external_source(path)
        require(pins.get(path) == external.phpt_sha256
                and release_digest(repo, version, external.path) == external.sha256,
                f"external source differs from php-{version}: {external.path}")

    compiler, sdk = identity
    return dict(version=version, commit=RELEASES[version][0], profile="sdk-full",
                compiler_revision=revision, phpc_sha256=compiler,
                provenance="external" if provenance is not None else "report",
                sdk=sdk["version"], sdk_fingerprint=hashlib.sha256(
                    json.dumps(sdk, sort_keys=True).encode()).hexdigest(),
                selections=sorted(reports), **summarize(pins, outcomes))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=RELEASES)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--profile", choices=["sdk-full"], required=True)
    parser.add_argument("--revision", required=True, help="full phpc commit")
    parser.add_argument("--provenance", type=Path, help="private build evidence for null revisions")
    parser.add_argument("--report", nargs=2, action="append", required=True,
                        metavar=("SELECTION", "FILE"),
                        help="once per reviewed selection: " + ", ".join(sorted(SELECTIONS)))
    args = parser.parse_args()
    try:
        reports = {}
        for name, path in args.report:
            require(name in SELECTIONS and name not in reports, "unknown or duplicate selection")
            reports[name] = Path(path).read_bytes()
        provenance = decode(args.provenance.read_bytes()) if args.provenance else None
        result = census(args.version, args.repo, args.revision, reports, provenance)
    except (ValueError, OSError, OverflowError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
