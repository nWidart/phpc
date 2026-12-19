# Standard string operations on PHP 8.4.29

The [manifest](php-8.4.29.sha256) reserves 100 paths under
`ext/standard/tests/strings/` at php-src tag `php-8.4.29`
(`7d70f887545452179c543abf44c97d643498f62d`). Each SHA-256 covers the
whole PHPT. All pins matched the [release inventory](../../census/README.md)
and the working files. Census registration awaits independent review.

## Frozen SDK result

**All 100 paths passed all three comparisons.** Stock PHP 8.4.29 NTS met
every expectation and exited 0 in every case. `phpc run`, relocatable VM
and linked embedded each matched stock on exit status, stdout and stderr
under the [driver's path rules](../../README.md#reading-results).
The driver exited 0 with no failures, skips, unsupported cases, timeouts,
pack rejections or expectation-only matches.

Twelve tests catch and print exceptions, including invalid lengths and
offsets at the limits of 64-bit integers. Two others check warnings for
invalid hex input and empty replacement keys. In `str_rot13_basic.phpt`,
the punctuation check prints `Strings unequal : TEST FAILED` when
`strcmp` returns zero. The literal expectation includes that line.
The result measures agreement with stock on these inputs only. It cannot
establish native dispatch or coverage of the entire strings directory.

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at `3a4be3c4a151fbfabc38a06d61c88de8f1217e1c`,
compiler `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` registry. The compiler and archive hashes
below matched before and after the run. The report's SDK fingerprint
matched the [Zend calls run](../zend-calls/README.md).

## Selection and review

Of 751 PHPTs directly in this directory, 172 have a filename beginning
with a prefix below. The counts apply in order. Exclude existing claims
first, then defer cases outside this review.

| Operation and filename prefixes | Candidates | Already claimed | Deferred | Selected |
| --- | ---: | ---: | ---: | ---: |
| Bytes — `bin2hex`, `hex2bin`, `chr`, `ord`, `strlen`, `strrev`, `trim`, `substr_int_min`, `str_rot13` | 22 | 2 | 4 | 16 |
| Comparison — `strcmp`, `strcasecmp`, `strncmp`, `strncasecmp`, `strnatcmp`, `strnatcasecmp`, `substr_compare` | 25 | 2 | 12 | 11 |
| Splitting and joining — `explode`, `implode`, `str_split`, `chunk_split`, `strtok` | 36 | 2 | 25 | 9 |
| Search — `str_contains`, `str_starts_with`, `str_ends_with`, `strpos`, `stripos`, `strrpos`, `strripos`, `strstr`, `stristr`, `strpbrk`, `strrchr`, `substr_count` | 67 | 1 | 12 | 54 |
| Replacement — `str_replace`, `str_ireplace`, `substr_replace`, `strtr` | 22 | 2 | 10 | 10 |
| Total | 172 | 9 | 63 | 100 |

Names below omit `.phpt`. [Upstream](../../upstream/php-8.4.29.sha256)
already owns `bin2hex_001` and `implode_basic`.
[Stdlib](../../stdlib/upstream.sha256) owns `explode_variation4`,
`str_contains`, `str_replace_array_refs2`, `strnatcasecmp_basic`,
`substr_compare`, `substr_replace_error` and `trim_error`.
Neither [Zend calls](../zend-calls/php-8.4.29.sha256) nor
[standard arrays](../standard-array/php-8.4.29.sha256) matched.
Two other registered files here, `pack_A` and `str_increment_basic`,
fall outside the prefixes.

To bound manual review, 48 remaining files over 2,048 bytes were deferred.
That limit applies to the complete file, including expected output.
The other 15 cases fell into three groups.

- Seven use `EXPECTREGEX`. This selection sticks to literal and formatted
  expectations. These are `strncasecmp_{basic,variation2,variation8}` and
  `strncmp_{basic,variation2,variation3,variation8}`.
- `chunk_split_variation{1,2}_32bit` require 32-bit integers.
  `chunk_split_variation3` and `str_ireplace_oom` target memory exhaustion.
  `explode_bug` builds a 145,999,999-byte separator.
- `strcmp_unterminated` requires `zend_test`. Both `chr_variation1` and
  `str_replace_basic` open their own script as a stream, adding a file
  access dependency to the string operation.

Every section of all 100 selected files was reviewed manually before execution.
All have `TEST` and `FILE`, 95 use `EXPECT` and five use `EXPECTF`.
Five include `CREDITS`. Only `str_replace_array_refs` sets `INI`
(`precision=14`). None requires a fixture, setup or cleanup program,
filesystem access, network access or subprocess. The programs use bounded
inputs, including all 256 byte values, a 65-element split with a negative
limit and a 1,000-byte repeated string for substring counts.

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
scratch=$(mktemp -d /private/tmp/standard-strings.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/standard-strings/php-8.4.29.sha256
report="${PRIVATE:?}/standard-strings.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
dd5554f88f0f45bd84355e2cec299654fbdbf3617c418bd464e46cb3667dbc03  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
awk '{print $2}' compatibility/{upstream/php-8.4.29,stdlib/upstream,shards/{zend-calls,standard-array}/php-8.4.29}.sha256 > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified manifest contains only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 100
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
