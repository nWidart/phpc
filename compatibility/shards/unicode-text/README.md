# Multibyte text on PHP 8.4.29

The [manifest](php-8.4.29.sha256) pins 124 mbstring and 22 iconv tests from
php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
Each SHA-256 covers the entire PHPT and matched both the tagged
[release inventory](../../census/README.md#verify-the-inventory) and the
working file. These paths are separate from the
[twelve registered selections](../../census/README.md#twelve-report-snapshot).
Registration and Linux verification await independent review.

## Frozen SDK result

**All 146 tests matched stock in all three modes.** Stock PHP 8.4.29 NTS
met every expectation and exited 0 each time. For all 124 mbstring and
22 iconv cases, `phpc run`, relocatable VM execution and the linked
embedded program matched stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results). The driver exited 0.
There were no failures, skips, unsupported cases, timeouts, pack rejections
or expectation-only matches.

The sample covers encoding detection and conversion, malformed sequences,
MIME headers, character widths, case mapping, string search and slicing.
The following counts refer to tests with the diagnostic in their expected
output. A test can emit more than one message.

| Diagnostic | Tests | Examples |
| --- | ---: | --- |
| Notice | 3 | Illegal input in iconv MIME decoding and encoding |
| Warning | 11 | Unknown encodings, invalid MIME line lengths, circular references and unsupported objects |
| Deprecation | 5 | HTML entities, internal encoding configuration, omitted input and negative trim width |

The programs check caught `ValueError` messages in 35 tests, including
invalid encoding names, empty encoding lists, offsets and entity maps.
Two of these tests also expect warnings.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, libiconv 1.11,
the driver at `119220217ddfbcbe7d8a23659d188b66b1f76120` and compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. The full
`phpc-8.4.29-darwin-aarch64-v2` SDK fingerprint, including stock PHP,
matched the [frozen census build](../../census/README.md#reproduce-the-frozen-import).
The compiler, SDK archive and manifest hashes below matched before and
after execution. This measures agreement on this build only. It cannot
establish native dispatch or portability across iconv implementations.

## Selection and review

I froze the selection before execution. Start with all PHPTs directly in
`ext/mbstring/tests/` and `ext/iconv/tests/` in inventory order. Preserve
case. The only existing claim was
[`ext/mbstring/tests/casefolding.phpt`](../../upstream/php-8.4.29.sha256).

| Remaining after each step | mbstring | iconv | Total |
| --- | ---: | ---: | ---: |
| Release inventory in scope | 454 | 83 | 537 |
| Remove existing claims | 453 | 83 | 536 |
| Restrict section names | 222 | 39 | 261 |
| Keep files of at most 1,600 bytes | 146 | 37 | 183 |
| Apply the exclusions below before manual review | 126 | 34 | 160 |
| Remove 14 cases after manual review | 124 | 22 | 146 |

Use the [driver's](../../phpt.py) `HEADER` pattern and allow only `TEST`,
`EXTENSIONS`, `CREDITS`, `FILE`, `EXPECT` and `EXPECTF`. This avoids conditional
execution, separate setup or cleanup, and configuration or request sections
outside this sample. The file size limit bounds manual review. Names below
omit `.phpt`.

Exclude the following before review.

- Leave request handling, output handlers and mail for separate testing.
  Exclude names beginning with `mb_get_info`, `mb_http`, `mb_output`,
  `mb_parse` or `mb_send_mail`.
- Exclude `bug78069` (external data), `ucs2_encoding` and `ucs4_encoding`
  (shared conversion helper), and `gh17047` (stream filter teardown).
- Defer extreme size and stack tests `gh17399`, `bug76532`, `gh20836`
  and `gh21223`, and shutdown regressions `gh19397` and
  `mb_list_encodings_gc_uaf`.

I read each of the 160 remaining `FILE` programs and checked its dependencies.
These were the only executable sections. I deferred the following cases
without running them.

| Count | Names | Reason |
| ---: | --- | --- |
| 8 | All iconv names containing `-charset-length-cve-` | These length checks build multi-megabyte strings. Keep allocation stress separate. |
| 4 | `bug52211`, `bug52941`, `bug79200`, `iconv_strlen` | The first branches on `ICONV_IMPL`. The others exercise provider-specific support for Korean charset aliases, Windows-1258 or EUC-JP. |
| 2 | `mb_internal_encoding`, `mb_strwidth` | Both include `common.inc`. I checked its array, class and object initialization. The PHPT pins do not cover the helper. |

All pins declare only their own extension. There are 123 literal
expectations, 23 `EXPECTF` patterns and one `CREDITS` section (`bug46806`).
The tests use fixed strings, byte sequences and bounded collections.
`bug66964` and `mb_check_encoding_array` exercise circular reference checks.
`bug54494` sets a content type in the CLI process. MIME headers and
`parse_str` inputs are local strings. Changes to encoding settings are
process-local. No selected program needs external files, network access,
subprocesses or cleanup.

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
scratch=$(mktemp -d /private/tmp/unicode-text.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/unicode-text/php-8.4.29.sha256
report="${PRIVATE:?}/unicode-text.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
a6e6f854e347c4b7c3a2d81401781aa1c8fd337bf7f39e4e2bfa4227c7d9f95f  $manifest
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
  compatibility/shards/{spl-collections,standard-math,bcmath-values}/php-8.4.29.sha256 \
  > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified manifest contains only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 146
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
shasum -a 256 -c "$scratch/inputs"
echo "Driver exit $rc"
test -s "$report"
python3 -B - "$scratch/pins" "$report" <<'PY'
import hashlib, json, os, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "compatibility/census")
from evidence import classify, decode, validate

report = decode(Path(sys.argv[2]).read_bytes())
rows = validate(report)
sdk = hashlib.sha256(json.dumps(report["sdk"], sort_keys=True).encode()).hexdigest()
if (sdk != "5eb6cd4cfd54db15dbe75c821d73e4ae474084f8afac5ad6efe3643d0341855b"
        or report["compiler_revision"] != os.environ["PHPC_COMPILER_REVISION"]
        or report["phpc_sha256"] != "437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437"
        or report["baseline"] != "sdk" or report["auto_extensions"]
        or report["local"] or report["files"] or report["allow_unlimited_memory"]
        or set(report["modes"]) != {"run", "vm", "embedded"}
        or report["jobs"] != 1 or report["timeout"] != 30):
    sys.exit("Different compiler, SDK or run settings")
pins = {n: h for h, n in (s.split("  ") for s in Path(sys.argv[1]).read_text().splitlines())}
if {n: row["sha256"] for n, row in rows.items()} != pins:
    sys.exit("Report does not cover the manifest")
for key in ("summary", "modes", "verdicts", "pack_diagnostics"):
    print(key, report[key])
print("Outcomes", Counter(classify(row) for row in rows.values()))
print("Stock exits", Counter(row.get("stock_exit") for row in rows.values()))
for name, row in rows.items():
    if row["status"] != "PASS":
        print(name, row.get("stock_exit"), row["verdict"])
PY
~~~

Inspect the counts even on exit 0, which permits skips and unsupported
cases. Exit 1 indicates failures or no passes. Exit 2 indicates a selection,
argument or preflight error.
