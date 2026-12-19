# Truncated path arguments in relocated stack traces

The [probe](probe.py) revisits three strict failures from the Zend bug
shards: `bug29896` from [below 60000](../zend-bugs-low/README.md#diagnostics)
and `bug61767` and `bug64960` from [60000 and above](../zend-bugs-high/README.md#diagnostics).
Each prints a stack trace whose third argument is the script path. Zend
cuts that string to 15 bytes and adds `...`. All three remain **strict
failures** in the virtual VM and linked application. This diagnostic is
separate from the [census](../../census/README.md). Never import these rows
or count them as additional coverage.

The earlier shard reports saw longer prefixes in the relocated targets but
did not verify the runtime paths. This probe confirms that the VM and the
embedded program cut the virtual path `/__phpc__/<entry>.php` correctly. The
longer prefix appears only after the driver translates `/__phpc__` back to
the work directory.

## Check the raw transcript at each path

`phpc run` and the local VM use the physical entry. With `--files`, the
driver runs stock at the eventual `moved/files/` location, deletes that
tree and moves the bundle there before execution. The
[virtual filesystem](https://nwidart.github.io/phpc/guides/bundles/#virtual-paths-and-autoloading)
exposes `/__phpc__/<entry>.php` after source removal for these single-file
programs.

Zend builds each argument with `smart_str_append_scalar()`. It keeps the
first `zend.exception_string_param_max_len` bytes (15 by default), escapes
`\`, control bytes and bytes above 126 as `\xHH`, then appends `...` when
the string was longer. The probe reimplements this rule from
`Zend/zend_smart_str.c` and recomputes each argument in bytes from the real
or virtual path. It never applies the driver's root translation first.

The probe verifies each input against the hash pinned by its shard. It
checks the stock staging parent and full entry suffix. It then renders the
pinned `EXPECTF` as a byte template, filling **every** slot with the
expected value at that execution's physical or virtual path. Frame files,
closure names, parents and lines all come from the path, not from the
candidate. The CLI prints a newline before the first displayed error, which
PHPT trimming removes from `bug64960`. The probe adds it back.

For each execution it compares the exit code, the whole stdout and empty
stderr with that oracle, and requires each truncated argument to equal the
recomputed bytes. It never rewrites candidate output. The private report
keeps every raw transcript as base64 with a SHA-256, together with the
exact path, its byte length and the printed arguments. For the virtual
stages it adds a separate `normalized_preview`: the arguments after the
driver's `/__phpc__` translation. The preview only explains the driver
diff. It is never evidence of equivalence.

| Reviewed PHPT | Stock exit | Truncated arguments | Other path slots |
| --- | ---: | ---: | --- |
| `Zend/tests/bug29896.phpt` | 0 | 1, in `debug_print_backtrace()` | Three frame files at lines 11, 16 and 19 |
| `Zend/tests/bug61767.phpt` | 255 | 2, in the fatal error and in `error_get_last()` | Error site, closure name at line 2, thrown site, `[file]` and `[line]` |
| `Zend/tests/bug64960.phpt` | 255 | 1, in the uncaught exception | Notice, two deprecations at line 20, closure name at line 17, throw site |

The [negative controls](test_probe.py) cover the byte rule itself, a
different parent with the same length, a changed parent inside the first
15 bytes, a virtual execution printing the physical cut, 14 and 16 kept
bytes, an untruncated path, a character count that keeps all of `長`, raw
instead of escaped bytes, a missing, short, long or Unicode ellipsis,
changed lines, leading, trailing or repeated output, a missing final
newline, a changed exit and stray stderr. They also check that the driver
comparison rejects the genuine virtual output, that its preview shows a
longer prefix, and that it accepts a forged virtual transcript that
printed the physical cut. The probe rejects that forgery.

## Result on 2026-12-19

PHP 8.4.29 at `7d70f887545452179c543abf44c97d643498f62d`, macOS 27.2.1
arm64, full `phpc-8.4.29-darwin-aarch64-v2` SDK CLI and registry. Frozen
release compiler built from `bca4c7776a4d53aad7eb1e2016a749a3db92c3ba`,
SHA-256 `437f7660fd3f71ed595847aa848f97ec00dc1fe9e71d19c88ae9a3855b251437`.
`libphpc.a` SHA-256 `6adb2da557eff47cddc2908a7e20ee46d4a42c773e3f9f7030ab434741a19692`.
Driver and probe at base `6b6dcc13d1df606c95799e6a21c18012e7198da3` with
this directory added. One worker, 30 seconds per subprocess. The host ran
other compatibility jobs, serialized through a shared lock.

The probe passed. It checked 152 truncated arguments across 114 executions
in 36 rows. Each row covers one case, parent and bundle mode. A virtual row
includes both VM and embedded. All 36 `phpc run` transcripts matched stock
byte for byte.

| Rows | Result |
| ---: | --- |
| 18 | Local and moved VMs matched stock exactly under the default, long and short parents. |
| 12 | Under all four parents, VM and embedded differed from physical stock. Both matched every byte at the virtual path. |
| 6 | Local and moved packing rejected the multibyte parent with `invalid local root`. |

The parents vary where the 15-byte cut falls in the physical path:

| Parent | Physical bytes, work / moved | Stock, run and physical VM argument | Virtual VM and embedded argument |
| --- | ---: | --- | --- |
| Default `/private/var/folders/.../T/tmp*` | 111 / 107 | `/private/var/fo...` | `/__phpc__/bug29...` |
| Long: default plus 95 bytes with spaces | 207 / 203 | `/private/var/fo...` | `/__phpc__/bug29...` |
| Short `/private/tmp/s*` | 65 / 61 | `/private/tmp/s2...` | `/__phpc__/bug29...` |
| Multibyte `/private/tmp/長*` | 67 / 63 | `/private/tmp/\xE9\x95...` | `/__phpc__/bug29...` |

The table shows `bug29896`. The other cases have the same path lengths, and
their virtual arguments end in `bug61...` and `bug64...`. The virtual path
is 22 bytes in all three. In the multibyte row, Zend cuts the three-byte
UTF-8 sequence for `長` after two bytes and escapes them. Stock and
`phpc run` printed that split exactly. The short row kept the `s` prefix
and the first random character of the directory name.

Every executed exit, stdout and stderr matched the oracle. `bug29896`
exited 0. The other two exited 255. Stderr was empty everywhere. After the
driver's translation, each virtual preview showed the whole work
directory followed by `bug29...`, `bug61...` or `bug64...`, as the shard
reports described. No preview equalled stock.

Separate driver runs over the three original paths gave three strict
passes each for local and moved. Virtual VM and embedded each kept three
strict failures with `run=PASS` and `verdict=EXPECTATION_MATCH`. No case
skipped, timed out or was unsupported. All four reports matched the
probe's compiler hash and PHP runtime fingerprint. The embedded report used
`--baseline sdk` and matched the probe's full SDK fingerprint.

### Conclusion

The relocated targets print the correct 15-byte prefix of their own path,
escaped the same way as stock. The only difference after successful
execution is the path representation inside the cut. This shows no runtime
defect. The strict verdicts, the shard manifests and the registry are
unchanged.

The driver cannot fix this by translation. Once Zend has cut the string,
the work directory cannot be recovered from `/__phpc__/bug29`, and
translating the cut prefix gives a longer string than stock. Rewriting
truncated arguments could hide a wrong count, escape or ellipsis.

### Limitations

- This is local macOS arm64 evidence with one SDK and compiler. Linux was
  not tested.
- The default and long parents share the first 15 bytes, so the cut never
  reaches their differing directories. The short and multibyte parents
  move the cut into the parent name.
- The multibyte parent was not packed in local or moved mode, so only stock,
  `phpc run` and the virtual targets executed under it.
- The probe uses the default `zend.exception_string_param_max_len`. No
  case sets it.
- Temporary names are random. The probe derives the oracle from the
  staged path it observes, after checking its parent and suffix.

## Reproduce

From the repository root, use a trusted PHP source checkout, a matching
[full SDK](https://nwidart.github.io/phpc/guides/toolchain/) and compiler.
Set `PHP_SRC`, `PHPC_EMBED_RUNTIME` and `PHPC` to absolute paths. The probe
creates its short and multibyte parents under `/private/tmp` and removes
them afterwards. Keep raw JSON private, because it holds full transcripts
and temporary paths.

~~~sh
set -eu
umask 077
export PATH="$PHPC_EMBED_RUNTIME/bin:$PATH"
dir=compatibility/shards/trace-arguments
private=$(mktemp -d)
python3 -B -m unittest discover -s "$dir"
python3 -B "$dir/probe.py" --php-src "$PHP_SRC" --phpc "$PHPC" > "$private/observations.json"

run_three() {
    label=$1
    expected=$2
    shift 2
    code=0
    python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --phpc "$PHPC" \
        --jobs 1 --timeout 30 --json "$@" \
        Zend/tests/bug29896.phpt Zend/tests/bug61767.phpt Zend/tests/bug64960.phpt \
        > "$private/$label.json" || code=$?
    test "$code" -eq "$expected"
}
run_three local 0 --local
run_three moved 0 --files
run_three vm 1
run_three embedded 1 --embedded --baseline sdk
~~~

The probe exits zero only when it reproduces the strict outcomes, the
oracle transcripts and the expected rejections. Each observation records
`strict`, `verdict`, per-mode results and a separate `diagnosis`: `exact`,
`path representation` or `rejected`. For each stage, `raw_equal` compares
the unmodified exit, stdout and stderr with stock, and `raw` holds the
streams. A rejected pack has no target transcript and gives no evidence of
equivalence.

Verify that all four driver `runtime` fingerprints and compiler hashes
match the probe, and that the embedded report uses the full SDK. Check all
three rows in each failing report for `run=PASS`, `vm=FAIL`,
`embedded=FAIL` where present and `verdict=EXPECTATION_MATCH`. Exit 1
alone cannot identify this discrepancy.
