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
| `--laravel VENDOR` | Laravel framework | Artisan success and blank label with exit 2, injected route parameter and service, JSON, escaped Blade HTML, domain exception (409), route constraint miss (404) and unsupported method (405) |
| `--twig VENDOR` | Twig | Escaped HTML, missing template with exit 3 and stderr, reuse of compiled PHP with different data |
| `--packages VENDOR` | Brick Math, Doctrine Inflector, Guzzle PSR-7 | Authoritative class map and missing class, multiplication beyond PHP integer range, pluralization, in-memory request headers and body, invalid number exception with exit 3 |
| `--upstream VENDOR --laravel-source DIR` | Laravel framework and PHPUnit | 33 reviewed configuration repository tests including dotted keys, array access, macros and type errors |

### Pinned Twig setup for PHP 8.3 and 8.4

The [lock file](twig-dependencies/composer.lock) pins Twig 3.31.1 and three
transitive packages. Only the initial installation needs network access.
Run from the repository root with Composer 2 and PHP 8.3 or 8.4.

~~~sh
set -eu
mkdir -p compatibility/.build
tree=$(mktemp -d "$PWD/compatibility/.build/twig.XXXXXXXX")
mkdir "$tree/home"
cp compatibility/applications/twig-dependencies/composer.json \
   compatibility/applications/twig-dependencies/composer.lock "$tree/"
env -i PATH="$PATH" HOME="$tree/home" COMPOSER_HOME="$tree/home/composer" \
    php -n "$(command -v composer)" --working-dir="$tree" \
    --no-plugins --no-scripts --no-interaction install --no-dev --prefer-dist
python3 -B compatibility/applications/run.py --twig "$tree/vendor"
~~~

The offline runner checks installed versions and distribution references
against the lock and verifies the entire resolved version map. It relies on
the supplied files being trusted. The compiler discovers the vendor tree,
seat calculator, configuration and Twig template from the entry script.
Add `--standalone --vm` on macOS to exercise both moved binaries.

Each mode gets a fresh directory for three processes. The first render
must load the generated PHP file from that directory. A missing template
must raise `LoaderError`. A final render must show a different reservation
count. The compiled file must keep its path, inode, modification time and
contents through the error and second render. This tests runtime generation
with a physical template, outside the strict source-free profile.

### Pinned Laravel setup for PHP 8.3 and 8.4

The [lock file](laravel-dependencies/composer.lock) pins Laravel 13.46.0,
Symfony Console 7.4.27 and PHPUnit 12.5.48 with their transitive dependencies.
It was resolved on PHP 8.3 without a platform override. The same installation
can supply both Laravel suites on both PHP versions. The application uses
75 packages. The configuration suite uses all 100, including PHPUnit.

This optional setup needs network access. Run from the repository root with
PHP 8.3 on `PATH`. It keeps the Composer home, cache, packages and reviewed
test source in a fresh ignored directory. If you already have the reviewed
source checkout, skip the download and point `--laravel-source` at that checkout.

~~~sh
set -eu
mkdir -p compatibility/.build
tree=$(mktemp -d "$PWD/compatibility/.build/laravel.XXXXXXXX")
mkdir -p "$tree/home" "$tree/source/tests/Config"
cp compatibility/applications/laravel-dependencies/composer.json \
   compatibility/applications/laravel-dependencies/composer.lock "$tree/"
env -i PATH="$PATH" HOME="$tree/home" TMPDIR="$tree/home" \
    COMPOSER_HOME="$tree/home/composer" COMPOSER_CACHE_DIR="$tree/cache" \
    php -n "$(command -v composer)" --working-dir="$tree" \
    --no-plugins --no-scripts --no-interaction install --no-dev --prefer-dist
rev=3add6c500f8620159d74c6b0132cbdf32b832685
curl -q -fsSL --proto '=https' \
    "https://raw.githubusercontent.com/laravel/framework/$rev/tests/Config/RepositoryTest.php" \
    -o "$tree/source/tests/Config/RepositoryTest.php"
~~~

Keep `tree` set to this directory for subsequent offline runs. On Apple
Silicon with both Homebrew PHP installations, run the following.

~~~sh
for version in 8.3 8.4; do
    PATH="/opt/homebrew/opt/php@$version/bin:$PATH" \
        python3 -B compatibility/applications/run.py \
        --laravel "$tree/vendor" --upstream "$tree/vendor" \
        --laravel-source "$tree/source" --standalone --vm || exit 1
done
~~~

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
  checks enabled for PHP and extensions. It never uses the original
  project's bootstrap or .env.
  It prints direct versions and a SHA-256 of the sorted name-to-version
  JSON map. Retain the same trusted installations to reproduce results.
  The version digest does not authenticate package contents.
* Every command and HTTP case has a fixed expected status, stdout and
  stderr. Stock PHP must meet that expectation first. Each candidate must
  then match the stock tuple byte for byte. HTTP entries emit status,
  content type and body, trimming trailing whitespace from the body.
  Each case starts a fresh process. Apart from Twig’s cache sequence,
  the framework cases use private application caches, a
  fixture-only key, array sessions and in-memory requests.
* Composer projects run through `phpc run` and `build --composer`. Once
  compilation finishes, the runner deletes the complete staged project
  including vendor, then moves the build and every selected executable.
  Standalones launch with an empty PATH and a fresh extraction directory
  per binary. The original trusted installation stays untouched.
* Separate trace probes require a native hit in the moved seat calculator
  and application builds and a vendor module load in VM mode. Twig must
  dispatch its own `Environment.php` through the VM. The PHPUnit
  entry has no native kernel requirement. Framework entry scripts can run
  wholly in Zend under `phpc run`. A pass establishes CLI behavior for these
  cases only. The driver tests neither network transport nor long-running
  workers.
* The Python tests inject a failing stock result, independent status and
  stream mismatches, missing dispatch traces, changed upstream source and
  inherited settings. Run them with `-B` to avoid writing a bytecode cache.

## Verified local selections

With the compiler from `1e69bfd` on macOS arm64, Composer 2.10.3 and
the four locked packages, all three Twig cases matched PHP 8.3.38 and
8.4.29 in `run`, moved Composer builds and both moved standalone modes.

### Earlier selections

The macOS arm64 runs used the compiler from `9a31edd` and Composer 2.10.3.
The Symfony and package rows retain the earlier integration results.
The Laravel rows use the pinned tree above.
All selected Composer cases matched stock in `run`, moved `build --composer`,
moved standalone and moved standalone VM. Both PHP versions passed the two
offline cases and checksum rejection.

| Selection | PHP 8.3.38 | PHP 8.4.29 |
| --- | --- | --- |
| Symfony Console and DI | 7.4.27 with String and VarExporter 7.4.27 | 7.4.27 with String and VarExporter 8.2.2 |
| Laravel CLI and HTTP (7 cases) | 13.46.0 | 13.46.0 |
| Brick Math, Doctrine Inflector, Guzzle PSR-7 | 1.0.0, 2.1.1, 3.6.1 | 1.0.0, 2.1.1, 3.6.1 |
| Laravel configuration (33 tests) | 13.46.0 with PHPUnit 12.5.48 | 13.46.0 with PHPUnit 12.5.48 |

PHP 8.4 also passed the original Laravel 13.46.0 application with Symfony
Console 8.2.1 and the 13.38.0 configuration suite with PHPUnit 12.5.40.
On PHP 8.3, the runner rejected that original application tree during
dependency resolution because Symfony Console 8.2.1 requires PHP 8.4.1
or later. The separate Symfony suite uses the application fixture.
Its distributions omitted upstream PHPUnit tests.
