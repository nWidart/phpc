# PHP 8.4.29 SPL extras

**157 of 160 tests matched stock in all three modes.** Stock PHP met all
160 expectations, and `phpc run` matched every stock result. The
relocatable VM and the linked embedded program each matched stock in 157
tests on exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1. The three failures are expectation-only matches
(`EXPECTATION_MATCH`). No cases were skipped, unsupported, timed out or
rejected by pack.

| Stock exit | Selected | Strict passes | Expectation-only matches |
| --- | ---: | ---: | ---: |
| 0 | 153 | 150 | 3 |
| 255 | 7 | 7 | 0 |

## Diagnostics

In `bug71236`, `spl_autoload_013` and `gh8318`, the VM and embedded stdout
differed from stock only in a `var_dump()` string length. The first two
dump the name of a closure, `{closure:<file>:<line>}`. `gh8318` dumps the
protected `file` property of an `Error`. Each string contains the path of
the entry file. Stock reported the length of the full temporary path, for
example `string(90)`. The bundled program reported a shorter length for the
same displayed path, for example `string(34)`. The driver rewrites paths but
does not rewrite these lengths. The upstream `EXPECTF` sections accept both
lengths. Exit codes and stderr were unchanged. A separate diagnostic run of
these three tests under the same settings showed the same result.

All seven tests with stock exit 255 matched stock exactly in every mode.

- `bug54291` and `bug77431` throw an uncaught `ValueError` for null bytes in
  `DirectoryIterator` and `SplFileInfo` paths before any file access.
- `bug67247` hits the integer overflow guard in `SplFixedArray::setSize()`.
- `bug70155` rejects an `ArrayObject` payload that wraps a `DateInterval`
  during `unserialize()`.
- `bug71204` unregisters the autoloader while loading and fails to find
  class `A`.
- `spl_autoload_012` leaves a chained autoloader exception uncaught.
- `bug77751` prints only `No crash.` and exits 255. Its output buffer
  callback writes all later output to an `SplTempFileObject` and returns an
  empty string, so any shutdown diagnostic stays hidden.

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `7339e8f4ae7ac97a55ac6b713748094d94d7f099`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS.
Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The commands below include the input and SDK metadata
hashes. The raw report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. The 20% target
requires 4,344 strict matches among 21,720 paths. These comparisons do
not measure native dispatch or memory safety.

## Selection and manual review

The candidate pool is the `spl-extra` scope that the #322 candidate lister
produced at `53a1c40`. It holds 363 paths under `ext/spl/tests/` from the
[release inventory](../../census/README.md#verify-the-inventory) for php-src
tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). None of them
was claimed by the upstream, stdlib or shard manifests at review time.
The lister's tiers served only as hints.

1. Defer 21 paths that the lister blocked.
2. Defer 158 paths whose static flags report filesystem, include, process,
   network, memory or random use, an `INI`, `SKIPIF`, `CLEAN` or `XFAIL`
   section, or an INI directive. The random flags mark `shuffle()`,
   `str_shuffle()` and `random_int()`. These paths were spot-checked, not
   reviewed in full.
3. Read the `FILE` section and dependencies of all 184 remaining paths.
   Each has only `TEST`, `FILE` and one expectation, plus optional `CREDITS`,
   `DESCRIPTION` or `EXTENSIONS` sections. Defer 16 for the reasons below.
4. Keep the first 160 of the remaining 168 paths in inventory order. The
   cap leaves out `spl_classes`, `spl_heap_count_basic`,
   `spl_heap_iteration_error`, `spl_object_id`, `spl_pq_top_basic`,
   `spl_pq_top_error_corrupt`, `unserialize` and `unserialize_errors`.

I froze the [manifest](php-8.4.29.sha256) before running any case.
Names omit `ext/spl/tests/` and `.phpt`.

| Reason | Files |
| --- | --- |
| Lists the working directory | `bug36258`, `bug36287`, `bug61828`, `filesystemiterator_flags` |
| Stats a relative path on disk | `SplFileInfo_getGroup_error`, `SplFileInfo_getInode_error`, `SplFileInfo_getOwner_error`, `SplFileInfo_getPerms_error` |
| The default `spl_autoload()` searches the include path for class files | `bug38325`, `bug52339`, `bug77359` |
| Evaluated PHP source | `bug73423`, `spl_autoload_014`, `spl_autoload_bug48541` |
| Needs dom or simplexml, which belong to their own scopes | `bug54971`, `bug81587` |

The SDK provides dom and simplexml. I deferred those two tests to keep this
shard on SPL and core built-ins.

The selected programs use fixed inputs and SDK built-ins. File objects use
only `SplTempFileObject`, `php://temp` or `php://memory`. `SplFileInfo` and
`DirectoryIterator` tests construct objects from fixed strings, or fail
argument validation, without touching the disk. `bug71236` and
`spl_autoload_002` register the default autoloader but never trigger it.
The 41 `EXPECTF` and 119 `EXPECT` sections need no external files,
processes or network access. The longest loop, in `bug71153`, iterates
200,000 empty `ArrayIterator` objects. `gh24264_5` suspends a `Fiber` and
destroys it.

The cases cover `SplObjectStorage`, `SplFixedArray`, `SplDoublyLinkedList`,
heaps, `ArrayObject` serialization, observers, autoloader registration,
class introspection helpers, `MultipleIterator`, recursive iterators that
re-enter during traversal, and CSV handling in temporary file objects.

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
scratch=$(mktemp -d /private/tmp/spl-extra.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/spl-extra/php-8.4.29.sha256
report="${PRIVATE:?}/spl-extra.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
2396c23c332e72b700f77aa378c8458aea7e0c7747076fda51793b0b55277067  $manifest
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
