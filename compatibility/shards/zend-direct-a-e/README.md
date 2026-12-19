# PHP 8.4.29 direct Zend tests, A to E

**127 of 160 tests matched stock in all three modes.** Stock PHP met all
160 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each matched stock exit status, stdout and
stderr on the same 127 tests under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 33 strict failures. No cases were skipped,
unsupported by the driver or timed out. Three failures were expectation-only
matches.

| Stock exit | Selected | Strict passes | Failed before VM and embedded execution | Expectation-only matches |
| --- | ---: | ---: | ---: | ---: |
| 0 | 99 | 96 | 0 | 3 |
| 255 | 61 | 31 | 30 | 0 |

## Diagnostics

For 30 tests, pack exited 255 without a bundle and matched the stock
diagnostic exactly. The embedded link step also exited 255 with the same
reported output. Neither target executed. The [verdict rules](../../verdicts.py)
require a VM-only failure for `EXPECTED_REJECTION`, so all 30 remain
`FAIL`. The table lists stems under `Zend/tests/` and uses inclusive ranges.

| Stock diagnostic | Cases |
| --- | --- |
| Repeated or conflicting modifiers (8) | `access_modifiers_001` through `007`, `access_modifiers_013` |
| Incompatible method declaration (2) | `abstract_inheritance_003`, `constructor_abstract_grantparent` |
| `#[AllowDynamicProperties]` on an enum, interface or trait (3) | `allow_dynamic_properties_on_enum`, `allow_dynamic_properties_on_interface`, `allow_dynamic_properties_on_trait` |
| Invalid `break` operand or target (4) | `break_error_001` through `004` |
| Invalid compile-time `::class` (5) | `class_name_as_scalar_error_001` through `003`, `class_on_constant_evaluated_expression`, `class_on_expression_in_constant_expression` |
| Built-in function result in write context (2) | `builtin_in_write_context_error1`, `builtin_in_write_context_error2` |
| Other compile-time error (6) | `call_user_func_array_array_slice_named_args` (positional after named argument), `class_uses_static`, `closure_use_auto_global`, `custom_assert_forbidden`, `declare_006` (non-literal ticks), `duplicate_label_error` |

The three expectation-only matches were `ErrorException_construct`,
`call_user_func_005` and `closure_065`. Each prints the script path inside
a `var_dump()` string: from `ErrorException::getFile()`, a closure's `file`
debug property and a closure name, respectively. Exit status and stderr
matched. VM and embedded stdout first differed at the string length.
Stock reported the length of the real script path, while the compiled
targets reported the length of their shorter virtual path. The driver
maps the path text but not the length. Both targets still met the test's
`EXPECTF` pattern, so the driver reports `EXPECTATION_MATCH` and keeps the
case as a strict failure.

The 31 strict passes with exit 255 raised errors during execution or
class linking. They covered unsupported operand types (`add_003`,
`add_004`, `add_007`, `div_002`), invalid `__debugInfo()` returns
(`debug_info-error-0` through `debug_info-error-true`, nine tests),
a private method call (`access_modifiers_010`), an object-to-string
conversion in `array_multisort()` (`array_multisort_exception`), class
aliases (`class_alias_008`, `009`, `016`, `020`), undefined class
constants or classes (`class_constants_001`, `002`), `static` and `parent`
outside a class (`class_name_as_scalar_error_005`, `006`), a closure as a
property name (`class_properties_const`), invalid clones (`clone_001`,
`003`, `004`), a class declared twice at runtime (`declare_already_in_use`),
calls on null and objects used as arrays (`dereference_002`,
`dereference_010`) and division by zero in a static initializer
(`div_by_zero_in_static`).

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `7339e8f4ae7ac97a55ac6b713748094d94d7f099`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. The run used one
job, a 30-second timeout and no automatic extensions. It ran on a shared
host through a two-slot queue, so this report makes no timing claims.
Each whole-file SHA-256 matched the tagged blob, the inventory, the checkout,
the #322 candidate list and the report row. The manifest, checkout files,
compiler and SDK archive hashes held across the run. The commands below
include the input and SDK metadata hashes. The raw report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. These comparisons
do not measure native dispatch.

## Selection and manual review

The candidate pool was the `zend-direct-a-e` list from #322 at `53a1c40`.
It holds 288 direct PHPT children of `Zend/tests/` from the
[release inventory](../../census/README.md#verify-the-inventory) for php-src
tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). It splits into
225 `ready`, 58 `review` and 5 `blocked` paths. None was claimed by
another manifest. I took only the `ready` tier. Every `ready` file has only
TEST, FILE and one expectation section. The `review` and `blocked` tiers
need INI, SKIPIF, EXTENSIONS or EXPECTHEADERS sections, includes, stream
wrappers, `zend_test`, the filesystem or STDIN, and stay for later shards.
`concat_002` also builds a 32 MiB string. The static tiers were hints only.

I read every `ready` program in full and searched for evaluated code,
includes, file and process access, clocks, randomness, environment and INI
reads, garbage collector calls and memory limits. I deferred the following
nine paths before execution because they evaluate PHP source. Names omit
`.phpt`.

| Reason | Files |
| --- | --- |
| Evaluated PHP source | `bug_debug_backtrace`, `class_constant_to_reference_cached`, `class_constants_006`, `class_constants_007`, `constant_expressions_dynamic`, `dynamic_class_const_fetch`, `errmsg_045`, `eval_constant_resolution`, `eval_parse_error_with_doc_comment` |

That left 216 eligible paths. I pinned the first 160 in inventory order,
ending at `dynamic_class_const_fetch_order`. I fixed this cut before any
execution. The other 56 eligible paths, from `dynamic_fully_qualified_call`
through `ex_func_null_during_property_write`, stay unclaimed for a later
shard. The selection has 63 EXPECT and 97 EXPECTF sections.

The programs use fixed inputs and SDK built-ins, including Date, SPL and
Reflection. `array_multisort_exception` constructs two `DateTime` objects
but prints only the conversion error. `declare_005` and `declare_007`
register tick functions inside a fixed `declare(ticks=1)` block. No
selected test needs external files, processes or network access.

The cases cover access modifiers, array and object operators, abstract
inheritance, `#[AllowDynamicProperties]`, `break` errors, callables and
`call_user_func()`, class aliases, class constants, `::class`, cloning,
closures and rebinding, debug backtraces, `__debugInfo()`, ticks,
dereferencing of call results and dynamic class constant fetches.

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
scratch=$(mktemp -d /private/tmp/zend-direct-a-e.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-direct-a-e/php-8.4.29.sha256
report="${PRIVATE:?}/zend-direct-a-e.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
5ee6c861bab11d9b1f193c2bd7e8228b5cbeeac7a79522b58707910801d32e66  $manifest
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
