# Standard math operations on PHP 8.4.29

The [manifest](php-8.4.29.sha256) reserves 57 distinct PHPTs under
`ext/standard/tests/math/` at php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). Each SHA-256 covers the
whole file and matches both the [release inventory](../../census/README.md)
and the working copy.
See the [twelve-report census](../../census/README.md#twelve-report-snapshot).

## Frozen SDK result

**All 57 tests passed all three comparisons.** Stock PHP 8.4.29 NTS met
every expectation and exited 0 each time. `phpc run`, the relocatable VM
and the linked embedded executable each matched stock exit status, stdout
and stderr under the [driver's path rules](../../README.md#reading-results).
The driver exited 0. There were no failures, skips, unsupported cases,
timeouts, pack rejections or expectation-only matches.

Thirteen tests expect deprecations for null arguments, loss of precision,
invalid digits or raising zero to a negative power. Ten tests catch errors
and print their messages, including both division by zero and division of
`PHP_INT_MIN` by −1 in `intdiv.phpt`. In `pow_basic2.phpt`, a formatted
expectation allows different renderings of an underflow result. All three
modes still had to match the exact stock output.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `99cd88808837bdf7e50a04a54257eb5d8bdcd5ac`, compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` registry. The manifest, compiler and SDK
archive hashes below matched before and after the run. The report's SDK
fingerprint matched the [standard strings run](../standard-strings/README.md).
These results cover observable behavior on this build. They do not prove
native execution or cover the entire math directory.

## Selection and review

The selection was frozen before execution. Start with the 173 tracked
PHPTs directly in the directory. Keep filenames beginning with one of the
case-sensitive prefixes below. This limits the review to arithmetic, numeric
classification, base conversion, rounding and formatting.

| Filename prefixes | Candidates | Already claimed | Deferred | Selected |
| --- | ---: | ---: | ---: | ---: |
| `abs`, `intdiv`, `fdiv`, `fmod`, `fpow`, `pow`, `sqrt`, `is_finite`, `is_infinite`, `is_nan` | 29 | 2 | 12 | 15 |
| `base_convert`, `bindec`, `decbin`, `dechex`, `decoct`, `hexdec`, `octdec` | 36 | 0 | 15 | 21 |
| `ceil`, `floor`, `round`, `number_format` | 32 | 1 | 10 | 21 |
| Total | 97 | 3 | 37 | 57 |

Apply these exclusions in order, then sort by relative path. Names below
omit `.phpt`.

1. Exclude the six earlier selections. Only [upstream](../../upstream/php-8.4.29.sha256)
   overlaps, with `intdiv_64bit`, `pow-operator` and `round_valid_rounding_mode`.
2. Bound manual review by whole-file size including output. Defer 27 files
   over 2,048 bytes, allowing up to 4,096 bytes for the `round` prefix to
   cover the longer rounding mode tables.
3. Six require 32-bit integers in `SKIPIF`. These are `decbin_variation1`,
   `dechex_variation1`, `decoct_variation1`, `hexdec_basic`, `octdec_basic`
   and `pow_variation1`.
4. Defer `pow_variation1_64bit`, `pow_variation2` and `round_variation1`.
   They open their own script as a stream, adding a filesystem dependency.
5. The upstream `round_gh12143_expand_rounding_target` sets
   `serialize_precisiion=17`. The [driver](../../phpt.py) rejects this
   spelling. Leave the fixture unchanged and defer it.

Manual review covered every section of the 67 candidates left after the
size filter. All 57 selected files have `TEST` and `FILE`. Of these, 43 use
literal `EXPECT` and 14 use formatted `EXPECTF`. The 18 `SKIPIF` programs
only check for eight-byte integers. The 11 `INI` sections set only
`precision=14`. The programs use bounded inputs and built-in PHP
functionality. They need no external fixtures, cleanup, filesystem access,
network, subprocesses, clock or randomness.
`round_modes_zeros` checks four representations of zero across eight modes
and four precisions. `round_bug71201` passes the minimum signed 32-bit
precision to one call and expects zero.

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

~~~sh
set -euC
set -o pipefail
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/standard-math.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/standard-math/php-8.4.29.sha256
report="${PRIVATE:?}/standard-math.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
2a52a3b699984b55ea62d2d84cc978740216a27f07ab26013a2969ac82a71497  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
LC_ALL=C grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream,shards/{zend-calls,standard-array,standard-strings,zend-objects}/php-8.4.29}.sha256 > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified manifest contains only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 57
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
shasum -a 256 -c "$scratch/inputs"
echo "Driver exit $rc"
shasum -a 256 "$report"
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
if {n: row["sha256"] for n, row in rows.items()} != pins or any(
        row.get("fixtures") or "source_sha256" in row for row in rows.values()):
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
