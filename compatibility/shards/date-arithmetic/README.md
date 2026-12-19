# PHP 8.4.29 date arithmetic

**All 124 selected tests passed strict comparison in all three modes.**
Stock PHP 8.4.29 NTS met every expectation. For each case, `phpc run`,
relocatable VM and linked embedded execution matched stock exit status,
stdout and stderr under the [driver's path rules](../../README.md#reading-results).
The offline driver exited 0 with no failures, skips, unsupported cases,
timeouts, pack rejections or expectation-only matches.

Stock exited 0 in 123 cases. In `014.phpt`, reversing the arguments to
`timezone_offset_get` raises an uncaught TypeError and exits 255 in stock
and all three modes. The comparisons also preserve warnings for comparing
intervals (`bug70810`) and reading an undefined property (`bug74852`), and
the string constructor deprecation in `bug44562`.

## Frozen SDK result

On 2026-12-19 the [driver](../../phpt.py) at
`99c3317fda68fa2eea4f5b5f2e7c0a5eda661971` used the full
`phpc-8.4.29-darwin-aarch64-v2` SDK for stock and all three modes on
macOS 27.2.1 arm64. Compiler revision was
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. The SDK fingerprint matched
the [array functions run](../array-functions/README.md).

Every whole-file SHA-256 matched the tagged blob, the
[release inventory](../../census/README.md#verify-the-inventory),
the checkout and the validated report row. The compiler, SDK archive,
manifest and checkout files matched before and after the run. The commands
below include the input hashes and SDK metadata fingerprint.

This is local evidence only. Registration and Linux validation remain
separate. These cases do not establish native dispatch or change the
published census. The 20% target requires 4,344 distinct strict matches
among 21,720 paths.

## Selection and manual review

The [manifest](php-8.4.29.sha256) was frozen before execution. Start with
708 PHPTs under `ext/date/tests/` at php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). Remove 95 distinct paths
from the [26 registered selections](../../census/README.md#twenty-six-report-snapshot)
at `99c3317fda68fa2eea4f5b5f2e7c0a5eda661971`. Upstream accounts for
one, stdlib for eight and date-values for 86. No other shard claim found
in the linked worktrees intersected the pins.

I inspected 160 distinct cases in two passes. Eight cases from the initial
screen were excluded by the tighter filters below. Those eight count
against the review limit and appear in the first two rows of the table.
For the remaining review, require TEST, FILE and EXPECT or EXPECTF, with
only optional CREDITS. Apply these Python byte patterns case-insensitively
to the FILE body, excluding the LF after its header and the LF immediately
before the expectation header. Require both positive patterns and reject
either negative pattern. Comments and strings count.

```text
+ date_default_timezone_set|DateTimeZone|\bUTC\b|\bGMT\b|@-?\d+|\bgm(?:date|mktime)\(|DateInterval
+ \d{4}|DateInterval
- \b(?:now|today|yesterday|tomorrow|require|include|time|microtime|sleep|rand|oom|ini_set|setlocale|unserialize)\b
- new DateTime(?:Immutable)?\s*\(\s*\)|eval\(|__unserialize|localtime\(\)|getdate\(\)|PHP_INT_MIN|new .?DateTime\(\)
```

Of 170 matches, take the 152 shortest bodies (at most 958 bytes) and
leave 18 longer ones unreviewed. Remove the 28 further deferrals below.
Keep all 124 remaining paths in inventory order. Names omit `.phpt`.
Deferrals are outside the measured denominator.

| Reason | Cases |
| --- | --- |
| Initial screen, implicit clock | `007`, `008`, `DatePeriod_double_constructor_call` |
| Initial screen, evaluated exports, malformed state or integer limit | `DateTime_set_state`, `DateTimeImmutable_set_state`, `DatePeriod_set_state`, `bug-gh16037`, `gh18422` |
| Uses the ambient zone for a date or period | `bug64653`, `bug81106`, `bug80998`, `multiple_calls_date_period_iterator_current`, `bug78055`, `gh14709` |
| Incomplete date or time, or missing zone on a format call | `bug33578`, `bug45529`, `bug51866`, `bug79580` |
| Changes the process TZ variable | `default-timezone-1`, `default-timezone-2` |
| Extreme negative year | `bug49585` |
| Includes calls without a timestamp | `005`, `idate_variation4`, `gmdate_basic`, `gmdate_variation3`, `gmdate_variation4`, `gmdate_variation5`, `gmdate_variation6`, `gmdate_variation11`, `gmdate_variation13`, `gmstrftime_basic`, `gmstrftime_variation3`, `gmstrftime_variation4`, `strftime_basic`, `strftime_variation3`, `strftime_variation4` |

I read every executable section and checked dependencies before pinning.
Each selected program has one FILE section. There are 110 EXPECT, 14 EXPECTF
and three CREDITS sections. No setup, cleanup, external fixtures, file I/O,
subprocesses or network access are required. The programs use SDK facilities
including date and reflection. Zone enumeration in `bug46111`, `bug51819`
and `bug52480` uses the SDK's own time zone database. These results may
change with another database.

Relative changes use a fixed base, including offsets around leap day in
`strtotime-relative` and monthly iteration in `date_period`. The latter
advances to the next month with explicit end dates. Other cases cover
the spring gap in Chicago, the repeated hour in Boise, fractional seconds
before the Unix epoch and differences between named zones and fixed offsets.
Standalone interval and parser tests inspect values or errors without
applying them to the current date.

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
scratch=$(mktemp -d /private/tmp/date-arithmetic.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/date-arithmetic/php-8.4.29.sha256
report="${PRIVATE:?}/date-arithmetic.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
a6355db49e0fbe3350d9a3e5cd4d8f7c626730cdfaf2dbf494fca8ec194b91ac  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
for file in compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 compatibility/shards/*/php-8.4.29.sha256; do
  if [ "$file" != "$manifest" ]; then awk '{print $2}' "$file"; fi
done > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 124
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
