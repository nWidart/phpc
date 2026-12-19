# Filename lengths after relocation

The [probe](probe.py) revisits two [standard library discrepancies](../../stdlib/README.md#relocatable-path-discrepancy)
and five [Zend call discrepancies](../zend-calls/README.md#five-executed-differences).
All seven remain **strict failures** in the virtual VM and linked application.
Their upstream `EXPECTF` patterns allow variable lengths. A match alone
cannot tell whether PHP counted the bytes correctly. This diagnostic is
separate from the [census](../../census/README.md). Never import these rows
or count them as additional coverage.

## Check the exact transcript at each path

`phpc run` and the local VM use the physical entry. With `--files`, the
driver runs stock at the eventual `moved/files/` location, deletes that tree
and moves the bundle there before execution. The [virtual filesystem](https://nwidart.github.io/phpc/guides/compiled-bundles/#virtual-paths-and-autoloading)
exposes `/__phpc__/<entry>.php` after source removal for these single-file
programs. The [driver](../../README.md#reading-results) translates the root
for comparison. The printed decimal count still describes the original
string and differs from the physical count.

The probe checks stock against its PHPT and verifies the staging parent
and full entry suffix. It uses each pinned `EXPECTF` as a byte template,
filling **every** slot with the expected value at the physical or virtual
path. This gives a matched logical path oracle without creating files at
the virtual root. It never rewrites candidate output. For each execution,
it independently counts the raw bytes inside every `string(N)` and compares
the entire stdout with the rendered template, including object IDs, line
numbers, unrelated values and the final newline. Stderr must be empty.
Only `closure_020` exits 255. All others exit zero.

| Reviewed PHPT | Values checked | Verified virtual string lengths in dump order (bytes) |
| --- | --- | --- |
| `ext/json/tests/json_decode_exceptions.phpt` | Exception and first frame both use the same file | 12, 0, 36, 36, 11, 1 |
| `ext/reflection/tests/ReflectionClass_FileInfo_basic.phpt` | User class filename and line range, internal class false results | 44 |
| `Zend/tests/closure_020.phpt` | Method-scoped name, file, fatal error and thrown location | 20, 25 |
| `Zend/tests/closure_026.phpt` | Constructor-scoped name and file twice, with the property key between dumps | 30, 25, 1, 30, 25 |
| `Zend/tests/closure_034.phpt` | Filename inside the closure name and in its file property | 37, 25 |
| `Zend/tests/closure_035.phpt` | Outer closure name, file and recursion marker | 37, 25 |
| `Zend/tests/named_params/backtrace.phpt` | Two dumped frames, printed frame, throw site and exception trace | 23, 4, 23, 4 |

For the two file-scoped closures, `{closure:` and `:3}` add 12 bytes to
the filename. The other closure names use `foo::x()` and `foo::__construct()`
and keep their lengths across roots. The [negative controls](test_probe.py)
include a forged physical count on a virtual name that passes root
translation, a character count for UTF-8 bytes, same-size file substitutions,
altered closure and trace lines, changed unrelated strings and stray output.

## Seven-case result on 2026-12-19

PHP 8.4.29 at `7d70f887545452179c543abf44c97d643498f62d`, macOS arm64,
full v2 SDK CLI and registry, release compiler
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`. One worker, 30 seconds per
subprocess. Compiler SHA-256 `437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437`,
`libphpc.a` SHA-256 `6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692`.

The offline probe at `2d507da268ddce6ce10b54b68f47e72477edffc0` checked
748 string lengths across 238 executions. All 84 `phpc run` transcripts
matched stock exactly. Each of the 84 rows covers one case, path variant
and bundle mode. A virtual row includes both VM and embedded.

| Rows | Result |
| ---: | --- |
| 28 | Local and moved VMs matched stock exactly under the original and longer ASCII roots. |
| 21 | Under both ASCII roots and the root containing `長`, VM and embedded differed from physical stock. Both matched every byte at the virtual path. |
| 35 | Local and moved packing rejected the non-ASCII root. All modes rejected the spaced basename before target execution. |

For example, `closure_034` printed 85 bytes for its name and 73 for its
file under the original root, 81 and 69 after moving, and 37 and 25 in
both virtual executions. The non-ASCII root gave 101 and 89 in stock and
run, with the same 37 and 25 in both virtual executions.

Separate driver runs over the seven original paths confirmed seven strict
passes each for local and moved. Virtual VM and embedded each retained
seven strict failures with `EXPECTATION_MATCH`. No case skipped or was
unsupported. All four reports matched the probe's compiler hash and PHP
fingerprint. The embedded report also matched the full SDK fingerprint.

The only observed difference after successful execution was the path
representation and its byte counts. These seven cases show no runtime
defect. The smallest safe fix is to report that evidence separately and
retain the strict mismatch. Rewriting arbitrary `string(N)` prefixes could
hide incorrect PHP output. A wrong count, path, value, stream or exit
fails the probe and needs investigation. The pack and link restrictions
below still apply.

## Earlier two-case measurement on 2026-12-19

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

## Reproduce

From the repository root, use a trusted PHP source checkout, a matching
[full SDK](https://nwidart.github.io/phpc/guides/executable/) and compiler. Set `PHP_SRC`, `PHPC_EMBED_RUNTIME`
and `PHPC` to absolute paths. Use a temporary parent accepted by the
[file-backed modes](https://nwidart.github.io/phpc/guides/compiled-bundles/#keep-the-original-paths).
Keep raw JSON private. The probe verifies the existing
[stdlib](../../stdlib/upstream.sha256) and [Zend](../zend-calls/php-8.4.29.sha256)
hashes before executing the matrix serially.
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

run_seven() {
    label=$1
    expected=$2
    shift 2
    code=0
    python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
        --jobs 1 --timeout 30 --json "$@" \
        ext/json/tests/json_decode_exceptions.phpt \
        ext/reflection/tests/ReflectionClass_FileInfo_basic.phpt \
        Zend/tests/closure_020.phpt Zend/tests/closure_026.phpt \
        Zend/tests/closure_034.phpt Zend/tests/closure_035.phpt \
        Zend/tests/named_params/backtrace.phpt \
        > "$private/$label.json" || code=$?
    test "$code" -eq "$expected"
}
run_seven local 0 --local
run_seven moved 0 --files
run_seven vm 1
run_seven embedded 1 --embedded --baseline sdk
~~~

The probe records strict status, per-mode results and the driver verdict.
Its separate `diagnosis` is `exact`, `path representation` or `rejected`.
For each executed stage, `raw_equal` compares the unmodified exit, stdout
and stderr with stock. `bytes` gives the filename length and `dump_bytes`
lists the observed string lengths in order. A rejected pack or link has
no target transcript and gives no evidence of equivalence.

Only `--embedded` accepts `--baseline sdk`. The other reports say `host`
because the driver resolves the CLI from PATH. Verify that all four
`runtime` fingerprints and compiler hashes match, and that the embedded
report uses the full SDK. Check all seven rows in each failing report for
`run=PASS`, `vm=FAIL`, `embedded=FAIL` where present and
`verdict=EXPECTATION_MATCH`. Exit 1 alone cannot identify this discrepancy.
