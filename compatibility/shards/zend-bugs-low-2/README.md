# PHP 8.4.29 Zend bug regressions below 60000, second batch

**148 of 160 tests matched stock in all three modes.** Stock PHP met all
160 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each executed 152 tests. Of those, 148
matched stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 12 strict failures. No cases were skipped,
unsupported by the driver or timed out. Four failures matched their
expectations but not the stock transcript.

| Stock exit | Selected | Strict passes | Expectation only | Failed before VM and embedded execution |
| --- | ---: | ---: | ---: | ---: |
| 0 | 107 | 106 | 1 | 0 |
| 255 | 53 | 42 | 3 | 8 |

## Diagnostics

For 8 tests, pack exited 255 without a bundle and matched the stock
diagnostic exactly. The embedded link step also exited 255 with the same
reported output. Neither target executed. The [verdict rules](../../verdicts.py)
require a VM-only failure for `EXPECTED_REJECTION`, so all 8 remain
`FAIL`. The table lists stems under `Zend/tests/`.

| Stock diagnostic | Cases |
| --- | --- |
| Cannot use `[]` for reading (3) | `bug41351`, `bug41351_2`, `bug41351_3` |
| `$this` as parameter (1) | `bug41117_1` |
| Import name already in use (1) | `bug42859` |
| `'\self'` is an invalid class name (1) | `bug43332_2` |
| Parse error: unexpected token `namespace` (1) | `bug43343` |
| Incompatible constructor declaration (1) | `bug51421` |

Four tests ran in both targets and satisfied their expectations, but their
transcripts differed from stock. The report preserves excerpts around the first
difference. VM and embedded excerpts agree in each case:

- `bug41209`, `bug45805` and `bug51394` print uncaught stack traces whose
  error-handler arguments include the script path, which PHP truncates
  after 15 bytes. The translated target excerpts show longer prefixes.
- `bug52193` dumps closures. Their `name` and `file` strings hold the
  script path. The first closure name shows `string(92)` in stock and
  `string(34)` in both targets. The expectation accepts either length.

The driver rewrites candidate paths to the stock path before comparing.
These differences are consistent with the shorter runtime path in the
relocated targets reported for the
[first high batch](../zend-bugs-high/README.md#diagnostics), the
[second high batch](../zend-bugs-high-2/README.md#diagnostics) and the
[closure dump follow-up](https://github.com/nWidart/phpc/issues/308).
The excerpts cannot establish whether the complete transcripts differ elsewhere.

The 42 strict passes with exit 255 covered uncaught exceptions and errors
during execution, undefined namespaced and class constants, type errors,
private constructor and property access, abstract method and interface
conflicts, and shutdown function errors. Examples are `bug43344_2`
through `bug43344_13`, `bug44414`, `bug48667_1`, `bug49908`, `bug50005`
and `bug51827`.

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `b52378dcf936663a05c18b5e4e9374b3701ec8d8`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It ran once, at
nice 15 with one job, from 22:10 to 22:16 UTC on a shared host with
load average near 13 (one-minute) and 16 (five-minute).
Each whole-file SHA-256 matched the tagged blob, inventory, checkout and
report row. The manifest, checkout files, compiler and SDK archive hashes
held across the run. The commands below include the input and SDK metadata
hashes. The raw report stays private.

This is local macOS evidence only. Since #470 the batch is
[registered](../../census/README.md#registered-second-batches). Its strict
credit awaits a certified Linux census. These comparisons
do not measure native dispatch.

## Selection and manual review

The pool is the 224 `zend-bugs-low` candidates that remained after the
[first batch](../zend-bugs-low/README.md). Its expanded `--list` output
has SHA-256
`c37f89cf1da5ed5fa0d2b5bb5fa4b567653f9f07531eee2d7b384a6a4005fbe1`,
which matches the
[frozen candidate summary](../../census/candidates/php-8.4.29.candidates)
registered by #392. I rechecked the list on main after #396 merged. The
pool has 191 ready, 30 review and 3 blocked paths. None of its paths
appears in another manifest, including the
[second high batch](../zend-bugs-high-2/php-8.4.29.sha256).

The first 18 pool paths are the first batch's deferrals. They stay
deferred for the reasons that batch lists. The other 206 paths come after
`bug39825.phpt` in inventory order. I reviewed them in that order and
stopped at the 160th selected test, `bug52940.phpt`. This covered 172
paths, from `bug39944.phpt` to `bug52940.phpt`. The 34 paths from
`bug53305.phpt` to `bug55825.phpt` were not reviewed. I deferred the
following 12 paths before execution. Names omit `.phpt`.

| Reason | Files |
| --- | --- |
| Evaluated PHP source | `bug43128`, `bug47714` |
| Includes a fixture | `bug46665` |
| Writes a file | `bug52508` |
| Runs a PHP subprocess (blocked: readline) | `bug40236` |
| Uses `__halt_compiler()` | `bug48930` |
| SKIPIF requires a 32-bit build | `bug46701` |
| Exhausts an 8 MiB `memory_limit` | `bug40770` |
| INI outside the embedded profile: highlight colours, `arg_separator.output` | `bug42767`, `bug46811` |
| INI outside the embedded profile: OPcache (blocked) | `bug43450` |
| Declares `simplexml` in EXTENSIONS | `bug43918` |

I read every selected program before freezing the
[manifest](php-8.4.29.sha256). Each file has TEST, FILE and one
expectation (89 EXPECT and 71 EXPECTF). Two also have CREDITS. Three have
INI with keys accepted by the embedded runtime profile:

- `memory_limit=128M` for `bug40261`, which fills 100,000 small arrays
  and does not approach the limit.
- `precision=16` for `bug45877`.
- `error_reporting=-1` for `bug51394`.

The programs use fixed inputs and SDK built-ins, including SPL,
Reflection, `debug_backtrace()`, `array_multisort()` and a
user stream wrapper with no backing file (`bug41421`). The largest loops
build 100,000 arrays (`bug40261`), concatenate a 2 MB string
(`bug44069`) or create 3,000 objects in a destructor (`bug47353`).
`bug42798` calls `exit()` inside an autoloader. Shutdown functions and
exception handlers only print fixed strings or report errors. No selected
test needs external files, processes or network access.

The cases cover references and returns by reference, array pointers,
magic methods and `__callStatic()`, self-referencing and namespaced
constants, namespace resolution and imports, callable strings and
deprecated `parent::`/`self::` callables, destructors and exceptions
while passing arguments, and string offsets.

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
scratch=$(mktemp -d /private/tmp/zend-bugs-low-2.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-bugs-low-2/php-8.4.29.sha256
report="${PRIVATE:?}/zend-bugs-low-2.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
cd7f5c253148f59936e5fa409d2e4cc4765057d512f8491e701e5ee7ad32f5b5  $manifest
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
