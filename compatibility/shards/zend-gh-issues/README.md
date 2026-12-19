# PHP 8.4.29 Zend GitHub issue regressions

**150 of 160 tests matched stock in all three modes.** Stock PHP met all
160 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each matched stock exit status, stdout and
stderr in the same 150 tests under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 10 strict failures. Seven failed before VM and
embedded execution. Three ran in both targets and failed strict comparison,
but matched the test expectation. No cases were skipped, unsupported by
the driver or timed out.

| Stock exit | Selected | Strict passes | Failed before VM and embedded execution | Expectation-only matches |
| --- | ---: | ---: | ---: | ---: |
| 0 | 122 | 121 | 0 | 1 |
| 255 | 38 | 29 | 7 | 2 |

## Diagnostics

For seven tests, pack exited 255 without a bundle and matched the stock
compile-time diagnostic exactly. The embedded link step also exited 255
with the same reported output. Neither target executed. The
[verdict rules](../../verdicts.py) require a VM-only failure for
`EXPECTED_REJECTION`, so all seven remain `FAIL`. Stems are under
`Zend/tests/`.

| Stock diagnostic | Cases |
| --- | --- |
| Invalid anonymous class modifiers (4) | `gh10377_1`, `gh10377_2`, `gh10377_3`, `gh10377_4` |
| Empty array element in an attribute argument (2) | `gh9138`, `gh9138_2` |
| `list()` as a standalone expression (1) | `gh11320_3` |

In `gh15907`, `gh16293_002` and `gh16799`, an error or assertion callback
received the entry path as a string argument and the uncaught exception
printed it in a stack trace. Stock PHP printed the first 15 bytes of the
staged physical path, `'/private/tmp/ze...'`. The VM and embedded program
print the virtual entry path under `/__phpc__` instead. The first stdout
difference in both targets was inside that shortened argument.

The report holds only the driver's difference sample, not raw target
output. Before it records a difference, the
[driver's path translation](../../README.md#reading-results) in
`compare()` replaces each `/__phpc__` root in target output with the
case's temporary work directory. The recorded target sample therefore
shows that directory followed by the target's remaining bytes. Its length
depends on the temporary root. It does not show the raw argument or the
length at which the targets shorten string arguments, and this run does
not establish either. Both outputs matched the EXPECTF patterns, so the
verdict is `EXPECTATION_MATCH`, but the strict status is `FAIL`.
`gh16293_002` exited 0; the other two exited 255.

The 29 strict passes with exit 255 exercised errors during execution
or class linking. They covered uncaught exceptions with call-site line
numbers across multi-line calls (`gh8810_1` through `gh8810_7`), enum
interface errors (`gh7792_1` through `gh7792_5`), trait method
compatibility (`gh14009_002`), constant-expression errors (`gh10356`,
`gh10486`, `gh10486_2`, `gh10709_3`, `gh8821`), exception-handler and
shutdown order (`gh10695_3`, `gh10695_4`), `E_USER_ERROR` and anonymous
class names (`gh13097_a`, `gh13097_b`), internal callback traces
(`gh14003`), and generators that throw through `yield from` or are
force-closed (`gh15275-003` through `gh15275-006`, `gh24989_uncaught`,
`gh9916-009`).

## Frozen SDK result

The offline run on 2026-12-19 used macOS 27.2.1 arm64, the repository
tree at `7339e8f4ae7ac97a55ac6b713748094d94d7f099` (driver last changed in
`0c62e67bd6a7c419470f1b09fca24ec49dcf5d0f`), compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It ran one job
with a 30-second timeout and no automatic extensions. Each whole-file
SHA-256 matched the tagged blob, inventory, checkout and report row. The
manifest, checkout files, compiler and SDK archive hashes held across the
run. The commands below include the input and SDK metadata hashes. The raw
report stays private.

This is local evidence only. Registration and Linux validation await
independent review. The published census is unchanged. These comparisons
do not measure native dispatch.

## Selection and manual review

The candidate pool is the `zend-gh-issues` scope of the PHP 8.4 coverage
map from #322 at `53a1c40`: 207 paths under `Zend/tests/` named after
php-src GitHub issues (`gh*.phpt`), each with a whole-file SHA-256 and a
static tier. I used the
[release inventory](../../census/README.md#verify-the-inventory) for php-src
tag `php-8.4.29` (`7d70f887545452179c543abf44c97d643498f62d`). No pool path
appears in the upstream, stdlib or other shard manifests.

I read every executable section of all 170 `ready` paths before
execution and checked the sections, dependencies and flags of the 37
`review` and `blocked` paths that decided their deferral. Static tiers served only as
hints. I deferred 47 paths and kept all 160 remaining paths in inventory
order, which stays within the 160-test cap. Names omit `.phpt`.

| Reason | Files |
| --- | --- |
| Evaluated PHP source | `gh10634`, `gh13931`, `gh20183_001`, `gh20183_002`, `gh7771_3`, `gh8841`, `gh9407` |
| Allocation or garbage-collector stress (30,000 WeakMap entries; `precision` set to 1,100,000,000) | `gh13569`, `gh15712` |
| Passes a relative file name to `getimagesize()` | `gh17162` |
| Requires zend_test | `gh10072`, `gh10072-2`, `gh10346`, `gh10469`, `gh14626`, `gh18756`, `gh19543-001`, `gh19543-002` |
| Request body sections or OPcache INI directives | `gh11138`, `gh12366` |
| Memory limits, out-of-memory fatals or stack exhaustion | `gh11189`, `gh11189_1`, `gh12073`, `gh18572`, `gh23088` |
| Garbage-collector threshold global state | `gh13670_001`, `gh13670_002`, `gh13670_003` |
| INI sections, OPcache or multibyte source encoding | `gh11580`, `gh16508`, `gh16630`, `gh7900` |
| Additional include or require fixtures | `gh10232`, `gh11108`, `gh16509`, `gh7771_1`, `gh7771_2` |
| User stream wrappers | `gh11735_1`, `gh11735_2`, `gh19844`, `gh8548`, `gh8548_2` |
| Inspects the entry path through `__FILE__` | `gh11320_2`, `gh9136`, `gh9136_2` |
| SKIPIF sections with lazy-object or integer-size guards | `gh19305-003`, `gh19679` |

Each selected file has only TEST, FILE, one expectation and optional
CREDITS: 95 EXPECT and 65 EXPECTF, seven with CREDITS. The programs use
fixed inputs and SDK built-ins, including SPL, Reflection and JSON. Shutdown
functions, destructors and exception handlers only print fixed strings or
values. Fibers suspend a fixed number of times and are destroyed at
shutdown or by explicit `gc_collect_cycles()`. The foreach and rehash
cases loop at most 64 times. No selected test reads files, starts
processes or uses the network.

The cases cover by-reference foreach over arrays that change during
iteration, exception and shutdown handler order, constant-expression
evaluation, trait and enum inheritance errors, property hooks, generators
and `yield from` inside fibers, destructor and cycle collection order,
and line numbers in stack traces.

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
scratch=$(mktemp -d /private/tmp/zend-gh-issues.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-gh-issues/php-8.4.29.sha256
report="${PRIVATE:?}/zend-gh-issues.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
21a11c8a1c416e1f7869a79325bbbb065a1bded7c79b8288b304d0e95c03aeff  $manifest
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
