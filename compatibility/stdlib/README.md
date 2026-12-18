# Standard library parity

[check.py](check.py) runs a fixed selection through the existing
[PHPT driver](../README.md). Each case checks a stock PHP expectation first,
then compares the exit status, stdout and stderr of `phpc run` and a packed
VM execution independently against stock. These checks cover observable
behavior. Zend can execute any of the tested code.

## Offline checks

From the repository root, use Python 3.9+, a cached Cargo build environment
and the [usual PHP and compiler prerequisites](../README.md). Put matching
PHP CLI and php-config on PATH. The fixtures target PHP 8.3 and 8.4 with
JSON, date, PCRE, Reflection and SPL loaded under `php -n`.

~~~sh
cargo build --offline --locked --release
reports=$(mktemp -d)
python3 compatibility/stdlib/check.py > "$reports/originals.json"
python3 compatibility/stdlib/check.py --files > "$reports/moved.json"
python3 compatibility/stdlib/check.py --controls > "$reports/controls.json"
~~~

The helper uses one worker and a 45-second deadline per subprocess. It prints
counts to stderr and writes the unmodified driver JSON to stdout. Exit 0
requires every case to pass except the explicit PHP 8.3 skip for
`arrays_find.phpt`. A failure, unsupported case or unexpected skip returns
1. Selection and preflight errors return 2. Run an individual fixture with
the driver directly, for example

~~~sh
python3 compatibility/phpt.py --php-src compatibility/stdlib/fixtures json_rows.phpt
~~~

The 25 originals run in the default relocatable mode with the entry removed
after packing. Add `--files` to either the originals or the pinned upstream
selection to move the file-backed bundle after deleting its staged inputs.
There are three cases in each area plus the PHP 8.4 search case.

| Prefix | Examples |
| --- | --- |
| arrays | Stable callback sorting, reference mutation, mismatched counts, short-circuit search |
| strings | NUL and UTF-8 bytes, replacement order, formatting, invalid offsets and warnings |
| json | Escaped duplicate keys, numeric types, error state, malformed and valid records on stdin |
| date | Fixed DST transition, leap day, timezone conversion, parse warnings and reset |
| pcre | Named offsets, replacement callbacks, invalid UTF-8 and recovery |
| reflection | Source ranges, repeated attributes, promoted properties, invocation errors |
| spl | Recursive iteration, object identity, queue underflow, invalid fixed-array writes |
| serialization | Aliases, cycles, hook dispatch, class restrictions, malformed payloads |

The **controls** run separately. Their raw driver report must show two FAIL
results and no passes. The helper returns success only when it detects the
intended failures. The wrong binary string length must fail the stock
expectation before either candidate runs. Redeclaring `strlen` must exit 255
on stock, match in run and fail packing with a matching diagnostic. No VM
program executed for that case. To see the raw exit 1, run

~~~sh
python3 compatibility/phpt.py --php-src compatibility/stdlib/controls wrong.phpt redeclare.phpt
~~~

## Reviewed upstream selection

[upstream.sha256](upstream.sha256) lists eight PHPTs per area under
`ext/standard/tests/{array,strings,serialize}` and
`ext/{json,date,pcre,reflection,spl}/tests`. The 64 files were byte-identical
in the trusted PHP 8.3.38 and 8.4.29 trees. Each uses inline PHP and an
expectation, with no external fixtures, helper scripts, network or filesystem
setup. Only paths and hashes are committed. The helper checks every listed
file before invoking the driver and rejects missing, symlinked or changed
inputs. Use a trusted, stable checkout. Temporary directories and hashes
provide no sandbox. Review all sections and dependencies before changing
the selection.

Run both versions on Apple Silicon with the matching Homebrew installations
and unpacked local sources. The upstream command uses `--local` for exact
physical filenames, including their byte lengths in object dumps.

~~~sh
reports=$(mktemp -d)
for version in 8.4.29 8.3.38; do
    (
        export PATH="/opt/homebrew/opt/php@${version%.*}/bin:$PATH"
        suite=compatibility/stdlib/check.py
        python3 "$suite" > "$reports/$version-originals.json" || exit 1
        python3 "$suite" --controls > "$reports/$version-controls.json" || exit 1
        python3 "$suite" --php-src "$HOME/Sites/php/php-src-$version" > "$reports/$version-upstream.json"
    ) || exit 1
done
~~~

## Reference results

Measured on macOS arm64 with the compiler and driver at `e20fbd1`.
Stock counts show matched expectations. Run and VM counts show passes
among attempted comparisons. A pack rejection is a VM failure, even when
its diagnostic matches. Each row has zero unsupported cases and zero
differing pack diagnostics.

| PHP | Selection | Selected | Stock | Run | VM | PASS | FAIL | SKIP | Matching pack rejections |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8.4.29 | Originals | 25 | 25 | 25/25 | 25/25 | 25 | 0 | 0 | 0 |
| 8.3.38 | Originals | 25 | 24 | 24/24 | 24/24 | 24 | 0 | 1 | 0 |
| Per version | Upstream local | 64 | 64 | 64/64 | 64/64 | 64 | 0 | 0 | 0 |
| Per version | Controls | 2 | 1 | 1/1 | 0/1 | 0 | 2 | 0 | 1 |
| Per version | Relocatable probe | 2 | 2 | 2/2 | 0/2 | 0 | 2 | 0 | 0 |

Five upstream cases on each version check an uncaught runtime error with a
nonzero exit. These pass only if both candidates reproduce it. Keep the
controls and the following two-case rerun separate from coverage totals.

### Relocatable path discrepancy

After verifying the upstream selection, reproduce with the same PHP on PATH
and `PHP_SRC` set to the matching checkout. This command should exit 1 on
the reference build.

~~~sh
python3 compatibility/phpt.py --php-src "$PHP_SRC" \
    ext/json/tests/json_decode_exceptions.phpt \
    ext/reflection/tests/ReflectionClass_FileInfo_basic.phpt
~~~

Both tests dump a filename using `var_dump`. The VM reports the length of
the virtual path. The driver translates the virtual root in the string but
the preceding `string(N)` still contains the original length. The resulting
byte differences are visible even though the translated names match.
Adding `--local` reproduces the passing upstream configuration. No extra
normalization is applied by this suite.
