# PHP 8.4.29 Zend bug regressions below 60000

**159 of 160 tests matched stock in all three modes.** Stock PHP met all
160 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each executed all 160 tests. In 159 cases
both matched stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with one strict failure. No cases were skipped,
unsupported by the driver, timed out or rejected during packing.

| Stock exit | Selected | Strict passes | Expectation only |
| --- | ---: | ---: | ---: |
| 0 | 146 | 145 | 1 |
| 255 | 14 | 14 | 0 |

## Diagnostics

The only failure was `bug29896`. Its error handler calls
`debug_print_backtrace()`, which truncates the file argument to 15 bytes
followed by `...`. Stock truncated the real work path. The VM and embedded
program truncated the shorter `/__phpc__/` path before the driver mapped it
to the work directory, so their frames are longer. All three outputs
satisfied the EXPECTF pattern, so the verdict is `EXPECTATION_MATCH`. The
case remains a strict failure. This resembles the relocated string lengths
in the [closure dump follow-up](https://github.com/nWidart/phpc/issues/308).

The 14 strict passes with exit 255 ended with uncaught errors during
execution. The table lists stems under `Zend/tests/`.

| Stock error | Cases |
| --- | --- |
| Missing class or interface (2) | `bug30519`, `bug30922` |
| Missing function (1) | `bug36268` |
| Property or member access (4) | `bug29015`, `bug29674`, `bug37632`, `bug38461` |
| Invalid string, array or object operation (5) | `bug24773`, `bug32660`, `bug33318`, `bug34064`, `bug36071` |
| User exception from `__get` (1) | `bug38624` |
| Argument type error (1) | `bug39003` |

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the
[driver](../../phpt.py) at `7339e8f4ae7ac97a55ac6b713748094d94d7f099`,
compiler revision `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. Each whole-file
SHA-256 matched the tagged blob, inventory, checkout and report row. The
manifest, checkout files, compiler and SDK archive hashes held across the
run. The commands below include the input and SDK metadata hashes. The raw
report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. These comparisons
do not measure native dispatch.

## Selection and manual review

I used the [release inventory](../../census/README.md#verify-the-inventory)
for php-src tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`).
Among the direct PHPT children of `Zend/tests/`, 384 basenames match
`^bug[0-9]+` with a leading bug number below 60000. None appear in the
[41 registered selections](../../census/README.md#forty-one-report-snapshot)
or other local shard manifests.

I read the candidates in inventory order and kept the first 160 that passed
review. That covered the first 178 candidates, from `bug18556` through
`bug39825`. The remaining 206 candidates were not reviewed. I deferred the
following 18 paths before execution. Names omit `.phpt`.

| Reason | Files |
| --- | --- |
| Writes or reads files outside the program | `bug21478`, `bug30998` |
| Includes a fixture, the entry file or stream wrapper source | `bug35634`, `bug38779`, `bug38779_1`, `bug39542` |
| Evaluated PHP source | `bug31102`, `bug33116`, `bug36513` |
| Opens the entry file | `bug34065` |
| Changes the process environment and locale | `bug18556` |
| Declares `simplexml`, `xml` or `session` in EXTENSIONS | `bug34199`, `bug34617`, `bug39602` |
| Sets INI other than `error_reporting` (OPcache optimization, highlight colours) | `bug30820`, `bug35655` |
| Depends on memory limits | `bug36568`, `bug39438` |

I read every selected program and checked its dependencies before freezing
the [manifest](php-8.4.29.sha256). Each file has TEST, FILE and one
expectation (126 EXPECT and 34 EXPECTF). Ten also set only `error_reporting`
in INI: `bug24436`, `bug31525`, `bug32290`, `bug32322`, `bug33257`,
`bug33558`, `bug33996`, `bug33999`, `bug35393` and `bug36071`. The
programs use fixed inputs and SDK built-ins, including SPL `ArrayObject`,
`ReflectionMethod`, `serialize` and `unserialize`. The calls
`set_time_limit(5)` in `bug29890` and `ini_set("report_memleaks", 0)` in
`bug26698` change no output. Shutdown functions, exception handlers and
destructors only print fixed strings. No selected test needs external
files, processes or network access.

The cases cover magic methods, visibility, static properties, destructors,
exceptions from constructors and iterators, references, string offsets and
backtraces.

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
scratch=$(mktemp -d /private/tmp/zend-bugs-low.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-bugs-low/php-8.4.29.sha256
report="${PRIVATE:?}/zend-bugs-low.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
6038658dd2f39926006eabfc8c1320c95a642a5822738937042dfa283fe3a1c1  $manifest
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
test "$#" -eq 160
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
