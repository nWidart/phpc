# PHP 8.4.29 additional array tests

**All 160 additional tests matched stock in all three modes.** Stock PHP
8.4.29 met 137 exact and 23 formatted expectations and exited 0 every time.
For every path, `phpc run`, relocatable VM and linked embedded execution
matched stock on exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results). The driver exited 0
with no failures, skips, unsupported cases, timeouts, pack diagnostics,
rejections or expectation-only matches.

Passing cases include the eight `gh16649/` regressions, where destructors
modify or release the array during `array_splice()` and stock raises an
error. Others exercise `range()` limits that fail before allocation, such
as an infinite bound in `range_bug70239_0` and an oversized step count in
`range_inputs_float_small_step_exhaustion`. Recursion detection appears in
`array_merge_recursive_object_leak`, `array_replace` and `bug42177`.
Deprecations for array functions called on objects appear in `gh16905`.

## Frozen SDK result

On 2026-12-19 the [driver](../../phpt.py) at
`7339e8f4ae7ac97a55ac6b713748094d94d7f099` used the full
`phpc-8.4.29-darwin-aarch64-v2` SDK for stock and all candidate modes on
macOS 27.2.1 arm64. The compiler revision was
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. Every whole-file SHA-256
matched the tagged blob, census inventory, checkout and private report row.
The manifest, checkout files, compiler and SDK archive hashes matched
before and after execution. The commands below verify these inputs and
the report's SDK fingerprint. The raw report stays private.

This local result measures observable behavior for the selected paths.
It does not establish native dispatch or change the published census.
Independent review, registration and Linux verification remain separate.
The 20% target requires 4,344 strict matches out of 21,720 release tests.

## Selection and manual review

I fixed the [manifest](php-8.4.29.sha256) before execution. The selection
uses the [inventory](../../census/README.md#verify-the-inventory) at
php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).

1. Start with 852 paths under `ext/standard/tests/array/`, including the
   nested `range/` and `gh16649/` directories. Exclude 409 paths claimed by
   the [41 registered selections](../../census/README.md#forty-one-report-snapshot).
   This leaves 443 paths: 405 direct children and 38 nested paths.
2. Require exactly `TEST`, `FILE`, then `EXPECT` or `EXPECTF`. This
   keeps 381 paths and sets aside 62 with `INI`, `SKIPIF`, `EXTENSIONS`,
   `CREDITS`, `CLEAN` or `EXPECTREGEX` sections or a missing `TEST` header.
3. Sort by the number of bytes between the end of the `--FILE--` line and
   the start of the expectation header, counting line endings. Break ties
   by path. Review each file in that order and keep it unless deferred,
   stopping at 160 kept paths. This reviewed the first 204 paths, up to
   1,360 bytes. The next path, `sort_variation9`, has the same length
   and sorts after the last kept path, `array_column_scalar_index_strict_types`.

I deferred 44 of the 204 reviewed paths before execution. These do not
count as driver skips. Names omit the `.phpt` suffix.

| Reason | Cases |
| --- | --- |
| Uses `$GLOBALS` as input or mutation target | `array_key_first`, `array_key_last`, `array_keys_on_GLOBALS`, `bug25708`, `bug29253`, `bug33989`, `bug65251`, `bug78759`, `count_symbol_table`, `extract_safety`, `extract_variation1`, `gh22678` |
| Calls `shuffle()` or `array_rand()`, even where output may be fixed | `array_rand`, `array_rand_basic1`, `array_rand_basic2`, `array_shuffle_basic`, `bug24897`, `bug48224`, `bug74361`, `bug74361_2`, `shuffle_basic2`, `shuffle_variation2`, `usort_variation11` |
| Opens the entry file as a stream or the working directory | `array_fill_keys_variation1` through `4`, `array_flip_variation4`, `array_keys_variation_005`, `array_map_variation17`, `array_splice_variation4`, `bug68553` |
| Assumes integer resource ID 3 for `STDERR` | `array_product_variation1`, `array_product_variation5`, `array_sum_variation8` |
| Includes the separate `compare_function.inc` comparator | `array_udiff_assoc_variation`, `array_uintersect_assoc_basic2` |
| Extreme merge or pad sizes | `GHSA-h96m-rvf9-jgm2`, `array_pad_too_large_padding` |
| Replaces the array during a recursive walk in a memory safety regression | `bug70713` |
| Architecture-sensitive floating-point range | `gh14140` |
| Primarily scalar comparisons or class export | `max_basic`, `min_basic`, `var_export3` |

These reasons follow the [array functions](../array-functions/README.md#selection-and-manual-review)
review where they overlap. Of the 160 pins, 139 are direct children,
13 are under `range/` and 8 are under `gh16649/`.

I read every selected program and its expectation. No pin has setup,
cleanup, INI settings or other executable sections. The programs use
fixed inputs and the SDK's built-in modules, including PCRE in `bug74345`.
None opens files or directories, reads the environment, includes other
files, starts processes or uses the network. Destructors and comparators
print fixed strings or modify only the test's own arrays. The `range()`
cases with large bounds throw before allocating. The largest successful
range, in `range_bug71197`, has about 51,300 elements. Self-referencing
arrays in `current_variation4`, `key_variation4` and `array_replace` are
traversed a fixed number of times. Top-level `extract()` and `compact()`
calls use local arrays and never pass `$GLOBALS`.

Coverage includes internal pointer movement through references, sorting
with each flag over octal, hexadecimal, boolean and mixed keys, callbacks
with too few or too many parameters, and `extract()` prefix modes. It also
covers `array_walk()` and `array_walk_recursive()` with objects, and
`array_column()` key types under weak and strict typing.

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
scratch=$(mktemp -d /private/tmp/array-extra.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/array-extra/php-8.4.29.sha256
report="${PRIVATE:?}/array-extra.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
61a787271128900959330202256ec9749de3e3b78e299973fd1915d4dc67700e  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
for file in compatibility/{upstream/php-8.4.29,stdlib/upstream,shards/*/php-8.4.29}.sha256; do
  if [ "$file" != "$manifest" ]; then
    awk '{print $2}' "$file"
  fi
done > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 160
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
