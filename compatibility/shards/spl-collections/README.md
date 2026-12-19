# SPL collections, iterators and exceptions on PHP 8.4.29

The [manifest](php-8.4.29.sha256) reserves 150 distinct paths directly in
`ext/spl/tests/` at php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). Each SHA-256 covers the
whole PHPT. All pins matched the [release inventory](../../census/README.md#verify-the-inventory)
and the checkout.
See the [twelve-report census](../../census/README.md#twelve-report-snapshot).

## Frozen SDK result

**All 150 paths passed all three comparisons.** Stock PHP 8.4.29 NTS met
every expectation. It exited 0 in 138 cases and 255 in 12. For both groups,
`phpc run`, relocatable VM and linked embedded execution matched stock on
exit status, stdout and stderr under the [driver's path rules](../../README.md#reading-results).
The driver exited 0 with no failures, skips, unsupported cases, timeouts,
pack rejections or expectation-only matches.

The 12 expected fatal errors all occurred during execution. Names below
omit `.phpt`.

| Diagnostic | Cases |
| --- | --- |
| Invalid argument types | `SplDoublyLinkedList_offsetGet_param_array`, `SplDoublyLinkedList_offsetGet_param_string`, `iterator_count`, `iterator_to_array` |
| Missing extraction flags or cached string | `SplPriorityQueue_setExtractFlags_zero`, `iterator_036` |
| Invalid reference assignment or iteration by reference | `iterator_035`, `iterator_069`, `spl_iterator_recursive_getiterator_error` |
| Private property access | `arrayObject_setFlags_basic2` |
| Reserved class name during iteration | `RecursiveIteratorIterator_dtor_order` |
| Exception from a generator after its first yield | `iterator_count_exception` |

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at `aa05df128021c3fc49da78f62af1546b5b435fe7`,
compiler `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` registry. The compiler and archive hashes
below matched before and after the run. The report's SDK fingerprint
matched the [standard strings run](../standard-strings/README.md).
These results establish agreement for this sample and build only.
They do not establish native dispatch or coverage of all SPL behavior.

## Selection and review

The rule and manifest were frozen before execution. Start with the 661
PHPTs directly in this directory. Lowercase the filename and match any
prefix below. Remove previously claimed paths, then defer whole files
larger than 700 bytes to bound manual review. Keep the original spelling
and inventory order for the remaining paths.

| Filename prefixes | Matched | Claimed | Over 700 bytes | Reviewed | Pinned |
| --- | ---: | ---: | ---: | ---: | ---: |
| `spldoublylinkedlist`, `splfixedarray`, `splheap`, `splobjectstorage`, `splpriorityqueue`, `splqueue`, `splstack`, `arrayobject` | 114 | 6 | 43 | 65 | 65 |
| `heap_`, `pqueue_`, `fixedarray_`, `dllist_`, `spl_heap`, `spl_pq` | 63 | 0 | 24 | 39 | 38 |
| `iterator_`, `recursiveiteratoriterator`, `regexiterator`, `appenditerator`, `callbackfilteriterator`, `recursivecallbackfilteriterator`, `spl_iterator`, `spl_caching`, `spl_limit`, `spl_recursive` | 111 | 2 | 62 | 47 | 47 |
| Total | 288 | 8 | 129 | 151 | 150 |

[Stdlib](../../stdlib/upstream.sha256) already covers all eight paths
below. [Upstream](../../upstream/php-8.4.29.sha256) also covers the last
two. [Zend calls](../zend-calls/php-8.4.29.sha256),
[standard arrays](../standard-array/php-8.4.29.sha256),
[standard strings](../standard-strings/php-8.4.29.sha256) and
[Zend objects](../zend-objects/php-8.4.29.sha256) have no overlap.

- `AppendIterator_invalid_ctor.phpt`, `ArrayObject__serialize_saves_iterator_class.phpt`
- `ArrayObject_illegal_offset.phpt`, `RecursiveIteratorIterator_invalid_aggregate.phpt`
- `SplDoublyLinkedList_add_invalid_offset.phpt`, `SplFixedArray_fromarray_indexes.phpt`
- `SplDoublyLinkedList_lifoMode.phpt`, `SplFixedArray_nested_foreach.phpt`

I read every section and checked dependencies for all 151 candidates.
I deferred `heap_003.phpt` because `shuffle()` randomizes insertion order.
Even with a fixed expected sort order, the four processes could exercise
different sequences of comparisons. No other candidate needed deferral.

All 150 pins have `TEST` and `FILE`, with 126 `EXPECT` and 24 `EXPECTF`.
There are 67 `CREDITS` sections. The only other section is `EXTENSIONS`
in `iterator_006.phpt`. It uses the SDK's SimpleXML on a literal document
with no external references. `RecursiveIteratorIterator_dtor_order.phpt`
evaluates a fixed declaration using a reserved class name to force a fatal
error during iteration. The self-references in the dump and collection
tests are bounded. The programs need no separate fixtures, setup, cleanup,
filesystem access, network access or subprocesses.

## Reproduce offline

Use the repository root on macOS with Python 3.9+, Git supporting
`--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set `PHP_SRC` to a
stable trusted php-src checkout, `PHPC` to the verified compiler executable,
`PHPC_EMBED_RUNTIME` to the matching [full SDK](https://nwidart.github.io/phpc/guides/executable/)
and `PRIVATE` to a private directory outside the repository. Use absolute
paths. Verify the compiler build record before setting its revision.
Review all sections again before changing any pin.

Run this in Bash. It checks the hashes, rejects overlapping paths, and
denies network access to the driver and its children. The report stays
private and the command refuses to overwrite an existing report.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/spl-collections.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/spl-collections/php-8.4.29.sha256
report="${PRIVATE:?}/spl-collections.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
10d8adf58be17d1718af3a6704606f124a92a3abec32af0517679f4c2e6d8b4b  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream,shards/{zend-calls,standard-array,standard-strings,zend-objects}/php-8.4.29}.sha256 > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified manifest contains only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 150
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
shasum -a 256 -c "$scratch/inputs"
echo "Driver exit $rc"
python3 -B - "$scratch/pins" "$report" <<'PY'
import hashlib, json, os, sys
from pathlib import Path

sys.path.insert(0, "compatibility/ci")
from compare import validate
from collections import Counter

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
    if row["status"] != "PASS":
        print(name, row.get("stock_exit"), row["verdict"])
PY
~~~

Inspect the counts even on exit 0, which permits skips and unsupported
cases. Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.
