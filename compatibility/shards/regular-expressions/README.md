# Regular expressions and character classification on PHP 8.4.29

The [manifest](php-8.4.29.sha256) reserves 104 PCRE and 32 ctype tests at
php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
Each SHA-256 covers the complete PHPT, including its original line endings.
All 136 matched both the checkout and the [pinned inventory](../../census/README.md#verify-the-inventory).
These paths are disjoint from the [twelve registered selections](../../census/README.md#twelve-report-snapshot).

## Frozen SDK result

**All 136 paths passed all three comparisons.** Stock PHP 8.4.29 NTS
with PCRE2 10.44 met every expectation. For each path, `phpc run`, the
relocatable VM and the linked embedded executable matched the stock exit
status, stdout and stderr under the [driver's path rules](../../README.md#reading-results).
The driver exited 0 with no failures, skips, unsupported cases, timeouts,
pack rejections, link failures or expectation-only matches.

Stock exited 0 in 134 cases. Among them, 18 PCRE tests expect warnings
for malformed patterns, invalid modifiers or array conversion. Two ctype
tests expect deprecations for passing an integer (`bug34645.phpt`) or
null (`ctype_print_basic.phpt`). The two remaining tests reproduced
stock exit 255 and the corresponding fatal error during execution.

- `preg_replace_callback_array_fatal_error.phpt` supplies an invalid
  callable, causing an uncaught `TypeError`.
- `preg_replace_callback_fatal_error_leak.phpt` redeclares a function
  inside a nested replacement callback.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at `119220217ddfbcbe7d8a23659d188b66b1f76120`,
compiler `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` registry. The manifest, compiler and
archive hashes below matched before and after the run. The SDK fingerprint
matched the [frozen census build](../../census/README.md#reproduce-the-frozen-import).
The result measures agreement on this sample and build only. It cannot
establish native dispatch or memory safety. Census registration and Linux
verification remain separate work.

## Selection and review

I froze the following rule and manifest before running the driver. Start
with the tracked PHPTs directly under each directory in inventory order.
Remove registered paths first. Require `TEST`, `FILE` and either `EXPECT`
or `EXPECTF`. Allow only `EXTENSIONS`, `DESCRIPTION` and `CREDITS` in
addition. This excludes fixtures with setup code, environment or INI
requirements, including all eight `oom_*` tests. Then limit whole files
to 4,096 bytes to bound manual review.

| Directory | Tracked | Claimed | Other sections | Over 4 KiB | Reviewed | Deferred | Pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ext/ctype/tests/` | 49 | 1 | 3 | 13 | 32 | 0 | 32 |
| `ext/pcre/tests/` | 175 | 8 | 40 | 4 | 123 | 19 | 104 |
| Total | 224 | 9 | 43 | 17 | 155 | 19 | 136 |

Names below omit `.phpt`. [Upstream](../../upstream/php-8.4.29.sha256)
owns `ctype_digit_basic` and shares `preg_filter` and `preg_match_non_capture`
with [stdlib](../../stdlib/upstream.sha256). Stdlib also owns `match_flags3`,
`preg_match_all_error3`, `preg_quote_basic`, `preg_replace`,
`preg_replace_callback` and `preg_replace_callback_array_numeric_index_error`.
The other ten selections have no paths here.

I inspected each executable section and its dependencies in all 155
candidates. I deferred these PCRE cases before execution.

| Reason | Cases |
| --- | --- |
| Forks and waits for a child process | `bug78272` |
| Switches to the host's optional `en_US` locale | `bug73483` |
| Targets a GC threshold, a compiled pattern size limit or allocator accounting | `bug63055`, `bug74183`, `bug81243` |
| Exercises iterator or stream destruction during shutdown | `gh15205_1`, `gh15205_2` |
| Memory safety regressions involving callbacks, malformed patterns or Unicode replacement | `bug73392`, `bug75207`, `bug75457`, `bug79188` |
| Offset overflow, negative lengths or byte matching inside UTF-8 input | `gh16184`, `gh16189`, `gh21134`, `preg_inline_utf_backslash_c`, `bug70345`, `preg_match_negative_length_match`, `preg_match_all_negative_length_match` |
| Prints constants without performing a match or replacement | `pcre.constants` |

The selected programs use fixed inputs. The ctype sweeps select the
portable C locale and examine at most 256 byte values per loop. PCRE
cases cover captures, offsets, UTF-8 errors, filtering, splitting,
quoting and replacements. The generated patterns in `bug47662` and
`bug72688` use 129 and 300 iterations respectively. Nested callbacks
in `pcre_reentrancy` go three levels deep. In `preg_match_frameless_leak`,
`random_int(1, 1)` can only return one. URL-like strings are data.
No pin needs external files, cleanup, network access or child processes.

All pins use one `FILE` section. There are 113 `EXPECT`, 23 `EXPECTF`
and two `DESCRIPTION` sections. The 34 `EXTENSIONS` sections name
`ctype` in all 32 ctype tests, `pcre` in `pcre_reentrancy` and `filter`
in `bug77193`, which validates a literal string against a local pattern.

## Reproduce offline

Use the repository root on macOS with Python 3.9+, Git supporting
`--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set `PHP_SRC` to a
stable trusted php-src checkout, `PHPC` to the verified compiler executable,
`PHPC_EMBED_RUNTIME` to the matching [full SDK](../../../website/src/content/docs/guides/executable.md)
and `PRIVATE` to a private directory outside the repository. Use absolute
paths. Verify the compiler build record before setting its revision.
Review all sections again before changing any pin.

Run this in Bash from the revision containing these pins. It checks the
hashes, rejects overlapping paths and denies network access to the driver
and its children. The report stays private and the command refuses to
overwrite an existing report.

~~~bash
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/regular-expressions.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/regular-expressions/php-8.4.29.sha256
report="${PRIVATE:?}/regular-expressions.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
151afe6d8711897f74a29a2a7cd860ba6a3da829590065b6314186d1195bd5b6  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 \
  compatibility/shards/{zend-calls,standard-array,standard-strings,zend-objects}/php-8.4.29.sha256 \
  compatibility/shards/{date-values,language-classes,reflection-symbols}/php-8.4.29.sha256 \
  compatibility/shards/{spl-collections,standard-math,bcmath-values}/php-8.4.29.sha256 > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified manifest contains only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 136
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
shasum -a 256 -c "$scratch/inputs"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
echo "Driver exit $rc"
test "$rc" -le 1 || exit "$rc"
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

Inspect the counts even on exit 0, which permits skips and unsupported
cases. Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.
