# PHP 8.4.29 core language, functions and output tests

**155 of 157 tests matched stock in all three modes.** Stock PHP met all
157 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each executed all 157 tests. In each target
155 matched stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 because two tests failed strict comparison. Both
outputs still met the PHPT expectation (`EXPECTATION_MATCH`). No cases were
skipped, unsupported by the driver, timed out or rejected during packing.

| Stock exit | Selected | Strict passes | Expectation-only matches |
| --- | ---: | ---: | ---: |
| 0 | 148 | 146 | 2 |
| 255 | 9 | 9 | 0 |

## Diagnostics

`tests/output/bug46897` and `tests/output/ob_start_basic_unerasable_005`
failed in the same way. Each buffers a notice from `ob_flush()` and then
dumps the buffer with `var_dump(ob_get_contents())`. The notice text
includes the script path. The report keeps only a preview at the first
differing byte for each target. Those previews show stock printing
`string(217)` and `string(238)`, while the VM and embedded program printed
`string(160)` and `string(181)`. The 57-byte differences are consistent
with shorter script paths in the notice, which the driver's path rules
cannot normalize inside a `string(N)` length. I did not capture or compare
full transcripts, so the previews do not establish the cause or rule out
later differences. The EXPECTF patterns accepted every output, but the
verdict rules give these cases no strict credit.

The nine strict passes with exit 255 reproduced fatal errors during
execution. They cover a `TypeError` from a typed `array_walk()` callback
(`tests/lang/bug24658`) and a by-reference `foreach` over an iterator
(`tests/lang/foreachLoopIterator.002`). They also cover output-handler
misuse (`bug65593`, `bug70970`, `gh20352`, `gh20837`, `ob_011` and
`ob_start_error_005` under `tests/output/`) and an uncaught
`DivisionByZeroError` (`tests/run-test/test006`).

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64 and the
[driver](../../phpt.py) at repository revision
`7339e8f4ae7ac97a55ac6b713748094d94d7f099`. It used compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. The run used
one job, a 30 second timeout, no automatic extensions and no network.
Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The commands below include the input and SDK
metadata hashes. The raw report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. The 30% target
in [#349](https://github.com/nWidart/phpc/issues/349) requires 6,516
strict matches among 21,720 paths. These comparisons do not measure
native dispatch.

## Selection and manual review

I used the [release inventory](../../census/README.md#verify-the-inventory)
for php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
The candidate pool was the `php-language` scope from the #322 coverage map
at `53a1c40`: 427 paths under `tests/` outside `ext/`, `Zend/` and `sapi/`.
None of them appear in the [upstream](../../upstream/php-8.4.29.sha256),
[stdlib](../../stdlib/upstream.sha256) or other shard manifests. The map's
tiers were hints only. I read every candidate's executable sections and
dependencies before execution. I deferred 270 paths and kept the remaining
157 in inventory order. Names below omit `.phpt`.

| Reason | Count | Files |
| --- | ---: | --- |
| Request sections, external expectations, or INI, ENV or extension requirements outside the driver (map tier `blocked`) | 152 | Not listed individually. Reproduce from the coverage map. |
| Evaluated PHP source | 14 | `tests/lang/`: `013`, `014`, `018`, `019`, `bug21961`, `bug35382`, `bug71897`, `foreachLoop.012` through `015`, `static_variation_001`, `static_variation_002`, `syntax_errors` |
| Includes additional files | 12 | `tests/basic/bug73969`, `tests/classes/constants_basic_003`, `tests/classes/interface_optional_arg_003`, `tests/lang/`: `015`, `016`, `024`, `bug28213`, `bug43958`, `include_variation1` through `3`, `throw_variation_001` |
| INI directive outside the embedded runtime profile | 14 | `tests/basic/`: `bug29971`, `bug31875`, `ini_parse_quantity_warnings`; `tests/classes/`: `bug65768`, `constants_comments_001`; `tests/lang/`: `bug20175`, `bug22231`, `bug24908`, `short_tags.001`, `short_tags.002`, `short_tags.004`; `tests/output/ob_017`; `tests/strings/`: `004`, `bug26703` |
| Depends on system locales | 3 | `tests/basic/consistent_float_string_casts`, `tests/lang/034`, `tests/lang/bug30638` |
| 32-bit platforms only | 10 | `tests/lang/constants/PHP_INT_32bit`, `tests/lang/integer_literals/` `binary_32bit`, `hexadecimal_32bit`, `octal_32bit`, `tests/lang/operators/operator_` `equals`, `gt_or_equal`, `identical`, `lt_or_equal`, `notequals`, `notidentical` `_variation` |
| Files, streams, processes, timeouts, network, memory limits, uploads or `open_basedir` | 65 | `tests/basic/`: `GHSA-*` (5), `oom_rfc1867_*` (13), `timeout_variation_*` (8), `bug45986`, `bug54514`, `bug67198`, `bug71273`, `bug80384`, `gh16998`; `tests/classes/autoload_001` through `006`; `tests/func/005a`, `010`; `tests/lang/`: `023`, `038`, `039`, `045`, `bug32924`, `bug35176`, `bug38579`, `bug45392`, `bug73172`; `tests/output/`: `bug74725`, `bug75236`, `gh15179`, `ob_start_basic_004`, `sapi_windows_vt100_support_*` (2), `stream_isatty_*` (3); `tests/run-test/extensions-shared`, `test010`; `tests/security/` (3); `tests/strings/001`, `002` |

The selection has 92 files under `tests/lang/`, including 26 in its
`operators/`, `integer_literals/` and `constants/` subdirectories,
25 under `tests/output/`, 10 each under `tests/basic/` and
`tests/classes/`, 7 each under `tests/func/` and `tests/run-test/`
and 4 under `tests/strings/`. Each file has one expectation (99 EXPECT,
56 EXPECTF and 2 EXPECTREGEX). One uses FILEEOF. Five set only `precision`,
`serialize_precision` or numeric `error_reporting` values. Seventeen have
SKIPIF code that checks only `PHP_INT_SIZE` or `PHP_OS_FAMILY`, and all
ran on this 64-bit host. Three name extensions in the SDK: `standard`,
`zlib` for `ob_gzhandler()` and `iconv` for `ob_iconv_handler()`.

The programs use fixed inputs and SDK built-ins. Loops are bounded, and
foreach mutation tests stop after fixed counts. `tests/output/gh20352`
opens 1,000 output buffers from a destructor. Shutdown functions only
print or start buffers. `tests/func/007` and `tests/basic/encoding` read
and set INI values at run time. No selected test needs external files,
processes or network access.

The cases cover arithmetic, bitwise and comparison operators on strings
and 64-bit integer limits, integer literal overflow and evaluation order.
They also cover by-reference passing and returns, foreach over arrays,
objects and iterators, static variables and `ArrayAccess`. The output
cases cover buffer nesting, callbacks, flags, unerasable buffers and
status reports.

I first excluded `bug60282` and `gh14808` because they require optional
extensions. The run report showed that the SDK bundles `zlib` and `iconv`,
so I added both before the run recorded here. Neither had been executed.
An earlier 155-path run differed only by those two cases.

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
scratch=$(mktemp -d /private/tmp/php-language.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/php-language/php-8.4.29.sha256
report="${PRIVATE:?}/php-language.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
86b8c9492e941dddb6e7494dce2e20da1ed22d943704d7ae3db8e3e65a45c098  $manifest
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
test "$#" -eq 157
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
