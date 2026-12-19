# String functions on PHP 8.4.29

The [manifest](php-8.4.29.sha256) pins 153 distinct PHPTs directly under
`ext/standard/tests/strings/` at php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). Each SHA-256 covers the
whole file and matched both the [release inventory](../../census/README.md#verify-the-inventory)
and the checkout. None of the paths belongs to the
[twelve registered selections](../../census/README.md#twelve-report-snapshot).
Census registration and Linux verification await independent review.

## Frozen SDK result

**All 153 paths passed all three comparisons.** Stock PHP 8.4.29 NTS met
every expectation and exited 0 in all 153 cases. Under the
[driver's path rules](../../README.md#reading-results), `phpc run`,
relocatable VM and linked embedded execution each matched stock on exit
status, stdout and stderr. This includes exact comparison of the seven
cases whose upstream regular expressions allow different integer magnitudes.
The driver exited 0. No cases failed, timed out, skipped, were unsupported,
matched only the expectation or produced a pack rejection.

The passing cases include the following diagnostics. Names omit `.phpt`.

| Diagnostic | Cases |
| --- | --- |
| Invalid character ranges, odd hex length, array conversion or undefined variable warnings | `addcslashes_005`, `ltrim_error`, `rtrim_error`, `bug61660`, `bug71969`, `str_word_count1` |
| Deprecated `utf8_decode` | `bug43957` |
| Caught argument errors | `bug33605`, `bug54322`, `join_error`, `sscanf_error`, `str_decrement_underflow`, `str_getcsv_errors`, `str_word_count1` |
| Caught object conversion error with stack trace | `sprintf_rope_optimization_002` |

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at `119220217ddfbcbe7d8a23659d188b66b1f76120`,
compiler `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` registry. The compiler and archive hashes
below matched before and after the run. The SDK fingerprint matched the
[SPL collections run](../spl-collections/README.md). These results apply
to this sample and build only. They do not establish native dispatch or
coverage of every string function.

## Selection and review

I froze the rule and manifest before running any test. Start with the 751
direct children ending in `.phpt`. Match the first applicable row by
case-sensitive filename prefix. Remove paths claimed by the twelve selections,
then apply the inclusive byte limits to the complete files, including expected
output. The limits bound review of short regressions and allow longer input
matrices for search and comparison. Remove the named deferrals below and
keep the remaining paths in inventory order.

| Filename prefixes | Bytes | Matched | Claimed | Too large | Reviewed | Pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `bug`, `gh` | 550 | 154 | 0 | 38 | 116 | 75 |
| `strcspn`, `strspn`, `stripos`, `stristr`, `strpos`, `strrchr`, `strripos`, `strrpos`, `strstr`, `strpbrk`, `substr_count`, `strtok` | 2,600 | 86 | 53 | 23 | 10 | 9 |
| `levenshtein`, `similar_text`, `strcmp`, `strcasecmp`, `strnat`, `strncmp`, `strncasecmp`, `substr_compare`, `strcoll` | 2,500 | 32 | 13 | 4 | 15 | 13 |
| `printf`, `sprintf`, `sscanf`, `vprintf`, `vsprintf`, `number_format` | 1,050 | 111 | 0 | 70 | 41 | 28 |
| `add`, `chop`, `count_chars`, `join`, `ltrim`, `nl2br`, `quotemeta`, `rtrim`, `str_`, `strip`, `ucwords`, `wordwrap` | 1,050 | 105 | 8 | 59 | 38 | 28 |
| Total | | 488 | 74 | 194 | 220 | 153 |

Of the 263 paths outside the prefixes, 37 were already claimed. Across
the directory, [standard strings](../standard-strings/php-8.4.29.sha256)
owns 100, [stdlib](../../stdlib/upstream.sha256) owns eight and
[upstream](../../upstream/php-8.4.29.sha256) owns three.

I manually inspected the executable sections and dependencies of all 220
candidates, including skip conditions. These 67 deferrals happened before
measurement. Names omit `.phpt`.

| Reason | Deferred cases |
| --- | --- |
| Integer-width guards, including both versions of paired tests | `bug23894_32bit`, `bug23894_64bit`, `sprintf_basic7`, `sprintf_basic7_64bit`, `sprintf_basic8`, `sprintf_basic8_64bit`, `sprintf_variation4`, `sprintf_variation4_64bit`, `vprintf_basic7`, `vprintf_basic7_64bit`, `vsprintf_basic7`, `vsprintf_basic7_64bit` |
| Locale selection or collation | `bug39873`, `bug68636`, `printf_h_H`, `sprintf_f_3`, `strcoll` |
| Path handling, script reads, an external data file or a failed file open | `bug24098`, `bug63874`, `bug65947`, `bug68996`, `bug71806`, `stristr_variation2`, `str_replace_basic` |
| Time or memory limits, allocator checks or deliberate exhaustion | `bug20169`, `bug27276`, `str_ireplace_oom`, `str_pad_variation1`, `str_pad_variation5`, `wordwrap_memory_limit`, `wordwrap_memory_limit_002`, `wordwrap_memory_limit_003`, `wordwrap_memory_limit_004`, `wordwrap_memory_limit_32bit` |
| Binary packing and unpacking, including large counts and loop regressions | `bug35817`, `bug36148`, `bug38770`, `bug61038`, `bug61764`, `bug69522`, `bug70487`, `bug75075`, `bug78833`, `gh10940`, `gh18976` |
| Checksums and password hashing outside this selection | `bug36306`, `bug50052`, `bug51059`, `bug62443` |
| Memory safety regressions involving invalid access, sizing or extreme argument indices | `bug38322`, `bug54238`, `bug64879`, `bug67249`, `bug67252`, `bug70667`, `bug72823`, `gh15552` |
| Altered or malformed serialized objects and session state | `bug68710`, `bug72433`, `bug72663_2`, `bug72663_3` |
| Reentrant output handlers during destruction | `gh20906_2`, `gh20906_3` |
| Process globals or random output | `bug78840`, `str_shuffle` |
| Require zend_test or GMP outside this SDK | `strcmp_unterminated`, `sprintf_rope_optimization_004` |

Every pin has `TEST` and `FILE`. There are 127 `EXPECT`, 19 `EXPECTF`
and seven `EXPECTREGEX` sections. The seven regexes check the sign or
zero result of `strncmp` and `strncasecmp`. The only other sections are
three `CREDITS` and four `INI`. The latter set `precision=14` in
`addcslashes_002`, `similar_text_basic` and `str_repeat_variation1`,
and `error_reporting=0` in `bug22224`.

The programs use bounded, in-memory inputs. For example, `bug72146`
passes `PHP_INT_MAX` as a removal length on a five-byte string.
`bug47168` round-trips its own scalar float through serialization.
PHP-like tags in the stripping cases are literal strings.
`wordwrap_trailing_break` uses the SDK's JSON encoder. No pin needs
another file, setup or cleanup program, network access or subprocess.

## Reproduce offline

Use the repository root on macOS with Python 3.9+, Git supporting
`--no-lazy-fetch`, a C toolchain and `sandbox-exec`. Set `PHP_SRC` to a
stable trusted php-src checkout, `PHPC` to the verified compiler executable,
`PHPC_EMBED_RUNTIME` to the matching [full SDK](../../../website/src/content/docs/guides/executable.md)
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
scratch=$(mktemp -d /private/tmp/string-functions.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/string-functions/php-8.4.29.sha256
report="${PRIVATE:?}/string-functions.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
601887c530fe19c6836edb5989445a73fa12b50b090a490aa90e50871c131464  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' \
  compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 \
  compatibility/shards/{zend-calls,standard-array,standard-strings,zend-objects}/php-8.4.29.sha256 \
  compatibility/shards/{date-values,language-classes,reflection-symbols}/php-8.4.29.sha256 \
  compatibility/shards/{spl-collections,standard-math,bcmath-values}/php-8.4.29.sha256 \
  > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified manifest contains only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 153
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
shasum -a 256 -c "$scratch/inputs"
echo "Driver exit $rc"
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
        or report["local"] or report["files"] or report["allow_unlimited_memory"]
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
    if row["status"] != "PASS":
        print(name, row.get("stock_exit"), row["verdict"])
PY
~~~

Inspect the counts even on exit 0, which permits skips and unsupported
cases. Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.
