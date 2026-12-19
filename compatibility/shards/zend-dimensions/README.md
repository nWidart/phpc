# PHP 8.4.29 Zend offsets and assignment

**123 of 145 tests matched stock in all three modes.** Stock PHP met all
145 expectations, and `phpc run` matched all 145. The relocatable VM and
linked embedded program each executed 123 tests and matched every one
on exit status, stdout and stderr under the [driver's path rules](../../README.md#reading-results).
Of these, 113 exited 0 and ten exited 255. Runtime errors such as taking
a reference to a string offset in `str_offset_002` count as strict matches.

The other 22 tests failed before VM or embedded execution. The driver
exited 1 with 123 PASS and 22 FAIL. There were no skips, unsupported cases,
timeouts, signals or expectation-only matches. All 145 outcomes remain in
the private report. This local run measures observable behavior only.
Independent review, registration and Linux verification remain pending.
The published count toward 4,344 strict matches out of 21,720 is unchanged.

## Compile diagnostics

Stock exited 255 in each case below. VM packing produced no bundle and
matched stock's exit status and both streams (`pack_diagnostic=MATCH`).
Embedded linking also exited 255 with the same reported diagnostic.
Because both stages failed, none qualifies for the VM-only
`EXPECTED_REJECTION` verdict. All 22 are `harness_error` under the
[census rules](../../census/README.md#read-the-counts) and earn no strict credit.

| Diagnostic | Names under `Zend/tests/` without `.phpt` |
| --- | --- |
| Unexpected opening brace in offset syntax | `alternative_offset_syntax_compile_error_in_const_expr`, `alternative_offset_syntax_compile_error_outside_const_expr`, `alternative_offset_syntax_in_encaps_string` |
| Coalescing assignment to a function result or to `$this` | `assign_coalesce_004`, `assign_coalesce_005`, `assign_coalesce_009` |
| Reading an empty dimension | `constant_expressions_coalesce_empty_dim` |
| List as iteration key or empty list as value | `foreach_list_003`, `foreach_list_004` |
| Checking an expression with `isset()` | `isset_expr_error`, `isset_func_error` |
| Unwritable target, mixed syntax or missing assignment | `list_008`, `list_010`, `list_011` |
| Empty array elements or assignment to `array()` | `list_012`, `list_013`, `list_014` |
| Empty list or missing keyed entries | `list_empty_error`, `list_empty_error_keyed`, `list_keyed_leading_comma` |
| Mixed keyed and unkeyed entries | `list_mixed_keyed_unkeyed` |
| Removed cast | `unset_cast_removed` |

## Selection and review

I froze the [145 pins](php-8.4.29.sha256) before execution. Start with the
[release inventory](../../census/README.md#verify-the-inventory) at php-src
tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). Keep inventory
order and apply these filters in sequence.

1. Take only direct children of `Zend/tests/` whose basename contains
   `array|offset|assign|isset|unset|list|foreach|key|dim` (regular expression,
   case insensitive). This yields 222 tests.
2. Remove the union of the [26 registered selections](../../census/README.md#twenty-six-report-snapshot).
   [Zend calls](../zend-calls/php-8.4.29.sha256) owns `call_user_func_array_prefer_ref`.
   [Zend exceptions](../zend-exceptions/php-8.4.29.sha256) owns
   `exception_during_property_assign_op` and `throwing_overloaded_compound_assign_op`.
   No other claims overlapped. This leaves 219.
3. Exclude 17 deliberate memory exhaustion tests starting with `oom_`.
   Set aside 19 names starting with `call_user_func`, `indirect_call`,
   `namespace_`, `static_in_trait`, `jmpznz` or `this_` to focus on data
   access and assignment. Defer 11 whole files over 1,450 bytes to bound
   the manual review.
4. I inspected the executable sections and dependencies of the remaining
   172 candidates. Exclude the following 27 before running the driver.
   Names omit `.phpt`. These deferrals do not count as driver skips.

| Reason | Tests |
| --- | --- |
| Reads the full global symbol table or probes its contents | `array_add_indirect`, `array_self_add_globals`, `isset_003`, `unset_cv08`, `unset_cv10` |
| Recursive merge regression involving a null pointer at key overflow | `array_merge_recursive_next_key_overflow` |
| Reads the clock or prints the source directory | `array_multisort_exception`, `assign_coalesce_006` |
| Out-of-range float to integer conversion | `array_offset_002`, `falsetoarray_003` |
| Reopens the entry file as a stream | `cast_to_array`, `offset_array`, `offset_bool`, `offset_long`, `offset_null`, `resource_key`, `settype_array` |
| Uses a standard input resource as a key | `const_array_with_resource_key`, `isset_array`, `list_keyed_conversions` |
| Opens a separate text fixture for update or includes an unpinned helper | `dim_assign_001`, `list_keyed_evaluation_order`, `unset_cv03`, `unset_cv04` |
| Reads through the data URL wrapper | `list_keyed_non_literals` |
| Starts a file-backed session | `unset_cv05`, `unset_cv06` |

Every pin has `TEST` and `FILE`, with 92 `EXPECT` and 53 `EXPECTF`. Only
`constant_arrays` and `foreach_002` add an `INI` section, both setting
`zend.enable_gc=1`. The tests use fixed inputs and built-in modules including
SPL. Some handlers replace individual named globals during offset access.
The iteration tests mutate small collections, including one-shot splices
and insertions at fixed keys. The integer limits are sparse keys or read
offsets, never allocation sizes. No selected case requires a helper file,
external input, subprocess or network.

## Frozen build

On 2026-12-19 the [driver](../../phpt.py) at
`99c3317fda68fa2eea4f5b5f2e7c0a5eda661971` ran on macOS 27.2.1 arm64
with compiler `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`.
The full `phpc-8.4.29-darwin-aarch64-v2` SDK supplied stock PHP 8.4.29 NTS
and all three modes. The commands below record the SHA-256 values for the
manifest, compiler, SDK archive and report's SDK metadata. All whole-file
hashes matched the tagged blobs, inventory, checkout and report rows.
The compiler, SDK archive, manifest and checkout pins verified before and
after execution.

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
scratch=$(mktemp -d /private/tmp/zend-dimensions.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-dimensions/php-8.4.29.sha256
report="${PRIVATE:?}/zend-dimensions.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
9a57d99a5eb69e240ca8c4d68bd719c314363633c22b743e876ac55938c6a429  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
for other in compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 \
             compatibility/shards/*/php-8.4.29.sha256; do
  if test "$other" != "$manifest"; then
    awk '{print $2}' "$other"
  fi
done > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 145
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
