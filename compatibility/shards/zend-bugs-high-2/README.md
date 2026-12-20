# PHP 8.4.29 Zend bug regressions from 60000, second batch

**140 of 160 tests matched stock in all three modes.** Stock PHP met all
160 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each executed 145 tests. Of those, 140
matched stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 20 strict failures. No cases were skipped,
unsupported by the driver or timed out. Five failures matched their
expectations but not the stock transcript.

| Stock exit | Selected | Strict passes | Expectation only | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: | ---: |
| 0 | 127 | 124 | 3 | 0 |
| 255 | 33 | 16 | 2 | 15 |

## Diagnostics

For 15 tests, pack exited 255 without a bundle and matched the stock
diagnostic exactly. The embedded link step also exited 255 with the same
reported output. Neither target executed. The [verdict rules](../../verdicts.py)
require a VM-only failure for `EXPECTED_REJECTION`, so all 15 remain
`FAIL`. The table lists stems under `Zend/tests/`.

| Stock diagnostic | Cases |
| --- | --- |
| Incompatible method declaration (4) | `bug71428.1`, `bug71428.3` (after an implicit-nullable deprecation), `bug73987_2`, `bug73987_3` |
| Illegal class name (2) | `bug69805`, `bug70782` |
| Cannot use `[]` for reading (2) | `bug70183`, `bug70912` |
| Interface method must not be final or abstract (2) | `bug71871`, `bug71871_2` |
| Static `__invoke()` (1) | `bug70215` |
| Function return value in write context (1) | `bug70240` |
| Parse error: unexpected double-quoted string (1) | `bug70430` |
| `$this` as parameter (1) | `bug71737` |
| Mixed keyed and unkeyed `list()` entries (1) | `bug72441` |

Five tests ran in both targets and satisfied their expectations, but their
transcripts differed from stock. All involve the script path inside
printed values:

- `bug70321` dumps a closure. Its `name` holds the script path. Stock
  printed `string(94)`. Both targets printed `string(35)` for the same
  rewritten text.
- `bug70944` and `bug72581` dump `Exception::__toString()` output, which
  holds the script path. Stock printed `string(124)`. Both targets printed
  `string(65)` for the same rewritten text.
- `bug72101` and `bug74164` print stack traces whose arguments include the
  script path. Stock truncated that argument after 15 bytes. Both targets
  showed a longer prefix of the rewritten path before the ellipsis. In
  `bug74164` a truncated closure name also differs: stock printed
  `{closure:/priva...`, both targets printed `{closure:/__php...`.

The driver rewrites candidate paths to the stock path before comparing.
These differences are consistent with a shorter runtime path in the
relocated targets, as in the [first batch](../zend-bugs-high/README.md#diagnostics)
and the [closure dump follow-up](https://github.com/nWidart/phpc/issues/308).
I did not verify the actual runtime paths beyond the `/__php` prefix
visible in `bug74164`.

The 16 strict passes with exit 255 covered uncaught exceptions and errors
during execution, inheritance compatibility errors and trait property
conflicts. Examples are `bug69905`, `bug70121`, `bug70689`,
`bug70873`, `bug70967`, `bug71221`, `bug73954` and `bug74546`.

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `8775c2b6b1e00f43aa09f7447f6d62bcd235ec52`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It ran once, at
nice 15 with one job, from 21:46 to 21:52 UTC on a shared host with
load average near 15.
Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The commands below include the input and SDK metadata
hashes. The raw report stays private.

This is local macOS evidence only. Since #470 the batch is
[registered](../../census/README.md#registered-second-batches). Its strict
credit awaits a certified Linux census. These comparisons
do not measure native dispatch.

## Selection and manual review

The pool is the 375 `zend-bugs-high` candidates that remained after the
[first batch](../zend-bugs-high/README.md). Its expanded `--list` output
has SHA-256
`92131c1feaad14da515fa0fb37b828ddbd90b6c8a2c1981ca8d682cf07e996c4`,
which matches the
[frozen candidate summary](../../census/candidates/php-8.4.29.candidates)
registered by #392. I rechecked the list after #392 merged. The pool has 310 ready,
58 review and 7 blocked paths. None of its paths appears in another
manifest.

The first 27 pool paths are the first batch's deferrals. They stay
deferred for the reasons that batch lists. The other 348 paths come after
`bug69788.phpt` in inventory order. I reviewed them in that order and
stopped at the 160th selected test, `bug74546.phpt`. This covered 174
paths, from `bug69802_2.phpt` to `bug74546.phpt`. I deferred the
following 14 paths before execution. Names omit `.phpt`.

| Reason | Files |
| --- | --- |
| Evaluated PHP source | `bug69832`, `bug70089`, `bug71163`, `bug71248`, `bug73156`, `bug73816` |
| Requires the entry file | `bug72594` |
| Writes a file | `bug70748` |
| Uses `__halt_compiler()` | `bug70164` |
| SKIPIF requires a 32-bit build | `bug70173` |
| Exhausts a 2 MiB `memory_limit` in an endless loop | `bug70258` |
| Needs `memory_limit=1G` and is resource-heavy | `bug74093` |
| INI outside the embedded profile: OPcache | `bug73288` |
| Needs the curl extension | `bug71930` |

I read every selected program before freezing the
[manifest](php-8.4.29.sha256). Each file has TEST, FILE and one
expectation (106 EXPECT and 54 EXPECTF). One also has DESCRIPTION.
`bug69892` has a SKIPIF that only checks for a 64-bit build. Seven have
INI with keys accepted by the embedded runtime profile:

- `zend.assertions=-1` for `bug70241` and `bug70293`.
- `zend.assertions=1` and `assert.exception=1` for `bug71922`.
- `zend.enable_gc=1` for `bug70805_1`, `bug70805_2` and `bug71818`.
- `error_reporting=0` for `bug74084`.

Two have EXTENSIONS from the full SDK: `bug70914` needs `pdo_sqlite` and
opens only `sqlite::memory:`. `bug71428.2` needs `pdo`.

The programs use fixed inputs and SDK built-ins, including SPL,
Reflection, `unserialize()`, `highlight_string()` and in-memory
`php://temp` streams (`bug70398`). The largest loops create 100,000
objects under a 20 MiB runtime `memory_limit` (`bug71818`), recurse 3,000
calls deep (`bug71474`) or unpack 17,000 arguments (`bug72767`). No
selected test needs external files, processes or network access.

The cases cover short-circuit evaluation, string offsets, references and
`list()`, `finally` and return values, generators and cycle collection,
destructors during shutdown, magic methods, `ArrayAccess`, closures
bound with `Closure::call()` and `bindTo()`, and inheritance
compatibility errors.

I verified each whole-file SHA-256 against the php-8.4.29 tag
(`7d70f887545452179c543abf44c97d643498f62d`), the checkout and the
[release inventory](../../census/README.md#verify-the-inventory).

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
scratch=$(mktemp -d /private/tmp/zend-bugs-high-2.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-bugs-high-2/php-8.4.29.sha256
report="${PRIVATE:?}/zend-bugs-high-2.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
9e45da61711cfe281a66b9c2f4b39362363df9d34919dcba251c958999043fc3  $manifest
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
