# PHP 8.4.29 language values and output

**128 of 140 paths matched stock in all three modes.** Stock PHP met all
140 expectations and `phpc run` matched all 140. The relocatable VM and
linked embedded executable each ran and matched 128. Twelve language
tests failed before either target ran. The [driver](../../phpt.py) exited 1.
There were no skips, unsupported cases, timeouts or expectation-only matches.

| Suite | Strict pass, exit 0 | Strict pass, exit 255 | Pack and link failed | Selected |
| --- | ---: | ---: | ---: | ---: |
| Language | 90 | 8 | 12 | 110 |
| Output | 29 | 1 | 0 | 30 |
| Total | 119 | 9 | 12 | 140 |

A strict pass matches stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results). Stock exited 255
on 21 paths. Nine reproduced the error during execution in all modes.
These cover missing classes (`041` through `044`), argument errors
(`catchable_error_001`, `type_hints_001`, `passByReference_002`), an
exception in a buffer callback (`bug32828`) and an undefined function
while a handler replaces the output (`ob_start_basic_003`).

## Compile diagnostics

On all twelve failures, packing exited 255 without a bundle and matched
stock on both streams and exit status (`pack_diagnostic=MATCH`). Embedded
linking also exited 255. Each remains a strict `FAIL` because both targets
failed. The [verdict rules](../../verdicts.py) require the other modes to
pass for `EXPECTED_REJECTION`. These are [harness errors](../../census/README.md#read-the-counts)
and earn no strict credit.

| Diagnostic | Paths under `tests/lang/`, without `.phpt` |
| --- | --- |
| Malformed or out-of-range Unicode escape | `string/unicode_escape_empty`, `string/unicode_escape_incomplete`, `string/unicode_escape_large_codepoint`, `string/unicode_escape_sign`, `string/unicode_escape_sign2`, `string/unicode_escape_whitespace` |
| Invalid interpolation or numeric literal | `bug21820`, `invalid_octal` |
| Reassignment of `$this` or reference on a foreach key | `bug24573`, `foreachLoop.006` |
| Duplicate static variable or incompatible parameter default | `static_basic_002`, `type_hints_003` |

## Frozen SDK

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the driver at
`99c3317fda68fa2eea4f5b5f2e7c0a5eda661971`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK for stock and all candidates.
The reproduction commands record the manifest, compiler, archive and SDK
metadata hashes. The manifest, checkout pins, compiler and archive were
unchanged after execution. Every report row matched its pin.

This local sample measures observable behavior. It cannot establish native
dispatch or predict results for untested paths. Registration and Linux
verification remain separate. The published census is unchanged.
The 20% target requires 4,344 strict matches among 21,720 release paths.

## Selection and manual review

I used the [release inventory](../../census/README.md#verify-the-inventory)
for php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
I checked the whole-file SHA-256 of all 382 PHPTs under `tests/lang/` and
`tests/output/` against the tagged inventory, including nested directories.

1. Exclude all [26 registered selections](../../census/README.md#twenty-six-report-snapshot).
   [Upstream](../../upstream/php-8.4.29.sha256) claims five paths and
   [language classes](../language-classes/php-8.4.29.sha256) claims 36.
   No other local shard claimed a remaining path. This leaves 341.
2. Keep only the 261 files whose section headers match exactly `TEST`,
   `FILE`, then `EXPECT` or `EXPECTF`. This avoids additional setup,
   input, cleanup and conditional execution. Exclude five basenames
   starting with `include`, `stream_` or `sapi_` to avoid file and terminal tests.
3. Sort by increasing whole-file byte count, then by full relative path
   in byte order. Review the first 160 through `tests/lang/bug28800.phpt`,
   leaving 96 outside the review. I read each executable section and
   checked its dependencies, including the four referenced fixtures.
   I deferred the following 20 without replacement and froze the remaining
   140 in inventory order before execution.

| Reason | Paths relative to `tests/`, without `.phpt` |
| --- | --- |
| Includes separate source files | `lang/015`, `lang/016`, `lang/throw_variation_001`, `lang/bug73172` (also changes locale) |
| Depends on missing files or include path | `lang/bug28213`, `lang/bug43958`, `output/bug75236` |
| Executes a second PHP source string with `eval` | `lang/013`, `lang/014`, `lang/018`, `lang/bug71897` |
| Depends on class registration order or assertion configuration | `lang/bug19566`, `lang/zend_throw_exception_001` |
| Integer width and overflow boundaries | `lang/bug24054`, `lang/bug27354` |
| Raw Windows-1251 bytes in HTML diagnostics | `output/bug74725` |
| Starts a buffer inside an output handler, including a shutdown crash regression | `output/bug65593`, `output/bug70970`, `output/gh20837`, `output/ob_start_error_005` |

The [manifest](php-8.4.29.sha256) contains 110 language and 30 output
tests with 106 literal and 34 formatted expectations. No pin needs
external files, a subprocess or a network connection. The regular expression
in `bug29944` uses built-in PCRE. The date comparison in
`compare_objects_basic2` specifies a fixed timestamp and zone. Recursion
in `008` stops when the static counter reaches ten.

The cases cover decimal strings with extra dots, numeric array keys,
references during iteration, dynamic assignment order, multi-level breaks
and Unicode escapes. Buffer tests check chunk sizes, nested flush and
discard order, handler exceptions and output at destruction.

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
scratch=$(mktemp -d /private/tmp/language-values.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/language-values/php-8.4.29.sha256
report="${PRIVATE:?}/language-values.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
0a4d79cab2cfda88c5542b6cdacc5f9fdc1b95edae8c38e209e9ac2fb7a9aa42  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 \
  $(find compatibility/shards -name php-8.4.29.sha256 \
    ! -path '*/language-values/*') > "$scratch/claimed"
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
