# PHP 8.4.29 legacy DOM nodes

**All 140 [pinned tests](php-8.4.29.sha256) passed in all three modes.**
Stock PHP met every upstream expectation. For each case, `phpc run`, the
relocatable VM and linked embedded execution matched stock on exit status,
stdout and stderr under the [driver's path rules](../../README.md#reading-results).
The offline driver exited 0. There were no failures, skips, unsupported
cases, timeouts, pack diagnostics, rejections or expectation-only matches.

Stock exited 0 for 139 cases. In `bug79852.phpt`, counting the same
`IteratorIterator` a second time attempts to rewind the DOM node list's
internal iterator. All four executions raised the expected uncaught
“Iterator does not support rewinding” error and exited 255.

## Frozen SDK result

On 2026-12-19 the [driver](../../phpt.py) at
`99c3317fda68fa2eea4f5b5f2e7c0a5eda661971` ran on macOS 27.2.1 arm64
with compiler `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. The full
`phpc-8.4.29-darwin-aarch64-v2` SDK supplied stock PHP and all three
candidate modes. The commands below record the SHA-256 values for the
manifest, compiler, SDK archive and report's SDK metadata.

Every whole-file SHA-256 matched the tagged blob, frozen inventory, checkout
and report row. The manifest, checkout files, compiler and SDK archive
were unchanged after execution. These local results measure observable
behavior only. They do not establish native dispatch or detect memory leaks.
Independent review, registration and Linux verification remain separate.
The [published census](../../census/README.md#twenty-six-report-snapshot)
is unchanged. The 20% target requires 4,344 strict matches out of 21,720.

## Selection and manual review

The [release inventory](../../census/README.md#verify-the-inventory) contains
468 direct children matching `ext/dom/tests/[^/]+\.phpt` at php-src tag
`php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). None overlap
the 26 registered selections or other shard claims checked before the run.
The 145 [modern DOM tests](../dom-modern/README.md) live in a subdirectory.

I used the following screen to prioritize small, self-contained files.
It deliberately over-excludes, including matches in titles and expectations.
Starting with the direct children in inventory order, read each verified
whole file as Latin-1 for a one-to-one byte mapping.

1. Defer 71 files with a section name outside `TEST`, `EXTENSIONS`, `FILE`,
   `EXPECT`, `EXPECTF` and `CREDITS`. Extract names with Python
   `re.findall(r'^--([A-Z_]+)--', text, re.M)`.
2. Defer 231 more matching the expression below with Python `re.search`
   and `re.I`. This screens for fixture access, external resources, HTML,
   modern DOM, process calls and known hazards.
3. Sort the remaining 166 by byte length then path, both ascending. Set
   aside the six largest. I read the executable section and checked the
   dependencies of each of the first 160. I deferred the 20 cases below
   and froze the other 140 in inventory order before execution.

~~~text
include|require|__DIR__|__FILE__|\bfile(?!--)|->(?:load|save)\s*\(|html|entity|doctype|dtd|schema|relaxng|LIBXML|Dom\\|\b(?:exec|system|unlink|fopen|readfile|chdir|getenv)\b|\boom|str_repeat|GHSA|use.after.free|segfault|crash|double.free|\buaf\b
~~~

| Deferred before execution | File stems |
| --- | --- |
| Null pointer, access violation or heap overflow regressions | `gh15137`, `gh20722`, `gh16149`, `gh15551`, `bug77569`, `gh16465` |
| Internal assertion regressions | `bug75451`, `gh16594`, `gh15910`, `gh16593`, `gh17991`, `gh23897` |
| Deleted XPath results, dangling references, node corruption or a sibling cycle | `bug69373`, `bug66502`, `bug_lifetime_parentNode_getAttributeNodeNS`, `bug36756`, `gh23365` |
| Unrestricted PHP callback registration with node removal or a foreign document | `xpath_php_function_removes_argument_node`, `xpath_php_function_foreign_doc` |
| Malformed fragment with suppressed parser diagnostics | `DOMDocumentFragment_appendXML_error_003` |

Every pin has one `TEST`, one `FILE` and one expectation (135 `EXPECT`,
five `EXPECTF`). There are 42 `CREDITS` sections and 139 `EXTENSIONS`
sections. Only `gh16317` uses DOM without declaring it. Two tests also
declare SimpleXML. The full SDK provides DOM, libxml, SimpleXML, JSON,
Reflection and SPL. All XML is built or parsed in memory. Namespace URIs
are identifiers. No case loads an entity, external resource or fixture,
starts a subprocess or needs setup or cleanup.

The tests cover live lists during removal, attribute adoption across
documents, fragment reuse, text normalization and namespace conflicts.
XPath tests check context nodes, namespace registration and node-set
conversion. The two callback tests allow only `strrev` or the local
`node_test` function, which counts nodes and sums name lengths.

## Reproduce offline

Run in Bash from the repository root on macOS with Python 3.9+, Git
supporting `--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set absolute
paths for `PHP_SRC` (stable, trusted php-src checkout), `PHPC` (verified
compiler), `PHPC_EMBED_RUNTIME` (matching full SDK) and `PRIVATE` (private
directory outside the repository). Verify compiler provenance before
setting the revision. Review all sections again before changing any pins.
Keep raw reports private.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/dom-nodes.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/dom-nodes/php-8.4.29.sha256
report="${PRIVATE:?}/dom-nodes.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
36a7b2c164761a0a1c428d7d246ce41ff6ba5932fc83e14f80105c361ad7d015  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 \
  compatibility/shards/{zend-calls,standard-array,standard-strings,zend-objects,date-values,language-classes,reflection-symbols,spl-collections,standard-math,bcmath-values,array-functions,dom-modern,json-filter,object-serialization,reflection-members,regular-expressions,simple-xml,spl-interfaces,string-functions,unicode-text,zend-enums,zend-exceptions,zend-generators,zend-types}/php-8.4.29.sha256 > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 140
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
echo "Driver exit $rc"
shasum -a 256 -c "$scratch/inputs"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
python3 -B - "$scratch/pins" "$report" <<'PY'
import hashlib, json, os, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "compatibility/ci")
from compare import validate

report = json.loads(Path(sys.argv[2]).read_bytes())
rows = validate(report)
sdk = hashlib.sha256(json.dumps(report["sdk"], sort_keys=True).encode()).hexdigest()
if (sdk != "5eb6cd4cfd54db15dbe75c821d73e4ae474084f8afac5ad6efe3643d0341855b"
        or report["compiler_revision"] != os.environ["PHPC_COMPILER_REVISION"]
        or report["phpc_sha256"] != "437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437"
        or report["baseline"] != "sdk" or report["auto_extensions"]
        or set(report["modes"]) != {"run", "vm", "embedded"}
        or report["jobs"] != 1 or report["timeout"] != 30):
    sys.exit("Different compiler, SDK or run settings")
pins = {n: h for h, n in (s.split("  ") for s in Path(sys.argv[1]).read_text().splitlines())}
if {n: row["sha256"] for n, row in rows.items()} != pins:
    sys.exit("Report does not cover the manifest")
for key in ("summary", "modes", "verdicts", "pack_diagnostics"):
    print(key, report[key])
print("Stock exits", Counter(row.get("stock_exit") for row in rows.values()))
for name, row in rows.items():
    if row["status"] != "PASS" or row.get("stock_exit"):
        print(name, row.get("stock_exit"), row["verdict"])
PY
~~~

Check the counts even on exit 0, which permits skips and unsupported cases.
Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.
