# PHP 8.4.29 Zend features A to M, second batch

**142 of 160 tests matched stock in all three modes.** Stock PHP met all
160 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each executed 145 tests. Of those, 142
matched stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 18 strict failures: 3 `EXPECTATION_MATCH` and
15 `FAIL`. No cases were skipped, unsupported by the driver or timed out.

| Directory under `Zend/tests/` | Selected | Strict passes | Expectation only | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: | ---: |
| `anon` | 1 | 1 | 0 | 0 |
| `array_unpack` | 1 | 1 | 0 | 0 |
| `assert` | 26 | 26 | 0 | 0 |
| `ast` | 3 | 3 | 0 | 0 |
| `asymmetric_visibility` | 14 | 14 | 0 | 0 |
| `attributes` | 41 | 39 | 2 | 0 |
| `constants` | 14 | 12 | 0 | 2 |
| `constexpr` | 2 | 0 | 1 | 1 |
| `enum` | 5 | 5 | 0 | 0 |
| `exit` | 19 | 7 | 0 | 12 |
| `fibers` | 34 | 34 | 0 | 0 |
| Total | 160 | 142 | 3 | 15 |

Stock exited 0 in 122 cases, 255 in 36 and 1 in 2. Of the strict passes,
119 exited 0, 21 exited 255 and 2 exited 1.

## Diagnostics

For 15 tests, pack exited 255 without a bundle and matched the stock
diagnostic exactly. The embedded link step also exited 255 with the same
output. Neither target executed. The [verdict rules](../../verdicts.py)
require a VM-only failure for `EXPECTED_REJECTION`, so all 15 remain
`FAIL`. Names omit `.phpt`.

| Stock diagnostic | Cases |
| --- | --- |
| Parse error: unexpected token `"exit"` (10) | `exit/define_die_constant`, `define_die_constant_namespace`, `define_die_function`, `define_die_function_namespace`, `define_exit_constant`, `define_exit_constant_namespace`, `define_exit_function`, `define_exit_function_namespace`, `define_goto_label_die_with_jump`, `define_goto_label_exit_with_jump` |
| Parse error: unexpected token `":"` (2) | `exit/define_goto_label_die`, `define_goto_label_exit` |
| Override of a final class constant (1) | `constants/final_constants/final_const2` |
| Private constant declared final (1) | `constants/final_constants/final_const3` |
| `new` in a property default (1) | `constexpr/new_not_allowed_property` |

Three tests ran in both targets and satisfied their expectations, but
their transcripts differed from stock. Exit status and stderr matched.
Each dumps a string that holds the script path:

- `attributes/005_objects` dumps an `ArgumentCountError` message. Stock
  printed `string(194)`. Both targets printed `string(121)`.
- `attributes/031_backtrace` dumps `debug_backtrace()` and
  `Exception::getTrace()` frames. The first `file` string was
  `string(100)` in stock and `string(27)` in both targets.
- `constexpr/new_arg_eval` dumps `__FILE__` passed to a constructor.
  Stock printed `string(98)`. Both targets printed `string(26)`.

