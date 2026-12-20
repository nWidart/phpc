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
from compare import digest, hazards, require, validate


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

    The name is the scope's own or one of its canonical numbered batches, as
    scopes.owner() decides.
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
    # Each second batch was reviewed from the pool its scope left after the
    # first selection (#441) and replayed on Linux ARM64 (#453, #463, #469).
    # Counts and digests come from the batch reviews. Keep this order: the
    # frozen second-batch probe artifacts list the batches in it.
    **{name: scoped(name, size, sha256) for name, size, sha256 in (
        ("zend-bugs-low-2", 160, "cd7f5c253148f59936e5fa409d2e4cc4765057d512f8491e701e5ee7ad32f5b5"),
        ("zend-bugs-high-2", 160, "9e45da61711cfe281a66b9c2f4b39362363df9d34919dcba251c958999043fc3"),
        ("array-extra-2", 123, "0d273fae7c543f5cc34957e7d5c87745ccaea4651c52f2b7a4a427312d599cd3"),
        ("zend-direct-f-z-2", 160, "9dd65d14e40b5352318a6d937f3eb5777b1c1409d23ff1c82bdeba60e928796f"),
        ("zend-type-declarations-2", 143, "e6bb7daa154eabe3000819ecf7650bfb8f0c64b71e068bab53ee645c809f808c"),
        ("zend-features-a-m-2", 160, "50701f5ddcecfb4f5f4b31a69a5c11a3046cf94bb6c617222a75c8282a9ba38d"),
        ("zend-features-n-z-2", 160, "86146ac91825fdc77aba8d0746ce7dbfe42d1a50ee7ee23c42691fb674863a7f"),
        ("standard-values-2", 48, "2e44906b0a722adbf1ee4e7326a772185b242d9de525ea16450f78fb7a38d9fb"),
        ("date-extra-2", 44, "740d447235520590d83b91ffe1480111ecc99e249ef09da4d12a85b63224aada"),
        ("spl-extra-2", 29, "ab598d7eb524c2b42263741150764c9d492e9b83b33edc50f0c901afb2362fef"),
        ("dom-extra-2", 160, "250602eac936f6215592c566671424e03e63bd53756bc6f972cdf92a2422c31e"),
        ("core-extensions-2", 160, "baf203259ab80d14a89cea19399cfaa83d61a6869cdde0a574e94c5b9bee8eca"),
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
STAGES = ("stock", *MODES)


class KnownFailure(NamedTuple):
    """A reviewed Linux comparison failure, bound to its PHPT bytes and complete transcripts."""
    phpt_sha256: str
    transcripts: tuple[str, str, str, str]


# The only SDK whose transcripts these pins describe.
KNOWN_FAILURE_SDK = "phpc-8.4.29-linux-aarch64-v2"
# Each entry was reviewed against the release blob and two independent Linux
# ARM64 runs (#449 and #453) that agreed on every digest. Each digest covers
# one complete transcript from --transcript-digests, in STAGES order: exit
# status, stdout and stderr, bound to the PHPT hash and the stage. Stock
# exited 0 and phpc run matched it. Both targets failed. A row that
# reproduces exactly these transcripts stays a comparison_failure with its
# failed modes and its place in the tested denominator, and earns no credit.
# The CI gate, distributed merge and certificate only stop treating it as
# unexpected. Any other result keeps its ordinary outcome and acceptance.
# Never add an entry without reviewing the release PHPT and a Linux run.
KNOWN_FAILURES = {
    "Zend/tests/008.phpt": KnownFailure(
        "afb35c06dcd752ae296dbd69227e7fd96a302abb8b89897347c294fd8abc8003",
        ("e9afade7f9972a85af29d167453c8ea67580c45a39d101eed7d7c095360a263d",
         "1b5b72e17b0efe8aae1ae6f488b2042e2b9a26bdf7cea7debd4dae6334fcae2d",
         "3c76f87ead5127b6cb8683fae3097b297e997b1508f6c657c04a7dce9938d4f9",
         "3ef7dcb195e2b3b9a3aeddd220cd115dd17550a85fdae81b711eb3a54bc16a7d")),
    "Zend/tests/017.phpt": KnownFailure(
        "e75a975c3ccffa8f921dfdfc42fb3deb35989749a0f24f4bdfbbf0ed74157b12",
        ("e0d295b599ac8c9cb1b08623b1c147a92099281100763f547f0a246db1bd1582",
         "a1c0a61a2e3657a79f949d3133a541580a6e008ee85e8f49ff4c4882c877b813",
         "b7a2598d498c8819c8a70738cffab40510d028116c77efc20e7e1df77714cac5",
         "b16ee20ee6aead9d29b1b369de49a979a9c92f5e2ac2bd39aada0459ce3627a6")),
    "Zend/tests/019.phpt": KnownFailure(
        "a6efdee969245a433a9d71cd776da12a66008a37e25a574d714355801337272c",
        ("744a7b9e9ac89fff7dcfef2d1c4b0f6b57cf806cbb431f0abd866a0e5ad0d5cc",
         "a9428fe9c39511ca64abd08e99d80c4632f4678a1aaf4022817e362512cda0da",
         "f7a78891295238646d9a940fc6c7ec68a42a083a259f9029f1dccc28f29a6058",
         "711f2c0b032a380df318f60727a353bff001fb6f53c37bc372f3df2bb0f24699")),
    "Zend/tests/gc_034.phpt": KnownFailure(
        "86f48e170ed83018dcae3ca9070f94facbe77ab5c646d0cc2013a751cd8c544e",
        ("3ebfd4c5970e0a2c480d0de27bdd6fda34c1e7b6d82878fb1bc0b076939392b4",
         "063af55d73abaf9f7602895e1c0dba2635810fa5d01634b10b9479e92c8dbde4",
         "c5ed0790d7213f1c90e5f42975a1f5cad63fbea27477bd0087e854ef9e96e434",
         "0d5a47d3a09bd7806f4b74bb6ff7bcc419525e50c116aac35e65b8d55fa369bf")),
    "Zend/tests/get_resource_id.phpt": KnownFailure(
        "f4b113d680b262769e3503f73bf78d10bbb0778287da9c7b056b4204634210e6",
        ("95cbfa529676b9920900a82a7e4dbb9fc6695930024c95032d76c8e3cc6d5840",
         "e581cb945eee4216240cd580e42eb84ee5a43b52b39b173c4ef5186fe497f4be",
         "e2abad05f250a794a228aab9539708d1d6ce36df69963674785174e3d2daa661",
         "484676b6345ae277042f705aaeeee1945f2b32d7ee6285223efabc16a7844a9b")),
    "Zend/tests/isset_str_offset.phpt": KnownFailure(
        "3426bcb3db4f2ff3c03393e3140dd35b8b41255e69f8280ab29abcd24a4e35ef",
        ("e4105cf82d0a15bcb849705214ea3179b3281df89babe84ad036bd0e9a90cd37",
         "012b0aa9cc7c5cb7896d086d6ea2ad0a574766b9c2a766eb562d4433e8552214",
         "bbe29a0c5cb73ec2f4ef0cb84e2e7fcc3f808143162528dcdaa08bcdd5eb4186",
         "56b9f6450bb0505771dbb6883b69a86cd5af7dab4513618f910c82dd0d7e3594")),
    "Zend/tests/offset_array.phpt": KnownFailure(
        "48ef70d0177129e8aa3e939c9a2a2e747e19b6a6102feacf6bbd411c97780853",
        ("3df1a3c0baf585b1bbe4d360cb212404d50f45715b7a87eed4ba1b95c18e8d9d",
         "020ea868f6af4548ac43b72004b994dfceb479a409bd8608901dd81e212ba1a1",
         "9dfe0f20f6cbcbddcce2b1084d44f0ab1228532d97d53a11755711cc7720f7ff",
         "6de3e779df7fc5f8188a945f84adc2d2dcfe56894a9739fa23b42162ab467223")),
    "Zend/tests/offset_bool.phpt": KnownFailure(
        "cfc8c11db641966c83264ed7af40facb76f0657b0508ff59e41ccac167121a29",
        ("83a1503adc12f82ad805ca629d82504ca88e1301d41cbb267167a74745904b7e",
         "d3bb3b9fcc2f4c8a05d6973835c1fb3b6e2dcd0eefa1fd3e47378e4e3a96b09b",
         "b4364cae407172458c24347371c900927fcd1c71e4bb4d32b4684aeb27a8f72f",
         "fb2919defde6904dcc67cee2fc1bb1b38912c9b3954e2bb8916df9b31452d3ba")),
    "Zend/tests/offset_long.phpt": KnownFailure(
        "5ba85463a8562d1745c0e27c7452dc4f5bc029c6af77bdcc8706b7e09d1433be",
        ("726ec7215218798a52039f883f54484334d331a6db35e1003a7ac543941ff3ca",
         "b4a7d456ee4e1bb7e322a2e436779fbddb1410c51362987af99b9fbe437c6b97",
         "f30345f44d728444cdc879f1ca9282b45f233555d464d668fc81b6f5e96dba45",
         "4507584e7cc83dc2bc27ebcbd76ba6387390216985eed7d7b4c51397df570811")),
    "Zend/tests/offset_null.phpt": KnownFailure(
        "db490d1777d615a70c6c2a39bb3acb3cf78b668cdb788ba267e0868787cc606b",
        ("a0152a1eea9d2364a3ddb73eb09564b34d8f215a7aab58e6fb4c18ac9686a3af",
         "c63e09901e6be5dd78ac565322a76ff95e6796d18a101033850ad3f86b8d6604",
         "43d25e222225e32047d7b4230afa7e69646921145e9f9a5862c51bb5b5008c0e",
         "0191db5d07af8d2241d4839b7b8d924bc3b957101828693902fc1a3fed095b2b")),
    "Zend/tests/offset_string.phpt": KnownFailure(
        "cbea648af709689d3cb7fe6a751f88c13275e530742e457bbd58feed61c303fb",
        ("2333e7eb37c237466af1806e0211a259585f70d422a8502ea2d909b4c3ef3086",
         "38a939b393c8282f2edfba7d1b3b66c33193a4162cafdbafb5b75a649d6d93d2",
         "b5c1ada592e27579bdceebb172147930b4e0dc9ebc0aaba7f566b0bbf5e4b288",
         "30778b6c5306c8b20e3bf156c7c35153e2ad9c08f1beb0db80d62bae6f71d37b")),
    "Zend/tests/resource_key.phpt": KnownFailure(
        "f67b85947e2717e7f68162b296a458d0696c1d832bfd8312ad76695cf2b1185f",
        ("97bbd6a2034a7bc85383bca540f7ce092df8360cd133a386568704929fe9d10d",
         "59e9303a2e5c19576cd2291a0b307b29d22d649fd19b8db2908a904a86d5e037",
         "79a39ea44c94723cb13c2bf7a6637974c7dfd71ffcf223ef02cd64e20d2031d1",
         "232c52d79b7d4ee1191d956fdc1b51ac1380261c8d8b445b01e832c47d9f9e02")),
    "Zend/tests/settype_array.phpt": KnownFailure(
        "b1b5b1d046a6a8f86ccf00b9427976179bd5c2f79c782a747c8b4b9d47f2f268",
        ("5ee1ea75e31a1f3bee3d6d8e19079597bd4b7095820a0a4063339c6ed4be69ab",
         "1d86426057b8d7f09959e7913211094b609362601ea80cec4b4d6ab32660e05c",
         "37114ade5552fa45893c26d5194658f0a6097e4b774e170002d57e3d31a1168e",
         "310e7b29509e5514c7e2c9ded0e6f3eef41eb42651320db1f3ccc108f729dbfd")),
    "Zend/tests/settype_bool.phpt": KnownFailure(
        "ec5920c7231cf276ec41799164acbdaec0ceade74d097825abe42d3bf3ba4276",
        ("2ad94e5d258c46e4983b4015ed37315005c2514172fe1ad87ff5cb0d3d952c1c",
         "711dd98a381e3e79e57011effd9b2c5d14046b5f5bb5a9a32ea63a2ba1777c97",
         "c99b0a4dbcb2dfbf79f78630add44906fabaa7ad26872ca6eb8cc672dab8351a",
         "4c7444759a73b7f39d86444ab688d679bd56a7c81c22c3cf711a1816cc089dfc")),
    "Zend/tests/settype_double.phpt": KnownFailure(
        "d7c60208c9e5c3579277ebec49c302d0559b5d9de58bb1f46159d62beedfd3ef",
        ("39b8a5ad667ae4d746c40d21901f05d6ce181443d606d651a7bf8b1f7cd96bc9",
         "34b75cc1af9820b93476843c8212b84de0cf625cc54c0a952651018929456e9f",
         "2e5485d689a425a5a8b756e16bc0e6310694ea719c719876cb15736209085bdd",
         "ef48d4a44f9026c9f7dd9bbc4eac87dec1c8f8e14b4a2a4388b6152f1776289a")),
    "Zend/tests/settype_int.phpt": KnownFailure(
        "bbd0a736dcc0880aef1bcf100dd4cc31a081899f4b762aed24bce9f025093b13",
        ("7f365ad4b254d79697ab42b6f038be87b77de3ddfc942a6a16084a4dd4cd9354",
         "60ab0c0f018d0f8b9708041049e681c74d0d8b31a77b515ec30d38c5e8176fc8",
         "1c6fd3fabcfeb286cc2f8f9561e559966ff0daa33e2cbd48ac7c7909273f88c4",
         "8f12cd49ae3cf4488b1ab6ec4d133949a42c1cf294e4e742660c08ca189bfa58")),
    "Zend/tests/settype_null.phpt": KnownFailure(
        "25280e62359ad366d0f6b2fc0d69723fd46458c63845a1a91523e22034932866",
        ("b445a14dc82dcfcd7723f379efc9efd43946decd33904cf040addc21d3297044",
         "47324691ed6d52ce9f9701b003549a3cf2e3a63138bca377168ec448a3079124",
         "ed2fd32add42d5c9924f1ad4bb4f94569bd5e83b04cd20dbe70381c78bf5c37d",
         "2482aa6209f52e6fef92423092bb15ca7a74da23eb136d3fcab4d0f24f846dec")),
    "Zend/tests/settype_object.phpt": KnownFailure(
        "7142c2b97512ed15716408fbd8ef331bad1f12e217622cca26c3b6dd4834f494",
        ("9dd8f2d77e1e09f4d640d126aeace0588a1faaf936ba71482490d29ee94e0e72",
         "2679229dc1d66dcaad6bbb10dc3fbe05509579c80fca388e60773cea4f26f533",
         "077ec61a8633f3bc9332738835bfededebc15aa85a121e5816d490ef72c61280",
         "7087e4c0b111c49a87e73b849f611be9fed3872b29ee761bfdabe91d5a6454fe")),
    "Zend/tests/settype_resource.phpt": KnownFailure(
        "fbc1afcb0c153a35211018232fa3b8d5bbb3e56594336be0ce737c1d12e22296",
        ("93948265b8107407f24ae043b9c3063aceb1412d2826becf8081b0b41d6f1956",
         "12e5f5876ebaac7773b081b2386b236f115a1935d952b5a12e63d0c57127b656",
         "2d72c9e3a3666a6e0d47019d3a8dccb7bd0c09c332e5aaa9942fca9d446ab89b",
         "347b892a23938578d81877b6b3f1da3ae6657915efadf75555b7f0401cd63547")),
    "Zend/tests/settype_string.phpt": KnownFailure(
        "b6991ffda8e4b5c27b011ce0a2eb398c6870c51ec9a7296de5953958eb8c5e80",
        ("ceccfd4b83392a4d5cb871afdfb9f7ef39d980f5a5084c7f0e0de90d3cb48c07",
         "f0a6500fa457363db9ededb38f6e07bfcaa5c2edf3a81c80ef780543f6cd7ba8",
         "70bcbce5932692f0291375acafd5c92b867acd26993543664a3425974c1401bc",
         "88acffb18569f88e1cf591bc528e0689c54eb03d8b37cb975be6874744825525")),
}


class Refusal(NamedTuple):
    """A reviewed Linux pre-execution refusal, bound to its PHPT bytes and complete transcripts."""
    phpt_sha256: str
    stock: str
    run: str


# Reviewed refusals of the 257 second-batch paths (#458), in REFUSAL_PINS:
# PHPT SHA-256, then the complete stock and run transcript digests from the
# Linux ARM64 probe in #453, then the release path. Stock exited 255 with a
# compile-time diagnostic, phpc run matched it, and no target ran: pack
# refused with output equal to stock, and the macOS review in #450 refused
# the same paths. Neither run recorded a complete link comparison, so no
# pin claims one. A row matches only when the driver itself reports
# `link_diagnostic: MATCH`: the refused embedded link reproduced the raw
# stock exit status, stdout and stderr and left no output. Such a row stays
# a harness_error with no execution and earns no credit. The CI gate,
# distributed merge and certificate only stop treating it as unexpected.
# Any other result keeps its ordinary outcome and acceptance. These pins are
# separate from REJECTIONS and every other reviewed exception. Never add an
# entry without the release PHPT, a Linux run and a reviewed refusal.
REFUSAL_PINS = HERE / "php-8.4.29.refusals"
REFUSAL_PINS_SHA256 = "0ec47a5f29f6c34e514a1b2d194eed81a2da37092856abafb3fe5897fbc6eaf0"
REFUSAL_SDK = KNOWN_FAILURE_SDK
REFUSAL_COUNT = 257


def refusal_pins(raw):
    """Parse the pin file. Any change to its bytes fails closed."""
    require(hashlib.sha256(raw).hexdigest() == REFUSAL_PINS_SHA256, "changed refusal pins")
    pins = {}
    for line in raw.decode().splitlines():
        phpt, stock, run, path = line.split("  ")
        require(path.endswith(".phpt") and path not in pins and all(map(digest, (phpt, stock, run))),
                "invalid refusal pin")
        pins[path] = Refusal(phpt, stock, run)
    require(len(pins) == REFUSAL_COUNT and list(pins) == sorted(pins), "incomplete refusal pins")
    return pins


REFUSALS = refusal_pins(REFUSAL_PINS.read_bytes())


class PatternOnly(NamedTuple):
    """A reviewed Linux expectation-only comparison, bound to its PHPT bytes and complete transcripts.

    A truncated trace pins no stock or run transcript (None). It pins all
    four trace digests instead.
    """
    phpt_sha256: str
    stock_exit: int
    transcripts: tuple[str | None, str | None, str, str]
    traces: tuple[str, str, str, str] | None = None


# The only SDK whose transcripts these pins describe.
EXPECTATION_SDK = KNOWN_FAILURE_SDK
# Reviewed expectation-only comparisons of the second batches (#460). Each
# entry holds the PHPT SHA-256, the stock exit status and the four complete
# transcript digests from the Linux ARM64 probe in #453, in STAGES order.
# Stock and phpc run agreed. VM and embedded changed only stdout, kept the
# exit status and stderr, and still met the PHPT's own EXPECTF pattern.
# Each prints the staged script path, or a value that contains it, with its
# byte count: stock prints the staging path and both targets print the
# shorter virtual /__phpc__ path. The staging directory always has the same
# length and transcript_digest() splits it out, so these digests repeat:
# the #463 replay reproduced all 23 of them. A digest that does not repeat
# leaves its row unexpected.
# The macOS review in #450 reported the same outcome, exit and modes.
#
# A row that reproduces exactly these transcripts stays expectation_only:
# a failed comparison in the tested denominator with no credit. The CI
# gate, distributed merge and certificate only stop treating it as
# unexpected. Any other result keeps its ordinary outcome and acceptance.
#
# Five more entries are truncated Zend traces (#465). Their uncaught stack
# trace prints the staged file argument cut to 15 bytes, `'/tmp/phpt-xxxxx...'`,
# with five random characters of the staging directory, so their stock and
# run transcript digests never repeat. Each pins the stock exit, the VM and
# embedded transcript digests, which print the virtual path and repeat, and
# the four trace digests that phpt.trace_digest() records for these PHPT
# hashes only. Each trace digest cuts exactly the 15 bytes in verified stack
# frames and nothing else. The #463 replay ran them in three new containers:
# the VM and embedded digests agreed in all three, and two independent
# repeats agreed on every trace digest with one cut span in stock and run
# and none in the targets. These rows still need every driver digest.
#
# Never add an entry without reviewing the release PHPT and a Linux run.
EXPECTATION_ONLY = {
    "Zend/tests/attributes/005_objects.phpt": PatternOnly(
        "9d87ae7b4b44d1c6eff1880c75da19fb10e55b77f8c92eca297982740ce3faf2", 0,
        ("9d9d8b369f8d420f2a642260975e2ac85605acf389cbff2086f6c7c07054e037",
         "83422fbf8773af4f09543231af2de63b00a29077ff7bccd342bb5d23e8adf2d4",
         "c6761ff9819d71cca0dc3b0111acfaf907f84f9ab2d48b36129718fcc7d2bdc3",
         "8c829fefa93e2eadcbb6458ab6e85f99a756d8b2de71e6fb837a3a52c486a6e4")),
    "Zend/tests/attributes/031_backtrace.phpt": PatternOnly(
        "586a3e60a999a01bbead1df6e1fb877aae3ff7929058597275be65d105400709", 0,
        ("e7b66f73ffdf6d1205ca5589820e0d81c7d8e5b70e351fe323ca667a055ed521",
         "2b85012b505693ba236557b870c3c25ab2840aaadfb108f8697a2c50ce9f7c42",
         "a15d829c7c4096772a8441e1360d47e9fd91cda1c1320fec8ab9ca30132009bb",
         "6803d82719a008eb78d053730547a295a8b7ef8d1a41c14c320254a16daa69ab")),
    "Zend/tests/bug41209.phpt": PatternOnly(
        "0941a4b68043afbab0f1949b6bd4d2db6fa818e6cdd118bbd9e87462ae89572b", 255,
        (None, None,
         "7fc75246aab9c08e2c40a5c3432bd1d07a38f0df62d4e2eec71e3b3c3d5832c3",
         "0c5ae76f895ad3ee168dd40c7790283cbf0925fab97691abd50ae8ecefc7efc7"),
        ("ed7a4e0c0bbf58d14e518212c1ac70b2784fd4e6af412b840cb28bc5d31cf90d",
         "57bd00e2b8c3af0dd796fc3eae5684bc925602d4e161e6b3b2f4af3e47bd3e69",
         "e9f66241b8b5b5f12e8978893b9a39ac1d6f63d9d3c0cd213294347866562d4f",
         "ab8e8011faa24f21ec1a969b72627ef677d84d31eb78e002207c5ee00249f2a0")),
    "Zend/tests/bug45805.phpt": PatternOnly(
        "079b40f6d28a1295c751eed93d18abd024235799f6965f864e402f0aaa405368", 255,
        (None, None,
         "9a787f8297109d8bf1adb14d77dc7f2d19f11d1268ca568d4b107fb2039d8bd7",
         "fe9db5bb63d5b01de168d25d98e831f987e8bf2b37e01ac479f966170a8dcf92"),
        ("1cf4401c4b3704bef1dc4ed9a3809a66cacc043dcfe755d4353c8ddaa7369990",
         "a59ee962172cbc1583bc103021091fa25272b801c979adec3563ba068e498193",
         "c1cb7ae016b7b7a12a080d2b187f2c7699b5b46290667d6d266848628b1735d4",
         "3dd484fda26a97df74e7a403e80cb74ffc4c4cd3da3f33068c00920ca2787984")),
    "Zend/tests/bug51394.phpt": PatternOnly(
        "885caef7cb213e66c8a0cdbe13a836629e0c8be5fbb8a61166009845ba1c2a66", 255,
        (None, None,
         "89915d56e3b95a0943574c91e1320446f35f40c8e0c4dbc35e1e9e4ad8b62b2f",
         "d3b764e079637a5f11a125cbe47d84a05c938d1e8cd670e68bf77eaac745770e"),
        ("d1196cfb9bd19a19e4d86a1243792e903d5657cd59a827dc6e442143adf808cf",
         "7a654c607a5a4cde5b62989efe513e7f3721d05ff751e098bfc11a868b67d314",
         "3dfca5912bed152409cab59167b238a0d73f1a5fe51885f396b550f7e938da50",
         "f7da481c74f4cf238b8a18c412889c50fa767fa43a1393a1405567f8cbabf5e0")),
    "Zend/tests/bug52193.phpt": PatternOnly(
        "c9cd5a195533f57eab1a6b63729628bc177571f7de5b79781592bf16c0819ab9", 0,
        ("5a24aacda79df35734c7a1547a9a7c4075572a03788143be5f748d29a9ebc425",
         "6ae6e3d641d3ae9c851d415a30e16e320d5ed68da5428536a23ce28f919e88ad",
         "d9f4650d332fc74591c15027f8ac100e1ce03fba49ada86f88443b0b2a2b358c",
         "bb6f92d9d8f39335b2cb64696eb9e47e0ca8174b533b7ee953c935f3d022a029")),
    "Zend/tests/bug70321.phpt": PatternOnly(
        "864cc00a0e367dfe3b3febf21b934207230a5b09e812caf784c357f8b78202c0", 0,
        ("2caef534bd871f655cd6094ccdd7b62e86084d271ff8c73598185002053d16f5",
         "6d7e70a56cbb4bb2753fb67c03bc0b9a5f04d30ed5288c9ca0d926ef83796e10",
         "42eff92adb26bdce998cd35d0dc173b8ea1b74481d27ab8c91481ce7ec43cb18",
         "2bc17c24838b33b4813cd74f8fd8991f1e3af20c1196e31fa9fd9123ba168f53")),
    "Zend/tests/bug70944.phpt": PatternOnly(
        "f4d4065014bc449a2e91ae13006ca904772a84314f8f460077509464233ee584", 0,
        ("97ba6d493d7875d05a1c2b70148e37d142e5e65a60096ce40229aadead0c2d19",
         "c7eb4488721d29d260a8280b9056c1d49ed76a7837ee46643725bce78b05f7e0",
         "6d21040917d1de69851780cf9e22de1f87ad2450ac5ac1b85c0cd5b2be6ad83d",
         "f50998714089ab2d3ddd267cd5aba56fa78e00e8208f5336c35dbb467f52540e")),
    "Zend/tests/bug72101.phpt": PatternOnly(
        "7aee92e587aa1dcdf586f033dfc706a44ad0398cdd763d7436d5d5dcb9ee2692", 255,
        (None, None,
         "61d4f586910597b23ec2e7edd26bff189149607ddda2365080f0dadfbf5baa19",
         "8fc137100458d7c4a58250d1365e6d64864bbbd2794681eb496523c15310c086"),
        ("672da8fbeea336107ce933058c71cc6a51530d743289aceea15b7a290e49d9e5",
         "0a5071db9a6f7a61886421952686f8ef44cca88418aef0569f631b2b8e763409",
         "9a69c7a40ba21a20c42a9d4fa405d6202f66e520dbe76c57b7a42ca3d6ac8532",
         "d236d47edbfe6bf43436d90f9078eded6a9106a2a42969e298098fd88b0ffa5e")),
    "Zend/tests/bug72581.phpt": PatternOnly(
        "aaecf166f5918e8b9b5165fa8033860c8fa53b80e10f3a9b9b417da2140e737a", 0,
        ("806c13f7549c04d2d1a77d8ee287c551529ac3fc490884997027597f9cac007a",
         "07dbaeb42d9c6f384e118ade99a2f77aae3a2d4c25d59c570e8593f0bef2a9ad",
         "bdb9ccb26c3179d281344782c60420bb0c6d411773dde620d7b5d3abf7a44609",
         "6256fb09160d489c1fa1328641cbdc5b733f45ce6ccc28f990f23230e3bb9c56")),
    "Zend/tests/bug74164.phpt": PatternOnly(
        "8d5be9438404870e9058fad10cea1f161c50976ed7f2ca0cd50aafa0c592e8a7", 255,
        (None, None,
         "568768e0b315ae5f9000f44cb2c282d0d47250a22f803b7474a338b4f437fac0",
         "07bab60b02f3c176a681f103f1f326460195554a178ccf2b32e83c63a7e0a346"),
        ("ad4fe8e23987d50ccb06d76e01149879309bb842ef1c4ea7f1c71a1adf366bca",
         "fd227562d2a63af6be84af7b66fbb404e9db2286b361429e21066fe925640ad3",
         "d272ef8b52bf69f9d04a1f492b2c8242bf07e10cf137334d2cf852a2db07bfb1",
         "101585f72134bab462531acffa3810525885737f03887b6b4e5f5c88fa16cd1e")),
    "Zend/tests/constexpr/new_arg_eval.phpt": PatternOnly(
        "8b5a3c42cae16a62939a31aaf4b58ca3d630a8dccda754bd1cafd4dad3e9c184", 0,
        ("8bb79cceb495d0e0c05b6e5ea4e69515c2efca4b18c1e2596f875be98d37c721",
         "4103bbc56393838eaa6e4a51efe2cfe148d9026c98e82b03942e66f2401622b3",
         "b5681a0d90c087ecd0d6fb5f953a371e7057ea770e1c9e8ea6546ec6e9da3b11",
         "27b4bad33c6fc2656c3513f126ba86d3262b9c06047afc2bedaf2f6b7776be51")),
    "Zend/tests/magic_const_in_global_scope.phpt": PatternOnly(
        "2ef849b94011d4701d1ab30cb5d24d02505498bc0a3e770ceca46c2773a2af6f", 0,
        ("7b9163e00d286d7cde0d614f4326dc93f889cced586388d4e9e378ed0d9669d7",
         "667a50d5a429f65bc41fec7736ccbd26704943d1311dfb2a5aef365834b4a1fa",
         "6db98363420d352e556788f3f018b6d1726a1f6579035f0f0021f8e7d333d92c",
         "ecfd52cd2a0a13dbcfa8027cf78dda333fc4b50b7a5f63914c2c7b8415e7a650")),
    "ext/dom/tests/dom_set_attr_node.phpt": PatternOnly(
        "a93e2fb453ca4acc698ca0b38ca87c944ec8f2406952ff5f718a5b4d39ea6e7c", 0,
        ("1df51293483713a8884f6260d777e6f53e3ea2f276fd564dac158309f5c2d01a",
         "b52a53dca481511f8efee32308761fce68999c6695210f5ecc98155793fced48",
         "4f7e7f91f27dc7c632d3d3665ed9c120ade1c5a8bcdbdffcc2154e0df3382558",
         "f3646b93971d88804924a47460557beae1c79cbf81329b475ea5981d6406c5ee")),
    "ext/reflection/tests/ReflectionFiber_backtrace.phpt": PatternOnly(
        "33c0243c02dda1f9f478ed73e3035c66c521c287a8aa39b5a801ddcbf96f274c", 0,
        ("e42ad9bfd2539a952b2abf1cd4906f47fb94bcc38cf2bab584515bcd677fb4b1",
         "1320f43f9c2ea3480dde165c297f668d985e399e87ab4dbb3ebce55b4df15345",
         "5081f52ed24359a978cbfef8c62216e3b496848dcb9f82e42f00841489790b73",
         "a3e210618492ac83372dd63da786612a859017acde71fb5a1ecdbcac2d30a2c9")),
    "ext/reflection/tests/ReflectionFiber_basic.phpt": PatternOnly(
        "19899da3ae719b81ce300033ef28eecc67f142c2b41345a56dd7852bc9bdc97a", 255,
        ("6fa24563759e3c1a935434669a8b517dc295b11fe72b550e9b106ae18898b7b6",
         "e77291266b2ad6a43c133afca6ff25520871cd4c6576ca3db0ecd49de0c111c0",
         "b2f1d0d35b8274d7d1a6cc334db8179809e7ba70ad1de7246f720e500b627b4b",
         "1690c17ffaf6b51fed2ecbf7f47d95d56f216af9ba3b33a34c6c3b1f3ce23377")),
    "ext/reflection/tests/ReflectionFiber_bug_gh11121_1.phpt": PatternOnly(
        "c65679daf34e6743ba0f491c362fb0a99dbacaa611ff3c42266711b332e330f5", 0,
        ("737245ab44d6b69fe403be6ad72efb23a5ccf54d71fd570e3470fbad63c80cff",
         "7b688b0e32b85e56ba0eecd1d1232218df56495d6488b9c8c64e6cfc7b6f0645",
         "00b174c95239d3e3ec29024ccd892b08af23f05e2a6a7235489b916eb4085947",
         "5812b58d77056b599654aaaf8c4adc24921aad822a1ea9f898b376d1ff101e04")),
    "ext/reflection/tests/ReflectionFiber_bug_gh11121_2.phpt": PatternOnly(
        "3307781f4a011eeff3b4ec42061283bc68ec25881b02fa3c1e2aaa3e518d1cc2", 0,
        ("6bed341a1cfeb7c96ca9599d13a6859bc90ee7844e1d114668765c179209f2d2",
         "05a45a38aaa1e87798cfcf7689b642934e044c9492705dda26e9ddc0116c94dc",
         "99ad563f4df683dd1d6d596d3f99c4e0464b79820ad26b95dd5e27a8e1999bc4",
         "dceba6ec28cb2c3145ce08e59d94ddc10315fd7dc44ad8e034686af39500f09c")),
    "ext/reflection/tests/ReflectionFiber_errors.phpt": PatternOnly(
        "6501294a123fbe3c18b9ebc9ada67d2d55c69ce78497304782dc33a2c84bac30", 0,
        ("e3f61fa1b2033ad858d22753e7ea288266fdd72e4487dd60c6eaba6fdb5a854b",
         "9175600cd2726b959d7c50d2e69de7794e5b90ba838bd6437ec3b8fb16345db6",
         "19be02819854875ef56766fd28d4f2d6082b760f3c8026d550a7e3416516d1a3",
         "0eb66d691fae9dd502278523f515ee8b67d42bc1f43d01bbd1431f90627a6fe9")),
    "ext/reflection/tests/ReflectionFiber_notrace_2.phpt": PatternOnly(
        "0258c2bf548829e8be387af9eaebf0c2caa24dc6f4d8013dc021ab3b2afea8e7", 0,
        ("d1f5bc83de02c9fd57c289976a441d5a96f408e206489f25265248ef954db5da",
         "8b71b9f7a9db4aaa9d59db5d31353cd0976369d443eeea2a81d38fadbf6b59a1",
         "d8d0bd52eaeefbc033d20ae4b0a8ca9df98756084196517dfc9dd79ff13e0ccc",
         "cd70c338525045971e322206c57e87e2405606894d5aa442feabead9ed39e606")),
    "ext/reflection/tests/ReflectionGenerator_basic.phpt": PatternOnly(
        "3bafd5096ded0d937f7d60342f4b9c317684ee0b699b5250d6a566771f221903", 0,
        ("07f5b806639901862fcda437eb1b9ef29d6d99c861642f8db0deead808cf9acd",
         "897028006a86faf4bf64f524cc873070f0d44f98532454347e3b3d2de429ed3c",
         "008b1ef4cb950497947bddae1a505bff64be3b31045bf0a99c2b674209eadbe0",
         "9f88245cb6f4d5d7d7e2427e64b528e8df76c933a535594fe84710eef3c09385")),
    "ext/reflection/tests/ReflectionGenerator_getTrace.phpt": PatternOnly(
        "3b78796f6b02d63b74ff89e88c7a6745b5b181960a04f8cf798278210232fced", 0,
        ("90fd12ca1ee45e7143a602c7abadfde1612b5704aae7497bb1f374f9c7e96f03",
         "7d28ff13b917b5a79c34a859b44b320923ceb2148207437b2fc448ffc4249b28",
         "232fed8f2c3d28ea8322ac285b2d1cf250606f195af681597fe93b98bf925348",
         "fa437558c249a17f805985ffc88af406469ca6ee0156994667055b86b7f6dc54")),
    "ext/reflection/tests/ReflectionGenerator_in_Generator.phpt": PatternOnly(
        "677bf7a21e3c0dc064d1483212fb57a0e84fcc094e53f68de9eb50ecaa795c59", 0,
        ("91b4f430fd730a105e17133ddf82dce2bcd3842408c7b18b3a6093699edf127c",
         "2bac6e1ce90d71f4638f9ece4bc826b07d9c692334ffe5a35444cfd4e225ba2c",
         "4aa746647d8e6c4bc0f0a3813759f561664146223534b1588306e3770876ccf2",
         "01c1f155a2115dae6b0366e1f2493ba95a9b06d332bb6c8cd807792e27d9a8f9")),
    "ext/reflection/tests/gh22681/ReflectionClass_name.phpt": PatternOnly(
        "ac4f3ce563961f52bb67ee584fc008388779313566015dc5b8173a9b4fe2c8c2", 0,
        ("d7095a298411c45b639280a41885066bbb977fdeb8f1c85366fbf90ce18a45f3",
         "c89c08ca2219e02c69f82b212e8f19622a7d317d9edfc12391e1e7d3fe4dec25",
         "9e1ca5c7a7f861852db6f5bc46ef1fa31d201073aea03cddbbb3fde4ac732e8f",
         "fedf60488a810e662cef3a0b78b78bd47f4df7b2e133058fe52cb0171ce4b11b")),
    "ext/reflection/tests/gh22681/ReflectionFunctionAbstract_name.phpt": PatternOnly(
        "0851055d9c3b81ec6fa69878a10d0ec30e61909aea1b71ead427600bfee5d2ca", 0,
        ("3277252d148405776e0f79abb56d8c6fc1e7acce0554e093310e99bbaa6d3a6a",
         "51920b03a7869d5d554e657c1b08d3ab3b7ec559b57bb291862d756d271cfd18",
         "679f04a8c3db5469d7006e979a22c9d9de9d5d603c1f73edf7d7970434748c51",
         "17cacd23cd8a91f9586909d6dc22915138bf86be3f0cc5796736e2c8e311f52e")),
    "ext/spl/tests/bug46051.phpt": PatternOnly(
        "d60b220874bcc4f3ce86cd395efa7afc29bc81dcb29a4d5fc5b6f8509410ea04", 0,
        ("24ea6c88a2edc860ff9eec18c07097b7791a0fddc3f58a738c06c9849e0e7fc1",
         "99c6abc782743ee32adae66d1ad82b32cceb70c172258d2931a4760fc8d867a5",
         "2fe77b6087883ab1fbc3cb086bb1cb4d92283d6cd4c510b7fefbae7a075972e3",
         "bbc8ae617d5aa460467623efc8a2540deb145d4bf1436ac06a7dc7d394c5f86a")),
    "ext/standard/tests/array/array_walk_closure.phpt": PatternOnly(
        "86c375e602f8bd41e5c1d08543f2fdf5f4cce91662c6339f12d9e1b46abb1be2", 0,
        ("6b965d071d48f4d7b0240037e2b59649d16b9391c080c2e73d9386b538bbad29",
         "fdfe20b76f66b5a25025d6906fc969a9e5a38d485ecedd9862a4173d23160c8a",
         "08f7db3be302826ff633949494ce7e07b507ed25cf24eb94c307dc9e065df7fb",
         "83f3f1314b4e69ebd8f318ce2d2c23025c63b9e3ba0ad47468cd43e46b86e9ff")),
    "ext/standard/tests/serialize/bug81111.phpt": PatternOnly(
        "563cd4bc1cc12a0e72a6848d415cfc9b89a8e5ded67e8f8c446a6867f5ace8ae", 0,
        ("5897c6e79cb13617822c359c0c313f53b93bb33a4db336e3910941d6c3f92862",
         "6e74e98d3425a0a133f8413d1e03332ae28c57ed36fcacc23fa235efd087cffb",
         "49a834347cad9322f40570df194aec5cade4f5b86fc55780dd6c07740ef985ec",
         "88409a0c3c75e24f4d2908232c4493e04d95d70e83295b30f28e81ade91e3541")),
}
# The truncated traces: their rows also carry the driver's trace digests.
TRACE_EXPECTATIONS = frozenset(path for path, pin in EXPECTATION_ONLY.items() if pin.traces)
# Paths whose acceptance needs complete driver evidence in every check.
COMPLETE_EVIDENCE = frozenset(KNOWN_FAILURES.keys() | REFUSALS.keys() | EXPECTATION_ONLY.keys())
OUTCOMES = ("pass", "comparison_failure", "matching_rejection", "expectation_only",
            "xfail", "diagnostic_only", "skip", "unsupported", "harness_error")
REPORT_FIELDS = set("""
    local files auto_extensions php version runtime baseline phpc compiler_revision
    phpc_sha256 root timeout results sdk summary verdicts jobs allow_unlimited_memory
    pack_diagnostics modes
""".split())
ROW_FIELDS = {"test", "sha256", "status", "reason", "verdict", "stock_exit",
              "expectations", "pack_diagnostic", "link_diagnostic", "xfail", "stock_expectation",
              "transcripts", "traces", *MODES}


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
    # Complete transcript digests are optional driver evidence. validate() checks their shape.
    require(isinstance(report, dict) and report.keys() in (REPORT_FIELDS, REPORT_FIELDS | {"transcript_digests"}),
            "unexpected report schema")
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


def stage_digests(transcripts):
    """Normalize driver digests to every stage in order. A stage that did not complete is None."""
    transcripts = transcripts if isinstance(transcripts, dict) else {}
    return {stage: transcripts.get(stage) for stage in STAGES}


def known_transcripts(path, transcripts):
    """True when every stage reproduced the reviewed Linux failure transcript exactly."""
    known = KNOWN_FAILURES.get(path)
    return known is not None and transcripts == dict(zip(STAGES, known.transcripts))


def complete_digests(digests):
    """True when every stage, in order, has a digest."""
    return (isinstance(digests, dict) and list(digests) == list(STAGES)
            and all(digest(value) for value in digests.values()))


def fixed_transcripts(path, transcripts, traces=None):
    """True when a strict pass of a known failure or expectation-only path carries complete, new target evidence.

    The driver proves a pass. A digest cannot, because targets print the
    virtual entry where stock prints the staging path. It can only expose a
    pass that still printed the reviewed transcript. A truncated trace also
    needs complete trace digests with new target digests. No other path may
    carry trace digests.
    """
    known = KNOWN_FAILURES.get(path) or EXPECTATION_ONLY[path]
    pinned = getattr(known, "traces", None)

    def new(digests, pins):
        return all(digests[stage] != value for stage, value in zip(STAGES[2:], pins[2:]))

    return (complete_digests(transcripts) and new(transcripts, known.transcripts)
            and (traces is None if pinned is None else complete_digests(traces) and new(traces, pinned)))


def known_failure(row, outcome, sdk):
    """True only for the exact reviewed Linux failure of a known path.

    The caller keeps the comparison_failure outcome. Without the reviewed SDK
    or complete matching digests, the row stays unexpected.
    """
    known = KNOWN_FAILURES.get(row.get("test"))
    return (known is not None and sdk == KNOWN_FAILURE_SDK and outcome == "comparison_failure"
            and row.get("sha256") == known.phpt_sha256 and row.get("status") == "FAIL"
            and row.get("verdict") == "FAIL" and row.get("stock_exit") == 0
            and tuple(row.get(mode) for mode in MODES) == ("PASS", "FAIL", "FAIL")
            and not {"pack_diagnostic", "xfail", "stock_expectation", "source_sha256"} & row.keys()
            and "transcripts" in row and known_transcripts(row["test"], stage_digests(row["transcripts"])))


def pattern_transcripts(path, transcripts, traces=None):
    """True when every stage reproduced the reviewed Linux expectation-only transcript exactly.

    A truncated trace needs every driver digest, the pinned VM and embedded
    ones, and exactly its four pinned trace digests. Its stock and run
    digests keep five random characters, so only their trace digests are
    compared. No other path may carry trace digests.
    """
    pin = EXPECTATION_ONLY.get(path)
    if pin is None:
        return False
    if pin.traces is None:
        return traces is None and transcripts == dict(zip(STAGES, pin.transcripts))
    return (complete_digests(transcripts) and (transcripts["vm"], transcripts["embedded"]) == pin.transcripts[2:]
            and traces == dict(zip(STAGES, pin.traces)))


def row_traces(row):
    """The driver's trace digests normalized to every stage, or None when the row has none."""
    return stage_digests(row["traces"]) if "traces" in row else None


def pattern_only(row, outcome, sdk):
    """True only for the exact reviewed Linux expectation-only comparison of a pinned path.

    The caller keeps the expectation_only outcome. Without the reviewed SDK,
    the pinned PHPT, stock exit and transcripts, and both targets meeting
    the PHPT expectation with only a stdout difference, the row stays unexpected.
    """
    pin = EXPECTATION_ONLY.get(row.get("test"))
    return (pin is not None and sdk == EXPECTATION_SDK and outcome == "expectation_only"
            and row.get("sha256") == pin.phpt_sha256 and row.get("status") == "FAIL"
            and row.get("verdict") == "EXPECTATION_MATCH" and row.get("stock_exit") == pin.stock_exit
            and tuple(row.get(mode) for mode in MODES) == ("PASS", "FAIL", "FAIL")
            and row.get("expectations") == dict(vm="MATCH", embedded="MATCH")
            and not {"pack_diagnostic", "link_diagnostic", "xfail", "stock_expectation",
                     "source_sha256"} & row.keys()
            and "transcripts" in row
            and pattern_transcripts(row["test"], stage_digests(row["transcripts"]), row_traces(row)))


def refused_transcripts(path, transcripts):
    """True when stock and run reproduced the reviewed transcripts and no target executed."""
    pin = REFUSALS.get(path)
    return pin is not None and transcripts == dict(stock=pin.stock, run=pin.run, vm=None, embedded=None)


def refused_evidence(path, transcripts, diagnostics):
    """Repeat the refusal check on sanitized evidence: exact digests and both raw comparisons."""
    return refused_transcripts(path, transcripts) and diagnostics == dict(pack="MATCH", link="MATCH")


def executed_transcripts(path, transcripts):
    """True when a strict pass of a refusal path shows complete evidence that every target ran.

    The driver proves a pass. A refused target leaves no digest, so a pass
    without one for each stage cannot be fresh.
    """
    return (path in REFUSALS and isinstance(transcripts, dict) and list(transcripts) == list(STAGES)
            and all(digest(value) for value in transcripts.values()))


def refusal(row, outcome, sdk):
    """True only for the exact reviewed Linux refusal of a pinned path.

    The caller keeps the harness_error outcome. Without the reviewed SDK,
    the pinned PHPT and transcripts, and complete stock, pack and link
    equality from the driver, the row stays unexpected.
    """
    pin = REFUSALS.get(row.get("test"))
    reason = row.get("reason")
    return (pin is not None and sdk == REFUSAL_SDK and outcome == "harness_error"
            and row.get("sha256") == pin.phpt_sha256 and row.get("status") == "FAIL"
            and row.get("verdict") == "FAIL" and row.get("stock_exit") == 255
            and tuple(row.get(mode) for mode in MODES) == ("PASS", "FAIL", "FAIL")
            and row.get("pack_diagnostic") == "MATCH" and row.get("link_diagnostic") == "MATCH"
            # Only the two refused targets failed. The previews prove nothing more.
            and isinstance(reason, str) and reason.startswith("vm pack exit 255, ")
            and " | embedded link exit 255, " in reason
            and not {"expectations", "xfail", "stock_expectation", "source_sha256"} & row.keys()
            and isinstance(row.get("transcripts"), dict) and set(row["transcripts"]) == {"stock", "run"}
            and refused_transcripts(row["test"], stage_digests(row["transcripts"])))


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
    # Only the reviewed truncated traces record trace digests. validate() checks their shape.
    require("traces" not in row or path in TRACE_EXPECTATIONS, f"unexpected trace digests for {path}")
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
    if "link_diagnostic" in row:
        require(any(part.startswith("embedded link exit 255,") for part in parts), "missing link refusal")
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
