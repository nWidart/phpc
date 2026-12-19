# Additional date tests on PHP 8.4.29

**131 of 132 tests matched stock in all three modes.** Stock PHP met all
132 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each matched stock exit status, stdout and
stderr in 131 tests under the [driver's path rules](../../README.md#reading-results).

The driver exited 1 with one strict failure. No cases were skipped,
unsupported by the driver, timed out or counted as expectation-only matches.

| Stock exit | Selected | Strict passes | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: |
| 0 | 126 | 126 | 0 |
| 255 | 6 | 5 | 1 |

## Diagnostics

`ExtendDateTime` declares `__set_state()` without a parameter. Stock and
run printed `Fatal error: Method MyDateTime::__set_state() must take exactly
1 argument` and exited 255. Pack exited 255 without a bundle and matched
the stock diagnostic. The embedded link step reported the same output.
Neither target executed. The [verdict rules](../../verdicts.py) require a
VM-only failure for `EXPECTED_REJECTION`, so the case remains `FAIL`.

The five strict passes with exit 255 end with an uncaught error at run
time. `bug53437_var1`, `bug66721`, `bug68942` and `bug68942_2` unserialize
invalid `DatePeriod`, `DateTime` or `DateTimeZone` state. `bug75002`
iterates a `DatePeriod` subclass whose constructor skips the parent.

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `7339e8f4ae7ac97a55ac6b713748094d94d7f099`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS and time zone
database `2026.6`. Each whole-file SHA-256 matched the tagged blob,
inventory, checkout and report row. The manifest, checkout files, compiler
and SDK archive hashes held across the run. The raw report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. These comparisons
do not measure native dispatch or coverage of the whole date extension.

## Selection and manual review

The candidate pool is the `date-extra` scope from the
[candidate inventory](https://github.com/nWidart/phpc/pull/322) at
`53a1c404f2c85ef0f85f1941bf03a5c07fa963ed`. It lists 489 previously
unmeasured PHPTs under `ext/date/tests/` in php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). Its rows hash to
`94cfc7467802d2e161f8c2203be8237c58403662d01fbc0665711923b1641009`,
the value the inventory records for the scope. I fixed the rules and the
manifest before measurement, and kept every measured outcome.

Static tiers and flags only bounded the review. They are not safety
verdicts. Apply these steps in order, counting each path once.

| Step | Removed | Remaining |
| --- | ---: | ---: |
| Scope pool | | 489 |
| Tier `blocked` (driver, extension or section limits) | 20 | 469 |
| `INI` sets `date.timezone`, which the [embedded profile](../../phpt.py) rejects | 142 | 327 |
| Any static flag other than `section:INI` | 103 | 224 |
| Deferred after manual review | 92 | 132 |

The 103 flagged paths were not reviewed further. They load include files
(46), have `SKIPIF` only (25), set `memory_limit` (13), read the clock (11),
start processes (4), combine `SKIPIF` and `INI` (2), use randomness (1) or
touch the file system (1).

I read every section of the 224 remaining paths and deferred these. Names
omit `.phpt`.

- **82 read the current time.** These tests build or format a date
  from the clock, even when they print only a name, class or error. Examples are
  constructors without a date, `now`, zone-only strings, relative phrases
  without a fixed base, `createFromFormat` without `|` or `!`, and `date`,
  `gmdate`, `strftime`, `gmstrftime`, `idate`, `getdate`, `localtime`,
  `mktime` or `gmmktime` without a full timestamp:
  `007`, `008`, `015`, `DatePeriod_double_constructor_call`,
  `DatePeriod_wrong_recurrence_on_constructor`, `DateTimeImmutable_serialization`,
  `DateTimePeriod_inherited_serialization`, `DateTimeZone_getOffset_basic1`,
  `DateTime_construct_basic1`, `DateTime_modify_invalid_format`,
  `DateTime_serialization`, `bug-gh11310-1`, `bug33562`, `bug33578`,
  `bug35624`, `bug45529`, `bug46108`, `bug51866`, `bug52342`, `bug55397`,
  `bug60302-001`, `bug60302-002`, `bug68549-dst-transition-DateTime-setTimestamp`,
  `bug71635`, `bug72719`, `bug73858`, `bug75857`, `bug79580`, `bug80057`,
  `createFromFormat_offset_over_99_hours`, `date-lenient-create`,
  `date_create_basic`, `date_period_set_state2`, `date_period_unserialize2`,
  `date_period_unserialize3`, `getdate_basic`, `gh10218`, `gh9880`,
  `gmdate_basic`, `gmdate_variation3` through `7`, `gmdate_variation10`,
  `11` and `13`, `gmmktime_variation7`, `gmstrftime_basic`,
  `gmstrftime_variation3` through `9`, `gmstrftime_variation13`, `17`,
  `19` and `21`, `idate_basic`, `idate_variation4`,
  `instantiate_uninstantiable_classes`, `localtime_basic`, `mktime_basic1`,
  `oo_001`, `strftime_basic`, `strftime_variation3` through `9`,
  `strftime_variation13`, `17`, `19` and `21`, `strtotime_variation_scottish`,
  `sunfuncts_partial_hour_utc_offset`, `timezone_offset_get_basic1` and
  `timezone_offset_get_error`.
- **4 evaluate generated PHP.** The `_set_state` tests for `DatePeriod`,
  `DateTime`, `DateTimeImmutable` and `DateTimeZone` pass `var_export`
  output to `eval`.
- **6 set `error_reporting` to a constant expression** such as
  `E_ALL&~E_DEPRECATED`. The embedded profile accepts numeric values only:
  `date_sunrise_variation7`, `date_sunrise_variation8`,
  `date_sunset_variation7`, `date_sunset_variation8`, `mktime-1` and
  `sunfuncts`.

I kept tests where a clock-reading call fails on its input before it
produces a date, such as `strtotime("monkey")` in `bug33536` and the
invalid `idate` formats in `005`. Subclasses that override the constructor
without calling the parent (`bug-gh11310-2`, `bug48476`) never read the clock.

All 132 pins have `TEST`, `FILE` and one expectation (86 `EXPECT` and 46
`EXPECTF`). Twelve include `CREDITS`. `bug30096` and `bug55407` set numeric
`error_reporting` in `INI`. None needs setup, cleanup, external files,
subprocesses or network access. Inputs are literal dates, timestamps,
intervals, ISO 8601 periods and serialized strings. The cases cover
serialization and `__unserialize` of every date class, `DatePeriod`
iteration and recurrences, daylight saving transitions in `add`, `sub` and
`diff`, lenient and strict format parsing, fixed-timestamp `getdate` and
`localtime`, sun functions with invalid coordinates, and time zone
abbreviations, offsets and transitions. Zone lists and historical offsets
depend on the SDK's time zone database.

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
scratch=$(mktemp -d /private/tmp/date-extra.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/date-extra/php-8.4.29.sha256
report="${PRIVATE:?}/date-extra.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
ae2041d651337219196d211d1830b6e44f63b8a7b1032e9bb914b211725f6436  $manifest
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
test "$#" -eq 132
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
if any(row.get("fixtures") for row in rows.values()):
    sys.exit("Unexpected external fixture")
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
