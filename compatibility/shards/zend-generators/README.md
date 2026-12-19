# Zend generators and fibers on PHP 8.4.29

**152 of 156 tests passed all three comparisons.** Stock PHP met every
expectation and `phpc run` matched stock on all 156. The relocatable VM
and linked embedded executable each matched 152 tests, differed on one
closure dump and could not run three invalid programs. The
[manifest](php-8.4.29.sha256) retains all 156 paths.

## Frozen SDK result

| Area | Strict pass, exit 0 | Strict pass, exit 255 | Expectation only | Pack and link failed |
| --- | ---: | ---: | ---: | ---: |
| Fibers | 23 | 25 | 0 | 0 |
| Generators | 86 | 18 | 1 | 3 |
| Total | 109 | 43 | 1 | 3 |

Strict passes matched stock exit status, stdout and stderr under the
[driver's path rules](../../README.md#reading-results). The 43 matching
fatal exits include invalid fiber transitions, exceptions during unwinding
and attempts to resume a running generator. The driver exited 1 with four
strict failures and no skips, unsupported cases, timeouts or signals.

All four failures are under `Zend/tests/generators/`.

- `generator_closure_collection.phpt` dumps a closure held by a generator.
  VM and embedded first differed from stock at stdout byte offset 46.
  Stock printed `string(110)` for the closure name. Both virtual targets
  printed `string(54)`, the byte length of
  `{closure:/__phpc__/generator_closure_collection.php:3}`. The driver
  translates the path but preserves the printed length. The physical
  length depends on the temporary directory. All modes exited 0 with
  matching stderr. Both differing transcripts satisfied `EXPECTF`, so
  the verdict is `EXPECTATION_MATCH`.
- `errors/generator_extend_error.phpt` tries to extend the final Generator
  class. `errors/yield_outside_function_error.phpt` uses `yield` at file
  scope. `yield_from_by_reference.phpt` delegates inside a by-reference
  generator. In all three cases, VM packing exited 255 with the exact stock
  diagnostic and no bundle (`pack_diagnostic=MATCH`). Embedded linking
  also exited 255. Neither target executed. The additional link failures
  rule out `EXPECTED_REJECTION`. These three verdicts remain `FAIL` and
  count as `harness_error` under the [census rules](../../census/README.md#read-the-counts).

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `119220217ddfbcbe7d8a23659d188b66b1f76120` and compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. Stock, run and VM used
the PHP 8.4.29 NTS CLI from `phpc-8.4.29-darwin-aarch64-v2`. Embedded used
the same SDK with its full registry. The manifest, compiler and archive
hashes below matched before and after the run. The report matched the
full SDK fingerprint and all 156 pins. This sample measures behavior on
this build only. It does not establish native dispatch. Registration and
Linux verification remain separate work.

## Selection and review

I fixed the rule and staged the [manifest](php-8.4.29.sha256) before
running any test. Each pin covers the complete PHPT at php-src tag
`php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). I checked
the original Git blobs against the [release inventory](../../census/README.md#verify-the-inventory)
and verified the checkout bytes.

Start with every PHPT under `Zend/tests/fibers/` and
`Zend/tests/generators/`, including subdirectories. Remove paths
claimed by the [twelve registered selections](../../census/README.md#twelve-report-snapshot).
For a bounded review focused on named behaviors, omit basenames starting
with `bug`, `gh`, `oss-fuzz-` or `destructors_`, then files larger than
1,100 bytes, then basenames starting with `backtrace` or `debug-backtrace`.
The last filter leaves tests like `yield_from_backtrace.phpt` that focus
on delegation. Match prefixes case-sensitively and keep inventory order.

| Directory | Total | Claimed | Numbered series | Over 1,100 bytes | Backtrace prefixes | Deferred | Pinned |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `fibers/` | 101 | 3 | 37 | 4 | 3 | 6 | 48 |
| `generators/` | 162 | 3 | 42 | 6 | 2 | 1 | 108 |
| Total | 263 | 6 | 79 | 10 | 5 | 7 | 156 |

All six prior claims belong to [upstream](../../upstream/php-8.4.29.sha256).
They are `catch-then-suspend`, `get-return` and `unfinished-fiber-with-finally`
in fibers and `auto_incrementing_keys`, `basic_yield_from_proxying` and
`fibonacci` in generators. Names here omit `.phpt`.

I deferred seven resource or host probes before execution.

- The three `fibers/out-of-memory-in-*` tests check `USE_ZEND_ALLOC` in
  `SKIPIF` and intentionally exhaust a 2 MiB limit through allocation or
  recursive fiber creation.
- `fibers/signal-async` and `fibers/signal-dispatch` require PCNTL and
  POSIX, send SIGUSR1 to the process and depend on signal delivery.
- `fibers/negative_stack_size` tries to set an invalid stack size.
  I left stack configuration outside the lifecycle sample.
- `generators/yield_from_deep_recursion` requests 512 MiB and nests
  50,000 delegations.

I read every section of each selected file and checked its dependencies.
All 156 have a single `FILE` section with either `EXPECT` (89) or
`EXPECTF` (67). The only section besides these and `TEST` is the supported
`zend.enable_gc = 1` setting in `generators/gc_with_yield_from.phpt`.
There are no external fixtures, setup scripts, cleanup scripts, network
calls, filesystem operations or child processes in the selected programs.

The iterator cases use SPL from the SDK. The serialization test uses two
fixed strings naming the internal Generator class. Shutdown, tick and
destructor callbacks stay inside one process. The open-ended loops in
`send_returns_current` and `yield_without_value` suspend at each yield
and receive only two and three sends respectively. The GC stress loop
runs 10,000 iterations and argument unpacking uses 16,384 integers per call.
Passing these cases checks output and exit status only. It cannot establish
memory safety or absence of leaks.

## Reproduce offline

Use Bash at the repository root with Python 3.9+, Git supporting
`--no-lazy-fetch`, a C toolchain and macOS `sandbox-exec`. Set absolute
paths for `PHP_SRC` (trusted, stable release checkout), `PHPC` (verified
compiler), `PHPC_EMBED_RUNTIME` (matching [full SDK](../../../website/src/content/docs/guides/executable.md))
and `PRIVATE` (private directory outside the repository). Verify compiler
provenance before setting its revision. Review any changed inputs again.

The commands reconstruct the selection, check the frozen hashes and deny
network access to the driver and its children. The report may contain
local paths and diagnostics. Keep it private and use a fresh destination.

~~~sh
set -euC
umask 077
export PHPC_EMBED_RUNTIME
export PHPC_COMPILER_REVISION=bca4c7776a4d53aad7eb1e2016a749a3db92c3ba
scratch=$(mktemp -d /private/tmp/zg.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-generators/php-8.4.29.sha256
report="${PRIVATE:?}/zend-generators.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
2710d426666dd5ae8cbdffbb6cdef08b11ab5f4b5474ff23d8b8ddee8c1ff0ac  $manifest
437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437  $PHPC
6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692  $PHPC_EMBED_RUNTIME/libphpc.a
EOF
shasum -a 256 -c "$scratch/inputs"
python3 -B - "$PHP_SRC" > "$scratch/pins" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "compatibility/census")
from evidence import reviewed
from inventory import inventory

root = Path(sys.argv[1]).resolve(strict=True)
pins = inventory(root, "8.4.29")
names = ("upstream stdlib zend-calls standard-array standard-strings zend-objects "
         "date-values language-classes reflection-symbols spl-collections standard-math bcmath-values")
claimed = set().union(*(reviewed(n, "8.4.29", pins) for n in names.split()))
excluded = ("bug", "gh", "oss-fuzz-", "destructors_", "backtrace", "debug-backtrace",
            "out-of-memory", "signal-", "negative_stack_size", "yield_from_deep_recursion")
for name in sorted(pins):
    if name in claimed or not name.startswith(("Zend/tests/fibers/", "Zend/tests/generators/")):
        continue
    path = root / name
    if path.resolve(strict=True) != path or not path.is_file():
        sys.exit("Unexpected checkout entry")
    if not path.name.startswith(excluded) and path.stat().st_size <= 1100:
        print(pins[name], name, sep="  ")
PY
cmp "$manifest" "$scratch/pins"
(cd "$PHP_SRC" && shasum -a 256 -c "$scratch/pins")
set -- $(awk '{print $2}' "$scratch/pins")
test "$#" -eq 156
rc=0
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --json "$@" \
  > "$report" || rc=$?
echo "Driver exit $rc"
shasum -a 256 -c "$scratch/inputs"
python3 -B - "$scratch/pins" "$report" <<'PY'
import hashlib, json, os, sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, "compatibility/census")
from evidence import classify, decode, validate

report = decode(Path(sys.argv[2]).read_bytes())
rows = validate(report)
pins = {n: h for h, n in (s.split("  ") for s in Path(sys.argv[1]).read_text().splitlines())}
if {n: row["sha256"] for n, row in rows.items()} != pins:
    sys.exit("Report differs from frozen pins")
sdk = hashlib.sha256(json.dumps(report["sdk"], sort_keys=True).encode()).hexdigest()
if (sdk != "5eb6cd4cfd54db15dbe75c821d73e4ae474084f8afac5ad6efe3643d0341855b"
        or report["compiler_revision"] != os.environ["PHPC_COMPILER_REVISION"]
        or report["phpc_sha256"] != "437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437"
        or report["baseline"] != "sdk" or report["jobs"] != 1 or report["timeout"] != 30
        or any(report[k] for k in ("local", "files", "auto_extensions", "allow_unlimited_memory"))
        or set(report["modes"]) != {"run", "vm", "embedded"}):
    sys.exit("Different compiler, SDK or run settings")
for key in ("summary", "modes", "verdicts", "pack_diagnostics"):
    print(key, report[key])
print(Counter((n.split("/")[2], classify(r), r.get("stock_exit")) for n, r in rows.items()))
for name, row in rows.items():
    if row["status"] != "PASS":
        print(name, row["verdict"], row.get("pack_diagnostic"), row.get("expectations"))
PY
~~~

Inspect the counts even when the driver exits 0, which permits skips
and unsupported cases. Exit 1 means at least one failure or no passes.
Exit 2 indicates a selection, argument or preflight error.
