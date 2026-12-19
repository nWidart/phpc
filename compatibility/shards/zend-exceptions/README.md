# Zend exceptions and control flow on PHP 8.4.29

**124 of 135 tests matched stock in all three modes.** Stock PHP met
every expectation and `phpc run` matched all 135. The relocatable VM and
linked embedded program each executed 124 cases and matched all 124.
The other 11 failed before either could execute. The [manifest](php-8.4.29.sha256)
retains every selected path, including those failures.

| Under `Zend/tests/` | Strict pass, exit 0 | Strict pass, exit 255 | Pack and link failed, stock exit 255 |
| --- | ---: | ---: | ---: |
| Direct files | 33 | 34 | 2 |
| `try/` | 53 | 4 | 9 |
| Total | 86 | 38 | 11 |

Strict matches cover exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results). The 38 nonzero
matches include uncaught exceptions, chained errors and exceptions thrown
by destructors. The driver exited 1 with 124 PASS and 11 FAIL. There were
no skips, unsupported cases, expectation-only matches, signals or timeouts.
This sample measures observable behavior on one build. It does not show
which code ran natively. Census registration and Linux verification await
independent review.

## Compile errors

For each failure, VM packing exited 255 without a bundle and reproduced
stock's exit status and both output streams exactly (`pack_diagnostic=MATCH`).
Embedded linking also exited 255 with the same reported fatal error.
Since both modes failed, the driver records `FAIL`. The
`EXPECTED_REJECTION` verdict requires all other modes to pass.
All 11 count as `harness_error` under the [census rules](../../census/README.md#read-the-counts).
They receive no strict credit and stay outside tested agreement.

| Diagnostic | Paths relative to `Zend/tests/`, without `.phpt` |
| --- | --- |
| Invalid catch class name | `catch_static` |
| Reassignment of `$this` | `this_in_catch` |
| Jump into `finally` | `try/finally_goto_001`, `try/finally_goto_002`, `try/finally_goto_004` |
| Missing `catch` or `finally` | `try/try_finally_004` |
| Jump out of `finally` | `try/try_finally_005`, `try/try_finally_007`, `try/try_finally_008`, `try/try_finally_009` |
| `break` outside a loop or switch | `try/try_finally_011` |

## Selection and review

I fixed the rule and [manifest](php-8.4.29.sha256) before measuring. Start
with the [release inventory](../../census/README.md#verify-the-inventory)
for php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
Take all PHPTs directly in `Zend/tests/try/`, `Zend/tests/exception/` and
`Zend/tests/exceptions/`. The latter two have no entries. Of the 2,601
PHPTs directly in `Zend/tests/`, take filenames containing `exception`,
`throw`, `catch` or `finally`, ignoring case. Search no other directories.

| Under `Zend/tests/` | Matched | Already claimed | Over 1,200 bytes | Reviewed | Deferred after review | Pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct files | 83 | 2 | 3 | 78 | 9 | 69 |
| `try/` | 78 | 2 | 0 | 76 | 10 | 66 |
| Total | 161 | 4 | 3 | 154 | 19 | 135 |

Remove all paths in the [twelve registered selections](../../census/README.md#twelve-report-snapshot).
[Upstream](../../upstream/php-8.4.29.sha256) owns `exception_024`,
`try/catch_finally_003` and `try/catch_novar_1`. [Zend calls](../zend-calls/php-8.4.29.sha256)
owns `closure_call_leak_with_exception`. Names here omit `.phpt`.
Limit manual review to 1,200 bytes per whole file. This sets aside
`ErrorException_construct`, `ErrorException_getSeverity` and
`exception_from_toString`.

I read every section of the remaining 154 files and checked dependencies.
Keep self-contained CLI cases in inventory order, including compile errors
and expected runtime errors. The following exclusions complete the rule.

| Deferred tests | Reason |
| --- | --- |
| `array_multisort_exception` | Both date objects use the current time, even though conversion should fail. |
| `deprecation_to_exception_during_inheritance` | The skip condition reads the host's `SKIP_PRELOAD` setting. |
| `exception_011` | The CLI driver cannot verify `EXPECTHEADERS`. |
| `oom_exception_trace` | Deliberate memory exhaustion with 30,000 recursive calls. |
| `constant_expressions_exceptions_002`, `try/try_multicatch_001` through `007` | The first needs `constant_expressions_exceptions.inc` for an invalid constant expression. The other seven need four classes from `try/exceptions.inc`. Both helpers fall outside the whole-PHPT pins. |
| `exception_during_include_stat`, `exception_stream_wrapper` | These use custom stream wrappers for include resolution or reads. This selection excludes all includes. |
| `require_once_warning_to_exception` | Requires a missing file and a particular filesystem error message. |
| `require_parse_exception` | The embedded profile does not accept `allow_url_include` for the inline data streams. |
| `try/finally_interrupt_after_return`, plus its `_generator` and `_nested` variants | The SDK lacks the `zend_test` observer used to trigger VM interrupts. |

Each pin has `TEST` and `FILE`, with 74 `EXPECT`, 61 `EXPECTF` and seven
optional `CREDITS` sections. No other sections occur. The autoloader in
`catch` would evaluate an empty class declaration for a local catch name
if invoked. The other autoloaders throw or resolve names in memory.
The chain walks follow exceptions created within the test. The backward
jump in `try/finally_goto_005` ends with a return in `finally`. No selected
program needs a helper file, external input, network access or subprocess.

## Frozen build

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at `119220217ddfbcbe7d8a23659d188b66b1f76120` and
compiler `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. Stock, run and VM
used the PHP 8.4.29 NTS CLI from `phpc-8.4.29-darwin-aarch64-v2`.
Embedded used the same SDK with its full registry. The manifest, compiler,
archive and all 135 whole-file hashes matched before and after the run.
The private report matched all 135 selected pins and the full SDK fingerprint
in the commands below.

## Reproduce offline

Use Bash from the repository root on macOS with Python 3.9+, Git supporting
`--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set absolute paths for
`PHP_SRC` (trusted, stable checkout), `PHPC` (verified compiler),
`PHPC_EMBED_RUNTIME` (matching full SDK) and `PRIVATE` (private directory
outside the repository). Check the compiler build record before setting
its revision. Review all sections and dependencies again if any pin changes.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/zend-exceptions.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-exceptions/php-8.4.29.sha256
report="${PRIVATE:?}/zend-exceptions.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
dfe5834e9cc7b836c6ed317bc21a0f6096ac0c95ad625cd4fd7b291273c3ca3f  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 \
  compatibility/shards/{zend-calls,standard-array,standard-strings,zend-objects,date-values,language-classes,reflection-symbols,spl-collections,standard-math,bcmath-values}/php-8.4.29.sha256 > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 135
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
echo "Driver exit $rc"
shasum -a 256 -c "$scratch/inputs"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
python3 -B - "$scratch/pins" "$report" <<'PY'
from collections import Counter
import hashlib, json, os, sys
from pathlib import Path

sys.path.insert(0, "compatibility/census")
from evidence import classify, decode, validate

pins = {n: h for h, n in (s.split("  ") for s in Path(sys.argv[1]).read_text().splitlines())}
report = decode(Path(sys.argv[2]).read_bytes())
rows = validate(report)
sdk = hashlib.sha256(json.dumps(report["sdk"], sort_keys=True).encode()).hexdigest()
if (sdk != "5eb6cd4cfd54db15dbe75c821d73e4ae474084f8afac5ad6efe3643d0341855b"
        or report["compiler_revision"] != os.environ["PHPC_COMPILER_REVISION"]
        or report["phpc_sha256"] != "437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437"
        or report["baseline"] != "sdk" or report["version"] != "8.4.29"
        or any(report[k] for k in ("local", "files", "auto_extensions", "allow_unlimited_memory"))
        or set(report["modes"]) != {"run", "vm", "embedded"}
        or report["jobs"] != 1 or report["timeout"] != 30):
    sys.exit("Different compiler, SDK or run settings")
if {n: r["sha256"] for n, r in rows.items()} != pins:
    sys.exit("Report does not cover the frozen manifest")
for key in ("summary", "modes", "verdicts", "pack_diagnostics"):
    print(key, report[key])
print(Counter((classify(r), r.get("stock_exit")) for r in rows.values()))
for name, row in rows.items():
    if row["status"] != "PASS":
        print(name, row["verdict"], classify(row), row.get("pack_diagnostic"))
PY
~~~

Keep the raw JSON and diagnostics private. Check the totals even on exit 0,
which permits skips and unsupported cases. Exit 1 indicates failures or no
passes. Exit 2 indicates a selection, argument or preflight error.
