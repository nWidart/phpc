# PHP 8.4.29 Zend dynamic invocation

**99 of 148 cases matched stock in all three modes.** Stock PHP 8.4.29 NTS
met all PHPT expectations. It exited 0 in 91 cases and 255 in 57. Ten of
those 57 errors reproduced during execution in all modes, including invalid
dynamic method names and calls on non-objects.

| Mode | Strict matches | Output differences | Rejected before execution |
| --- | ---: | ---: | ---: |
| phpc run | 148 | 0 | 0 |
| Relocatable VM | 99 | 2 | 47 |
| Linked embedded | 99 | 2 | 47 |

The [driver](../../phpt.py) exited 1 with 49 strict failures, no skips,
unsupported cases or timeouts. All selected outcomes are retained.

## Diagnostics

Two tests ran in all modes and received `EXPECTATION_MATCH`. In
`call_user_func_003` and `closure_066`, VM and embedded first differed
from stock in the reported byte length of a dumped closure name. The
lengths were 44 versus 97 and 37 versus 90 respectively. Stock lengths
depend on the temporary path. The [path rules](../../README.md#reading-results)
normalize the displayed path but leave the printed length intact.
Both outputs satisfy the variable-length `EXPECTF` patterns. Exit status
and stderr match.

For the other 47 cases, pack exited 255 with the stock diagnostic and
produced no bundle. Embedded linking also exited 255. Its recorded output
excerpts matched pack's, subject to the driver's 300-byte stream limit.
Neither artifact ran. All 47 verdicts remain `FAIL` because both modes
failed. None qualify for the VM-only `EXPECTED_REJECTION` verdict.

The following names omit `.phpt`. Number ranges are inclusive.

| Rejection | Count | Tests |
| --- | ---: | --- |
| Incompatible declarations | 4 | `argument_restriction_001`–`003`, `006` |
| Invalid closure bindings | 3 | `closure_use_parameter_name`, `closure_use_variable_twice`, `static_variables_closure_bind` |
| Invalid first-class callable syntax | 4 | `first_class_callable_008`, `011`–`013` |
| Parsing, namespace placement and redeclaration | 4 | `function_arguments_001`, `function_arguments_002`, `function_outside_namespace`, `function_redecl` |
| Magic parameters by reference | 7 | `magic_by_ref_001`–`007` |
| Magic signatures and modifiers | 16 | `magic_methods_003`, `005`–`008`, `010`–`020` |
| Magic inheritance | 2 | `magic_methods_inheritance_rules_non_trivial_01` and `_02` |
| Serialization and state methods | 5 | `magic_methods_serialize`, `magic_methods_set_state`, `magic_methods_sleep`, `magic_methods_unserialize`, `magic_methods_wakeup` |
| Reserved names | 2 | `static_in_trait_insteadof_reference`, `this_as_parameter` |

## Frozen SDK result

On 2026-12-19, revision `99c3317fda68fa2eea4f5b5f2e7c0a5eda661971`
supplied the driver on macOS 27.2.1 arm64. Stock and all candidates used
the full `phpc-8.4.29-darwin-aarch64-v2` registry. The commands below record
the compiler revision and SHA-256 values for the compiler, SDK archive,
SDK metadata and manifest. Each whole-file hash matched the tagged blob,
inventory, checkout and validated report row. Compiler, archive, manifest
and checkout hashes were unchanged after execution.

This local comparison measures observable behavior only. Independent review,
registration and Linux validation remain pending. The published census is
unchanged. The 20% target requires 4,344 strict matches out of 21,720.

## Selection and manual review

I froze the [148 pins](php-8.4.29.sha256) in inventory order before execution.
The starting point was the [release inventory](../../census/README.md#verify-the-inventory)
for php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).

1. Of 2,601 direct PHPT children of `Zend/tests/`, 311 basenames match
   `function|arg|call|closure|variadic|param|reference|method|ref_`.
   Remove 24 matching `array|offset|assign|isset|unset|list|foreach|key|dim`.
   Both searches are case-insensitive.
2. Remove all paths in the [26 registered selections](../../census/README.md#twenty-six-report-snapshot).
   Zend calls claims 53, Zend exceptions seven and Zend objects three.
   No other claim overlaps. This leaves 224 cases.
3. Defer 34 basenames matching the case-sensitive expression
   `^(oom_|dereference_|const_dereference_)|_uaf|_leak|^first_class_callable_assert`.
   This sets aside exhaustion, lifetime and assertion configuration tests
   and unrelated dereferencing. Limit review to whole files of at most
   800 bytes, setting aside 26 more.
4. I read the executable sections and checked dependencies for the remaining
   164. The following 16 deferrals omit the `.phpt` suffix. None entered
   the driver or its skip count.

| Reason | Cases |
| --- | --- |
| Mutate a referenced argument during string conversion or destroy the owning object during assignment | `call_with_refs`, `unexpected_ref_bug`, `write_property_ref_overwrite_return` |
| Crash or leak regression outside this review | `closure_057`, `closure_063`, `dynamic_fully_qualified_call`, `method_exists` |
| Dynamic declarations via eval | `class_constant_to_reference_cached`, `method_static_var`, `static_variable_in_dynamic_function`, `static_variable_in_dynamic_function_2` |
| Attempts to capture the global symbol table | `closure_use_auto_global` |
| Trace arguments depend on exception settings | `debug_backtrace_sensitive_named_variadic` |
| Requires separate weak and strict include files | `first_class_callable_015` |
| Recursive call relies on an argument error to terminate | `func_arg_fetch_optimization` |
| Registers a shutdown callback | `register_shutdown_function_refcount` |

Every pin has one `TEST`, one `FILE` and either `EXPECT` (70) or `EXPECTF`
(78). Only `indirect_call_string_003` adds `CREDITS`. All inputs are local
to the programs. They use built-ins including Reflection and SPL, with no
fixture, network, subprocess or filesystem dependency. The stack extension
case unpacks a bounded 1,024 arguments. The dynamic `extract` cases pass
fixed arrays to exercise scope restrictions.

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
scratch=$(mktemp -d /private/tmp/zend-invocation.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-invocation/php-8.4.29.sha256
report="${PRIVATE:?}/zend-invocation.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
f45601fd8010d122c3b5d2666209d83adb49021f1a985366ee624e8b6381f1b1  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 \
  compatibility/shards/{array-functions,bcmath-values,date-values,dom-modern,json-filter,language-classes,object-serialization,reflection-members,reflection-symbols,regular-expressions,simple-xml,spl-collections,spl-interfaces,standard-array,standard-math,standard-strings,string-functions,unicode-text,zend-calls,zend-enums,zend-exceptions,zend-generators,zend-objects,zend-types}/php-8.4.29.sha256 > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 148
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
