# PHP 8.4.29 type declaration tests, second batch

**28 of 143 tests matched stock in all three modes.** Stock PHP met all
143 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each matched stock exit status, stdout and
stderr on the same 28 tests under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 115 strict failures. Every failure is a stock
compile-time error that pack reproduced exactly. No cases were skipped,
unsupported by the driver, timed out or counted as expectation-only
matches.

| Stock exit | Selected | Strict passes | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: |
| 0 | 7 | 7 | 0 |
| 255 | 136 | 21 | 115 |

## Diagnostics

For all 115 failures, stock PHP stopped with a compile-time error. Pack
exited 255 without a bundle, and the driver's pack diagnostic check
matched the full stock diagnostic. The embedded link step also exited
255. The driver records only the first 300 bytes of each link stream.
Those excerpts agree with the pack excerpts, but the report cannot show
that the full link output matched stock. Neither target executed. The
[verdict rules](../../verdicts.py) require a VM-only failure for
`EXPECTED_REJECTION`, so all 115 remain `FAIL`. The table lists stems
under `Zend/tests/type_declarations/`. Ranges are inclusive.

| Stock diagnostic | Cases |
| --- | --- |
| Duplicate or redundant type (29) | all 7 `dnf_types/redundant_types/` tests, both `intersection_types/redundant_types/` tests, `iterable/iterable_alias_redundancy_array_1`, `_array_2`, `_iterable` and `_object_3` through `_object_6`, and 13 `union_types/redundant_types/` tests: `bool_and_false`, `bool_and_true`, `bool_instead_false_and_true`, `bool_instead_true_and_false`, `duplicate_class_type`, `duplicate_type`, `iterable_and_Traversable`, `iterable_and_Traversable_2`, `iterable_and_array`, `object_and_class_type`, `object_and_class_type2`, `object_and_static`, `object_and_static2` |
| Method signature incompatible with its parent (21) | `dnf_types/variance/invalid_covariance_drop_type1` and `2`, `intersection_types/variance/invalid2`, `invalid3`, `invalid5`, `invalid_covariance_drop_type1` and `2`, `iterable/iterable_004`, `iterable_005`, `mixed/inheritance/mixed_parameter_inheritance_error1` through `4`, `mixed_return_inheritance_error1` through `3`, `parameter_type_variance`, `parameter_type_variance_2`, `union_types/variance/invalid_001` through `003` |
| Type cannot be part of an intersection type (17) | every `intersection_types/invalid_types/` test except `invalid_nullable_type` |
| `mixed`, `void`, `never` or `null` combined with another type or marked nullable (11) | `mixed/syntax/mixed_parameter_error1`, `mixed_parameter_error2`, `mixed_return_error`, `mixed_void_return_error`, `nullable_mixed_parameter_error`, `nullable_mixed_property_error`, `nullable_mixed_return_error`, `nullable_void`, `union_types/never_with_class`, `union_types/void_with_class`, `union_types/redundant_types/nullable_null` |
| Reserved type or class name (11) | `mixed/syntax/mixed_class_error`, `scalar_relative_typehint_disallowed`, `scalar_reserved2`, `3`, `4`, `6` and `7`, `scalar_reserved2_use`, `3_use`, `4_use` and `6_use` |
| Property type differs from its parent (8) | `mixed/inheritance/mixed_property_inheritance_error1` through `8` |
| Parse error (5) | `intersection_types/invalid_types/invalid_nullable_type`, `intersection_types/parse_error`, `intersection_types/parsing_attribute`, `mixed/casting/mixed_cast_error`, `static_type_property` |
| Invalid default value (5) | `intersection_types/bug81268`, `iterable/iterable_002` (after an implicit-nullable deprecation), `scalar_float_with_invalid_default`, `union_types/illegal_default_value_argument`, `union_types/illegal_default_value_property` |
| `strict_types` not first or in block mode (5) | `scalar_strict_declaration_placement_001`, `002`, `003` and `008`, `strict_nested` |
| `static` outside a class or on a parameter (2) | `static_type_outside_class`, `static_type_param` |
| Typed function returns without a value (1) | `nullable_typed_return_without_value` |

The 21 strict passes with exit 255 failed during execution, after class
linking began. They covered DNF and intersection variance and property
invariance checks that PHP defers to run time (`dnf_types/variance/invalid1`,
`invalid_covariance_intersection_to_union1` through `3`,
`invalid_invariance1`, `invalid_invariance1_var`, `invalid_invariance2` and
`valid9`, and `intersection_types/variance/invalid1`, `invalid4`,
`invalid6`, `invalid_covariance_intersection_to_union1` through `3`,
`invalid_invariance1` and `invalid_invariance2`), `class_alias()` to a
reserved name (`scalar_reserved2_class_alias`, `3`, `4` and `6`) and
`union_types/variance/invalid_004`.

