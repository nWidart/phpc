# BCMath values on PHP 8.4.29

The [manifest](php-8.4.29.sha256) pins 117 whole PHPTs from php-src
tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
Each SHA-256 matched the tagged blob, the working file and the
[release inventory](../../census/README.md).
See the [twelve-report census](../../census/README.md#twelve-report-snapshot).

## Frozen SDK result

**116 of 117 cases passed all three comparisons.** Stock PHP 8.4.29 NTS
met every PHPT expectation. `phpc run` matched all 117. The relocatable VM
and linked embedded program each executed 116 cases and matched stock
exit status, stdout and stderr in all 116 under the
[driver's path rules](../../README.md#reading-results).

The one failure was `number/class_extends_error.phpt`. Declaring a subclass
of the final class `BcMath\Number` produces a fatal error on line 3.
Stock and `run` exited 255. VM packing also exited 255, matched the stock
diagnostic exactly and produced no bundle. Embedded linking reported the
same fatal error and exited 255. Neither target executed. The driver
returned 1 and recorded one `FAIL`. The [census classifier](../../census/evidence.py)
counts this as one `harness_error`, outside the 116 completed comparisons.

All other stock exits were zero. There were no skips, unsupported cases,
timeouts or expectation-only matches. These results measure agreement on
the selected inputs. They do not establish native execution or agreement
on the deferred cases.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the driver at
`99cd88808837bdf7e50a04a54257eb5d8bdcd5ac`, compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` registry. The compiler and archive hashes
below matched before and after the run. The SDK fingerprint including
stock PHP matched the [frozen census](../../census/README.md).

## Selection and review

The rule and pins were fixed before measurement. Start with all 169 PHPTs
under `ext/bcmath/tests/` in path order, including subdirectories.
Exclude the [six earlier selections](../../census/README.md#six-report-snapshot) first.
None of their 546 distinct paths belongs to BCMath. Apply these exclusions
in order and keep every remaining path, regardless of outcome.

| Deferred | Reason |
| ---: | --- |
| 38 | Every test with an `INI` section sets `bcmath.scale`, outside the [driver](../../phpt.py) allowlist. This includes all 20 cases using `run_bcmath_tests_function.inc`. |
| 8 | The remaining tests requiring `bcround_test_helper.inc` depend on a separate file. Its digest would need fixture evidence outside the current census row schema. |
| 1 | `number/construct_32bit.phpt` requires 32-bit integers. |
| 1 | `gh17398.phpt` requests scale 2,147,483,647 and expects memory exhaustion and a kill signal. |
| 4 | Leave memory safety and crash regressions to an isolated review. These cover an out-of-bounds write (`GHSA-x692-q9x7-8c3f.phpt`), buffer underflow (`bug78878.phpt`), stack buffer overflow (`gh16978.phpt`) and property access by reference (`number/gh18641.phpt`). |

The 117 selected cases include 38 directly in the test directory, 15
directly in `number/`, 32 in `number/methods/` and 32 in `number/operators/`.
They exercise signed zero, quotient and remainder, explicit and inferred
scale, all eight rounding modes, malformed numbers, zero divisors and
`BcMath\Number` construction, conversion, properties and serialization.

Every section of each selected file was reviewed manually before execution.
All declare `TEST`, `EXTENSIONS` (only `bcmath`) and `FILE`. There are 106
literal expectations, 11 `EXPECTF`, four `CREDITS` and one `DESCRIPTION`.
The only `SKIPIF` programs check for 64-bit integers in
`bcround_precision_bounds`, `bug60377` and `number/construct_64bit`.
The first two exercise rejection of out-of-range arguments. The programs
use fixed inputs and bounded loops. Deserialization uses literal
`BcMath\Number` records. One comparison uses `STDERR` as a resource value
without writing to it. No selected program needs external fixtures,
cleanup, network access, filesystem access or subprocesses.

## Reproduce offline

Use the repository root on macOS with Python 3.9+, Git supporting
`--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set `PHP_SRC` to a
stable trusted php-src checkout, `PHPC` to the verified compiler executable,
`PHPC_EMBED_RUNTIME` to the matching [full SDK](https://nwidart.github.io/phpc/guides/executable/)
and `PRIVATE` to a private directory outside the repository. Use absolute
paths. Verify the compiler build record before setting its revision.
Review all sections again before changing any pin.

Run this in Bash. It checks the hashes, rejects overlapping paths, and
denies network access to the driver and its children. The report stays
private and the command refuses to overwrite an existing report.

~~~bash
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/bcmath-values.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/bcmath-values/php-8.4.29.sha256
report="${PRIVATE:?}/bcmath-values.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
b9bd8cc171d45155be03c4417c6cc44255c86ac5fd004b17645fb959f343ee3f  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream,shards/{zend-calls,standard-array,standard-strings,zend-objects}/php-8.4.29}.sha256 > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified manifest contains only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 117
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
shasum -a 256 -c "$scratch/inputs"
echo "Driver exit $rc"
python3 -B - "$scratch/pins" "$report" <<'PY'
import hashlib, json, os, sys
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
for name, row in rows.items():
    if row["status"] != "PASS" or row.get("stock_exit"):
        print(name, row.get("stock_exit"), row["verdict"])
PY
~~~

Inspect the counts even on exit 0, which permits skips and unsupported
cases. Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.
