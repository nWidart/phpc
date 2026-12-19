# Fixed dates, intervals and time zones on PHP 8.4.29

The [manifest](php-8.4.29.sha256) reserves 86 distinct PHPTs from php-src
tag `php-8.4.29` at `7d70f887545452179c543abf44c97d643498f62d`. Each
SHA-256 covers the complete file. All pins matched the tag through the
[release inventory](../../census/README.md#verify-the-inventory) and the
working files.
See the [twelve-report census](../../census/README.md#twelve-report-snapshot).

## Frozen SDK result

**All 86 tests passed all three comparisons.** Stock PHP 8.4.29 NTS met
every expectation and exited 0 in each case. `phpc run`, the relocatable
VM and the linked embedded executable each matched stock exit status,
stdout and stderr under the [driver's path rules](../../README.md#reading-results).
The driver exited 0 with no failures, skips, unsupported cases, timeouts,
pack rejections or expectation-only matches.

Five tests expect warnings, four expect deprecations and one expects a
notice. These counts overlap. For example, passing null to
`date_interval_create_from_date_string` produces both a deprecation and
a warning before returning false. The invalid time zone in
`date_default_timezone_set_error` produces a notice and returns false.
The results cover these inputs on this build only. They do not establish
native execution or coverage of the entire date extension.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at `99cd88808837bdf7e50a04a54257eb5d8bdcd5ac`
and compiler `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. All modes used
the full `phpc-8.4.29-darwin-aarch64-v2` SDK with time zone database
`2026.6`. The compiler, SDK archive and manifest matched the hashes below
before and after the run. The report's SDK fingerprint matched the
[standard strings run](../standard-strings/README.md).

## Selection and review

The rule and manifest were fixed before measurement. Start with the 708
PHPTs directly under `ext/date/tests/`. Match the case-sensitive filename
prefixes below. Remove paths in the six earlier selections at
`99cd88808837bdf7e50a04a54257eb5d8bdcd5ac`, then files larger than
1,536 bytes including expected output. This bounds the manual review.
Sort the remaining paths lexicographically and apply the exclusions below.

| Prefix | Candidates | Claimed | Over size limit | Reviewed | Deferred after review | Pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `Date` | 152 | 5 | 63 | 84 | 35 | 49 |
| `date_` | 69 | 3 | 14 | 52 | 20 | 32 |
| `timezone_` | 14 | 0 | 2 | 12 | 7 | 5 |
| Total | 235 | 8 | 79 | 148 | 62 | 86 |

Names below omit `.phpt`. [Upstream](../../upstream/php-8.4.29.sha256)
owns `date_period_include_end`. [Stdlib](../../stdlib/upstream.sha256)
owns `DateInterval_days_prop1`, `DateTimeImmutable_modify_invalid_format`,
`DateTimeZone_construct_error`, `DateTime_construct-dst-overlap`,
`DateTime_setISODate_basic1`, `date_period_exclude_start_and_include_end`
and `date_time_immutable001`. Its `date-set-timestamp` falls outside the
prefixes. [Zend calls](../zend-calls/php-8.4.29.sha256),
[standard arrays](../standard-array/php-8.4.29.sha256),
[standard strings](../standard-strings/php-8.4.29.sha256) and
[Zend objects](../zend-objects/php-8.4.29.sha256) have no date claims.

I reviewed every section of the 148 candidates and their included files
before execution. Apply these exclusions in order, counting each path once.

- **6 with `SKIPIF`.** Three `date_default_timezone_*` tests change `TZ`
  and skip Windows. `date_diff` checks the slow-test setting before
  172,800 comparisons. `timezone_transitions_get_extreme_period` targets
  memory exhaustion. It and `timezone_transitions_get_near_max` require
  64-bit integers.
- **2 with `EXPECTREGEX`.** Both `timezone_version_get*` tests check the
  database version string. This review uses literal or formatted expectations.
- **27 with `INI`.** All set `date.timezone`, which the [driver's embedded
  profile](../../phpt.py) rejects. The two `date_timestamp_set*` tests
  also contain a function call in the settings section.
- **11 with `require`.** The remaining `DateTime_add-*`, `DateTime_days-*`,
  `DateTime_diff-*` and `DateTime_sub-*` tests load `examine_diff.inc`
  and a `DateTime_data-*.inc` file. The PHPT hash covers neither dependency.
- **4 with `eval`.** The `_set_state` tests for `DatePeriod`, `DateTime`,
  `DateTimeImmutable` and `DateTimeZone` execute generated PHP. Direct
  state restoration with fixed data remains in scope.
- **12 with current-time inputs.** Exclude these even if only an error or
  property is printed. They use omitted dates, empty strings, zone-only
  dates, `yesterday` or `time()`. The names are
  `DatePeriod_double_constructor_call`, `DatePeriod_wrong_recurrence_on_constructor`,
  `DateTimePeriod_inherited_serialization`, `DateTimeZone_getOffset_basic1`,
  `DateTime_construct_basic1`, `DateTime_modify_invalid_format`,
  `date_create_basic`, `date_period_set_state2`, `date_period_unserialize2`,
  `date_sunrise_and_sunset_basic`, `date_sunrise_and_sunset_error` and
  `timezone_offset_get_basic1`.

All 86 pins have `TEST` and `FILE`, 61 use `EXPECT` and 25 use `EXPECTF`.
Eight include `CREDITS` and one includes `DESCRIPTION`. None needs setup,
cleanup, external files, subprocesses or network access. Serialized data
comes from literals or objects built in the test. Relative expressions
describe intervals or modify fixed dates. For example, `date_modify-1`
crosses the skipped day in Kwajalein in 1993 and both Amsterdam clock
changes in 2005. Zone lists and historical offsets depend on the SDK's
time zone database.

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
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/date-values.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/date-values/php-8.4.29.sha256
report="${PRIVATE:?}/date-values.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
fde106e844e1c3433e414740efa526452d688f9d55917179cb5fb9b1626eda35  $manifest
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
test "$#" -eq 86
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
if any(row.get("fixtures") for row in rows.values()):
    sys.exit("Unexpected external fixture")
if {n: row["sha256"] for n, row in rows.items()} != pins:
    sys.exit("Report does not cover the manifest")
for key in ("summary", "modes", "verdicts", "pack_diagnostics"):
    print(key, report[key])
for name, row in rows.items():
    if row["status"] != "PASS" or row.get("stock_exit"):
        print(name, row.get("stock_exit"), row["verdict"])
sys.exit(0 if report["summary"]["PASS"] == len(pins) else 1)
PY
~~~

The driver can exit 0 with skips or unsupported cases. The final check
requires a strict pass on every pin. Driver exit 1 indicates failures or
no passes. Exit 2 indicates a selection, argument or preflight error.
