"""Disjoint review scopes for unmeasured PHP 8.4.29 PHPTs, decided by path alone.

The candidate inventory groups unmeasured paths with these rules. The census
registry requires every pin of a selection named after a scope, or of one of
its canonical numbered batches, to belong to that scope, so a registered
selection cannot drift outside its review pool.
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


# A batch number is 2 or more, in ASCII digits, without a sign or leading zero.
NUMBER = re.compile("[2-9]|[1-9][0-9]+")


def names(scopes):
    """The scope names, refused if any name is repeated or could read as a numbered batch."""
    result = frozenset(scope.name for scope in scopes)
    if len(result) != len(scopes) or any(re.search("-[0-9]+$", name) for name in result):
        raise ValueError("scope names must be unique and must not end in a number")
    return result


NAMES = names(SCOPES)

# The twelve second batches that #441 reviewed and #470 registered, each from
# the pool that remained after the first selection of its scope. The
# second-batch probe and its tests keep this frozen set. Ownership comes from
# owner(), which accepts any canonical numbered batch.
SECOND_BATCHES = {f"{name}-2": name for name in (
    "zend-bugs-low", "zend-bugs-high", "array-extra", "zend-direct-f-z",
    "zend-type-declarations", "zend-features-a-m", "zend-features-n-z",
    "standard-values", "date-extra", "spl-extra", "dom-extra", "core-extensions")}


def batch(name):
    """The scope of a canonical numbered batch `<scope>-<n>` with n of 2 or more, or None.

    Only an existing scope name followed by one hyphen and a canonical number
    qualifies. `zend-bugs-low-3` belongs to `zend-bugs-low`. Names such as
    `zend-bugs-low-1`, `zend-bugs-low-02`, `zend-bugs-low-2-2`, `zend-bugs-low3`
    or `upstream-2` belong to none.
    """
    scope, hyphen, number = name.rpartition("-")
    return scope if hyphen and scope in NAMES and NUMBER.fullmatch(number) else None


def owner(name):
    """The scope whose pool a selection named `name` was reviewed from, or None."""
    return name if name in NAMES else batch(name)
