# PHP 8.4.29 direct Zend tests, F to Z

**123 of 160 tests matched stock in all three modes.** Stock PHP met all
160 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each matched stock exit status, stdout and
stderr on the same 123 tests under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 37 strict failures. No cases were skipped,
unsupported by the driver or timed out. Three failures were expectation-only
matches.

| Stock exit | Selected | Strict passes | Failed before VM and embedded execution | Expectation-only matches |
| --- | ---: | ---: | ---: | ---: |
| 0 | 111 | 111 | 0 | 0 |
| 255 | 49 | 12 | 34 | 3 |

## Diagnostics

For 34 tests, pack exited 255 without a bundle and matched the stock
diagnostic exactly. The embedded link step also exited 255 with the same
reported output. Neither target executed. The [verdict rules](../../verdicts.py)
require a VM-only failure for `EXPECTED_REJECTION`, so all 34 remain
`FAIL`. The table lists stems under `Zend/tests/` and uses inclusive ranges.

| Stock diagnostic | Cases |
| --- | --- |
| Invalid flexible heredoc or nowdoc indentation, or unterminated body (20) | `flexible-heredoc-error1` through `13`, `flexible-nowdoc-error1` through `7` |
| Other heredoc parse error (2) | `heredoc_013`, `heredoc_014` |
| Invalid `goto` target (5) | `jump06` through `jump10` |
| Closure created in an attribute argument or `new` expression (2) | `first_class_callable_assert2`, `first_class_callable_assert3` |
| Other compile-time error (5) | `030` (re-assign `$this`), `031` (`[]` for reading), `034` (multiple default clauses), `interface_extends_static`, `invalid_const_class_name` |

The three expectation-only matches were `gh_21699`, `gh_21699_parent` and
`gh_21699_static`. Each test throws from an error handler while
`call_user_func()` resolves a `self::`, `parent::` or `static::` callable,
and the uncaught exception's trace prints the handler's arguments. That
includes the file path, truncated by `zend.exception_string_param_max_len`.
VM and embedded stdout first differed inside that truncated argument:
stock printed the first 15 bytes of the real script path, while the
compiled targets printed a longer path after the driver mapped their
virtual script root. Exit status 255 matched. Both targets still met the test's
`EXPECTF` pattern, so the driver reports `EXPECTATION_MATCH` and keeps the
case as a strict failure.

The 12 strict passes with exit 255 raised errors during execution or
class linking. They covered invalid callables (`028`,
`indirect_call_array_001`, `002`, `005`), calls to abstract `__callStatic()`
methods (`gh_17718_001`, `002`), an undeclared static property (`037`) and
class or interface declaration errors (`iface_constant_visibility_variance`,
`inter_007`, `inter_05`, `inter_06`, `interface_constructor_prototype_001`).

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

The candidate pool was the `zend-direct-f-z` list from #322 at `53a1c40`.
It holds 605 direct PHPT children of `Zend/tests/` from the
[release inventory](../../census/README.md#verify-the-inventory) for php-src
tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). It splits into
380 `ready`, 207 `review` and 18 `blocked` paths. None was claimed by
another manifest. I took only the `ready` tier. Every `ready` file has only
TEST, FILE and one expectation section, plus DESCRIPTION or CREDITS in
seven files. The `review` and `blocked` tiers need INI, SKIPIF, CLEAN, ENV,
includes, extensions, the filesystem or processes, and stay for later
shards. The static tiers were hints only.

I searched each `ready` program for evaluated code, includes, file and
process access, clocks, randomness, environment and INI reads, garbage
collector calls, memory limits and `__HALT_COMPILER()`, and read every hit.
I deferred the following 35 paths before execution. Names omit `.phpt`.

| Reason | Files |
| --- | --- |
| Evaluated PHP source | `flexible-heredoc-nowdoc`, `flexible-nowdoc-error8`, `instanceof`, `method_static_var`, `output_started_at_eval`, `restore_error_reporting`, `self_class_const_in_unknown_scope`, `self_in_eval`, `static_variable_in_dynamic_function`, `static_variable_in_dynamic_function_2`, `this_in_eval`, `use_no_eval_conflict` |
| Garbage collector state or cycle collection | `gc_001`, `gc_002`, `gc_003`, `gc_042`, `gc_043`, `gc_044`, `gc_048`, `gc_050`, `gc_051`, `gc_052`, `gc_053` |
| `__HALT_COMPILER()` payloads or offsets in the entry file | `halt01`, `halt03`, `halt_compiler1`, `halt_compiler3`, `halt_compiler4`, `halt_compiler5` |
| Memory exhaustion | `oom_interrupt_unfinished_call_frame`, `oom_interrupt_unfinished_call_frame_fiber` |
| Depends on loaded files, functions or classes in the build | `get_required_files`, `get_defined_functions_basic`, `instantiate_all_classes` |
| Reads the CLI `argc` global | `get_defined_vars` |

That left 345 eligible paths. I read the remaining programs in inventory
order and pinned the first 160 that passed review, ending at `jump16`. I
fixed this cut before any execution. The other 185 eligible paths, from
`jump17` onward, stay unclaimed for a later shard. The selection has 84
EXPECT and 76 EXPECTF sections.

The programs use fixed inputs and SDK built-ins, including PCRE, SPL and
Reflection. The largest loop, in `globals_005`, adds 100 globals.
`jump12` exits inside a `declare(ticks=1)` block. No selected test needs external files, processes
or network access.

The cases cover function arguments and `func_get_arg()`, class and
interface introspection, dynamic and indirect calls, `__call()` and
`__callStatic()` callbacks, first-class callables, flexible heredoc and
nowdoc syntax, numeric conversions, `instanceof`, interface inheritance,
false-to-array promotion, frameless calls and `goto`.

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
scratch=$(mktemp -d /private/tmp/zend-direct-f-z.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-direct-f-z/php-8.4.29.sha256
report="${PRIVATE:?}/zend-direct-f-z.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
159b7b0cf94249e3e3c1dd7cdf0a6dca7c052ba7c1bf76cf9c4da427b5126360  $manifest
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
