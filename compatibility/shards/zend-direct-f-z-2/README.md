# PHP 8.4.29 direct Zend tests, F to Z, second batch

**110 of 160 tests matched stock in all three modes.** Stock PHP met all
160 expectations and `phpc run` matched every stock result. The relocatable
VM and linked embedded program each matched stock exit status, stdout and
stderr on the same 110 tests under the
[driver's path rules](../../README.md#reading-results).

The driver exited 1 with 50 strict failures. No cases were skipped,
unsupported by the driver or timed out. One failure matched its
expectation but not the stock transcript.

| Stock exit | Selected | Strict passes | Failed before VM and embedded execution | Script read failures | Expectation-only matches |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0 | 110 | 89 | 0 | 20 | 1 |
| 255 | 50 | 21 | 29 | 0 | 0 |

## Diagnostics

For 29 tests, pack exited 255 without a bundle and matched the stock
diagnostic exactly. The embedded link step also exited 255 with the same
reported output. Neither target executed. The [verdict rules](../../verdicts.py)
require a VM-only failure for `EXPECTED_REJECTION`, so all 29 remain
`FAIL`. The table lists stems under `Zend/tests/` and uses inclusive ranges.

| Stock diagnostic | Cases |
| --- | --- |
| Parse error (11) | `numeric_literal_separator_002` through `009`, `oct_whitespace`, `real_cast` (removed cast), `short_echo_as_identifier` |
| Incompatible method declaration (8) | `objects_002` through `objects_008`, `oss-fuzz-465488618` |
| Declaration collides with an import (3) | `name_collision_07` through `09` |
| Reference to a nullsafe chain (3) | `oss-fuzz-69765`, `oss_fuzz_60011_1`, `oss_fuzz_60011_2` |
| Reserved class or trait name (3) | `special_name_error2`, `special_name_error3`, `static_in_trait_insteadof_list` |
| Invalid class name in a constant expression (1) | `oss_fuzz_59764` |

Twenty tests open their own script with `fopen(__FILE__, 'r')` and use the
stream only as a value. In both relocated targets `fopen()` failed and
printed a warning where stock printed the next expected line. Eighteen
then kept exit 0 and failed their expectations. `017` and
`get_resource_id` exited 255. The [script read audit](#script-read-audit)
lists the cases, shows that none reads, seeks or inspects the file, and
corrects the cause given when the batch merged: deleting the staged entry
is not what makes the open fail. These reads were reviewed as safe before
execution and stay in the manifest.

`magic_const_in_global_scope` dumps `__FILE__` and `__DIR__`. Both targets
matched the `EXPECTF` pattern, but the first string differed from stock:
stock printed `string(101)` and both targets printed `string(41)`. This
is consistent with the shorter runtime path in relocated targets reported
for the [first F to Z batch](../zend-direct-f-z/README.md#diagnostics) and
the [closure dump follow-up](https://github.com/nWidart/phpc/issues/308).
The driver reports `EXPECTATION_MATCH` and keeps the case as a strict
failure.

The 21 strict passes with exit 255 raised errors during execution or
class linking. They covered class, interface and trait redeclaration
(`name_collision_01` through `06`), unsupported array operands
(`mul_001`, `not_002`), interface misuse (`objects_012`, `013`, `014`),
private property access (`objects_017`), parameter type errors
(`objects_022`), invalid method names (`objects_025`), `$this` outside
object context (`objects_026`), undeclared static properties
(`objects_029`, `030`), `parent` without a parent class
(`parent_class_name_without_parent`), and uncaught errors from fuzzer
regressions (`oss_fuzz_438780145`, `oss_fuzz_456317305`,
`oss_fuzz_60441`).

## Script read audit

**All 20 opens are handle-only.** None of the programs reads bytes, seeks,
asks for metadata or includes its own file. Each needs only a successful
read-only open of `__FILE__` that yields a resource of type `stream`. Every
case still fails and earns no credit.

| Output | Cases | What a strict match needs |
| --- | ---: | --- |
| Opaque value | 10 | A truthy stream resource: `008`, `gc_034`, `get_resource_id`, `isset_str_offset`, `offset_bool`, `offset_long`, `offset_null`, `offset_string`, `settype_bool`, `settype_null` |
| Resource type | 1 | `017` prints `stream`, then `Unknown` after `fclose()` |
| Resource number | 9 | `019`, `offset_array`, `resource_key` and `settype_array`, `settype_double`, `settype_int`, `settype_object`, `settype_resource`, `settype_string` print the number. The frozen stock excerpts show 5 for `019`, `offset_array`, `resource_key` and `settype_int`. |

`get_resource_id` and `017` also call `fclose()`, and both relocated
targets exited 255 for them. `019` also opens `__DIR__` as a directory and
prints that resource. No case reads the directory.

### Cause

Relocated targets compile the entry as `/__phpc__/Zend/tests/<name>.php`,
so `__FILE__` names a virtual path. The runtime's
[virtual path overlay](../../../src/vfs.c) replaces the `file` wrapper. It
answers stat and directory calls from the path index, but opens only
non-code assets. A compiled module has no source stream, so its `fopen()`
fails whether or not the staged entry still exists. The
[bundle guide](https://nwidart.github.io/phpc/guides/bundles/#virtual-paths-and-autoloading)
documents this: PHP source reads under a virtual path need physical files.
The driver translates `/__phpc__` to the staged root before it compares
output, so the frozen excerpts show the staged path in the warning. The
excerpts end inside the warning text, so they do not show the reason PHP
printed. This cause comes from reading the source. It was not confirmed by
a run.

### Routes to Linux certification

When this audit was written, the [certificate check](../../ci/certify.py)
accepted a reviewed strict failure only as `expectation_only` or
`harness_error`. These 20 rows are neither, so registering this manifest
would have marked them unexpected and stopped the Linux gate. The
separate reporting route below now exists for Linux: see
[Linux pins](#linux-pins).

- `--local` and `--files` give PHP the real file. Both bundles keep the
  original bytes readable, so neither supports a source-free certificate.
- Deferring the 20 paths would hide genuine runtime differences that this
  shard already reports.
- Separate diagnostic reporting is the smallest change that keeps the gate
  strict. A reviewed table of these 20 paths could accept only the shape
  [`audit.py`](audit.py) checks: `run` passes, both targets fail with the
  same reason, the warning names the case's own entry under the staged root,
  and the target exit matches the pin. That shape rests on excerpts, so
  [complete transcripts](#complete-transcripts-for-the-script-reads) bind
  each whole failure as well. The certificate would count them as
  failures, never as passes. This needs a new outcome in the certificate
  and the registry, which this audit does not add.
- A runtime fix could give a compiled module a read-only handle without its
  bytes. It would need to refuse every read, seek and metadata call, keep
  `stream` as the resource type and allocate the same resource numbers as
  stock CLI. That could earn strict passes for the 10 value cases. The type
  case and the 9 number cases also need evidence that the targets allocate
  the same numbers as stock. That fix changes the runtime and is out of
  scope here.

### Check the evidence

Run from the repository root with Python 3.9+. Without inputs the tests use
synthetic controls only. `PHP_SRC` points to a trusted php-8.4.29 checkout.
`SCRIPT_READ_REPORT` points to the private relocatable report from the run
above. The audit never runs PHP or phpc and prints no source bytes or host
paths.

~~~sh
python3 -B compatibility/shards/zend-direct-f-z-2/test_audit.py
PHP_SRC="$PHP_SRC" SCRIPT_READ_REPORT="$PRIVATE/zend-direct-f-z-2.json" \
  python3 -B compatibility/shards/zend-direct-f-z-2/test_audit.py
python3 -B compatibility/shards/zend-direct-f-z-2/audit.py \
  --php-src "$PHP_SRC" --report "$PRIVATE/zend-direct-f-z-2.json"
~~~

The source audit checks each file's SHA-256 against the manifest. It
accepts a FILE section only with exactly one read-only open of `__FILE__`,
no other `__FILE__` or `__DIR__` use except `019`'s `opendir()`, and calls
drawn only from the functions these 20 programs use or declare. Any reader,
seek, metadata call, file class, include or dynamic call fails the check.
The expectation must carry each pinned type or number line, and the value
cases must print no resource. The report audit requires exactly these 20
rows to fail with a `fopen()` warning. The allowlist covers only these
programs. It is not a general proof for other tests.

In the tagged tree, 200 parsed FILE sections call `fopen(__FILE__, 'r')`.
This manifest holds 20 of them. The only other registered match,
`ext/tokenizer/tests/token_get_all_variation12`, has the call inside a
string that it tokenizes.

## Frozen SDK result

The offline run on 2026-12-20 used macOS 27.2.1 arm64, the [driver](../../phpt.py)
at `ddb290236b53a8eef0f212b61550850c02de54b5`, compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` and the full
`phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS. It ran once, at
nice 15 with one job, a 30-second timeout and no automatic extensions,
from 02:33 to 02:38 UTC on a shared host with load average near 3
(one-minute) and 5 (five-minute) at the start. This report makes no
timing claims. Each whole-file SHA-256 matched the tagged blob, the
inventory, the checkout, the candidate list and the report row. The
manifest, checkout files, compiler and SDK archive hashes held across the
run. The commands below include the input and SDK metadata hashes. The raw
report and the review log stay private.

This is local macOS evidence only. Since #470 the batch is
[registered](../../census/README.md#registered-second-batches). Its strict
credit awaits a certified Linux census. These comparisons
do not measure native dispatch.

## Selection and manual review

The pool is the 445 `zend-direct-f-z` candidates that remained after the
[first batch](../zend-direct-f-z/README.md). Its expanded `--list` output
has SHA-256
`eb23c46d734dd50baad05b214134a98ca001c3d5514a5b49e9b45fb3258af46c`,
which matches the
[frozen candidate summary](../../census/candidates/php-8.4.29.candidates)
registered by #392. I rechecked the list on main at `ddb2902`. The pool
has 220 ready, 207 review and 18 blocked paths. None of the selected paths
appears in another manifest.

I reviewed the pool in inventory order across all three tiers. The 35
first-batch deferrals stay deferred for the reasons that batch lists; 33
of them fall inside the reviewed range. I stopped at the 160th selected
test, `static_variables_global_2`. This covered 358 paths, from `008.phpt`
to `static_variables_global_2.phpt`. The 87 paths from
`static_variables_recursive.phpt` onward were not reviewed and stay
unclaimed for a later shard. I deferred the following 165 paths before
execution. Names omit `.phpt`.

| Reason | Count | Files |
| --- | ---: | --- |
| Memory exhaustion or memory-limit probes | 62 | 58 `oom_*` tests, which are all reviewed ones except the two first-batch deferrals, `oom_hard_limit_exceeded`, `oom_interrupt` and `oom_soft_limit_in_callback`; `memory_get_peak_usage` and `memory_reset_peak_usage` (`memory_limit=-1`, blocked), `memory_limit_gc_cached_chunks`, `object_gc_in_shutdown` |
| Includes a fixture or resolves an include path | 37 | `014`, `first_class_callable_015`, `globals_004`, `heredoc_001` through `008`, `heredoc_011`, `list_keyed_evaluation_order`, `list_keyed_evaluation_order_nested`, `no_early_binding_if_already_declared`, `nowdoc_001` through `008`, `nowdoc_011`, `nowdoc_012`, `ns_022`, `ns_027`, `ns_028`, `ns_065`, `ns_066`, `ns_067`, `ns_069`, `include_fail_during_read`, `include_stat_is_quiet`, `oss_fuzz_64209`, `require_once_warning_to_exception`, `require_parse_exception` |
| Garbage collector state or cycle collection | 35 | `gc_004` through `gc_024`, `gc_027` through `gc_031`, `gc_033`, `gc_035` through `gc_039`, `gc_041`, `gc_045`, `gc_047`, `gc_049`, `gc_054` (ranges cover existing files) |
| Requires `zend_test` (blocked) | 9 | `inherit_internal_static`, `internal_class_variance`, `iterable_or_null`, `number_or_str_zpp`, `oom_hard_limit_exceeded`, `oom_soft_limit_in_callback`, `overloaded_func_001`, `overloaded_func_002`, `singleton_array` |
| INI outside the embedded profile | 9 | `globals_001` through `003` (`variables_order`), `ignore_repeated_errors`, `ignore_repeated_source`, `nowdoc_013`, `nowdoc_014` (highlight colours), `ns_026` (OPcache), `oss_fuzz_60741` (`open_basedir`) |
| Evaluated PHP source | 3 | `is_a`, `operator_unsupported_types`, `runtime_compile_time_binary_operands` |
| SKIPIF requires a 32-bit build | 3 | `hex_overflow_32bit`, `int_overflow_32bit`, `int_underflow_32bit` |
| Declares `mbstring` in EXTENSIONS | 2 | `GHSA-wm6j-2649-pv75`, `ns_086` |
| Runs a subprocess or signal | 2 | `new_oom`, `oom_interrupt` |
| Reads `__HALT_COMPILER()` data or writes files | 2 | `halt02`, `halt_compiler2` |
| XFAIL (known stock failure) | 1 | `interface_constructor_prototype_002` |

`gc_039` also declares `mbstring`. `oom_request_parsing` also runs a CGI
subprocess. `oom_unserialize_013` also loads `zend_test`. Selected `gc_*`
tests enable the collector but never call `gc_collect_cycles()` or
`gc_status()`: `gc_025`, `gc_032`, `gc_034` and `gc_046`.

I read every selected program and its SKIPIF before freezing the
[manifest](php-8.4.29.sha256). Each file has TEST, FILE or FILE_EXTERNAL
and one expectation (69 EXPECT and 91 EXPECTF). `php_tag_only` uses
FILE_EXTERNAL; its fixture holds only `<?php`. Four have SKIPIF:
`int_overflow_64bit`, `int_underflow_64bit` and
`shift_left_overflow_range` check `PHP_INT_SIZE`, and `record_errors_001`
reads `SKIP_PRELOAD`. Thirteen have INI with keys accepted by the
embedded runtime profile:

- `zend.enable_gc=1` for `gc_025`, `gc_032` and `gc_046`.
- `error_reporting=8191` for `objects_002` through `objects_007`,
  `objects_009` and `objects_011`.
- `precision=14` for `oct_overflow` and `settype_double`.

The programs use fixed inputs and SDK built-ins, including SPL,
Reflection, lazy proxies and property hooks. Twenty open the test script
read-only, and `019` also opens its directory. `list_keyed_non_literals`
reads an inline `data:` URI. `isset_array` and `list_keyed_conversions`
use `STDIN` only as an array offset. The largest data is a 10,000-byte
method name in `objects_025`. No selected test writes files, needs other
external files, processes or network access.

The cases cover `define()`, `isset()`, `empty()` and `unset()`, integer
overflow, `goto`, keyed `list()`, magic constants and methods,
`method_exists()` and `property_exists()`, name collisions, numeric
literal separators, nowdoc syntax, object comparison and inheritance,
string and resource offsets, `settype()`, compound string operators,
static variables, and fuzzer regressions for hooks, nullsafe chains and
constant expressions.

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
scratch=$(mktemp -d /private/tmp/zend-direct-f-z-2.XXXXXXXX)
export TMPDIR="$scratch"
manifest=compatibility/shards/zend-direct-f-z-2/php-8.4.29.sha256
report="${PRIVATE:?}/zend-direct-f-z-2.json"
test ! -e "$report" && test ! -L "$report" || exit 1
cat > "$scratch/inputs" <<EOF
9dd65d14e40b5352318a6d937f3eb5777b1c1409d23ff1c82bdeba60e928796f  $manifest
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

## Complete transcripts for the script reads

**All 20 script-read cases still fail, and each failure now has complete
evidence.** A second offline run of only these 20 tests recorded a SHA-256
for each whole stock, `phpc run`, VM and embedded transcript. Every row
kept the outcome from the frozen run: stock exited 0, `run` passed, and VM
and embedded failed. 18 targets exited 0 and failed their expectations;
`017` and `get_resource_id` exited 255. No case passed or earned credit.
The [script read audit](#script-read-audit) checks the sources and the
shape of the frozen excerpts, which end inside the `fopen()` warning and
cannot show what follows it. These hashes cover every byte.

[`transcripts.py`](transcripts.py) pins the four hashes for each case and
checks a private report without reading raw output or the first-difference
excerpt. It accepts a row only in one of two shapes:

- An ordinary strict pass in all three modes, so a genuine fix keeps its
  credit. All four hashes must be present, and neither target hash may
  equal its pinned failure. A pass that still shows a reviewed failure
  transcript is a contradiction and fails the check.
- The reviewed failure: the manifest's test hash, stock exit 0, `run`
  passing, both targets failing without a pack diagnostic, a `FAIL`
  verdict, and all four hashes equal to the pins. VM and embedded are
  compared separately, even where their output is identical.

Anything else fails the check, including a changed suffix after the same
warning, another exit status, new stderr, a partial fix in one target, an
`EXPECTATION_MATCH`, a missing hash or a report without
`--transcript-digests`. The frozen report has no hashes, so the check
rejects it. Each hash replaces only the exact ephemeral staging directory,
as the [driver guide](../../README.md#reading-results) describes.

The hashes prove only that a transcript is, or is not, byte for byte the
reviewed one, apart from the staging directory. They cannot prove that a
target matched stock: targets print `/__phpc__` where stock prints the
staging path, so their hashes differ even on a pass. That comparison stays
with the driver's strict rules. The check classifies evidence. It changes no verdict, certificate or
registry, and approves no exception. Registration and Linux validation
remain separate.

### Run

The run on 2026-12-20 from 04:39:23 to 04:39:57 UTC used macOS 27.2.1
arm64 and the same inputs as the frozen run: compiler revision
`bca4c7776a4d53aad7eb1e2016a749a3db92c3ba` (binary SHA-256 `437f7660…1437`),
the full `phpc-8.4.29-darwin-aarch64-v2` SDK with PHP 8.4.29 NTS
(`libphpc.a` SHA-256 `6adb2da5…9692`, SDK metadata hash `5eb6cd4c…855b`),
one job, nice 15, a 30-second timeout, no automatic extensions and no
network. The driver was this change on `677bd06`. The host was shared,
with a one-minute load average of 4.5 at the start and 3.7 at the end. The
manifest, the 20 checkout files, the compiler and `libphpc.a` matched their
hashes before and after the run. Every mode, verdict and expectation
result matched the frozen report. The excerpts differ only where the
longer staging path, which stock prints in its own warnings, moves the
byte offset and window. The raw report stays private. This run makes no
timing claims.

### Limits

- The run was performed once. The driver tests show that hashes do not
  change with the staging directory, but this host did not repeat the
  20 cases.
- The pins hold for this macOS SDK only. Linux output, or another stock
  build, will not match until it is reviewed and pinned separately.
- A different staging path length that changes printed lengths, such as a
  `string(N)` dump of a path, would change the hash. None of these 20 prints
  one, and such a change fails closed.

### Check the evidence

Run from the repository root with Python 3.9+. The tests use synthetic
transcripts only.

~~~sh
python3 -B compatibility/shards/zend-direct-f-z-2/test_transcripts.py
python3 -B compatibility/shards/zend-direct-f-z-2/transcripts.py "$PRIVATE/transcripts.json"
~~~

To reproduce the report, follow the frozen protocol above with these
changes. Select only the 20 pinned paths, add `--transcript-digests` and
write to a new private file:

~~~sh
set -- $(python3 -B -c 'import sys; sys.path.insert(0, "compatibility/shards/zend-direct-f-z-2")
from transcripts import PINS; print(*PINS)')
test "$#" -eq 20
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
  --baseline sdk --embedded --jobs 1 --timeout 30 --transcript-digests --json "$@" \
  > "$PRIVATE/transcripts.json" || echo "Driver exit $?"
~~~

The driver exits 1 because all 20 cases fail.

## Linux probe

The macOS pins above say nothing about Linux. [`probe.py`](probe.py) collects
the same complete-transcript evidence on the Linux ARM64 runner that the
[targeted check](../../ci/targeted.md#source-read-probe) uses. It runs only
when the tested merge changes one of its inputs: a file in this directory
other than Markdown, the driver (`compatibility/phpt.py`,
`compatibility/match.php`), the report check (`compatibility/ci/compare.py`),
`compatibility/ci/targeted.py`, the runtime overlay in `src/vfs.c`, the Linux
SDK Dockerfile or `targeted.yml`. Shared compiler inputs do not trigger it,
so most PRs skip it.

The probe verifies the PHP 8.4.29 tag against the frozen inventory and
requires each of the 20 files to match both the release and this shard's
manifest. It stages only those 20 files and runs the driver once with
`--baseline sdk --embedded --transcript-digests`, two jobs and a 45-second
timeout, in the same network-disabled, read-only, unprivileged container as
the targeted sample. It then checks the report with the shared
[report check](../../ci/compare.py), the compiler revision, the
`phpc-8.4.29-linux-aarch64-v2` SDK and a Linux arm64 runtime.

It publishes `compatibility-php-source-read-probe/source-read-probe.json`.
The file is built field by field and checked against a closed schema
before upload:

- `revision`, `scope` (the changed inputs), `manifest_sha256` and
  `php_release` (tag and commit).
- `identity`: compiler revision and binary SHA-256, SDK version with its
  `libphpc.a`, registry and producer hashes, and stock PHP version, OS,
  machine and binary hash.
- `cases`: for each of the 20 paths in sorted order, the test hash, the
  driver status and verdict, the three mode results, any pack diagnostic,
  the four transcript digests, the exit codes and `macos_pin`, which says
  for each stage whether the digest equals the macOS pin.
- `counts`: cases, complete cases, statuses, mode results, digests equal
  to the macOS pins, strict passes and `credited`, which is always 0.
  `credit` is always `none`.

Exit codes come from structured fields and the driver's exact
`<mode> exit N (stock M)` and stream-difference forms. A mode that passed
exited like stock. Any other form, or a stage without a digest, gives
`null`. The file never contains the driver's reason, excerpts, paths, host
names or other free text. A setup, driver or validation error writes
`status: error` with a fixed `reason` code (`setup`, `driver` or
`evidence`) and no cases. The job log prints the same fixed reason, never
the exception text. The probe discards the driver's stderr, which can
quote transcripts and paths. The targeted sample keeps its own log as before.

`status: complete` means only that all 20 rows ran every stage and kept all
four digests and known exit codes. A stage without a digest or a known exit
makes its case and the run incomplete. Before upload, the schema check
recomputes each case's completeness, its `macos_pin` values from its
digests, its status against the mode results, the exact sorted case list
and every count. It rejects any summary whose stored values differ. It does not mean that PHP agreed: the per-case status still
says FAIL for each failure. A missing digest or mode makes the run
`incomplete`. An incomplete or failed probe fails the targeted job, which
still uploads `targeted.json` first. A complete probe with 20 failures does
not. The probe never runs [`transcripts.py`](transcripts.py), never treats
equality with a macOS pin as acceptance and changes no sample, gate,
certificate, registry or census rule. The reviewed Linux pins are
described in [Linux pins](#linux-pins).

Check the probe offline. The tests use synthetic reports only and never
start PHP, phpc or Docker:

~~~sh
python3 -B compatibility/shards/zend-direct-f-z-2/test_probe.py
~~~

To reproduce on a Linux ARM64 host, build the `phpc-census` image from a
tested two-parent merge as the targeted guide describes, clone the
`php-8.4.29` tag and run:

~~~sh
python3 -B compatibility/shards/zend-direct-f-z-2/probe.py scope "$(git rev-parse HEAD)"
python3 -B compatibility/shards/zend-direct-f-z-2/probe.py run /path/to/php-src \
  "$(git rev-parse HEAD)" /tmp/source-read-probe.json
~~~

## Linux pins

Two independent Linux ARM64 runs produced the evidence for these pins:

- #449: the source-read probe at tested merge
  `da5c63440e8d75571f45fc7694518da787d774da`, 20 cases, 2 jobs, 45 s
  timeout
- #453: the second-batch probe at tested merge
  `ff215ea048f887ea8d52f7b54a132b2de52716bd`, the whole batch under the
  census policy, 1 job, 30 s timeout

Both runs used the `phpc-8.4.29-linux-aarch64-v2` SDK and the same phpc
binary (`d10f5bd8…`). The `libphpc.a` and stock PHP binary hashes differ
between the two images. Both artifacts pass their own schema checks. For
each of the 20 cases, they agree on all four digests, on the test hash
recorded in the shard manifest, on stock exit 0, on `run` passing and on
both targets failing. Neither run has a pack diagnostic. #453 classifies
exactly these 20 rows as `comparison_failure`. The Linux digests equal the
macOS pins in `transcripts.py`, except stock and run for
`Zend/tests/017.phpt`.

`KNOWN_FAILURES` in [evidence.py](../../census/evidence.py) pins these
Linux digests. The census then reports each exact failure as a known
`comparison_failure`: it keeps its failed modes and its place in the tested
denominator, earns no credit, and no longer counts as unexpected. Any
other transcript or result blocks as before. A genuine fix keeps its
strict pass. See
[known Linux comparison failures](../../census/README.md#known-linux-comparison-failures)
for the exact rule. Since #470 this shard is registered.

The two artifacts stay private. To compare them with the pins, put
`source-read-probe.json` and `second-batches.json` in one directory and run:

~~~sh
PHPC_KNOWN_FAILURE_ARTIFACTS=/path/to/artifacts \
  python3 -B compatibility/ci/test_known_failures.py
~~~
