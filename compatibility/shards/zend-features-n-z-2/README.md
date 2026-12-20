# PHP 8.4.29 Zend features N to Z, second batch

**84 of 160 tests matched stock in all three modes.** Stock PHP met all
159 expectations it ran and `phpc run` matched every stock result. The
relocatable VM and linked embedded program each executed 84 tests, and all
84 matched stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 75 `FAIL` results and 1 `UNSUPPORTED` case. No
cases were skipped, timed out or counted as expectation-only matches.

| Directory under `Zend/tests/` | Selected | Strict passes | Failed before VM and embedded execution | Unsupported |
| --- | ---: | ---: | ---: | ---: |
| `readonly_classes` | 14 | 4 | 10 | 0 |
| `readonly_props` | 20 | 11 | 9 | 0 |
| `restrict_globals` | 16 | 4 | 12 | 0 |
| `return_types` | 36 | 3 | 33 | 0 |
| `throw` | 4 | 4 | 0 | 0 |
| `traits` | 39 | 38 | 0 | 1 |
| `typehints` | 5 | 2 | 3 | 0 |
| `use_const` | 7 | 4 | 3 | 0 |
| `use_function` | 15 | 10 | 5 | 0 |
| `varSyntax` | 4 | 4 | 0 | 0 |
| Total | 160 | 84 | 75 | 1 |

Stock exited 0 in 62 cases and 255 in 97. All 62 exit-0 cases and 22 of
the exit-255 cases passed strictly.

## Diagnostics

For all 75 failures, pack exited 255 without a bundle and matched the
stock compile diagnostic exactly. The embedded link step also exited 255
with the same output. Neither target executed. The
[verdict rules](../../verdicts.py) require a VM-only failure for
`EXPECTED_REJECTION`, so all 75 remain `FAIL`. Names omit `.phpt`.

| Stock diagnostic | Cases |
| --- | --- |
| Invalid return type on a magic method, constructor or destructor (13) | `return_types/014`, `018`, `019`, `033` through `041`, `044` |
| `never` or `void` function returns, or is used as a parameter type (10) | `return_types/never_disallowed1`, `never_disallowed2`, `never_disallowed4`, `never_finally_return`, `never_return_throw`, `never_parameter`, `void_disallowed1`, `void_disallowed2`, `void_disallowed3`, `void_parameter` |
| Incompatible method declaration (6) | `return_types/031`, `bug71978`, `inheritance001`, `inheritance002`, `never_no_variance`; `readonly_classes/readonly_class_final_modifier` (extends a final class) |
| Generator return type is not a supertype of Generator (3) | `return_types/generators002`, `generators006`, `never_generator` |
| `self` or `parent` outside a class (2) | `return_types/024`, `026` |
| `$GLOBALS` modified other than by `$GLOBALS[$name] = $value` (7) | `restrict_globals/invalid_assign`, `invalid_assign_list`, `invalid_assign_op`, `invalid_assign_ref_lhs`, `invalid_foreach`, `invalid_foreach_ref`, `invalid_unset` |
| Other invalid `$GLOBALS` uses (5) | `restrict_globals/invalid_append`, `invalid_append_isset`, `invalid_append_unset`, `invalid_assign_list_ref`, `invalid_assign_ref_rhs` |
| Readonly modifier, type, default or inheritance rules (15) | `readonly_classes/readonly_class_duplicated_modifier`, `readonly_class_dynamic_property_attribute`, `readonly_class_inheritance_error1`, `readonly_class_inheritance_error2`, `readonly_class_missing_type1`, `readonly_class_missing_type2`; `readonly_props/multiple_modifiers`, `readonly_const`, `readonly_method`, `readonly_method_trait`, `readonly_to_readwrite`, `readwrite_to_readonly`, `readonly_with_default`, `readonly_without_type`, `static` |
| Parse error: `readonly` before `enum`, `interface` or `trait` (3) | `readonly_classes/readonly_enum`, `readonly_interface`, `readonly_trait` |
| Qualified scalar type name (3) | `typehints/bug76198`, `fully_qualified_scalar`, `namespace_relative_scalar` |
| Imported name already in use or redeclared (8) | `use_const/conflicting_use`, `define_imported`, `define_imported_before`; `use_function/case_insensivity`, `conditional_function_declaration`, `conflicting_use`, `define_imported`, `define_imported_before` |

The driver reported `traits/constant_016` as `UNSUPPORTED` with
`INI directive variables_order outside embedded runtime profile`. No
mode ran it. The test sets `variables_order=EGPCS` so that `$_ENV` is
filled. I selected it because the driver accepts the key and its ENV
variable, but the embedded profile does not. The result is kept.