The driver rewrites candidate paths to the stock path before comparing,
after PHP has printed the length. The targets report source files under
a shorter virtual root, as in the [first batch](../zend-features-a-m/README.md#eleven-differences-in-source-path-lengths).

The 21 strict passes with exit 255 covered failed assertions, uncaught
exceptions inside fibers, readonly `Deprecated` properties, `Deprecated`
message type errors, inherited constant conflicts, a deprecated
exception handler and a user error raised in a fiber (`fibers/gh10437`).
The two passes with exit 1 call `exit(1)` from the `finally` block of a
destroyed fiber (`fibers/gh24265-001`, `gh24265-002`).

## Frozen SDK result

The offline run on 2026-12-20 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at repository revision `ddb733517beb946c57ff7824110a6d602dad2a56`,
compiler revision `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It ran once, at
nice 15 with one job, from 01:58 to 02:03 UTC on a shared host with load
average between 5 and 10.
Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The commands below include the input and SDK metadata
hashes. The raw report stays private.

This is local macOS evidence only. Since #470 the batch is
[registered](../../census/README.md#registered-second-batches). Its strict
credit awaits a certified Linux census. These comparisons
do not measure native dispatch.

## Selection and manual review

The pool is the 426 `zend-features-a-m` candidates that remained after the
[first batch](../zend-features-a-m/README.md). Its expanded `--list`
output has SHA-256
`2db6bf0840c81ff68c9daa4516e0b8a1472a837f096e925b1ef0bea0821176cf`,
which matches the
[frozen candidate summary](../../census/candidates/php-8.4.29.candidates)
registered by #392. The pool has 310 ready, 102 review and 14 blocked
paths. None of its paths appears in another manifest.

I reviewed the pool in inventory order and stopped at the 160th selected
test, `fibers/gh9735-003.phpt`. This covered 194 paths, from
`anon/004.phpt` to `fibers/gh9735-003.phpt`. The remaining 232 paths are
unreviewed. I deferred the following 34 paths before execution. Names
omit `Zend/tests/` and `.phpt`.

| Reason | Files |
| --- | --- |
| Evaluated PHP source, deferred by the first batch | `closures/gh19653_2`, `constexpr/new`, `constexpr/new_named_params` |
| Evaluated PHP source | `attributes/deprecated/functions/throwing_error_handler_001`, `constants/dir-constant-eval` |
| Includes fixture files | `attributes/030_strict_types`, `bug67436/bug67436`, `bug67436/bug67436_nohandler`, `closures/closure_from_callable_basic`, `closures/closure_from_callable_error`, `constants/dir-constant-includes`, `constants/dir-constant-nested_includes` |
| Includes a fixture with `__halt_compiler()` | `constants/gh18850` |
| Needs the `zend_test` extension | `attributes/016_custom_attribute_validation`, `constants/gh18463-class-constant` (also evaluates source), `enum/comparison-internal`, `enum/implements-internal`, `enum/instanceof-backed-enum`, `enum/instanceof-unitenum`, `enum/internal_enums`, `enum/internal_enums_strict_types`, `enum/no-clone-internal`, `enum/no-dynamic-properties-internal` |
| Prints a random value | `anon/004`, `attributes/deprecated/class_constants/value_unknown_at_compile_time_001`, `attributes/deprecated/message_004` |
| INI outside the embedded profile: `disable_functions` | `assert/disable_assert_function`, `exit/disabling_die`, `exit/disabling_exit` |
| INI outside the embedded profile: `fiber.stack_size` | `fibers/gh20483` |
| Writes PHP files and runs them in a child process | `exit/exit_named_arg`, `exit/exit_statements`, `exit/exit_values` |
| Exhausts a 16 MiB `memory_limit` and is marked slow | `fibers/gh19983` |

I read every selected program before freezing the
[manifest](php-8.4.29.sha256). Each file has TEST, FILE and one
expectation (99 EXPECT and 61 EXPECTF). One also has CREDITS.
`array_unpack/already_occupied` has a SKIPIF that only checks for a
64-bit build. 38 have INI with keys accepted by the embedded runtime
profile: `zend.assertions` (1, 0 or -1) in 34, with
`assert.exception=1` in 14 of them, and `zend.enable_gc=1` in 4. No
selected test has EXTENSIONS, ARGS, ENV, STDIN or CLEAN.

`anon/005` calls `rand()` but prints only `NULL`. `assert/expect_015`
and `ast/ast_serialize_backtick_literal` contain shell backticks and
`eval()` only inside `assert(0 && ...)` or `false && ...`, so that code
is compiled but never runs. `fibers/gh10249` and
`fibers/negative_stack_size` change `fiber.stack_size` at runtime to an
invalid value. The largest loops run 100,000 passing assertions
(`assert/expect_006`) or create 50,000 objects
(`fibers/destructors_012`). No selected test needs external files,
processes or network access.

The cases cover AST printing in assertion messages, asymmetric
visibility, attributes and Reflection, `#[\Deprecated]` and
`#[\Override]`, final class constants, `exit` and `die` as reserved
names, enums with `json_encode()` and `debug_zval_dump()`, and fibers
with backtraces, destructors and cycle collection.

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
scratch=$(mktemp -d /private/tmp/zend-features-a-m-2.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-features-a-m-2/php-8.4.29.sha256
report="${PRIVATE:?}/zend-features-a-m-2.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
50701f5ddcecfb4f5f4b31a69a5c11a3046cf94bb6c617222a75c8282a9ba38d  $manifest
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
