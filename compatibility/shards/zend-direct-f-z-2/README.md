# PHP 8.4.29 direct Zend tests, F to Z, second batch

**110 of 160 tests matched stock in all three modes.** Stock PHP met all
160 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each matched stock exit status, stdout and
stderr on the same 110 tests under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 50 strict failures. No cases were skipped,
unsupported by the driver or timed out. One failure matched its
expectation but not the stock transcript.

| Stock exit | Selected | Strict passes | Failed before VM and embedded execution | Script read failures | Expectation-only matches |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0 | 110 | 89 | 0 | 20 | 1 |
| 255 | 50 | 21 | 29 | 0 | 0 |

## Diagnostics

For 29 tests, pack exited 255 without a bundle and matched the stock
diagnostic exactly. The embedded link step also exited 255 with the same
reported output. Neither target executed. The [verdict rules](../../verdicts.py)
require a VM-only failure for `EXPECTED_REJECTION`, so all 29 remain
`FAIL`. The table lists stems under `Zend/tests/` and uses inclusive ranges.

| Stock diagnostic | Cases |
| --- | --- |
| Parse error (11) | `numeric_literal_separator_002` through `009`, `oct_whitespace`, `real_cast` (removed cast), `short_echo_as_identifier` |
| Incompatible method declaration (8) | `objects_002` through `objects_008`, `oss-fuzz-465488618` |
| Declaration collides with an import (3) | `name_collision_07` through `09` |
| Reference to a nullsafe chain (3) | `oss-fuzz-69765`, `oss_fuzz_60011_1`, `oss_fuzz_60011_2` |
| Reserved class or trait name (3) | `special_name_error2`, `special_name_error3`, `static_in_trait_insteadof_list` |
| Invalid class name in a constant expression (1) | `oss_fuzz_59764` |

