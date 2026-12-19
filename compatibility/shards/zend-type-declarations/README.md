# PHP 8.4.29 typed properties, typed constants and variance

**135 of 157 tests matched stock in all three modes.** Stock PHP met all
157 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each matched the same 135 tests on exit
status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 22 strict failures. No cases were skipped,
unsupported by the driver, timed out or counted as expectation-only matches.

| Stock exit | Selected | Strict passes | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: |
| 0 | 108 | 108 | 0 |
| 255 | 49 | 27 | 22 |

## Diagnostics

For all 22 failures, stock PHP stopped with a compile-time fatal error.
Pack exited 255 without a bundle and matched the stock diagnostic exactly.
The embedded link step also exited 255 with the same output. Neither
target executed. The [verdict rules](../../verdicts.py) require a VM-only
failure for `EXPECTED_REJECTION`, so all 22 remain `FAIL`. The table lists
stems under `Zend/tests/type_declarations/`.

| Stock diagnostic | Cases |
| --- | --- |
| Class constant type invalid or incompatible with its value or parent (7) | `typed_class_constants_inheritance_error1`, `typed_class_constants_inheritance_error2`, `typed_class_constants_multiple_constants`, `typed_class_constants_type_error1`, `typed_class_constants_type_error4`, `typed_class_constants_type_error5`, `typed_class_constants_type_error6` |
| Property type invalid, null default or inheritance mismatch (6) | `typed_properties_035`, `typed_properties_049`, `typed_properties_053`, `typed_properties_054`, `typed_properties_109`, `typed_properties_protected_inheritance_mismatch` |
| Typed function returns without a value (3) | `typed_return_null_false_without_value`, `typed_return_null_without_value`, `typed_return_without_value` |
| Method signature incompatible or `parent` without a parent class (3) | `variance/parent_in_class_failure1`, `variance/parent_in_class_failure2`, `variance/static_variance_failure` |
| `ReturnTypeWillChange` on a class, function or property (3) | `variance/return_type_will_change_class_error`, `variance/return_type_will_change_function_error`, `variance/return_type_will_change_property_error` |

The 27 strict passes with exit 255 failed during execution, after class
linking began. They covered constant and property conflicts during trait,
interface or parent linking (`typed_class_constants_inheritance_error3`
through `error6`, `typed_class_constants_type_error10`,
`typed_properties_085`), uncaught type errors (`typed_properties_039`,
`typed_properties_040`, `typed_properties_055`, `typed_properties_060`),
and 17 variance cases. Those were `abstract_constructor`,
`class_order_autoload_error1` through `error9`, `class_order_error`,
`infinite_recursion`, both `internal_parent/unresolvable_inheritance_check_*`
tests, `loading_exception1`, `loading_exception2` and `trait_error`.

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `7339e8f4ae7ac97a55ac6b713748094d94d7f099`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It used one job,
a 30-second timeout and no automatic extensions, with network access
denied by `sandbox-exec`. Each whole-file SHA-256 matched the tagged blob,
inventory, checkout and report row. The manifest, checkout files, compiler
and SDK archive hashes held across the run. The SDK fingerprint matched
the [frozen census](../../census/README.md#reproduce-the-frozen-import).
The raw report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. These comparisons
do not measure native dispatch.

## Selection and manual review

I used the `zend-type-declarations` candidate list from the
[coverage map](https://github.com/nWidart/phpc/issues/322) at revision
`53a1c40`. It lists 326 previously unmeasured paths under
`Zend/tests/type_declarations/` at php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). Its static tiers served as
hints only. Before execution I fixed this rule: keep the paths whose name
below `type_declarations/` starts with `typed_` or `variance/`. That kept
165 candidates in list order. The other 161 paths cover DNF, intersection,
union, iterable, mixed and scalar type syntax, strict-mode includes and
weak-mode placement. They remain for later selections.

None of the 165 paths appears in the [upstream](../../upstream/php-8.4.29.sha256),
[stdlib](../../stdlib/upstream.sha256) or other shard manifests.
[Zend objects](../zend-objects/php-8.4.29.sha256) already owns
`typed_properties_001` through `typed_properties_030`. I read every section
of all 165 files and deferred the following 8 before execution. Names omit
`.phpt`.

| Reason | Files |
| --- | --- |
| Integer-width `SKIPIF` section | `typed_properties_044`, `typed_properties_061`, `typed_properties_075`, `typed_properties_097` |
| Requires the `zend_test` extension | `typed_properties_095` |
| Evaluated PHP source | `typed_properties_052`, `typed_properties_084` |
| Output depends on the `zend.assertions` setting, which the file does not set | `typed_class_constants_ast_print` |

The [manifest](php-8.4.29.sha256) keeps the remaining 157 paths in list
order. Each file has only TEST, FILE and one expectation (96 EXPECT and
61 EXPECTF). The programs use fixed inputs and SDK built-ins, including
SPL autoloading and iterators, Reflection and the DateTime classes. The
autoloaders only declare classes or print and throw fixed strings. The
`DateTimeZone::listIdentifiers` override returns an empty array, and
`suppressed_incompatible_return_type` parses a fixed date without
printing it. No selected test needs external files, processes, network
access or the current time.

The cases cover typed class constants and their inheritance, typed
property coercion, references, increments, magic methods and
uninitialized state, functions that return without a value and variance
checks across autoloading, traits, internal parents and `static`.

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
scratch=$(mktemp -d /private/tmp/zend-type-declarations.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-type-declarations/php-8.4.29.sha256
report="${PRIVATE:?}/zend-type-declarations.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
e734cbc72ba2913640a39d5f09352d341c8e51dd2c3fe401eb70619cab6b5e08  $manifest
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
test "$#" -eq 157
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
argument or preflight error. The 2026-12-19 run reported 135 passes,
22 failures, 22 matching pack diagnostics and stock exits of 0 for 108
paths and 255 for 49.
