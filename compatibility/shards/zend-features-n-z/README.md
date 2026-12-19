# PHP 8.4.29 Zend features, N to P

**125 of 154 tests matched stock in all three modes.** Stock PHP met all
154 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each executed the same 125 tests. All 125
matched stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 29 strict failures. No cases were skipped,
unsupported by the driver, timed out or counted as expectation-only matches.

| Stock exit | Selected | Strict passes | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: |
| 0 | 105 | 105 | 0 |
| 255 | 49 | 20 | 29 |

## Diagnostics

For all 29 failures, pack exited 255 without a bundle and matched the stock
diagnostic exactly. The embedded link step also exited 255 with the same
reported output. Neither target executed. The [verdict rules](../../verdicts.py)
require a VM-only failure for `EXPECTED_REJECTION`, so all 29 remain
`FAIL`. The table lists stems under `Zend/tests/`.

| Stock diagnostic | Cases |
| --- | --- |
| Parse error (7) | `new_without_parentheses/`: `assign_to_new`, `unset_new` and the five `new_without_ctor_arguments_parentheses_*` cases other than `static_property` |
| Nullsafe operator in write or reference context (12) | `nullsafe_operator/`: `004` through `010`, `017`, `020`, `021`, `022`, `024` |
| Incompatible method declaration (7) | `object_types/missing_return_type_inheritance_in_class`, `parameter_default_values/internal_declaration_error_{class_const,const,int,null}`, `parameter_default_values/userland_declaration_error_{class_const,const}` |
| Invalid default value for a typed parameter or property (2) | `nullable_types/union_nullable_property_fails`, `object_types/invalid_default_value` |
| Parent hook call from a different property (1) | `property_hooks/gh17234` |

The 20 strict passes with exit 255 raised their errors while executing
or linking classes at run time. They covered nullable parameter and return
variance (`nullable_types/contravariant_nullable_return_fails`,
`covariant_nullable_param_fails`), a missing argument
(`nullable_type_parameters_do_not_have_default_value`), `new` with a
nullsafe class name (`nullsafe_operator/019`), an interface missing an
`object` return type and `object` return and parameter type errors
(seven `object_types` cases), an incompatible internal
interface method (`parameter_default_values/internal_declaration_error_false`)
and invalid property fetches in constant expressions (eight
`prop_const_expr` cases).

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `0c62e67bd6a7c419470f1b09fca24ec49dcf5d0f`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS.
Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The commands below include the input and SDK metadata
hashes. The raw report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. These comparisons
do not measure native dispatch.

## Selection and manual review

I used the [release inventory](../../census/README.md#verify-the-inventory)
for php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
The candidate pool was the `zend-features-n-z` scope listed by the
[coverage map](https://github.com/nWidart/phpc/issues/322) at `53a1c40`:
452 previously unclaimed paths in 22 subdirectories of `Zend/tests/`,
from `new_without_parentheses/` to `zend_ini/`. Its static tiers served
only as hints.

I took every path, whatever its tier, from the first nine subdirectories
in inventory order, `new_without_parentheses/` through `property_hooks/`.
That gave 174 paths. Stopping before `readonly_classes/` kept the review
near the 160-case limit without choosing cases by outcome. None of these
paths appears in the upstream, stdlib or 42 local shard manifests.
I deferred the following 20 paths before execution and kept the remaining
154 in inventory order. Names omit `.phpt`.

| Reason | Files |
| --- | --- |
| Additional include fixtures | `offsets/` `ArrayAccess_container_offset_behaviour`, `ArrayObject_container_offset_behaviour`, `appending_containers`, `appending_containers_in_fetch`, `array_container_offset_behaviour`, `false_container_offset_behaviour`, `invalid_container_offset_behaviour`, `null_container_offset_behaviour`, `object_container_offset_behaviour`, `reference_containers_appended`, `string_container_offset_behaviour`; `property_hooks/set_value_parameter_type_variance_004` |
| Requires zend_test, with a memory limit outside the driver range for the last three | `offsets/internal_handlers`, `offsets/internal_handlers_extended`, `property_hooks/backed_delegated_read_wirte`, `property_hooks/read_sibling_backing_value`, `property_hooks/virtual_read_write` |
| Changes OPcache or JIT settings | `offsets/runtime_compile_time_offset_access` (also a slow test), `property_hooks/gh17376` |
| Inspects the entry file path | `nullsafe_operator/029` |

| Directory | Selected |
| --- | ---: |
| `new_without_parentheses/` | 11 |
| `nullable_types/` | 10 |
| `nullsafe_operator/` | 40 |
| `numeric_strings/` | 8 |
| `object_types/` | 11 |
| `offsets/` | 1 |
| `parameter_default_values/` | 7 |
| `prop_const_expr/` | 19 |
| `property_hooks/` | 47 |

I read every selected program and checked its dependencies before freezing
the [manifest](php-8.4.29.sha256). Each file has TEST, FILE and one
expectation (76 EXPECT and 78 EXPECTF). Three also carry CREDITS.
Two list SDK extensions: `property_hooks/gh25265` needs DOM and
`prop_const_expr/attributes` needs Reflection.
The programs use fixed inputs and SDK built-ins. In
`numeric_strings/oss_fuzz_427814456`, `random_int(2, 2)` always returns 2.
Error handlers that clear globals and the recursive hook in
`property_hooks/recursion` run a fixed number of times. No selected test
needs external files, processes or network access.

The cases cover `new` without parentheses, nullable and `object` types,
the nullsafe operator in read, write and reference contexts, leading and
trailing whitespace in numeric strings, signature checks against internal
and userland defaults, enum and object property fetches in constant
expressions, and property hooks with inheritance, iteration, serialization
and magic methods.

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
scratch=$(mktemp -d /private/tmp/zend-features-n-z.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-features-n-z/php-8.4.29.sha256
report="${PRIVATE:?}/zend-features-n-z.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
36707a40ab0cde929428c29b7d2f9267c948032044e47bb0bc9b0bb53865de95  $manifest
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
test "$#" -eq 154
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
