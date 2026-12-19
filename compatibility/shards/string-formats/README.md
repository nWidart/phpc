# PHP 8.4.29 string formats

**146 of 148 tests matched stock PHP in all three modes.** For these 146,
stock PHP 8.4.29 NTS met the expectation and exited 0. Each of `phpc run`,
relocatable VM and linked embedded execution matched its exit status,
stdout and stderr under the [driver's path rules](../../README.md#reading-results).
The driver exited 1. Both failures remain in the denominator. There were
no skips, unsupported results, timeouts, pack rejections or expectation-only
matches.

## Two failures before candidate execution

Neither failure has a recorded stock exit or any candidate result. The
[expectation matcher](../../match.php) runs separately from the test.

- `sprintf_variation15.phpt` failed the stock `EXPECTF` comparison. The
  diagnostic shows identical truncated prefixes. A likely cause is the
  literal pair of percent signs in the input and eight expected strings.
  The matcher reduces `%%` to one percent sign, while a string passed to
  `%s` retains both. The report does not locate the first differing byte.
- `vprintf_variation7.phpt` triggered an unknown modifier warning for
  `t` in `preg_match()` and an uncaught internal error. The matcher exited
  255. The expected output contains a literal `0x01` byte, also the
  matcher's regex delimiter. It ends the pattern before the next iteration.

Passing comparisons include notices for limited multibyte entity support
in `htmlentities21` and `htmlentities23`, short input in `pack_Z`, invalid
uuencoded data in `uuencode`, and warnings when tokenization resumes after
exhaustion in `strtok_variation3` through `strtok_variation6`. Array conversion
warnings occur in `join_variation5`, `strval` and `str_replace_variation1`.
The last also deprecates a null search argument. Cases with caught errors
include missing format arguments, invalid split lengths and unpack offsets.

## Frozen SDK result

On 2026-12-19 the [driver](../../phpt.py) at
`99c3317fda68fa2eea4f5b5f2e7c0a5eda661971` ran offline on macOS 27.2.1
arm64 with compiler `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the
full `phpc-8.4.29-darwin-aarch64-v2` SDK for stock and candidate execution.
The commands below include the manifest, compiler and SDK archive hashes
and the fingerprint of the report's SDK metadata. The first three hashes
and all checkout pins matched before and after the run. Each whole-file
SHA-256 matched the tagged blob, inventory, checkout and report row.

This local sample measures observable behavior. It cannot establish native
dispatch or predict results for untested paths. Independent review, census
registration and Linux validation remain separate. The published census
is unchanged. The 20% target requires 4,344 strict matches in 21,720 paths.

## Selection and manual review

I froze the [148 pins](php-8.4.29.sha256) before execution. Start with all
751 direct PHPTs in `ext/standard/tests/strings/` at php-src tag
`php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). Apply these
filters in [inventory](../../census/README.md#verify-the-inventory) order.
Counts below are exclusions at each step. No deferral counts as a runtime skip.

1. Remove 264 paths claimed by the [26 registered selections](../../census/README.md#twenty-six-report-snapshot).
   Only upstream (3), stdlib (8), standard-strings (100) and string-functions
   (153) intersect this directory. I found no further claims in the other
   worktrees' shard manifests.
2. Set aside 79 cases with more than 1,600 bytes in `FILE`, counting the
   final newline. This bounds source review without limiting expected output.
3. Set aside 174 paths by case-sensitive stem prefix to focus on named
   string operations. Exclude numeric cases `005` and `006` and prefixes
   `basename`, `bug`, `crypt`, `dirname`, `fprintf`, `get_meta`, `gh`, `highlight`,
   `locale`, `md5`, `nl_lang`, `oom`, `oss`, `parse_str`, `pathinfo`, `php_strip`,
   `sapi`, `setlocale`, `sha`, `show_source`, `str_ireplace_oom`, `str_shuffle`,
   `vfprintf` and `wordwrap_memory`. This leaves 234.
4. Defer cases with `SKIPIF` (45), `EXTENSIONS` (9) or `EXPECTREGEX` (3)
   to avoid conditional execution, extension setup and regex expectations.
   Exclude 18 more whose raw `FILE` matches the case-insensitive byte regex
   `\b(fopen|setlocale|time)\b`. This removes 12 stream cases, five locale
   cases and one conservative match on the literal word “time” in `soundex`.
5. I reviewed the 159 remaining programs and dependencies. Defer the
   following 11 before execution and keep every other path. Names omit `.phpt`.

| Reason | Cases |
| --- | --- |
| Allocates a 145,999,999-byte separator | `explode_bug` |
| Extreme field width and precision literals | `sprintf_star` |
| Unsupported `output_handler` setting, sometimes with charset and filter settings | `htmlentities01`, `htmlentities10` through `htmlentities14` |
| Driver rejects literal percent sequences as unknown `EXPECTF` placeholders | `convert_uuencode_basic`, `sprintf_variation52`, `utf8` |

The last reason is historical. Since
[issue 339](https://github.com/nWidart/phpc/issues/339) the driver treats
these sequences as literal text, as PHP 8.4.29 `run-tests.php` does. This
selection was not rerun or changed. The
[additional string tests](../strings-extra/README.md) report all three
cases.

Every pin has one `TEST`, one `FILE` and either `EXPECT` (111) or `EXPECTF`
(37). Six also set `precision=14`. There are no other sections. The inputs
use built-in functions and local declarations. No case needs another file,
process, network, locale change or random input. The recursive callback in
`stripslashes_variation4` walks a small fixed array. The HTML 4 table check
visits 10,000 code points. The large split lengths in `str_split_variation6`
and `str_split_variation7` act on short strings and bound each piece.

The selection exercises positional arguments, signs, padding and scientific
notation, scanning with and without output references, CSV separators,
tokenizer state, case-insensitive offsets and binary masks. Other cases
cover embedded NULs, malformed multibyte input, quoted-printable round trips
and repeated reads at explicit offsets in packed data.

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
scratch=$(mktemp -d /private/tmp/string-formats.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/string-formats/php-8.4.29.sha256
report="${PRIVATE:?}/string-formats.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
7d0c0cab90e8c9e476fd1332c4ba111f6341e00f7d3275a81b797ebe9a07a931  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B compatibility/census/inventory.py 8.4.29 "$PHP_SRC" --shard all > "$scratch/inventory"
grep -Fxf "$manifest" "$scratch/inventory" > "$scratch/pins"
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
for other in compatibility/{upstream/php-8.4.29,stdlib/upstream}.sha256 \
             compatibility/shards/*/php-8.4.29.sha256; do
    if [ "$other" != "$manifest" ]; then
        awk '{print $2}' "$other"
    fi
done > "$scratch/claimed"
awk 'NR==FNR {seen[$0]=1; next} seen[$2]++ {exit 1}' "$scratch/claimed" "$scratch/pins"

# The verified pins contain only simple relative paths.
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 148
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
