# Doctrine DBAL with SQLite

This optional check compares the [embedded SDK](https://nwidart.github.io/phpc/guides/executable/)'s
stock PHP CLI with two relocated executables. It uses a local, file-backed
SQLite database. Run from the repository root with Python 3.9+ including
`sqlite3`, a C toolchain, Rust and an SDK with extension selection support.

## Install the locked dependencies

Use a PHP CLI with PDO, PDO SQLite and support for running Composer under
`php -n`. This step needs network access, curl, shasum and unzip. It verifies
Composer 2.10.3 and installs DBAL 4.6.0, Doctrine Deprecations 1.2.0,
PSR Cache 3.0.0 and PSR Log 3.0.2 into a fresh ignored directory.

~~~sh
set -eu
fixture=compatibility/applications/doctrine
mkdir -p compatibility/.build
tree=$(mktemp -d "$PWD/compatibility/.build/doctrine.XXXXXXXX")
mkdir "$tree/home"
cp "$fixture/composer.json" "$fixture/composer.lock" "$tree/"
curl -q -fsSL https://getcomposer.org/download/2.10.3/composer.phar -o "$tree/composer.phar"
echo "7a2d379d5b8ffdaa028580ef26494c36d2feef4b178d3dd1473a4dbc5e17c8d6  $tree/composer.phar" | shasum -a 256 -c -
env -i PATH="$PATH" HOME="$tree/home" COMPOSER_HOME="$tree/home/composer" \
    php -n "$tree/composer.phar" --working-dir="$tree" \
    --no-plugins --no-scripts --no-interaction install --no-dev --prefer-dist
~~~

## Run offline

Keep `tree` from the installation step. With Cargo dependencies cached,
build the compiler and point the runner at the SDK installation.

~~~sh
cargo build --offline --locked
export PHPC_EMBED_RUNTIME="$PWD/target/php-embedded/install"
python3 -B compatibility/applications/doctrine/check.py "$tree/vendor" --phpc target/debug/phpc
~~~

Use only a trusted vendor tree. The runner checks installed versions and
distribution references against [the lock](composer.lock). This checks
metadata and does not authenticate the installed code. The runner copies
the installation into a temporary project and executes it with the caller's
permissions. It runs no Composer commands and needs no credentials or server.

## What a pass covers

- The stock SDK CLI runs [the entry](main.php) with `-n`. Both PDO extensions
  must load and PDO must list the SQLite driver. A missing driver exits 2
  before autoloading. The manifest declares both extensions for discovery.
- Discovery must find the locked packages and every PHP file, including the
  generated loader. The strict audit must accept all PHP files as modules.
  [The policy](policy.json) omits only two vendor READMEs containing PHP
  examples. No application or dependency code is excluded.
- The runner builds `standalone --embedded --composer` with the full registry
  and with `--auto-extensions`. It checks the latter selects `pdo` and
  `pdo_sqlite` without manual overrides. DBAL supports other drivers, so
  the scanner may warn about dynamic PDO selection and retain extra drivers.
  Only SQLite is exercised.
- Both executables move out of the build directory. The runner deletes that
  directory, including the staged vendor tree, before launching either.
  Each process gets an empty PATH, private working directory, home, temporary
  directory and fresh external database. The original installation stays intact.
- A reused prepared insert commits an apostrophe and SQL NULL. A second
  transaction changes the ticket count from 1 to 6 before a duplicate seat
  raises DBAL's unique constraint exception with SQLSTATE `23000`. Rollback
  restores 1. The same connection commits a new seat and runs an ordered
  prepared query. The runner checks stock exit status, stdout and stderr
  against fixed expectations and requires the same bytes from each binary.
  Python independently reopens each database read-only after exit and checks
  all three rows, including the restored count and the new seat.
- A separate traced run of each executable checks that every included file
  has a virtual path and rejects reading its source. Its file list must match
  the VM trace, including the PDO SQLite driver and exception class.
  This covers the modules loaded by this workload. It does not trace arbitrary
  filesystem calls or establish native execution of DBAL methods.
