# PHP 8.4.29 Zend features: match, arguments, increments and conversions

**125 of 147 tests matched stock in all three modes.** Stock PHP met all
147 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each matched the same 125 tests on exit
status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 22 strict failures: 11 `EXPECTATION_MATCH` and
11 `FAIL`. No cases were skipped, unsupported by the driver or timed out.

| Directory under `Zend/tests/` | Selected | Strict passes | Expectation only | Rejected before execution |
| --- | ---: | ---: | ---: | ---: |
| `anon` | 13 | 13 | 0 | 0 |
| `array_unpack` | 10 | 7 | 0 | 3 |
| `arrow_functions` | 6 | 6 | 0 | 0 |
| `closures` | 7 | 7 | 0 | 0 |
| `constexpr` | 9 | 7 | 0 | 2 |
| `float_to_int` | 15 | 15 | 0 | 0 |
| `function_arguments` | 28 | 16 | 8 | 4 |
| `in-de-crement` | 29 | 28 | 0 | 1 |
| `match` | 30 | 26 | 3 | 1 |
| Total | 147 | 125 | 11 | 11 |

Stock exited 0 in 122 cases and 255 in 25. Of the strict passes, 113
exited 0 and 12 exited 255.

## Diagnostics

For 11 tests, pack exited 255 without a bundle and matched the stock
diagnostic exactly. The embedded link step also exited 255 with the same
output. Neither target executed. The [verdict rules](../../verdicts.py)
require a VM-only failure for `EXPECTED_REJECTION`, so all 11 remain
`FAIL`. Names omit `.phpt`.

| Stock diagnostic | Cases |
| --- | --- |
| Parse error (4) | `function_arguments/call_with_leading_comma_error`, `call_with_multi_inner_comma_error`, `call_with_multi_trailing_comma_error`, `call_with_only_comma_error` |
| Spread in a destructuring assignment (2) | `array_unpack/in_destructuring`, `in_destructuring_2` |
| Unpacking a non-array constant (1) | `array_unpack/unpack_invalid_type_compile_time` |
| `new` in a class constant (1) | `constexpr/new_not_allowed_class_constant` |
| Positional argument after a named one (1) | `constexpr/new_positional_after_named` |
| Function return value in write context (1) | `in-de-crement/increment_function_return_error` |
| Duplicate default match arm (1) | `match/038` |

The 12 strict passes with exit 255 raised errors during execution:
unhandled match cases (`match/006`, `007`, `027`, `match_of_phi_optimization`,
`match_scdf_cleanup`), increments of objects (`oss-fuzz-60734_predec-object`,
`oss-fuzz-60734_preinc-object`), `SensitiveParameterValue` misuse
(`sensitive_parameter_value_no_dynamic_property`, `_serialize`,
`_to_string`), an undefined variable in a spread (`array_unpack/undef_var`)
and a non-array constant spread (`array_unpack/gh9769`).

## Eleven differences in source path lengths

Both targets first differed from stock at the same stdout byte in each
case. Exit status and stderr matched. The `EXPECTF` patterns accept either
output, so each case earns `EXPECTATION_MATCH` and counts as one strict
failure.

- Eight `function_arguments/sensitive_parameter*` cases dump
  `debug_backtrace()` or `Exception::getTrace()` frames. The `file` string
  length was 79 bytes shorter in the VM and embedded program than in stock.
- `match/037` dumps an `UnhandledMatchError` cast to string, which
  includes the file path. Its first dumped length was 92 bytes against 158.
- `match/029` and `match/030` print an uncaught exception trace. PHP
  truncates the error handler's file argument to 15 bytes. Stock cut the
  long scratch path. The targets cut the shorter virtual path, so the
  translated text differs.

The targets report source files under the virtual root `/__phpc__`,
which is shorter than the stock scratch path. The
[driver translates the path](../../README.md#reading-results) after PHP
has printed its length or truncated it. The difference depends on
the temporary directory, as in
[reflection members](../reflection-members/README.md#four-differences-in-reflected-string-lengths).

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at repository revision `7339e8f4ae7ac97a55ac6b713748094d94d7f099`,
compiler revision `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS.
Each whole-file SHA-256 matched the tagged blob, inventory and checkout.
The manifest, checkout files, compiler and SDK archive hashes held across
the run. The SDK fingerprint matches [Zend names](../zend-names/README.md).
The raw report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. These comparisons
do not measure native dispatch.

## Selection and manual review

I used the [release inventory](../../census/README.md#verify-the-inventory)
for php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
The candidate pool was the `zend-features-a-m` scope listing from the
coverage map, which holds 573 paths. I froze the rule and manifest before
execution. The rule kept every `ready` path in nine whole directories:
`anon`, `array_unpack`, `arrow_functions`, `closures`, `constexpr`,
`float_to_int`, `function_arguments`, `in-de-crement` and `match`.
This gave 152 paths. None was claimed by the upstream, stdlib or shard
manifests.

I deferred five paths before execution because they evaluate PHP source
with `eval()`. All 147 remaining paths stay in inventory order.

| Reason | Files |
| --- | --- |
| Evaluated PHP source | `closures/gh19653_2`, `constexpr/new`, `constexpr/new_named_params`, `function_arguments/sensitive_parameter_eval_call`, `function_arguments/sensitive_parameter_eval_define` |

I read every selected program before freezing the
[manifest](php-8.4.29.sha256). Each file has only TEST, FILE and one
expectation, with an optional CREDITS section (84 EXPECT and 63 EXPECTF).
The programs use fixed inputs and SDK built-ins, including SPL for
ArrayIterator and ArrayObject, Reflection, and `json_encode` and
`serialize` for `SensitiveParameterValue`. Error handlers only print,
throw or change the operand under test. `closure_from_callable_gc` runs
`gc_collect_cycles()` twice. No selected test needs external files,
processes, network access, INI settings or extra extensions.

The cases cover match arms and strict comparison, unhandled match errors,
argument count and type errors, trailing commas in calls, sensitive
parameters in backtraces, increment and decrement of strings, booleans,
null and properties under error handlers, float-to-int conversion
warnings, array spread with string keys, anonymous classes, arrow
function capture and `new` in initializers.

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
scratch=$(mktemp -d /private/tmp/zend-features-a-m.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-features-a-m/php-8.4.29.sha256
report="${PRIVATE:?}/zend-features-a-m.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
5aa1b9c60ae5836678265e825575f542de57de29e64e99f2ba61fd9dea308d1f  $manifest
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
test "$#" -eq 147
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
