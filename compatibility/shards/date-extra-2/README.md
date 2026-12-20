# PHP 8.4.29 date extra cases, second batch

**All 44 tests matched stock in all three modes.** Stock PHP met all 44
expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each matched stock exit status, stdout and
stderr in all 44 tests under the
[driver's path rules](../../README.md#reading-results).

The driver exited 0. No cases failed, were skipped, were unsupported by
the driver or timed out. There were no pack diagnostics, expected
rejections or expectation-only matches.

| Stock exit | Selected | Strict passes |
| --- | ---: | ---: |
| 0 | 43 | 43 |
| 255 | 1 | 1 |

## Diagnostics

`ext/date/tests/bug55397.phpt` exited 255 in all four executions. It
unserializes `O:8:"DateTime":0:{}` and raises the expected uncaught
`Error: Invalid serialization data for DateTime object` before its
comparison with the current time runs.

## Frozen SDK result

The offline run on 2026-12-20 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at `41416a6f021f4db48f15bd38798bd14f8fda02b1`,
compiler revision `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS and time zone
database `2026.6`. It ran once, at nice 15 with one job and a 30-second
timeout, from 03:39 to 03:41 UTC on a shared host with a load average
near 4. No automatic extensions were enabled and the sandbox denied
network access.
Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The commands below include the input and SDK metadata
hashes. The raw report stays private.

This is local macOS evidence only. Since #470 the batch is
[registered](../../census/README.md#registered-second-batches). Its strict
credit awaits a certified Linux census. These comparisons
do not measure native dispatch or coverage of the whole date extension.

## Selection and manual review

The pool is the 357 `date-extra` candidates that remained after the
[first batch](../date-extra/README.md). Its expanded `--list` output has
SHA-256 `0b2558aa6a17530aed9ed21b12901f6ae80cbe9ac226b9353a894392b999d99b`,
which matches the
[frozen candidate summary](../../census/candidates/php-8.4.29.candidates)
registered by #392. I regenerated the list at `41416a6` and it matched
byte for byte. The pool has 90 ready, 257 review and 10 blocked paths.
None of its paths appears in another manifest.

I fixed the rules and the [manifest](php-8.4.29.sha256) before
measurement, and kept every measured outcome. Static tiers and flags only
bounded the review. They are not safety verdicts. Apply these steps in
order, counting each path once.

| Step | Removed | Remaining |
| --- | ---: | ---: |
| Scope pool | | 357 |
| Tier `blocked` (driver, extension or section limits) | 10 | 347 |
| `INI` sets `date.timezone`, which the [embedded profile](../../phpt.py) rejects | 140 | 207 |
| Any static flag other than `section:INI` or `section:SKIPIF` alone | 78 | 129 |
| Deferred after manual review | 85 | 44 |

As in the first batch, the 78 flagged paths were not reviewed further.
They load include files (46), set `memory_limit` for large inputs (13),
read the clock (11), start processes (9), use randomness (1) or touch
the file system (1). Some carry more than one flag. Unlike the first
batch, the 33 paths whose only extra flag is `SKIPIF` were read in full.

The 96 unflagged paths are the first batch's 92 manual deferrals and four
`strftime` and `gmstrftime` variations. I read every section of these and
of the 33 `SKIPIF` paths, then applied a narrower clock rule: defer only
when the printed result can depend on the current time. A test that reads
the clock but then replaces the value, prints only a class, zone name,
weekday or error, or fails before using the value, was kept. I deferred
these. Names omit `.phpt`.

- **67 print a result derived from the current time.** These dump or
  format `now`, call `date`, `gmdate`, `strftime`, `gmstrftime`, `idate`,
  `getdate`, `localtime`, `mktime` or `gmmktime` without a full timestamp,
  or print an offset that changes with daylight saving time:
  `007`, `008`, `DateTimeZone_getOffset_basic1`, `DateTime_construct_basic1`,
  `bug33578`, `bug46108`, `bug51866`, `bug80057`, `date_create_basic`,
  `getdate_basic`, `gh10218`, `gmdate_basic`, `gmdate_variation3` through
  `7`, `10`, `11` and `13`, `gmmktime_variation7`, `gmstrftime_basic`,
  `gmstrftime_variation3` through `21` (19), `idate_basic`,
  `idate_variation4`, `localtime_basic`, `mktime_basic1`, `oo_001`,
  `strftime_basic`, `strftime_variation3` through `21` (19) and
  `timezone_offset_get_basic1`. `bug80057` compares two separate clock
  reads to the minute and could fail at a minute boundary. Several
  `strftime` variations also set the `en_US` locale.
- **6 set `error_reporting` to a constant expression** such as
  `E_ALL&~E_DEPRECATED`, which the embedded profile rejects:
  `date_sunrise_variation7`, `date_sunrise_variation8`,
  `date_sunset_variation7`, `date_sunset_variation8`, `mktime-1` and
  `sunfuncts`.
- **4 evaluate generated PHP.** The `_set_state` tests for `DatePeriod`,
  `DateTime`, `DateTimeImmutable` and `DateTimeZone` pass `var_export`
  output to `eval`.
- **7 skip on this 64-bit macOS host.** `009_win32` runs only on Windows.
  `bug41523`, `bug53437_var3`, `gmdate_variation12`, `mktime-3`,
  `strtotime-mysql` and `strtotime3` run only on 32-bit builds. Their
  64-bit counterparts are selected where they exist.
- **1 exhausts memory on purpose.** `timezone_transitions_get_extreme_period`
  requests every transition up to `PHP_INT_MAX`.

Thirty-one selected tests read the clock without printing a result that
depends on it:

- The value is replaced before output by `setTimestamp`, `setTime`,
  `setISODate` or `__unserialize`: `DateTimeImmutable_serialization`,
  `DateTime_serialization`, `bug52342`,
  `bug68549-dst-transition-DateTime-setTimestamp`, `gh9880` and
  `sunfuncts_partial_hour_utc_offset`.
- Only a class, property, zone name, weekday or time of day is printed:
  `015`, `DatePeriod_double_constructor_call`,
  `DateTimePeriod_inherited_serialization`, `bug-gh11310-1`, `bug35624`,
  `bug45529`, `bug60302-001`, `bug60302-002`, `bug71635`, `bug72719`,
  `bug75857`, `createFromFormat_offset_over_99_hours` and
  `strtotime_variation_scottish`. The weekday cases run in UTC.
  `bug73858` prints the day count of January, which does not depend on
  the current year.
- The call fails before the value is used, or only the error is printed:
  `DatePeriod_wrong_recurrence_on_constructor`,
  `DateTime_modify_invalid_format`, `bug33562` (empty format), `bug55397`,
  `bug79580`, `date_period_set_state2`, `date_period_unserialize2`,
  `date_period_unserialize3`, `instantiate_uninstantiable_classes` and
  `timezone_offset_get_error`.
- `date-lenient-create` resets each parsed date with `setTime(0, 0)` or
  prints the parse error.

The other 13 come from the `SKIPIF` group. Twelve check for a 64-bit
build: `big_year`, `bug41523-64bit`, `bug53437_var5`, `bug53437_var6`,
`bug69806`, `bug77243-001`, `bug77243-002`, `gmdate_variation12_64bits`,
`mktime-3-64bit`, `strtotime-mysql-64bit`, `strtotime3-64bit` and
`timezone_transitions_get_near_max`. `009` skips on Windows and formats a
fixed timestamp in the default C locale. All 13 ran on this host.

All 44 pins have `TEST`, `FILE` and one expectation (31 `EXPECT` and 13
`EXPECTF`). Two include `CREDITS`. `mktime-3-64bit` sets numeric
`error_reporting=2047` in `INI`, which the embedded profile accepts.
`gh9880` and `bug69806` change `date.timezone` with `ini_set()` at run
time. None needs setup, cleanup, include files, external files,
subprocesses or network access. The cases cover serialization and
invalid unserialization of date classes, `DatePeriod` construction
errors, abstract subclasses, lenient format parsing, far-future and
negative timestamps, ISO week numbering around year zero, daylight saving
transitions in `setTimestamp`, time zone transitions near `PHP_INT_MAX`
and sun functions with partial-hour offsets. Zone names, links and
historical offsets depend on the SDK's time zone database.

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
scratch=$(mktemp -d /private/tmp/date-extra-2.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/date-extra-2/php-8.4.29.sha256
report="${PRIVATE:?}/date-extra-2.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
740d447235520590d83b91ffe1480111ecc99e249ef09da4d12a85b63224aada  $manifest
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
test "$#" -eq 44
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