Twenty tests open their own script with `fopen(__FILE__, 'r')` and use the
stream as a value. In the default relocatable mode the driver deletes the
entry before VM and embedded execution, as the
[driver guide](../../README.md) describes. In both targets the excerpt
shows an `fopen()` warning for the script path where stock printed the
next expected line. Eighteen then kept exit 0 and failed their
expectations. `017` and `get_resource_id` exited 255. The cases are `008`,
`017`, `019`, `gc_034`, `get_resource_id`, `isset_str_offset`,
`offset_array`, `offset_bool`, `offset_long`, `offset_null`,
`offset_string`, `resource_key` and `settype_array`, `settype_bool`,
`settype_double`, `settype_int`, `settype_null`, `settype_object`,
`settype_resource` and `settype_string`. The excerpts end inside the warning,
so they do not show its full reason. These reads were
reviewed as safe before execution and stay in the manifest.
[`--local` bundles](https://nwidart.github.io/phpc/guides/bundles/#keep-the-original-paths)
keep the entry on disk but were not run here.

`magic_const_in_global_scope` dumps `__FILE__` and `__DIR__`. Both targets
matched the `EXPECTF` pattern, but the first string differed from stock:
stock printed `string(101)` and both targets printed `string(41)`. This
is consistent with the shorter runtime path in relocated targets reported
for the [first F to Z batch](../zend-direct-f-z/README.md#diagnostics) and
the [closure dump follow-up](https://github.com/nWidart/phpc/issues/308).
The driver reports `EXPECTATION_MATCH` and keeps the case as a strict
failure.

The 21 strict passes with exit 255 raised errors during execution or
class linking. They covered class, interface and trait redeclaration
(`name_collision_01` through `06`), unsupported array operands
(`mul_001`, `not_002`), interface misuse (`objects_012`, `013`, `014`),
private property access (`objects_017`), parameter type errors
(`objects_022`), invalid method names (`objects_025`), `$this` outside
object context (`objects_026`), undeclared static properties
(`objects_029`, `030`), `parent` without a parent class
(`parent_class_name_without_parent`), and uncaught errors from fuzzer
regressions (`oss_fuzz_438780145`, `oss_fuzz_456317305`,
`oss_fuzz_60441`).

## Frozen SDK result

The offline run on 2026-12-20 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `ddb290236b53a8eef0f212b61550850c02de54b5`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It ran once, at
nice 15 with one job, a 30-second timeout and no automatic extensions,
from 02:33 to 02:38 UTC on a shared host with load average near 3
(one-minute) and 5 (five-minute) at the start. This report makes no
timing claims. Each whole-file SHA-256 matched the tagged blob, the
inventory, the checkout, the candidate list and the report row. The
manifest, checkout files, compiler and SDK archive hashes held across the
run. The commands below include the input and SDK metadata hashes. The raw
report and the review log stay private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. These comparisons
do not measure native dispatch.

## Selection and manual review

The pool is the 445 `zend-direct-f-z` candidates that remained after the
[first batch](../zend-direct-f-z/README.md). Its expanded `--list` output
has SHA-256
`eb23c46d734dd50baad05b214134a98ca001c3d5514a5b49e9b45fb3258af46c`,
which matches the
[frozen candidate summary](../../census/candidates/php-8.4.29.candidates)
registered by #392. I rechecked the list on main at `ddb2902`. The pool
has 220 ready, 207 review and 18 blocked paths. None of the selected paths
appears in another manifest.

I reviewed the pool in inventory order across all three tiers. The 35
first-batch deferrals stay deferred for the reasons that batch lists; 33
of them fall inside the reviewed range. I stopped at the 160th selected
test, `static_variables_global_2`. This covered 358 paths, from `008.phpt`
to `static_variables_global_2.phpt`. The 87 paths from
`static_variables_recursive.phpt` onward were not reviewed and stay
unclaimed for a later shard. I deferred the following 165 paths before
execution. Names omit `.phpt`.

| Reason | Count | Files |
| --- | ---: | --- |
| Memory exhaustion or memory-limit probes | 62 | 58 `oom_*` tests, which are all reviewed ones except the two first-batch deferrals, `oom_hard_limit_exceeded`, `oom_interrupt` and `oom_soft_limit_in_callback`; `memory_get_peak_usage` and `memory_reset_peak_usage` (`memory_limit=-1`, blocked), `memory_limit_gc_cached_chunks`, `object_gc_in_shutdown` |
| Includes a fixture or resolves an include path | 37 | `014`, `first_class_callable_015`, `globals_004`, `heredoc_001` through `008`, `heredoc_011`, `list_keyed_evaluation_order`, `list_keyed_evaluation_order_nested`, `no_early_binding_if_already_declared`, `nowdoc_001` through `008`, `nowdoc_011`, `nowdoc_012`, `ns_022`, `ns_027`, `ns_028`, `ns_065`, `ns_066`, `ns_067`, `ns_069`, `include_fail_during_read`, `include_stat_is_quiet`, `oss_fuzz_64209`, `require_once_warning_to_exception`, `require_parse_exception` |
| Garbage collector state or cycle collection | 35 | `gc_004` through `gc_024`, `gc_027` through `gc_031`, `gc_033`, `gc_035` through `gc_039`, `gc_041`, `gc_045`, `gc_047`, `gc_049`, `gc_054` (ranges cover existing files) |
| Requires `zend_test` (blocked) | 9 | `inherit_internal_static`, `internal_class_variance`, `iterable_or_null`, `number_or_str_zpp`, `oom_hard_limit_exceeded`, `oom_soft_limit_in_callback`, `overloaded_func_001`, `overloaded_func_002`, `singleton_array` |
| INI outside the embedded profile | 9 | `globals_001` through `003` (`variables_order`), `ignore_repeated_errors`, `ignore_repeated_source`, `nowdoc_013`, `nowdoc_014` (highlight colours), `ns_026` (OPcache), `oss_fuzz_60741` (`open_basedir`) |
| Evaluated PHP source | 3 | `is_a`, `operator_unsupported_types`, `runtime_compile_time_binary_operands` |
| SKIPIF requires a 32-bit build | 3 | `hex_overflow_32bit`, `int_overflow_32bit`, `int_underflow_32bit` |
| Declares `mbstring` in EXTENSIONS | 2 | `GHSA-wm6j-2649-pv75`, `ns_086` |
| Runs a subprocess or signal | 2 | `new_oom`, `oom_interrupt` |
| Reads `__HALT_COMPILER()` data or writes files | 2 | `halt02`, `halt_compiler2` |
| XFAIL (known stock failure) | 1 | `interface_constructor_prototype_002` |

`gc_039` also declares `mbstring`. `oom_request_parsing` also runs a CGI
subprocess. `oom_unserialize_013` also loads `zend_test`. Selected `gc_*`
tests enable the collector but never call `gc_collect_cycles()` or
`gc_status()`: `gc_025`, `gc_032`, `gc_034` and `gc_046`.

I read every selected program and its SKIPIF before freezing the
[manifest](php-8.4.29.sha256). Each file has TEST, FILE or FILE_EXTERNAL
and one expectation (69 EXPECT and 91 EXPECTF). `php_tag_only` uses
FILE_EXTERNAL; its fixture holds only `<?php`. Four have SKIPIF:
`int_overflow_64bit`, `int_underflow_64bit` and
`shift_left_overflow_range` check `PHP_INT_SIZE`, and `record_errors_001`
reads `SKIP_PRELOAD`. Thirteen have INI with keys accepted by the
embedded runtime profile:

- `zend.enable_gc=1` for `gc_025`, `gc_032` and `gc_046`.
- `error_reporting=8191` for `objects_002` through `objects_007`,
  `objects_009` and `objects_011`.
- `precision=14` for `oct_overflow` and `settype_double`.

The programs use fixed inputs and SDK built-ins, including SPL,
Reflection, lazy proxies and property hooks. Twenty open the test script
read-only, and `019` also opens its directory. `list_keyed_non_literals`
reads an inline `data:` URI. `isset_array` and `list_keyed_conversions`
use `STDIN` only as an array offset. The largest data is a 10,000-byte
method name in `objects_025`. No selected test writes files, needs other
external files, processes or network access.

The cases cover `define()`, `isset()`, `empty()` and `unset()`, integer
overflow, `goto`, keyed `list()`, magic constants and methods,
`method_exists()` and `property_exists()`, name collisions, numeric
literal separators, nowdoc syntax, object comparison and inheritance,
string and resource offsets, `settype()`, compound string operators,
static variables, and fuzzer regressions for hooks, nullsafe chains and
constant expressions.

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
scratch=$(mktemp -d /private/tmp/zend-direct-f-z-2.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-direct-f-z-2/php-8.4.29.sha256
report="${PRIVATE:?}/zend-direct-f-z-2.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
9dd65d14e40b5352318a6d937f3eb5777b1c1409d23ff1c82bdeba60e928796f  $manifest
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
