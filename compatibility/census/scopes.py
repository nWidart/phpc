"""Disjoint review scopes for unmeasured PHP 8.4.29 PHPTs, decided by path alone.

The candidate inventory groups unmeasured paths with these rules. The census
registry requires every pin of a selection named after a scope, or of one of
its exact second batches, to belong to that scope, so a registered selection
cannot drift outside its review pool.
"""
import re
from typing import NamedTuple

BUG_ID = re.compile(r"bug(\d+)")


class Scope(NamedTuple):
    name: str
    issue: str  # "#NNN" for a scope with an open review issue, else "-"
    prefixes: tuple  # directories, each ending in "/"
    direct: bool = False  # direct children only
    pattern: str = ""  # regex searched in the path after the prefix, ignoring case
    bug_ids: tuple = ()  # half-open range of the leading bug ID


ZEND = ("Zend/tests/",)
STANDARD = "ext/standard/tests/"
# Ordered and first match wins, so scopes are disjoint by construction. Each
# scope supplied one registered selection of the same name, reviewed from its
# pool. Keep the rules unchanged so those selections stay inside their pools.
SCOPES = (
    Scope("zend-bugs-low", "#315", ZEND, True, r"^bug\d", (0, 60000)),
    Scope("zend-bugs-high", "#316", ZEND, True, r"^bug\d", (60000, 10 ** 9)),
    Scope("array-extra", "#317", (STANDARD + "array/",)),
    Scope("strings-extra", "#318", (STANDARD + "strings/",)),
    Scope("zend-gh-issues", "-", ZEND, True, r"^gh\d"),
    Scope("zend-direct-a-e", "-", ZEND, True, r"^[a-e]"),
    Scope("zend-direct-f-z", "-", ZEND, True),
    Scope("zend-type-declarations", "-", ("Zend/tests/type_declarations/",)),
    Scope("zend-features-a-m", "-", ZEND, False, r"^[a-m]"),
    Scope("zend-features-n-z", "-", ZEND),
    Scope("php-language", "-", ("tests/",)),
    Scope("standard-general", "-", (STANDARD + "general_functions/",)),
    Scope("standard-values", "-", tuple(STANDARD + name + "/" for name in (
        "math", "serialize", "url", "password", "class_object", "versioning", "crypt"))),
    Scope("date-extra", "-", ("ext/date/tests/",)),
    Scope("spl-extra", "-", ("ext/spl/tests/",)),
    Scope("dom-extra", "-", ("ext/dom/tests/",)),
    Scope("mbstring-values", "-", ("ext/mbstring/tests/",)),
    Scope("core-extensions", "-", tuple(f"ext/{name}/tests/" for name in (
        "reflection", "hash", "tokenizer", "ctype", "json", "bcmath", "random", "filter"))),
    Scope("xml-family", "-", tuple(f"ext/{name}/tests/" for name in (
        "simplexml", "xml", "xmlreader", "xmlwriter", "libxml"))),
)


def scope_of(path):
    for scope in SCOPES:
        prefix = next((p for p in scope.prefixes if path.startswith(p)), None)
        if prefix is None:
            continue
        rest = path[len(prefix):]
        if scope.direct and "/" in rest or scope.pattern and not re.search(scope.pattern, rest, re.I):
            continue
        if scope.bug_ids and not scope.bug_ids[0] <= int(BUG_ID.match(rest)[1]) < scope.bug_ids[1]:
            continue
        return scope.name
    return "unscoped"


# Second batches reviewed from the pool that remained after the first selection
# of the scope they extend. Only these exact names inherit a scope's rule. Any
# other suffix or name owns no scope.
SECOND_BATCHES = {f"{name}-2": name for name in (
    "zend-bugs-low", "zend-bugs-high", "array-extra", "zend-direct-f-z",
    "zend-type-declarations", "zend-features-a-m", "zend-features-n-z",
    "standard-values", "date-extra", "spl-extra", "dom-extra", "core-extensions")}


def owner(name):
    """The scope whose pool a selection named `name` was reviewed from, or None."""
    if any(scope.name == name for scope in SCOPES):
        return name
    return SECOND_BATCHES.get(name)