The 7 passes with exit 0 cover valid DNF, intersection, `iterable`
and `mixed` property inheritance, typed references held by intersection
and union properties, and increments of `int|float` and `int|bool`
properties past the integer limits.

## Frozen SDK result

The offline run on 2026-12-20 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at `41416a6f021f4db48f15bd38798bd14f8fda02b1`,
compiler revision `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It ran once, at
nice 15 with one job, a 30-second timeout and no automatic extensions,
from 03:29 to 03:31 UTC on a shared host. The load average was near 4
(one-minute) and 3.5 (five-minute) at the start. This report makes no
timing claims. Each whole-file SHA-256 matched the tagged blob, the
inventory, the checkout, the candidate list and the report row. The
manifest, checkout files, compiler and SDK archive hashes held across the
run. The commands below include the input and SDK metadata hashes. The raw
report and the review log stay private.

This is local macOS evidence only. Since #470 the batch is
[registered](../../census/README.md#registered-second-batches). Its strict
credit awaits a certified Linux census. These comparisons
do not measure native dispatch.

## Selection and manual review

The pool is the 169 `zend-type-declarations` candidates that remained
after the [first batch](../zend-type-declarations/README.md). Its
expanded `--list` output has SHA-256
`7c13325b784a4fc81232ce3ebbf24e1e3ab947b45324013c4dfe0b8a1f4be2f9`,
which matches the
[frozen candidate summary](../../census/candidates/php-8.4.29.candidates)
registered by #392. I rechecked the list on main at `41416a6`. The pool
has 146 ready, 20 review and 3 blocked paths. None of the selected paths
appears in another manifest.

I read every section of all 169 files in inventory order and deferred
the following 26 before execution. The 8 first-batch deferrals stay
deferred for the reasons that batch lists. Names omit `.phpt`.

| Reason | Count | Files |
| --- | ---: | --- |
| Requires a `.inc` fixture | 8 | `explicit_weak_include_strict`, `strict_call_weak`, `strict_call_weak_explicit`, `strict_include_explicit_weak`, `strict_include_weak`, `weak_call_strict`, `weak_explicit_call_strict`, `weak_include_strict` |
| Integer-width `SKIPIF` section | 8 | `scalar_return_basic`, `scalar_return_basic_64bit`, `scalar_strict`, `scalar_strict_64bit`, `typed_properties_044`, `typed_properties_061`, `typed_properties_075`, `typed_properties_097` |
| Requires the `zend_test` extension (blocked) | 3 | `typed_properties_095`, `union_types/inheritance_internal`, `union_types/internal_trait_use_typed_union` |
| Opens the test script with `fopen(__FILE__)` | 2 | `mixed/validation/mixed_property_strict_success`, `mixed/validation/mixed_property_weak_success` |
| `zend.multibyte` INI and `mbstring` in EXTENSIONS | 2 | `scalar_strict_declaration_placement_006`, `scalar_strict_declaration_placement_007` |
| Evaluated PHP source | 2 | `typed_properties_052`, `typed_properties_084` |
| Output depends on the `zend.assertions` setting, which the file does not set | 1 | `typed_class_constants_ast_print` |

The four `scalar_*` tests with `SKIPIF` also read an inline `data:` URI.

The [manifest](php-8.4.29.sha256) keeps the remaining 143 paths in list
order. Each file has only TEST, FILE and one expectation (7 EXPECT and
136 EXPECTF). The programs use fixed inputs and SDK built-ins:
`class_alias()`, `stdClass`, `ArrayIterator` and the `Traversable`,
`Iterator`, `Countable` and `ArrayAccess` interfaces. No selected test
reads or writes files, includes other files, evaluates source, or needs
processes, network access or the current time.

The cases cover DNF, intersection and union type syntax and redundancy,
`iterable` as an alias of `Traversable|array`, `mixed`, `void`, `never`
and `static` placement rules, reserved scalar type names, default value
checks, `strict_types` placement, and parameter, return and property
variance.

I verified each whole-file SHA-256 against the php-8.4.29 tag
(`7d70f887545452179c543abf44c97d643498f62d`), the checkout and the
[release inventory](../../census/README.md#verify-the-inventory).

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
scratch=$(mktemp -d /private/tmp/zend-type-declarations-2.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-type-declarations-2/php-8.4.29.sha256
report="${PRIVATE:?}/zend-type-declarations-2.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
e6bb7daa154eabe3000819ecf7650bfb8f0c64b71e068bab53ee645c809f808c  $manifest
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
test "$#" -eq 143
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
argument or preflight error. The 2026-12-20 run reported 28 passes,
115 failures, 115 matching pack diagnostics and stock exits of 0 for 7
paths and 255 for 136.
