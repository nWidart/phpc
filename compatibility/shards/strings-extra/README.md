# PHP 8.4.29 additional string tests

**141 of 143 tests matched stock in all three modes after the EXPECTF fix
for [issue 339](https://github.com/nWidart/phpc/issues/339).** The first
run matched 137 and left five cases unsupported because the driver rejected
literal percent text in their EXPECTF sections. PHP 8.4.29 `run-tests.php`
treats that text literally, and so does the driver now. Four of the five
pass. `utf8` now fails at VM pack and embedded link time with a compiler
error. No pin changed.

| Outcome | First run | After issue 339 |
| --- | ---: | ---: |
| Strict pass in run, VM and embedded | 137 | 141 |
| Strict failure, `EXPECTATION_MATCH` | 1 | 1 |
| Strict failure, `FAIL` | 0 | 1 |
| `UNSUPPORTED` by the driver | 5 | 0 |
| Total selected | 143 | 143 |

Only six cases changed or failed. The other 137 passed in both runs with
the same pinned SHA-256. Names omit `.phpt`.

| Case | First run | After issue 339 |
| --- | --- | --- |
| `convert_uuencode_basic` | `UNSUPPORTED` | `PASS` |
| `gh15552` | `UNSUPPORTED` | `PASS`, stock exit 255 |
| `parse_str_basic4` | `UNSUPPORTED` | `PASS` |
| `sprintf_variation52` | `UNSUPPORTED` | `PASS` |
| `utf8` | `UNSUPPORTED` | `FAIL` |
| `sprintf_rope_optimization_001` | `FAIL`, `EXPECTATION_MATCH` | `FAIL`, `EXPECTATION_MATCH` |

The first run is kept below as historical evidence. Both runs stay in the
denominator. Neither changes the published census.

## First run (historical)

Stock PHP met 138 expectations and exited 0 each time. `phpc run` matched
all 138. The relocatable VM and linked embedded program each matched 137
under the [driver's path rules](../../README.md#reading-results). The driver
could not support five cases and ran no comparison for them. It exited 1
with one strict failure. No cases were skipped, timed out or rejected at
pack time. `pack_diagnostics` recorded no MATCH or DIFFER.

## Diagnostics

`sprintf_rope_optimization_001` passed in `phpc run`. VM and embedded
printed `var_dump(sprintf("%s-%s-%s", __FILE__, __LINE__, 1))` with a
different string length. Stock printed `string(120)` for the full work
directory path. VM and embedded printed `string(48)`, the length under the
`/__phpc__` root. The driver translates that root back to the work directory
but leaves the length unchanged. Both modes still satisfied the EXPECTF
pattern, so the verdict is `EXPECTATION_MATCH`. The case remains a strict
failure. It resembles the relocated closure dumps tracked in
[issue 308](https://github.com/nWidart/phpc/issues/308).

In the first run the driver reported `unknown EXPECTF placeholder` for
five cases. Each expectation contains literal percent text that the driver
then rejected. No stock or candidate process ran, so that run provides no
evidence either way for them. Names omit `.phpt`.

| Case | Literal text in EXPECTF |
| --- | --- |
| `convert_uuencode_basic` | uuencoded output such as `%C`, `%I` and `%-` |
| `gh15552` | `%n$` in an uncaught ValueError message |
| `parse_str_basic4` | `% n` in a heading and `%b` in a parsed value |
| `sprintf_variation52` | `%%%.2f`, `%X` and `%"` in echoed format strings |
| `utf8` | URL-encoded bytes such as `%C3` and `%E6` |

PHP 8.4.29 matches these sequences as literal text, except that `%A` in
`%C3%A6` still expands to `.*`, as upstream does.

## Rerun after issue 339

The driver from
[issue 339](https://github.com/nWidart/phpc/issues/339) reran all 143 pins
on 2026-12-19 between 20:21 and 21:00 CET, including queue time, on the
same macOS 27.2.1 arm64 host. The checkout was
`6369036538416735a429437da23de713b051fd35`. The compiler, `libphpc.a`,
SDK fingerprint and flags match the first run, and the manifest still
has SHA-256 `b6b40b3634f1d6b210ff900c2b9f7341914405cd25de0823067749ce828bf6a2`.
Each pin matched the tagged php-src checkout before and after the run.
The host ran other agents and PHPT shards in two shared slots and was
heavily loaded. The 30-second timeout was never reached.

Stock exited 0 for 142 cases and 255 for `gh15552`, whose expectation is
an uncaught `ValueError`. `phpc run` matched all 143. VM and embedded each
matched 141. `pack_diagnostics` recorded no MATCH or DIFFER. The driver
exited 1.

`utf8` passed under stock and `phpc run`. VM pack and embedded link both
exited 1 before execution with `phpc: invalid utf-8 sequence of 1 bytes
from index 38`. Byte 38 of `FILE` is a raw Latin-1 `0xE6` in a string
literal, so this is a compiler limitation and not an expectation mismatch. The case
stays selected as a strict failure.

`sprintf_rope_optimization_001` failed as in the first run. Only the
stock path length differs, because the run used a different temporary
directory.

## Frozen SDK result (first run)

The offline run on 2026-12-19 ran from 19:07:25 to 19:13:52 UTC on macOS
27.2.1 arm64. The checkout was `7339e8f4ae7ac97a55ac6b713748094d94d7f099`.
The [driver](../../phpt.py) last changed in
`0c62e67bd6a7c419470f1b09fca24ec49dcf5d0f`. Compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` ran with the full
`phpc-8.4.29-darwin-aarch64-v2` SDK and PHP 8.4.29 NTS. The host also ran
other agents. The 1-minute load average was about 28 at the start. The
30-second timeout was never reached.

Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The report's SDK fingerprint matched the
[Zend names run](../zend-names/README.md). The raw report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. These comparisons do
not measure native dispatch.

## Selection and manual review

I used the [release inventory](../../census/README.md#verify-the-inventory)
for php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
`ext/standard/tests/strings/` holds 751 PHPTs, all direct children.
The 41 registered selections (upstream, stdlib and the 39 shard manifests)
claim 412 of them. That leaves 339 candidates.

The pool takes candidates whose sections fit one of two shapes. Either the
file has only `TEST`, `FILE` and one `EXPECT` or `EXPECTF`, with optional
`CREDITS` (173 files). Or its only extra section is a `SKIPIF` that skips
non-64-bit platforms (29 files). This excluded 137 candidates without review:
75 with `INI`, `ENV`, `EXTENSIONS` or `CLEAN`, 6 with `EXPECTREGEX` and 56
with any other `SKIPIF`. Those `SKIPIF` sections cover Windows, 32-bit,
locale and allocator conditions.

I read every section of the 202 pool files and deferred 59 before execution.
The remaining 143 are frozen in inventory order in the
[manifest](php-8.4.29.sha256), below the 160-case cap.

| Reason | Count | Files |
| --- | ---: | --- |
| Creates, writes or deletes files | 23 | `fprintf_variation_{001,002,004,005,009}`, `fprintf_variation_{003,006,007,008}_64bit`, `vfprintf_basic{1,2,3,4,5,6,8,9}`, `vfprintf_basic7_64bit`, `get_meta_tags`, `md5_file`, `sha1`, `sha1_file`, `php_strip_whitespace` |
| Opens its own script or directory as a resource input | 15 | `chr_variation1`, `implode_variation`, `join_error1`, `join_variation1`, `print_variation1`, `printf_variation2`, `sprintf_variation1`, `sprintf_variation2`, `sprintf_variation54`, `strip_tags_variation2`, `stristr_variation2`, `strtr_variation6`, `strtr_variation8`, `strval_variation1`, `vprintf_variation2` |
| Reads its own source, a data fixture or a missing path | 8 | `006`, `bug63874`, `bug71806`, `gh20906_1`, `gh20906_2`, `show_source_basic`, `show_source_variation1`, `show_source_variation2` |
| User stream wrapper plus a directory read | 1 | `sha1_file_stream_error` |
| Inspects the entry path | 2 | `gh20906_3`, `pathinfo` |
| Random output | 2 | `str_shuffle`, `str_shuffle_basic` |
| Lowers `memory_limit` at runtime | 1 | `bug27276` |
| Sets a non-C locale | 1 | `get_html_translation_table_basic2` |
| Over 16 KiB, to bound manual review | 6 | `bug49785`, `html_entity_decode_html5`, `htmlentities_html5`, `strcspn_variation12`, `strspn_variation12`, `substr_replace` |

Of the 143 selected files, 81 use `TEST`, `FILE` and `EXPECT` and 35 use
`EXPECTF`. Three add `CREDITS`. Twenty-four have the 64-bit `SKIPIF`. No
selected file has `INI`, `ENV`, `EXTENSIONS`, `CLEAN` or `EXPECTREGEX`.
No selected program reads or writes files, opens sockets or starts
processes.

A few programs change process state or depend on optional features.
`strcoll` sets `LC_COLLATE` to `C`. `bug54055` raises `precision` with
`ini_set` across 580 iterations. `bug20169` calls `set_time_limit(5)`.
`bug72434` unserializes a `ZipArchive` payload and calls
`gc_collect_cycles()`. Its result depends on the SDK's extensions, which
stock and the candidates share. `sprintf_rope_optimization_001` and
`sprintf_rope_optimization_003` pass `__FILE__` to `sprintf` and echo
caught exceptions with their traces.
The largest inputs are a 100,000-byte `quoted_printable_encode` argument
in `bug64879` and SHA-crypt rounds of up to 123,456 in `crypt_sha256` and
`crypt_sha512`.

The cases cover hashing and `crypt`, `pack` and `unpack`, HTML entity
tables for several single-byte charsets, `printf`-family formats, `sscanf`,
`str_getcsv`, `parse_str`, `basename`, `chunk_split`, `wordwrap`,
`strip_tags`, uuencoding and regression tests for `str_replace`,
`substr_replace`, `implode` and `strtr` with re-entrant `__toString`.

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
scratch=$(mktemp -d /private/tmp/strings-extra.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/strings-extra/php-8.4.29.sha256
report="${PRIVATE:?}/strings-extra.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
b6b40b3634f1d6b210ff900c2b9f7341914405cd25de0823067749ce828bf6a2  $manifest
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
test "$#" -eq 143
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

Expect driver exit 1 with the counts after issue 339. Exit 0 would still permit
skips and unsupported cases, so check the counts. Exit 2 indicates a
selection, argument or preflight error.
