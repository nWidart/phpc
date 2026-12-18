# PHP language parity

Run the 28 original CLI cases from the repository root. The driver uses Python
3.9+ (standard library), a Unix host, and the same PHP CLI, matching
`php-config`, C toolchain, tokenizer and OPcache as [VM bundles](../docs/bundles.md).
With Cargo dependencies cached, the whole check runs offline.

With the [embedded runtime](../docs/embedded.md) built and PHPC_EMBED_RUNTIME
exported, run `python3 -B compatibility/phpt.py --embedded --jobs 3` on macOS
or Linux with PHP 8.4.29. This adds an independent linked executable result to
each case. The driver deletes the entry and listed virtual modules before
launch. Bare relative fixtures in the working directory remain available.
The option is mutually exclusive with `--local`. Embedded INI coverage is
limited to precision, serialize_precision and zend.assertions. Add
`--auto-extensions` to also test the reduced registry. The driver passes
the test's EXTENSIONS list as explicit requirements in that mode.
The [reviewed PHP 8.4.29 manifest](upstream/README.md) pins 84 upstream tests.

~~~sh
cargo build --offline --locked --release
python3 compatibility/phpt.py
python3 compatibility/phpt.py arithmetic.phpt paths.phpt
python3 compatibility/phpt.py --jobs 4 --json --timeout 30 > parity.json
python3 compatibility/phpt.py --local --json > local-parity.json
~~~

By default each test uses a relocatable bundle and deletes the entry before
execution. `--local` selects [local directory bundles](../docs/bundles.md#keep-the-original-paths)
for the entire run. This keeps the staged files on disk and requires byte
equality without any path translation. JSON records `local` so results from
the two modes can be distinguished. Report each mode separately.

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
variadic calls, control flow, generators, fibers, traits, enums, attributes,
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

There is no implicit external discovery. Empty selections, missing files,
duplicates, absolute paths and paths resolving outside the root are command
errors. The default is one worker. Use `--jobs N` for independent cases that
do not share external state. Results remain sorted by path. JSON includes
the hashes of copied dependencies and separate run and VM counts for cases
that reached comparison. Record the checkout revision along
with the JSON report, which includes the PHP executable and version, phpc
path and SHA-256, timeout, root, individual file hashes, outcomes and counts.
No upstream tests are vendored or included in the offline count.

### Supported PHPT subset

- Use TEST first, one FILE or FILEEOF and one EXPECT, EXPECTF or
  EXPECTREGEX. DESCRIPTION and CREDITS are metadata. FILE bytes are copied
  unchanged to a same-stem PHP file. FILEEOF removes trailing CR and LF.
- ARGS uses POSIX shell quoting without substitution or expansion. STDIN
  passes the exact section bytes to each execution. The driver sets
  `TEST_PHP_EXECUTABLE` and its shell-escaped variant to the selected CLI.
- The driver follows literal `.inc` includes below the test directory,
  including nested dependencies. It copies bare includes for filesystem
  lookup and passes `__DIR__ . '/name.inc'` dependencies to pack as explicit
  modules. It rejects symlinked fixtures and parent traversal. This is a
  textual scan, so comments can produce extra dependencies and dynamic
  expressions, assets and arbitrary setup may still fail on stock PHP.
- INI supports simple one-per-line assignments for precision, serialization
  precision, error reporting, assertions, garbage collection, short tags,
  variables order, exception traces, repeated errors and positive memory
  limits up to 256 MiB in bytes or M. See `INI_KEYS` in [phpt.py](phpt.py).
  A case-local PHP wrapper supplies the same `-d` values during stock, run,
  pack and exec, including PHP subprocesses used for compiler setup.
  INI values cannot override the VM loader or load extensions.
- EXTENSIONS checks modules already loaded by `php -n`. SKIPIF runs once
  under that CLI. Empty output proceeds. A successful `skip` message skips.
  CLEAN runs under `php -n` after each attempted application execution.
  Unexpected output, stderr or a nonzero exit from either helper fails the
  case. Neither helper uses the case INI overrides.
- EXPECT checks stock stdout with outer PHP trim whitespace removed and
  CRLF converted to LF. EXPECTF supports `%% %e %s %S %a %A %w %i %d %x %f %c`,
  embedded NUL via `%0` and paired `%r…%r` raw regex regions. EXPECTREGEX
  takes a PCRE body. Both use a separate time-limited PHP matcher anchored
  to the entire trimmed string with dot matching LF. Stderr is compared
  independently across modes. Merged transcripts and other SAPIs are outside
  scope.
- Unknown or duplicate sections, missing required sections, ambiguous
  expectations, unsupported INI options and unsupported format tokens
  are UNSUPPORTED. This includes ENV, XFAIL, FILE_EXTERNAL and web requests.
  Invalid PCRE fails the oracle check.

## Reading results

Each selected file contributes **one** result. The denominator is
`selected = PASS + FAIL + SKIP + UNSUPPORTED`. SKIP covers an absent
extension or SKIPIF decision. Neither skips nor unsupported cases pass.
Exit 0 requires at least one pass and zero failures. Exit 1 means a failure
or no passes. Exit 2 indicates a selection, argument or preflight error.

1. Stock `php -n -f entry.php --` must match the expectation. A stock failure
   leaves both candidate results absent. The driver records the stock exit
   code, including intentional nonzero exits.
2. Run `phpc run` and independently `phpc pack` followed by `phpc exec`.
   Every mode starts with a fresh working directory at the same absolute
   path. Only local mode keeps the entry after packing. A failed or noisy
   (stderr) pack fails VM and prevents exec. A run failure still allows VM.
3. PASS requires both modes to match stock exit status, stdout and stderr.
   In default mode the only translation maps the VM's exact `/__phpc__` root at path
   boundaries to this case's work directory. Filenames, line numbers,
   unrelated paths, whitespace and binary bytes remain significant. Even
   when EXPECTF accepts several answers, candidates must match stock.
   An invalid program can now match stock in run mode and still fail VM
   because PHP cannot produce bytecode for a compile-time fatal error.

JSON separately records `pack_diagnostic` for exit 255 with diagnostic output
and no bundle. MATCH requires the exact stock exit code, stdout and stderr
without any path translation. DIFFER means at least one differs. Both count
as VM failures because no compiled program ran. `pack_diagnostics` totals the
two groups.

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
~~~

The first command should succeed. It uses real stock PHP and a test double
for phpc to inject changes to stdout, stderr and exit status, a pack failure
and a timeout. It also checks selection boundaries, skip logic, denominator,
matcher, INI isolation, cleanup and path rules. The second command uses the real compiler and
**should exit 1 with two failures**. The intentionally wrong expectation
fails stock. The embedded payload passes run and fails default VM packing.
With `--local`, the payload should pass both modes. These controls live outside the default fixtures.
