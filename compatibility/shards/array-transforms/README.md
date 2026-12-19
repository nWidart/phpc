# PHP 8.4.29 array transformations

**All 160 additional tests matched stock in all three modes.** Stock PHP
8.4.29 met 142 exact and 18 formatted expectations and exited 0 every
time. For every path, `phpc run`, relocatable VM and linked embedded
execution matched stock on exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results). The driver exited
0 with no failures, skips, unsupported cases, timeouts, pack diagnostics,
rejections or expectation-only matches.

Passing cases include warnings for values other than strings and integers in
`array_count_values2`, array-to-string conversion in
`array_unique_variation8` and object-to-float conversion in
`array_multisort_variation9`. Lossy float keys in
`array_key_exists_variation3` triggered deprecations. Nested calls in
`array_shift_variation5` triggered notices about passing only variables
by reference.

## Frozen SDK result

On 2026-12-19 the [driver](../../phpt.py) used the full
`phpc-8.4.29-darwin-aarch64-v2` SDK for stock and all candidate modes on
macOS 27.2.1 arm64. The compiler revision was
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. Every whole-file SHA-256
matched the tagged blob, census inventory, checkout and private report row.
The manifest, checkout files, compiler and SDK archive hashes matched
before and after execution. The commands below verify these inputs and
the report's SDK fingerprint.

This local result measures observable behavior for the selected paths.
It does not establish native dispatch or change the published census.
Independent review, registration and Linux verification remain separate.
The 20% target requires 4,344 strict matches out of 21,720 release tests.

## Selection and manual review

I fixed the [manifest](php-8.4.29.sha256) before execution. The selection
uses the [inventory](../../census/README.md#verify-the-inventory) at
php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
The following counts use phpc revision
`99c3317fda68fa2eea4f5b5f2e7c0a5eda661971`.

1. Start with 852 paths under `ext/standard/tests/array/`. Exclude 249
   distinct paths from the [26 registered selections](../../census/README.md#twenty-six-report-snapshot).
   Upstream and stdlib share two of their four and eight paths. Standard
   array adds 100 and array functions adds 139. No other shard claimed a pin.
2. Of 603 remaining paths, keep 565 direct children. Match the filename
   prefix with `^(array_|[akur]*sort|natcasesort)` (466 paths). Require
   exactly `TEST`, `FILE`, then `EXPECT` or `EXPECTF` (446 paths).
3. Build a shortlist of 179 files with at most 889 bytes between the
   end of `--FILE--` and the start of the expectation header, counting
   line endings. This favors short programs independently of output size.
   Screen out the 19 names below and manually review the remaining 160.
   Keep all 160 in inventory order.

These deferrals happened before execution. They do not count as driver
skips. Names omit the `.phpt` suffix.

| Reason | Cases |
| --- | --- |
| Opens the script or a directory | `array_fill_keys_variation1`, `array_fill_keys_variation3`, `array_flip_variation4`, `array_keys_variation_005`, `array_splice_variation4` |
| Uses the global symbol table or stderr resource | `array_keys_on_GLOBALS`, `array_product_variation1`, `array_product_variation5`, `array_sum_variation8` |
| Extreme padding or platform integer limits | `array_pad_too_large_padding`, `array_slice_variation5`, `array_slice_variation6` |
| Random key selection or shuffling | `array_rand`, `array_rand_basic1`, `array_rand_basic2`, `usort_variation11` |
| Loads `compare_function.inc` | `array_udiff_assoc_variation`, `array_uintersect_assoc_basic2` |
| Conservative date filter matched a literal field name | `array_column_variant` |

I read every selected program and checked its dependencies. Each has one
executable section. All use fixed data and built-ins or callbacks defined
in the same file. None needs an external fixture, filesystem, network,
subprocess or additional extension. The string `eval` in
`array_map_variation16` tests rejection of a language construct as a
callback. The self-references in `array_map_variation2` and
`array_values_variation4` go through shallow operations and recursion-aware
dumps. The recursive walks use finite inputs.

The cases exercise numeric and string key collisions, chunking with and
without key preservation, references after slicing and merging, and
sorting with duplicate keys and equal values. Object comparisons use
local methods. The walk tests include private and protected property names
with embedded NUL bytes.

## Reproduce offline

Run in Bash from the repository root with the driver and census
registry at the revision above on macOS with Python 3.9+, Git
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
scratch=$(mktemp -d /private/tmp/array-transforms.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/array-transforms/php-8.4.29.sha256
report="${PRIVATE:?}/array-transforms.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
9faa43e1e62e2bd431cc5e968133d3b8de4c8323779a661980ebb7694f3b19d5  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B - "$PHP_SRC" "$manifest" <<'PY'
import sys
from pathlib import Path

sys.path.insert(0, "compatibility/census")
from evidence import SELECTIONS, inventory, reviewed

version = "8.4.29"
pins = inventory(Path(sys.argv[1]), version)
claimed = {p for name in SELECTIONS for p in reviewed(name, version, pins)}
paths = [line.split("  ")[1] for line in Path(sys.argv[2]).read_text().splitlines()]
if len(set(paths)) != 160 or claimed.intersection(paths):
    sys.exit("Duplicate or already registered path")
if "".join(f"{pins[p]}  {p}\n" for p in sorted(paths)) != Path(sys.argv[2]).read_text():
    sys.exit("Manifest differs from inventory")
PY
(cd "$PHP_SRC" && shasum -a 256 -c "$OLDPWD/$manifest")

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$manifest")
test "$#" -eq 160
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
echo "Driver exit $rc"
shasum -a 256 -c "$scratch/inputs"
(cd "$PHP_SRC" && shasum -a 256 -c "$OLDPWD/$manifest")
python3 -B - "$manifest" "$report" <<'PY'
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
