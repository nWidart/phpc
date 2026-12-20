# PHP language parity

The **PHP-compatibility** PR artifact separates [upstream release coverage](ci/README.md#reproduce-the-release-census)
from the local regression matrix. Each registered PHP 8.4.29 path counts once
toward coverage, even when several selections include it.

For the [combined offline regression checks](ci/README.md), select the
matching PHP CLI and `php-config` on PATH and run the following from the
repository root, substituting `8.3` when testing PHP 8.3.

~~~sh
python3 -B compatibility/ci/run.py 8.4 --jobs 2
~~~

This includes the language fixtures, [standard library](stdlib/README.md)
fixtures, [extension tests](https://nwidart.github.io/phpc/guides/extensions/) and the self-contained
[application checks](applications/README.md). The standard library and
application guides also describe separate runs with trusted upstream PHP,
Symfony, Laravel, Twig and Composer installations.

## Language fixtures

Run the 31 original CLI cases from the repository root. The driver uses Python
3.9+ (standard library), a Unix host, and the same PHP CLI, matching
`php-config`, C toolchain, tokenizer and OPcache as [VM bundles](https://nwidart.github.io/phpc/guides/bundles/).
With Cargo dependencies cached, the whole check runs offline.

With the [embedded runtime](https://nwidart.github.io/phpc/guides/toolchain/) built and PHPC_EMBED_RUNTIME
exported, run `python3 -B compatibility/phpt.py --embedded --jobs 3` on macOS
or Linux with PHP 8.4.29. This adds an independent linked executable result to
each case. The driver deletes the entry and listed virtual modules before
launch. Bare relative fixtures in the working directory remain available.
The option is mutually exclusive with `--local`, `--files` and `--zend-test`.
The [linked CLI profile](https://nwidart.github.io/phpc/guides/executable/) accepts numeric settings for
precision, assertion behavior, garbage collection, exception arguments,
error reporting and a positive memory_limit up to 256 MiB in canonical decimal bytes or
whole MiB with an M or m suffix. Large and unlimited memory opt-ins have no
effect on this embedded limit. Add
`--auto-extensions` to also test the reduced registry. The driver passes
the test's EXTENSIONS list as explicit requirements in that mode.
The [reviewed PHP 8.4.29 manifest](upstream/README.md) pins 90 upstream tests.

~~~sh
cargo build --offline --locked --release
python3 compatibility/phpt.py
python3 compatibility/phpt.py arithmetic.phpt paths.phpt
python3 compatibility/phpt.py --jobs 4 --json --timeout 30 > parity.json
python3 compatibility/phpt.py --local --json > local-parity.json
python3 compatibility/phpt.py --files --php-src compatibility/files relocation.phpt
~~~

By default each test uses a relocatable bundle and deletes the entry before
execution. `--local` selects [local directory bundles](https://nwidart.github.io/phpc/guides/bundles/#keep-the-original-paths)
for the entire run. This keeps the staged files on disk and requires byte
equality without any path translation. `--files` selects
[relocatable bundles with readable PHP](https://nwidart.github.io/phpc/guides/bundles/#move-an-application-with-its-resources).
It packages the entry, code dependencies and staged resources, removes the
entire input tree, then moves the bundle so its `files/` directory occupies
the original test directory. Both candidates must match stock bytes exactly.
The separate relocation fixture checks a nested INI file, an include alias,
an embedded payload and a writable sibling. In this mode the script directory
is named `files`. A PHPT that requires a particular checkout directory suffix
can fail its stock expectation here. Use `--local` for the full language sweep.
Report modes separately using
the JSON `local` and `files` flags.

By default, the driver precompiles literal includes relative to `__DIR__`.
To test code that needs PHP to compile an include when execution reaches
the require statement, add `--runtime-includes` with `--files` or `--local`.
The entry still runs as packed bytecode. The file-backed bundle carries
the dependencies as verified assets. The report records this option so
comparisons cannot silently switch strategies. The [file fixtures](files/README.md)
compare skipped and caught includes, virtual filenames and source reads.

~~~sh
python3 compatibility/phpt.py --files --runtime-includes --php-src compatibility/files late-include.phpt
~~~

Use `--phpc /absolute/path/to/phpc` for another build. Select PHP through
`PATH` because phpc invokes both `php` and `php-config` by name. For example,
on Apple Silicon with both Homebrew versions installed, run the following.

~~~sh
for version in 8.4 8.3; do
    PATH="/opt/homebrew/opt/php@$version/bin:$PATH" python3 compatibility/phpt.py || exit 1
done
~~~

The fixtures exercise strict arithmetic and overflow replay, counted loops,
integer and array-field reductions, instance methods, reflection and source locations, weak and
compound types, references, array keys, destructuring, closures, named and
variadic calls, control flow, generators, object lifetime across fiber suspension, traits, enums, attributes,
magic methods, hooks, exception unwinding, error handlers, strings, JSON and
shutdown order with a nonzero exit. Three cases cover CLI input and cleanup,
sibling includes, and compiler and runtime diagnostics. The property hook
case requires PHP 8.4.
These are behavioral checks. Zend executes much of this code, and a pass
makes no claim about native dispatch, performance or wider PHP coverage.

## Selected upstream tests

**Only use trusted, reviewed tests and dependencies.** SKIPIF, FILE, included
files and CLEAN run as your user. They can read, write, start processes or
access the network. A temporary directory and timeout provide no security
isolation. The driver neither fetches PHP sources nor invokes the checkout's
test harness.

Point `--php-src` at a local checkout and supply individual paths relative to
it. For example, set these variables to the checkout and one reviewed PHPT.

~~~sh
python3 compatibility/phpt.py --php-src "$PHP_SRC" --json "$REVIEWED_PHPT"
~~~

To run every PHPT under `Zend/tests` and `tests/lang` in a trusted checkout,
select `--language` explicitly. Use matching PHP and php-config on PATH.
`--progress` writes counts to stderr and keeps JSON on stdout. The second
command is optional and permits test-specific unlimited PHP memory limits.
Review those inputs and run in an isolated environment with resource limits.

~~~sh
python3 compatibility/phpt.py --php-src "$PHP_SRC" --language --local --jobs 4 --timeout 90 --progress --json > language.json
python3 compatibility/phpt.py --php-src "$PHP_SRC" --language --local --jobs 4 --timeout 90 --progress --json --allow-unlimited-memory > language-unlimited.json
~~~

There is no implicit external discovery. Empty selections, missing files,
duplicates, absolute paths and paths resolving outside the root are command
errors. The default is one worker. Use `--jobs N` for independent cases that
do not share external state. Results remain sorted by path. JSON includes
the hashes of copied dependencies and separate run and VM counts for cases
that reached comparison. Record the checkout revision along
with the JSON report, which includes the PHP executable and version, phpc
path and SHA-256, timeout, root, individual file hashes, outcomes and counts.
No upstream tests are vendored or included in the offline count.

### Runtime identity and sharing results

By default, `--baseline host` uses the PHP CLI and `php-config` on PATH for
stock PHP, `run` and VM. With `--embedded`, the linked candidate always uses
`PHPC_EMBED_RUNTIME`. Add `--baseline sdk` to use that SDK's CLI and tools
for the reference and both other candidates too. The driver checks the
SDK reference against the SDK fingerprint before running cases. The
[90-case driver](upstream/README.md) and [64-case matrix](stdlib/README.md#compare-runtime-baselines)
accept the same baseline choice. Check the same inputs separately against
each reference. Changing the reference can change extension skips.

Every JSON report records `runtime` with PHP version, OS, machine, integer
width, debug and ZTS flags, loaded module versions, library versions exposed
by PHP (including PCRE and timezone data), and SHA-256 hashes of PHP,
`php-config` and OPcache. These are startup observations under `-n`.
They do not inventory every external dependency. Optional shared modules
retain their separate hashes. Linked runs add `sdk.runtime`, SDK version and
archive hash, plus v2 registry and producer hashes. For automatic builds,
`selected_extensions` records the producer's verified selection on each
successful link. Core is implicit. Full builds use the SDK registry.

The binary hash identifies the compiler tested. Set `PHPC_COMPILER_REVISION`
to its full Git commit hash when known. The driver records this supplied
value as `compiler_revision`, or null if absent. A checkout can differ from
an existing binary. For a fresh build from a clean checkout, run

~~~sh
cargo build --release --locked
export PHPC_COMPILER_REVISION=$(git rev-parse HEAD)
python3 -B compatibility/phpt.py --json > private.json
python3 -B compatibility/ci/public.py private.json > share.json
~~~

Keep raw reports and comparison diffs private. They contain absolute paths,
diagnostics and potentially application output. The [exporter](ci/public.py)
retains relative test names, hashes, runtime evidence and individual outcomes
while omitting local paths, raw streams and free-text reasons. Use raw JSON
for [regression comparisons](ci/README.md#compare-individual-reports).

### Additional coverage profiles

The [optional extension guide](extensions/PHPT.md) covers `--opcache` and
`--intl PATH`. Use matching trusted modules. Keep these reports separate
from default runs, since PHP's available extensions can change outcomes.

For the four reviewed memory, timeout and GC cases below, choose a host
with several GiB of spare memory and use an isolated environment. The
driver requires one worker for `--resource-heavy`. This sets the upstream
`RUN_RESOURCE_HEAVY_TESTS=1` and `USE_ZEND_ALLOC=1` switches and keeps
SKIPIF active. The report records both switches, including inherited
values. Only the combination with `--allow-large-memory` permits `2100M`.
The embedded profile does not support this option.

~~~sh
python3 -B compatibility/phpt.py --php-src "$PHP_SRC" --local --jobs 1 \
    --resource-heavy --allow-large-memory --timeout 90 --json \
    Zend/tests/bug55509.phpt Zend/tests/bug68412.phpt \
    Zend/tests/bug74093.phpt Zend/tests/bug78010.phpt > heavy.json
~~~

### Optional zend_test module

Some language PHPTs declare `zend_test`, PHP's internal test extension.
Use `--zend-test MODULE` only with a **trusted local build**. Even the
preflight loads native code. Match the checkout, PHP CLI, `phpize` and
`php-config` versions and build in a fresh directory. For example, with
`PHP_SRC` set to the absolute path of the matching release checkout,
run these commands from the repository root in an isolated environment.

~~~sh
set -eu
version=$(php -n -r 'echo PHP_VERSION;')
test "$(php-config --version)" = "$version"
mkdir -p compatibility/.build
build=$(mktemp -d "$PWD/compatibility/.build/zend-test.XXXXXX")
cp -R "$PHP_SRC/ext/zend_test" "$build/"
(
    cd "$build/zend_test"
    phpize
    ./configure --with-php-config="$(command -v php-config)" --enable-zend-test
    make -j1 EXTRA_INCLUDES="-I$PHP_SRC"
)
module="$build/zend_test/modules/zend_test.so"
python3 compatibility/phpt.py --zend-test "$module" --jobs 2 \
    --php-src compatibility/controls zend-test.phpt without-zend-test.phpt
python3 compatibility/phpt.py --zend-test "$module" --local \
    --php-src "$PHP_SRC" Zend/tests/gh10346.phpt
~~~

The extra include path supplies source headers such as PHP 8.3's
`ext/dom/php_dom.h`. No installation or INI change is needed. The paired
controls should both pass, including with `--local` or `--files`. They
check that helpers and applications see the module only in the declaring
case and that helpers retain the default INI values.

The driver checks for a clean load under `php -n` before scheduling tests.
A missing file, startup warning, incompatible module API, already loaded
`zend_test` or a module that fails to register `zend_test` causes exit 2.
Verify the source revision and provenance separately.
JSON records the resolved `zend_test` path and `zend_test_sha256` for the
run, and `zend_test: true` on cases configured to use it.

Only cases listing `zend_test` in EXTENSIONS receive the module for SKIPIF,
stock, run, pack, exec and CLEAN. The harness applies the reviewed
`ZEND_TEST_INI_KEYS` in [phpt.py](phpt.py) only to these cases. Internal
`-r` setup keeps observers registered for Zend's system ID and silences
their traces. Tests cannot supply module paths through INI. The module
is external to the bundle and the production compiler's extension list
is unchanged.

### Supported PHPT subset

- Use TEST first, one FILE, FILEEOF or FILE_EXTERNAL and one EXPECT, EXPECTF
  or EXPECTREGEX. DESCRIPTION, CREDITS, FLAKY and WHITESPACE_SENSITIVE are
  metadata. Cases run once. FILE bytes are copied unchanged to a same-stem
  PHP file. FILEEOF removes trailing CR and LF. FILE_EXTERNAL reads a
  non-symlink sibling `.inc` or `.php` file and records its SHA-256.
  The local and default modes preserve the test path below the checkout.
- ARGS uses POSIX shell quoting without substitution or expansion. STDIN
  passes the exact section bytes to each execution. The driver sets
  `TEST_PHP_EXECUTABLE` and its shell-escaped variant to the selected CLI.
  ENV accepts `PHPT_*`, numbered `ENV` variables and two language-suite
  variables listed in `case_environment`. Assignments apply to the individual
  application and pack processes without changing the parent environment.
- The driver follows literal `.inc` includes below the test directory,
  including nested dependencies. It copies bare includes for filesystem
  lookup and passes `__DIR__ . '/name.inc'` dependencies to pack as explicit
  modules. The scan also stages literal `__DIR__` references to INI, text
  and include files, sibling includes for a simple interpolated class name,
  and includes from a same-stem directory used with `set_include_path`.
  It rejects symlinked fixtures and parent traversal. This is a
  textual scan, so comments can produce extra dependencies and dynamic
  expressions, assets and arbitrary setup may still fail on stock PHP.
- INI supports simple one-per-line assignments for precision, serialization
  precision, error reporting, assertions, garbage collection, short tags,
  variables order, exception traces, repeated errors and positive memory
  limits up to 256 MiB in bytes or M. `--allow-unlimited-memory` additionally
  accepts `memory_limit=-1`. The independent `--allow-large-memory` allows
  `1G` and `2G` for reviewed stack and property-hook tests. See the
  [resource-heavy profile](#additional-coverage-profiles) for `2100M`. Run
  memory-intensive cases in isolation with low concurrency.
  See `ini_flags` in [phpt.py](phpt.py) for
  encoding, session, highlighting, disabled functions, restricted path
  placeholders and OPcache settings. `auto_prepend_file` can name a single
  sibling `.inc` file, optionally prefixed with `{PWD}/`. A case-local wrapper applies the
  settings to stock and candidate PHP processes. The OPcache lock directory
  stays in temporary storage. Internal `-r` setup commands suppress duplicate
  diagnostics and omit the test's open_basedir so they can fingerprint
  the runtime. CLI application diagnostics remain enabled. The VM requires
  OPcache. Cases requesting incompatible loader options remain unsupported.
- EXTENSIONS checks modules already loaded by `php -n` by default. SKIPIF runs once
  under that CLI. Empty output proceeds. A successful `skip` message skips.
  CLEAN runs under `php -n` after each attempted application execution.
  Unexpected output, stderr or a nonzero exit from either helper fails the
  case. Neither helper uses the case INI overrides.
- EXPECT checks stock stdout, or stderr when stdout is empty, with outer
  PHP trim whitespace removed and CRLF converted to LF. For stock exit
  codes 129 through 159 the oracle appends the upstream `Termsig` line.
  This changes only the expectation check. The differential uses raw output
  and status. EXPECTF supports `%e %s %S %a %A %w %i %d %x %f %c`,
  embedded NUL via `%0` and paired `%r…%r` raw regex regions. As in PHP 8.4.29,
  `%%` matches two percent signs and `%%d` matches a percent sign followed
  by digits. Any other percent sequence, such as `%n`, `%X` or `%E6`, is
  literal text, and `%f` uses the PHP 8.4.29 float pattern, which rejects
  `1.`. Placeholders also expand inside raw regions, where literal
  slashes must be escaped as `\/`. Unlike `run-tests.php`, the driver
  reports an unpaired `%r` as unsupported instead of matching it literally.
  EXPECTREGEX
  takes a PCRE body. Both use a separate time-limited PHP matcher anchored
  to the entire trimmed string with dot matching LF. Stderr is compared
  independently across modes. Merged transcripts and other SAPIs are outside
  scope.
- Unknown or duplicate sections, missing required sections, ambiguous
  expectations, unsupported INI options and unsupported format tokens
  are UNSUPPORTED. This includes empty XFAIL sections, PHPDBG and web requests.
  Invalid PCRE fails the oracle check.

## Reading results

Each selected file contributes **one** result. The denominator is
`selected = PASS + FAIL + SKIP + UNSUPPORTED`. SKIP covers an absent
extension or SKIPIF decision. Neither skips nor unsupported cases pass.
Exit 0 requires at least one pass and zero failures. Exit 1 means a failure
or no passes. Exit 2 indicates a selection, argument or preflight error.

1. Stock `php -n -f entry.php --` must match the expectation, with the
   explicit XFAIL exception below. An unexpected stock failure
   leaves all candidate results absent. The driver records the stock exit
   code, including intentional nonzero exits.
2. Run `phpc run` and independently `phpc pack` followed by `phpc exec`.
   With `--embedded`, also link the application and execute it after removing
   the entry and packaged modules. Every mode starts with a fresh working directory at the same absolute
   path. Only local mode keeps the entry after packing. A failed or noisy
   (stderr) pack fails VM and prevents exec. A run failure still allows VM.
3. PASS requires every selected mode to match stock exit status, stdout and stderr.
   In default mode the only translation maps the VM or embedded program's exact `/__phpc__` root at path
   boundaries to this case's work directory. Filenames, line numbers,
   unrelated paths, whitespace and binary bytes remain significant. Even
   when EXPECTF accepts several answers, candidates must match stock.
   An invalid program can now match stock in run mode and still fail VM
   because PHP cannot produce bytecode for a compile-time fatal error.

JSON separately records `pack_diagnostic` for exit 255 with diagnostic output
and no bundle. MATCH requires the exact stock exit code, stdout and stderr
without any path translation. DIFFER means at least one differs. Both count
as VM failures because no compiled program ran. `pack_diagnostics` totals the
two groups. With `--transcript-digests`, the pack must also leave nothing
behind, as described for the link below. Without that flag the earlier rule
stays unchanged.

With `--embedded`, JSON also records `link_diagnostic` when the link exits
255 with diagnostic output and leaves nothing behind: no application and no
new, changed or missing name anywhere under the case's staging directory,
compared with a listing taken just before the step. A directory that cannot
be listed counts as output, so the driver records nothing. MATCH requires the
complete raw stock exit code, stdout and stderr, compared before the
300-byte reason preview and without path translation. DIFFER means at least
one differs. A link that left output, timed out or exited otherwise records
nothing. Both count as embedded failures because no linked program ran, so
such a row never has an embedded digest or expectation result.

`--transcript-digests` adds a `transcripts` object to each executed row,
with a SHA-256 for `stock`, `run`, `vm` and `embedded`. Each hash covers the
whole exit status, stdout and stderr, and binds them to the test file hash
and the stage. The driver splits each stream on the exact bytes of the
case's ephemeral staging directory and frames every piece with its length.
Nothing else is normalized: `/__phpc__` stays as printed, and any other byte
difference changes the hash. A stage that timed out, was killed, exceeded
the output limit or never ran, such as `vm` after a failed pack, has no
hash. The flag never changes a status or verdict. The
[report check](ci/compare.py) requires a stock hash for every compared row
and a hash for every passing mode. A row whose stock run failed its
expectation may carry only a well-formed stock hash. Raw output stays in the private run.

For five reviewed release PHPTs, listed by hash as `TRACE_TESTS`, the flag
also adds a `traces` object with one more SHA-256 beside each stage hash.
These are the
[truncated Zend traces](census/README.md#reviewed-second-batch-expectation-only-and-unexecuted-cases).
PHP prints the staged file argument of their uncaught stack trace as its
first 15 bytes and `...`, which keeps five random characters of the
staging directory. `trace_digest()` hashes the same complete transcript
with its own framing and also cuts out exactly those 15 bytes, only in a
stack frame of the staged entry or an internal call where they are the last
string argument before the line. Any other byte, suffix, length or location
stays in the hash. The report check requires one trace hash for each stage
hash and nothing else. No other row records trace hashes.

### Strict results and detailed verdicts

The JSON `status`, `summary`, per-mode counts and process exit code retain
the strict policy. The additional `verdict` on each row and `verdicts` on
the report partition the same selection. Each strict FAIL gets one of the
following labels.

| Verdict | Evidence |
| --- | --- |
| `EXPECTED_REJECTION` | Pack matched stock's exit 255 and both output streams exactly, left no bundle and all other selected modes passed. |
| `EXPECTATION_MATCH` | Every differing mode produced a different stdout accepted by the PHPT matcher with unchanged exit code and stderr. |
| `XFAIL` | A nonempty XFAIL section describes a known issue. Stock missed the expectation and all selected modes reproduced stock exactly. |
| `XPASS` | Stock unexpectedly satisfied the marked expectation and all selected modes matched stock. Review the upstream marker. |
| `FAIL` | Any remaining failure, including changed exit codes, failed helpers, mismatched diagnostics and candidate differences on XFAIL cases. |

PASS, SKIP and UNSUPPORTED retain their meanings. The eight categories
sum to `selected`. To measure exact behavior including
matching rejections, report PASS and EXPECTED_REJECTION separately alongside
the strict VM result. A matching rejection supplies no evidence of VM execution.

For ordinary stdout differences, the `expectations` object records MATCH or
DIFFER for each candidate rechecked against EXPECT, EXPECTF or EXPECTREGEX.
The driver keeps the original byte diff. A permissive pattern can accept a
real behavior change, including different memory readings. A single match
does not establish randomness. For XFAIL tests, only a successful matcher
returning a mismatch qualifies. Malformed patterns, signals, timeouts and
cleanup errors remain failures. JSON retains the reason in `xfail` and the
stock match in `stock_expectation`.

Every subprocess has a 15-second deadline by default. A timeout kills its
process group. Signals, timeouts and streams larger than 4 MiB fail the
stage. Output is captured in temporary files and checked after execution,
so disk use is not bounded. The driver sets the C locale and UTC environment,
clears PHPC_TRACE and PHPC_VM_TRACE, and inherits the remaining environment.
Use deterministic cases. Random output, time, external state and machine
paths can affect comparisons.

## Negative controls

~~~sh
python3 compatibility/test_phpt.py -v
python3 compatibility/phpt.py --php-src compatibility/controls wrong.phpt payload.phpt
python3 compatibility/phpt.py --php-src compatibility/controls payload-safe.phpt
~~~

The first command should succeed. It uses real stock PHP and a test double
for phpc to inject changes to stdout, stderr and exit status, a pack failure
and a timeout. It also checks selection boundaries, skip logic, denominator,
matcher, INI isolation, cleanup and path rules. The second command uses the real compiler and
**should exit 1 with two failures**. The intentionally wrong expectation
fails stock. The payload control reads its own payload through `$argv[0]`.
It passes run, and default VM packing refuses it because
[source-free builds omit payloads](https://nwidart.github.io/phpc/guides/bundles/#compiler-payloads).
With `--local` or `--files`, it should pass both modes. The third command
should pass. Its code before the halt only echoes a literal, so the default
VM bundle omits the PHP-looking payload and matches stock. These controls
live outside the default fixtures.

The [runtime audit](runtime/README.md) checks the observable behavior behind
the stable differences separately, keeping all strict failures in the report.

## Full local language sweep with detailed verdicts

The following measurements used local builds before the PR. The build
identifiers in these results refer to the original local history.

The macOS arm64 release build at `d84a47c` ran every PHPT in `Zend/tests`
and `tests/lang` from the two release tags, with the same input hashes
as `91ec255`. Each release ran separately with
`--language --local --allow-unlimited-memory --jobs 7 --timeout 90`.
The host sandbox blocked networking and limited writes to temporary
storage. No timeout or signal was reported.

| PHP | Selected | Strict pass | Expected rejection | Expectation match | XFAIL | Skip | Unsupported |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8.4.29 | 5,380 | 4,499 | 734 | 10 | 1 | 128 | 8 |
| 8.3.38 | 4,691 | 3,928 | 642 | 7 | 1 | 108 | 5 |

All 8,427 previous strict passes held. Both strict comparisons flag
`interface_constructor_prototype_002` changing from UNSUPPORTED to FAIL
with verdict XFAIL. No other strict status, mode result, stock exit or
pack diagnostic changed. The 1,395 strict failures comprise 1,376 matching
rejections, 17 alternate outputs and those two XFAILs. No XPASS or other
failure occurred.

Eight alternate outputs involved [module and memory readings](runtime/README.md).
Eight involved random values, process IDs or GC timings. The remaining
PHP 8.4 case, `gh18572`, reported a stack error during object comparison.
Stock reported the error during comparison. The upstream pattern accepts
both. Earlier paired replays reproduced this difference with both compiler
versions under a longer temporary root and matched stock under a shorter
root. These observations describe the selected cases and environment only.

## Follow-up coverage of earlier exclusions

The local macOS arm64 run at `d84a47c` revisited 175 of the 251 PHP
8.3.38 and 8.4.29 cases that skipped or lacked driver support at `91ec255`.
The selections below are disjoint from each other. They overlap the full
language sweep. Each release counts separately.

| Selection | Selected | Strict pass | Expected rejection | Expectation match | XFAIL | Skip | Unsupported |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Missing zend_test | 142 | 109 | 8 | 20 | 0 | 5 | 0 |
| Resource-heavy and Zend MM | 8 | 8 | 0 | 0 | 0 | 0 | 0 |
| Missing OPcache or intl and previously unsupported | 25 | 8 | 2 | 0 | 2 | 0 | 13 |

Use the matching trusted checkout, `--local --jobs 1 --timeout 90` and
the [extension](extensions/PHPT.md) or [resource](#additional-coverage-profiles)
instructions above. The zend_test selection also used `--runtime-includes`,
`--allow-unlimited-memory` and `--allow-large-memory`. Keep that include
strategy separate from precompiled includes. The OPcache and intl selection
used `--allow-unlimited-memory`. The resource selection had bounded limits.

Of the original exclusions, 157 reached comparison. The other 94 include
76 host or build skips outside the selection, five SKIPIF decisions with
zend_test, and 13 unsupported cases. The latter require CGI or web request
handling, PHPDBG, or settings incompatible with VM file caching. On both
releases `interface_constructor_prototype_002` reproduced the upstream
XFAIL exactly. The 20 expectation matches include variable stack addresses.
The [stack-limit findings](#follow-up-on-missing-zend_test-skips) illustrate
why matching a pattern alone cannot establish equal behavior.

### Follow-up on the 94 remaining cases

The [pinned build and SAPI profiles](profiles/README.md) revisited all
94 exclusions with matching PHP versions. The additional runs produced
81 strict passes, two exact compile rejections, three different outputs
matching upstream expectations, four skips and four unsupported VM
settings. All 64 tests requiring four-byte integers passed under ARM
emulation. These are separate local-path results across multiple PHP
builds. The original host sweep above is unchanged.

## Earlier language verification on macOS arm64

This snapshot used the release tags below with matching PHP CLI and
php-config. Each full run selected both language directories with
`--language --local --allow-unlimited-memory --jobs 7 --timeout 90`.
The host sandbox blocked network access and restricted writes to temporary
storage. The driver itself does not impose these restrictions.

| PHP tag | Selected | Pass | Fail | Skip | Unsupported | Matching rejections within Fail | Execution differences within Fail |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| php-8.4.29 | 5,380 | 4,499 | 744 | 128 | 9 | 734 | 10 |
| php-8.3.38 | 4,691 | 3,928 | 649 | 108 | 6 | 642 | 7 |

The two releases share tests. Each row counts its own selection. No stock
expectation failed. No pack rejection differed from stock. The remaining
unsupported cases need web request or response handling, PHPDBG, XFAIL
semantics or settings incompatible with this VM's OPcache configuration.
Most skips require the zend_test extension or a 32-bit host.

Eight execution differences also varied across stock-only repeats. They
involved random values, process IDs and garbage-collection timing. Stock
output stayed stable in the other nine. The VM reported different extension
counts, peak memory or allocation sizes and limits in out-of-memory errors.
All differences remain failures. Randomized cases can change the totals.

A separate `--files` sample covered 1,016 cases on PHP 8.4.29 and 884 on
8.3.38. It included all 1,612 VM failures from the earlier default-mode
sweep, 238 previous passes and 50 more cases covering new driver features.
Each result matched its local-mode classification after the original staged
tree was deleted. Of the 1,900 selected cases, 520 passed, 1,364 were
matching pack rejections and 16 differed during execution. This sample
overlaps the full suite. It does not measure overall relocation coverage.

### Integration rerun and Fiber fix

The full rerun at `9a31edd` reproduced every overall verdict in the table.
The comparator flagged one change within a failure. On PHP 8.4,
`attributes/deprecated/message_004` also differed in `phpc run`. The PHPT
chooses a random letter. In 32 additional replays, stock, run and VM each
printed both letters. All met the upstream expectation and no other bytes
differed within a replay. The original comparison still reports the change.

After the [object lifetime fix](https://nwidart.github.io/phpc/guides/bundles/#object-lifetime), a
targeted selection covered all 17 earlier execution differences and cases
referencing destructors, fibers, weak references, garbage collection,
memory readings or optimizer settings. It included 346 cases on PHP 8.3
and 406 on PHP 8.4. The local run had 728 passes, eight matching pack
rejections and 16 execution differences. Only `fibers/gh19983` changed
verdict from the earlier local run. Its allocation failure and line number
now match stock. The moved run had 729 passes because the random letters
in `message_004` happened to match.

Of the original nine repeatable differences, eight remain strict failures.
The [runtime audit](runtime/README.md) verified the module inventories,
peak memory readings and usage-dependent limits in both local and moved
modes. These overlapping checks do not replace a full post-fix sweep.

### Follow-up on missing zend_test skips

A separate sandboxed run selected the exact 142 rows skipped solely for
missing `zend_test` in the full runs above. The PHPT hashes matched the
baseline. Each release used its own module built from the matching tag,
`--local --allow-large-memory --allow-unlimited-memory --jobs 1 --timeout 90`
and `--zend-test`. Without the module option all 142 still skipped.

| PHP tag | Selected | Pass | Fail | Skip | Unsupported | Run pass / fail | VM pass / fail | Pack MATCH / DIFFER |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| php-8.4.29 | 80 | 63 | 14 | 3 | 0 | 67 / 10 | 63 / 14 | 4 / 0 |
| php-8.3.38 | 62 | 46 | 14 | 2 | 0 | 50 / 10 | 46 / 14 | 4 / 1 |

All 137 cases reaching stock passed their expectations. Both releases
skipped a debug-build test and a test requiring `STACK_LIMIT_DEFAULTS_CHECK`.
PHP 8.4 also skipped a test marked unreliable by SKIPIF.

Each release had four matching pack rejections and ten stack-limit
failures. All ten printed different stack addresses across three stock-only
repeats. The driver retains byte comparisons and counts these as failures.
On PHP 8.3, `stack_limit_012` also produced the differing pack rejection.
Packing the included file hit the same compilation fatal before the
program could print its stack information.

Separate transcript checks found two VM differences beyond addresses.
On both releases, `stack_limit_009` reported a stack-use count 71 lower
in exec than in stock and run. On PHP 8.4, `stack_limit_012` packed,
then exec emitted 254 undefined-variable warnings and exhausted 128 MiB.
Stock and run hit the expected compilation stack limit. Both observations
recurred in three additional replays each.

With `--runtime-includes`, the VM reaches the expected compilation stack
limit in `stack_limit_012` on both releases, including after relocation.
Absolute stack addresses still differ. The strict result remains FAIL.