The 22 strict passes with exit 255 raised their errors while linking
classes or executing. They covered conflicting trait properties and
constants (`traits/bug60369`, `constant_005` through `constant_010`,
`constant_015`, `property003` through `property005`,
`readonly_props/readonly_trait_mismatch`), a readonly class using a
mutable trait property (`readonly_classes/gh9285_error`), incompatible
inherited return and parameter types (`return_types/009`,
`inheritance003`, `rfc004`, `traits/inheritance003`), classes named in
trait `as` rules (`traits/bug64235`, `bug64235b`), overriding a final
trait constructor after Reflection output (`traits/bugs/gh13177`), a
private trait alias called from global scope (`traits/language008b`) and
an undefined imported function (`use_function/no_global_fallback2`).

## Frozen SDK result

The offline run on 2026-12-20 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at repository revision `c0bbb364a460602ba9b1c7ddd8214b4878099435`,
compiler revision `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It ran once, at
nice 15 with one job, from 02:22 to 02:26 UTC on a shared host. Load
average was 7.4 just before launch. At driver start it read 17.3
(one-minute) and 8.1 (five-minute); at the end, 6.3 and 10.3. No
benchmark or compiler build was running.
Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The commands below include the input and SDK metadata
hashes. The raw report stays private.

This is local macOS evidence only. Since #470 the batch is
[registered](../../census/README.md#registered-second-batches). Its strict
credit awaits a certified Linux census. These comparisons
do not measure native dispatch.

## Selection and manual review

The pool is the 298 `zend-features-n-z` candidates that remained after the
[first batch](../zend-features-n-z/README.md). Its expanded `--list`
output has SHA-256
`a878267cb18600456404ebcc43bcc74fefbe2630fae8060440eec1ab6ffc0ceb`,
which matches the
[frozen candidate summary](../../census/candidates/php-8.4.29.candidates)
registered by #392. The pool has 221 ready, 36 review and 41 blocked
paths. None of its paths appears in another manifest, including the
[second A to M batch](../zend-features-a-m-2/php-8.4.29.sha256).

The first 20 pool paths are the first batch's deferrals. They stay
deferred for the reasons that batch lists. I reviewed the other paths in
inventory order and stopped at the 160th selected test,
`varSyntax/encapsed_string_deref.phpt`. This covered 202 paths, from
`readonly_classes/gh9285_error.phpt` to
`varSyntax/encapsed_string_deref.phpt`. The 76 paths from
`varSyntax/indirectFcall.phpt` to the end of `zend_ini/` were not
reviewed. I deferred the following 42 paths before execution. Names
omit `Zend/tests/` and `.phpt`.

| Reason | Files |
| --- | --- |
| Needs the `zend_test` extension | `stack_limit/stack_limit_001` through `stack_limit_015` (seven also set `memory_limit` above 256 MiB), `return_types/internal_functions001` through `003`, `try/finally_interrupt_after_return`, `finally_interrupt_after_return_generator`, `finally_interrupt_after_return_nested`, `traits/bug69579` |
| Has a PHPDBG section | `stack_limit/gh16041_001`, `gh16041_002` |
| Includes fixture files | `try/try_multicatch_001` through `007`, `traits/bug74922b`, `use_const/no_global_fallback`, `shadow_core`, `shadow_global`, `use_function/no_global_fallback`, `shadow_core`, `shadow_global` |
| Includes a fixture and enables OPcache | `return_types/inheritance006`, `inheritance008` |
| Enables OPcache | `return_types/inheritance007`, `inheritance009` |

I read every selected program before freezing the
[manifest](php-8.4.29.sha256). Each file has TEST, FILE and one
expectation (45 EXPECT and 115 EXPECTF). `traits/bugs/gh13177` has a
SKIPIF that only skips old Windows builds. `traits/constant_016` has the
only INI and ENV sections. No selected test has EXTENSIONS, ARGS, STDIN
or CLEAN.

The programs use fixed inputs and SDK built-ins, including Reflection,
`serialize()`, `unserialize()` on literal strings and
`get_declared_traits()`. `typehints/or_null` prints 20 `TypeError`
traces but starts no process. `throw/exit_in_finally` and `throw/leaks`
call `exit` inside `finally` or a constructor argument. No loop runs more
than a few dozen iterations. No selected test needs external files,
processes or network access.

The cases cover readonly classes and properties, restrictions on
`$GLOBALS`, return type rules for magic methods, `never` and `void`,
`throw` expressions, trait constants, properties, aliases and
abstract methods, fully qualified type names, `use const` and
`use function` imports, and dereferencing constants and encapsed
strings.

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
scratch=$(mktemp -d /private/tmp/zend-features-n-z-2.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-features-n-z-2/php-8.4.29.sha256
report="${PRIVATE:?}/zend-features-n-z-2.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
86146ac91825fdc77aba8d0746ce7dbfe42d1a50ee7ee23c42691fb674863a7f  $manifest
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
