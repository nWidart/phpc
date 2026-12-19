# Filename lengths after relocation

The two [standard library discrepancies](../../stdlib/README.md#relocatable-path-discrepancy)
remain **strict failures** in the virtual VM and linked application. Both
satisfy their upstream `EXPECTF` patterns (`EXPECTATION_MATCH`). Local and
moved file-backed bundles match stock exactly. These are repeat observations
of two existing paths. The frozen [census](../../census/README.md) stays at
144 strict passes among 146 distinct tests exercised, out of 21,720 PHPTs.
Do not import this diagnostic or add its rows to coverage.

## What PHP sees

Stock PHP dumps the absolute name of the staged **.php** file. In
`ext/json/tests/json_decode_exceptions.phpt`, both the exception's file
and the first trace frame contain that name. In
`ext/reflection/tests/ReflectionClass_FileInfo_basic.phpt`,
`ReflectionClass::getFileName()` returns it for the user class. The internal
class still returns false. PHP counts the bytes inside the quotes in
`string(N)`, including the root and separators.

`phpc run` and the local VM use the physical entry. With `--files`, the
driver runs stock at the eventual `moved/files/` location, deletes that tree
and moves the bundle there before execution. The [virtual filesystem](../../../docs/bundles.md#virtual-paths-and-autoloading)
intentionally exposes a stable name after source removal. For these entries
the root is `/__phpc__` and the module name is the basename. The
[driver](../../README.md#reading-results) translates the root in the displayed
path for comparison. The name then agrees but the printed decimal byte
count still describes the original virtual string. The patterns accept
variable lengths. Neither pattern proves the length correct.

### Measured on 2026-12-19

PHP 8.4.29 at `7d70f887545452179c543abf44c97d643498f62d`, macOS arm64,
full v2 SDK CLI and registry, release compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. One worker, 30 seconds per
subprocess. Compiler SHA-256 `437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437`,
`libphpc.a` SHA-256 `6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692`.

Each pair gives **JSON / Reflection** bytes. Stock and run agreed in every
row. Physical counts depend on the temporary directory. Both virtual
executions reported the same names and counts.

| Path variant | Stock in work tree | Local VM | Stock at moved location | Moved VM | Virtual VM and linked, each |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 117 / 131 | 117 / 131 | 109 / 117 | 109 / 117 | 36 / 44 |
| Longer root with spaces | 153 / 167 | 153 / 167 | 145 / 153 | 145 / 153 | 36 / 44 |
| Root containing `長` | 133 / 147 | Rejected | 125 / 133 | Rejected | 36 / 44 |
| Basename prefixed with `with spaces ` | 138 / 146 | Rejected | 145 / 153 | Rejected | Rejected |

The UTF-8 component `長` contributes three bytes. Local and moved packing
reject this root with `invalid local root`. Spaces are allowed in physical
roots. A space in the module basename fails all three pack commands and
embedded linking with `invalid relative PHP module name`. Those attempts
produced no candidate filename. The basename experiment uses temporary
copies with unchanged PHPT bytes and a shorter directory layout.

## Proposed logical-path check

Keep this diagnostic separate from strict comparison. For these two reviewed
dumps only, check the following before calling the logical names equivalent.

1. Require stock to match its PHPT. Check the physical staging root and full
   expected suffix. Require each executed mode to exit zero with empty stderr.
2. Check both JSON fields and the single Reflection field in the raw bytes.
   Require the exact physical name in run and file-backed modes, and the exact
   `/__phpc__/<entry>` in virtual modes. Both roots must identify the same
   relative module. Never accept an arbitrary path with the right basename.
3. Independently validate every printed count against that field's **own raw
   bytes** before any translation. Require all remaining output bytes to
   agree, including line numbers and unrelated string lengths.
4. Preserve each strict verdict. A pack or link rejection gives no evidence
   of logical equivalence.

The [negative controls](test_probe.py) include a virtual name falsely
reporting the physical byte count. Translating its root alone could hide
the error. The diagnostic rejects it, a character count in the second JSON
field and a same-length substitution of the wrong path.

## Reproduce

From the repository root, use a trusted PHP source checkout, a matching
[full SDK](../../../docs/embedded.md) and compiler. Set `PHP_SRC`, `PHPC_EMBED_RUNTIME`
and `PHPC` to absolute paths. Use a temporary parent accepted by the
[file-backed modes](../../../docs/bundles.md#keep-the-original-paths).
Keep raw JSON private. The [probe](probe.py) verifies the two existing
[stdlib hashes](../../stdlib/upstream.sha256) before executing the matrix.
It uses the driver's raw observations and exits zero only when it reproduces
the strict outcomes, checks the dumps and confirms the expected rejections.

~~~sh
set -eu
umask 077
export PATH="$PHPC_EMBED_RUNTIME/bin:$PATH"
dir=compatibility/shards/path-identity
private=$(mktemp -d)
python3 -B -m unittest discover -s "$dir"
python3 -B "$dir/probe.py" --php-src "$PHP_SRC" --phpc "$PHPC" > "$private/observations.json"

run_pair() {
    label=$1
    expected=$2
    shift 2
    code=0
    python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
        --jobs 1 --timeout 30 --json "$@" \
        ext/json/tests/json_decode_exceptions.phpt \
        ext/reflection/tests/ReflectionClass_FileInfo_basic.phpt \
        > "$private/$label.json" || code=$?
    test "$code" -eq "$expected"
}
run_pair local 0 --local
run_pair moved 0 --files
run_pair vm 1
run_pair embedded 1 --embedded --baseline sdk
~~~

Only `--embedded` accepts `--baseline sdk`. The other reports say `host`
because the driver resolves the CLI from PATH. Verify that all four
`runtime` fingerprints and compiler hashes match, and that the embedded
report uses the full SDK. Check both rows in each failing report for
`run=PASS`, `vm=FAIL`, `embedded=FAIL` where present and
`verdict=EXPECTATION_MATCH`. Exit 1 alone cannot identify this discrepancy.
