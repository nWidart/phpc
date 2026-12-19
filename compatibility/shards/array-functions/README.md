# PHP 8.4.29 array functions

**All 139 additional tests passed in all three modes.** Stock PHP 8.4.29
NTS met every expectation. For each test, `phpc run`, relocatable VM and
linked embedded execution matched stock on exit status, stdout and stderr
under the [driver's path rules](../../README.md#reading-results).
The offline run exited 0 with no failures, skips, unsupported cases,
timeouts, pack rejections or expectation-only matches.

Stock exited 0 in 137 cases and 255 in two. In `array_next_error2.phpt`
and `prev_error3.phpt`, passing a literal array to `next()` or `prev()`
raises an uncaught error because the argument must be passed by reference.
Both errors occurred during execution in all modes. The corresponding
function-return cases (`array_next_error1.phpt` and `prev_error2.phpt`)
emitted notices and returned values instead.

## Frozen SDK result

On 2026-12-19 the [driver](../../phpt.py) at
`119220217ddfbcbe7d8a23659d188b66b1f76120` used the full
`phpc-8.4.29-darwin-aarch64-v2` registry on macOS 27.2.1 arm64.
The compiler revision was `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`.
The SDK supplied stock PHP and all three candidate modes. The SDK
fingerprint matched the [SPL collections run](../spl-collections/README.md).
The reproduction commands record the SHA-256 values for the manifest,
compiler, SDK archive and report's SDK metadata.

Every whole-file SHA-256 matched the tagged blob, the
[release inventory](../../census/README.md#verify-the-inventory), the
checkout and the corresponding report row. The manifest, checkout files,
compiler and SDK archive hashes matched before and after the run.

This is local evidence for the selected cases. It does not measure native
dispatch, memory leaks or all PHP array behavior. Registration and Linux
verification remain separate. The [published census](../../census/README.md#twelve-report-snapshot)
is unchanged.

## Selection and manual review

I froze the rule and [manifest](php-8.4.29.sha256) before execution.
Start with the 852 PHPTs under `ext/standard/tests/array/` at php-src tag
`php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).

1. Keep the 814 direct children. Leave 38 nested paths outside this review.
2. Remove the union of the [twelve registered selections](../../census/README.md#twelve-report-snapshot).
   [Upstream](../../upstream/php-8.4.29.sha256) claims four paths and
   [stdlib](../../stdlib/upstream.sha256) claims eight, including two in common.
   [Standard arrays](../standard-array/php-8.4.29.sha256) claims another 100.
   The other nine selections have no overlap. This leaves 704 paths.
3. Limit manual review to whole files of at most 850 bytes. This sets aside
   524 larger cases. Remove the 41 named deferrals below from the remaining
   180 and keep all 139 others in inventory order.

I read each candidate's sections, including setup and cleanup where present,
and checked dependencies. The table omits the `.phpt` suffix. These exclusions
never entered the run or its skip count.

| Reason for deferral | Files |
| --- | --- |
| Extreme merge, fill or pad sizes | `GHSA-h96m-rvf9-jgm2`, `array_fill_error2`, `array_pad_too_large_padding` |
| Two 100,000-element arrays exceed this review's small-input scope | `array_sum` |
| Intentional memory exhaustion | `gh25311`, `oom_array_chunk`, `oom_array_map_zip` |
| 30,000 levels of nesting and a stack setting outside the embedded profile | `gh23111`, `gh23113` |
| Replaces the array during a recursive walk in a memory safety regression | `bug70713` |
| Writes and deletes a file, or reopens the entry file as a stream | `array_count_values_variation`, `array_fill_keys_variation3`, `array_splice_variation4` |
| Includes a separate comparator from `compare_function.inc` | `array_udiff_assoc_variation` |
| Uses the process global symbol table as input or a mutation target | `array_keys_on_GLOBALS`, `bug29253`, `bug31158`, `bug33989`, `bug65251`, `bug78759`, `count_symbol_table`, `extract_safety`, `extract_variation1` |
| Assumes a specific integer resource ID for stderr | `array_product_variation5`, `array_sum_variation8` |
| Requires GMP, zend_test or FFI outside this SDK registry | `array_product_variation6`, `array_sum_variation9`, `array_sum_objects_operation_no_cast`, `array_sum_objects_operation_no_cast_FFI` |
| Malformed initial `--TEST--n` header | `bug24198` |
| Calls shuffle or random key selection, even where output may be fixed | `bug24897`, `bug48224`, `bug74361`, `bug74361_2` |
| Integer-width gate or architecture-sensitive floating-point range | `bug35014`, `bug35014_64bit`, `gh14140` |
| Primarily scalar comparisons or class export | `max`, `max_basic`, `min_basic`, `var_export3` |

Every pin has `TEST` and `FILE`, with 124 `EXPECT` and 15 `EXPECTF`.
The only other sections are two `CREDITS` and two `INI` settings
(`precision=14` in `004` and `array_fill_keys`). The programs use fixed inputs
and the SDK's built-in modules, including SPL for `ArrayObject`. The recursive
map visits a finite tree. The cycles in `compact_variation1` and
`count_variation3` exercise recursion detection on small arrays. No pin
requires an external fixture, filesystem access, subprocess or network.

Coverage includes string and numeric keys after slicing and chunking, NUL
bytes in search results, append positions after negative keys, and references
after extraction and deduplication. The sort cases exercise numeric key
renumbering, multi-column ties, ascending and descending comparisons, and
natural ordering before and after a referenced value changes.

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
scratch=$(mktemp -d /private/tmp/array-functions.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/array-functions/php-8.4.29.sha256
report="${PRIVATE:?}/array-functions.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
8251d05d6fb8512c7bc6732dc9bb8d9596fb724520a3defbd85bb1f5fd7586c7  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 \
  compatibility/shards/{zend-calls,standard-array,standard-strings,zend-objects,date-values,language-classes,reflection-symbols,spl-collections,standard-math,bcmath-values}/php-8.4.29.sha256 > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 139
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
