# Application compatibility

Run from the repository root with Python 3.9+, a PHP CLI with matching
`php-config`, the C toolchain and OPcache. Select both PHP tools through
`PATH`. All executions use `php -n` or the corresponding packaged runtime.

~~~sh
cargo build --offline --locked --release
python3 -B compatibility/applications/test_runner.py
python3 compatibility/applications/run.py
~~~

The default suite needs no Composer, installed packages, network or server.
It passes a spaced argument through a seat calculator that reads an INI file
and includes a PHP template. It also checks a failing command with stderr
and exit 4. The runner compares stock PHP with `phpc run`, a moved `phpc build`
with its two explicit siblings, and a moved `pack --files` bundle via
`phpc exec`. It modifies the packaged INI and requires a checksum failure
naming that file before any application output.

Use `--phpc PATH` for another compiler. An unselected application is printed
as SKIP. Any failed selected suite, including missing dependencies, makes
the runner exit nonzero. The runner continues to the next suite after a
failure. Builds have a 300-second timeout and individual launches 60 seconds.

## Real projects

Use trusted Composer 2 vendor directories from existing installations.
For example, point `FIXTURES` at a previously installed pair of
[framework examples](../../examples/frameworks/README.md). The suite does
not call the examples' setup script. The Composer executable on `PATH` must
be a PHP script or PHAR runnable under `php -n`.

~~~sh
python3 compatibility/applications/run.py \
    --symfony "$FIXTURES/symfony/vendor" \
    --laravel "$FIXTURES/laravel/vendor" \
    --packages "$FIXTURES/laravel/vendor"
~~~

Add `--standalone` and/or `--vm` on macOS with Rust and Apple command line
tools for `standalone --composer` and `standalone --composer-vm` respectively.
These flags apply to every selected Composer suite. For example, with a
PHP 8.3 compatible Symfony installation and the separate package selection
from the Laravel vendor directory, run the following.

~~~sh
PATH="/opt/homebrew/opt/php@8.3/bin:$PATH" python3 compatibility/applications/run.py \
    --symfony "$SYMFONY83/vendor" --packages "$FIXTURES/laravel/vendor" \
    --standalone --vm
~~~

| Option | Selection | Observable behavior |
| --- | --- | --- |
| `--symfony VENDOR` | Console and DependencyInjection | Compiled container, autowired service, config argument, reservations, invalid command input with exit 2 and stderr |
| `--laravel VENDOR` | Laravel framework | Artisan command, injected route parameter and service, JSON, escaped Blade HTML, domain exception rendered as 409, route constraint miss rendered as 404 |
| `--packages VENDOR` | Brick Math, Doctrine Inflector, Guzzle PSR-7 | Authoritative class map and missing class, multiplication beyond PHP integer range, pluralization, in-memory request headers and body, invalid number exception with exit 3 |
| `--upstream VENDOR --laravel-source DIR` | Laravel framework and PHPUnit | 33 reviewed configuration repository tests including dotted keys, array access, macros and type errors |

### Reviewed Laravel tests

Supply a vendor installation containing both Laravel and PHPUnit and a
separate Laravel framework source checkout. Only
`tests/Config/RepositoryTest.php` is read from the checkout. The driver
checks its SHA-256 against the reviewed file from Laravel framework commit
`3add6c500f8620159d74c6b0132cbdf32b832685` before copying it. Different
bytes fail. Review changes and update the digest and expected test count
together before extending this selection.

~~~sh
python3 compatibility/applications/run.py \
    --upstream "$LARAVEL_DEV/vendor" --laravel-source "$FRAMEWORK_SOURCE" \
    --standalone --vm
~~~

The installed framework is the implementation under test. PHPUnit receives
only that test file, with configuration and result caching disabled. The
entry checks PHPUnit's exit status and summarizes its private JUnit report.
The expected result is 33 test cases and zero skipped, failed or errored
cases. No PHPUnit timing, local paths or host project bootstrap enter the
comparison. This is a selection from the upstream suite.

## Isolation and assertions

* Supply only reviewed local installations without secrets or linked package
  contents. Installed code, autoload files and selected tests execute with
  the caller's permissions. Temporary directories isolate stale inputs and
  caches. They provide no security sandbox.
* The runner reads Composer 2 `vendor/composer/installed.json` and offers
  ordinary zip-installed libraries in their default paths as a local package
  repository. Composer resolves only the requested dependencies, including
  their transitive requirements, and mirrors them into a disposable fixture.
  The temporary link to the vendor directory is removed before running any
  application. Packagist, networking, scripts and plugins are disabled.
  The runner regenerates the authoritative autoloader and keeps platform
  checks enabled. It never uses the original project's bootstrap or .env.
  It prints direct versions and a SHA-256 of the sorted name-to-version
  JSON map. Retain the same trusted installations to reproduce results.
  The version digest does not authenticate package contents.
* Every command and HTTP case has a fixed expected status, stdout and
  stderr. Stock PHP must meet that expectation first. Each candidate must
  then match the stock tuple byte for byte. HTTP entries emit status,
  content type and body, trimming trailing whitespace from the body.
  Each case starts a fresh process with private application caches, a
  fixture-only key, array sessions and in-memory requests.
* Composer projects run through `phpc run` and `build --composer`. Once
  compilation finishes, the runner deletes the complete staged project
  including vendor, then moves the build and every selected executable.
  Standalones launch with an empty PATH and a fresh extraction directory
  per binary. The original trusted installation stays untouched.
* Separate trace probes require a native hit in the moved seat calculator
  and application builds and a vendor module load in VM mode. The PHPUnit
  entry has no native kernel requirement. Framework entry scripts can run
  wholly in Zend under `phpc run`. A pass establishes CLI behavior for these
  cases only. The driver tests neither network transport nor long-running
  workers.
* The Python tests inject a failing stock result, independent status and
  stream mismatches, missing dispatch traces, changed upstream source and
  inherited settings. Run them with `-B` to avoid writing a bytecode cache.

## Verified local selections

The initial run used the compiler from `e20fbd1` on macOS with Composer
2.10.3. All selected Composer cases matched stock in `run`, moved
`build --composer`, moved standalone and moved standalone VM. Both PHP
versions passed the two offline cases and checksum rejection.

| Selection | PHP 8.3.38 | PHP 8.4.29 |
| --- | --- | --- |
| Symfony Console and DI | 7.4.27 with String and VarExporter 7.4.27 | 7.4.27 with String and VarExporter 8.2.2 |
| Laravel CLI and HTTP | Unavailable | 13.46.0 |
| Brick Math, Doctrine Inflector, Guzzle PSR-7 | 1.0.0, 2.1.1, 3.6.1 | 1.0.0, 2.1.1, 3.6.1 |
| Laravel configuration tests | Unavailable | 13.38.0 with PHPUnit 12.5.40 |

Composer rejected the available Laravel 13.46.0 installation on PHP 8.3
because its Symfony Console 8.2.1 requires PHP 8.4.1 or later. No complete
compatible Laravel dependency set was available offline. The local Symfony
Console distributions omitted upstream PHPUnit tests. Symfony coverage
comes from the original application fixture.
