---
title: Load PHP extensions
description: Inspect the PHP extensions available to phpc and select the modules a script, directory bundle or standalone executable needs.
---

phpc runs PHP with `-n`, so extensions enabled in your usual INI files may be missing. Use a trusted PHP CLI installation and matching `php-config` on PATH, then inspect it.

```sh
phpc extensions
```

The JSON inventory lists PHP's executable, version, default extension directory and each supported module.

- A **built-in** module is already available in `php -n`.
- A **shared** module has passed a real load probe.
- **Missing** means there is no corresponding module file. Check the extension directory.
- **Incompatible** means a candidate exists but its probe failed, for example because of a module API mismatch or an unresolved library. Inspect the reported diagnostic and check the PHP version.

Inventory can load native code, so use only trusted installations. Without an explicit selection the previous commands and bundle formats are unchanged.

## Select modules

For a script that needs PDO SQLite, run

```sh
phpc run --extensions pdo_sqlite script.php
```

Selecting `pdo_sqlite` implies `pdo` and loads it first. The separate `sqlite3` API has its own selection. Add `sqlite3` if you use that API.

Place `--extensions` and its comma-separated list immediately after `run`, `discover`, `pack` or the macOS `standalone` command, before any other options. The list is case insensitive and rejects duplicate or unknown names. It accepts `pdo`, `pdo_sqlite`, `sqlite3`, `mbstring`, `openssl`, `curl`, `intl`, `bcmath` and `calendar`.

Built-ins always remain enabled. Selection makes them required. PHP startup warnings, a failing process or a missing requested module fail the probe.

There is no automatic Composer installation or extension inference. For example, `phpc discover --extensions intl path/to/main.php` checks Composer requirements with intl loaded. The same selection works before `--composer` and `--composer-vm` on standalone builds.

Reusable `build` output still relies on the caller's PHP invocation. For these directory builds, configure the PHP process that loads the build. For [embedded executables](../executable/), use the embedded toolchain's extension profile.

## Probe another directory

The default directory comes from `php -n -r 'echo ini_get("extension_dir");'`. On Homebrew, `php-config --extension-dir` may point at a different PECL directory. To try a specific trusted directory, use `phpc extensions --extension-dir DIR` or put `--extension-dir DIR` immediately after the selection list. For example, run

```sh
phpc extensions --extension-dir /path/to/modules
```

This only changes ordinary module lookup. OPcache remains a separately loaded Zend extension. The compiler accepts ASCII letters, digits, spaces and `/_-.@` in shared module directory paths.

## Move a package

:::note
Commands that call `target/release/phpc` run from a clone of the repository. If you installed phpc, call `phpc` instead.
:::

Use a matching CLI and headers. For explicit packages the compiler checks the PHP version against `php-config --version`, then also checks the actual relocated modules.

Build the compiler, inspect the installation and run the [fixture](https://github.com/nWidart/phpc/blob/main/tests/fixtures/extensions.php) with seven modules.

```sh
cargo build --offline --locked --release -j 2
phpc="$PWD/target/release/phpc"
"$phpc" extensions
modules=pdo,pdo_sqlite,sqlite3,mbstring,openssl,curl,intl
"$phpc" run --extensions "$modules" tests/fixtures/extensions.php
```

Then pack a directory bundle and build a standalone executable. Move each one before you run it.

```sh
work=$(mktemp -d)
"$phpc" pack --extensions "$modules" --files tests/fixtures/extensions.php "$work/app"
mv "$work/app" "$work/moved"
"$phpc" exec "$work/moved"

"$phpc" standalone --extensions "$modules" tests/fixtures/extensions.php "$work/tool"
mv "$work/tool" "$work/renamed"
mkdir "$work/cache"
TMPDIR="$work/cache" PATH= "$work/renamed"
```

Each run should print `42 CAFÉ ok offline é 12,345`. The fixture executes SQL in both in-memory APIs, uppercases UTF-8, encrypts and decrypts with OpenSSL, reads a local file through curl and uses ICU normalization and number formatting. It uses no network services.

- [Directory bundles](../bundles/) still require phpc and the original PHP and OPcache builds. Formats 4, 5 and 6 correspond to the existing virtual, local and file-backed layouts with explicit requirements. The manifest records ordered requirements, the shared subset and SHA-256 digests of the packaged modules and libraries. Built-ins add no files. The loader checks the host and copies only verified content to a private directory before probing or loading packaged code. The same modules participate in compilation, file-backed relocation and execution. As with other bundles, the manifest detects damage and supplies no proof of origin.
- [Standalone executables](../executable/#macos-launcher) embed the PHP executable and its dependencies. Shared modules and their linked non-system libraries join the same relocated, signed and verified runtime cache. The build reuses common libraries across the PHP and extension dependency graphs. Cache damage triggers private extraction. A startup check in the generated native module stops the application if PHP failed to register a selected shared extension.

## Limits

Packaging shared modules currently requires single-architecture macOS Mach-O inputs and the Apple tools described in the [standalone guide](../executable/#macos-launcher). Only linked libraries are followed. Runtime-loaded plugins, certificates, external configuration and databases remain application or host responsibilities.

## Verified scope and reproduction

On macOS arm64 with Homebrew PHP 8.4.29 and 8.3.38 NTS, both installations provided PDO, pdo_sqlite, sqlite3, mbstring, OpenSSL, curl, BCMath and Calendar as built-ins. The only ordinary shared module in either default directory was **intl**. Its dependency graph included four ICU libraries. The integration test deletes the source, launches a renamed executable with an empty PATH under sandbox-exec denying Homebrew and /usr/local reads, then damages the cached extension and runs again. The directory test removes and corrupts the module and a linked library. The ICU tests require a separate intl.so and skip that path if intl is built in or absent. Another macOS test uses BCMath and Calendar together, checks their manifest order and corrupts each packaged module in turn. It skips if either extension is missing.

The commands reuse `$phpc` and `$work` from [Move a package](#move-a-package).

```sh
for version in 8.4 8.3; do
    PATH="/opt/homebrew/opt/php@$version/bin:$PATH" \
      cargo test --offline --locked --release -j 2 --test extensions --test vm -- --test-threads=1 --nocapture
done

# Deliberate incompatibility using the two trusted installations
other=$(/opt/homebrew/opt/php@8.3/bin/php -n -r 'echo ini_get("extension_dir");')
PATH="/opt/homebrew/opt/php@8.4/bin:$PATH" "$phpc" extensions --extension-dir "$other"
PATH="/opt/homebrew/opt/php@8.4/bin:$PATH" "$phpc" pack --extensions intl --extension-dir "$other" \
  tests/fixtures/extensions.php "$work/incompatible"
```

The final command should fail before producing output. Other operating systems, universal binaries and shared variants of the original six local built-ins remain unverified. These tests establish offline operation only.

## Standalone check on a second Mac

Use Python 3.9+ and the release compiler built above. Set `RUNNER_TEMP` to a temporary directory if running locally. The default [smoke fixture](https://github.com/nWidart/phpc/blob/main/compatibility/extensions/smoke.php) requires BCMath, Calendar and intl. It checks decimal carry beyond native integer precision, leap-year arithmetic, native dispatch, an argument with a space and ICU normalization.

```sh
# Build job, with PHP and matching php-config on PATH
python3 -B compatibility/extensions/smoke.py build "$RUNNER_TEMP/smoke"

# Check job, after transferring tool and manifest.json into this directory
python3 -B compatibility/extensions/smoke.py check "$RUNNER_TEMP/smoke"
```

Use a new directory for the build. Transfer both files from the same trusted run to a compatible macOS runner of the same architecture. Run the [checker](https://github.com/nWidart/phpc/blob/main/compatibility/extensions/smoke.py) from the same revision. It uses Python's standard library and /usr/bin/sandbox-exec. The check job needs no PHP, Rust or compiler installation. The SHA-256 digest detects damage in transit. Anyone who can replace the artifact can replace the digest too.

The checker restores execute permission on a private renamed copy. It clears the child environment, sets an empty PATH, uses a fresh temporary directory and enables native and cache tracing. The sandbox denies network access and reads from Homebrew, /usr/local, the repository, the artifact directory, the original PHP binary and its module directory. The checker verifies exact output, cache publication and reuse, and the set of extracted modules. It flips a byte in each shared module separately and requires a successful launch with private extraction. A successful command prints a JSON report. Check `shared` for actual dynamic coverage, as built-ins require no separate files.

## Reproduce two additional shared modules

To exercise shared BCMath and Calendar even when the host includes them statically, build a private CLI using a trusted local php-src checkout. Use Autoconf, pkg-config, re2c and a recent Bison on PATH. The following commands use an exported release tag and a temporary install prefix. They leave the source checkout and global installs alone.

```sh
set -eo pipefail
export PATH="/opt/homebrew/opt/bison/bin:$PATH"
work=$(mktemp -d /private/tmp/phpc-extensions.XXXXXXXX)
for version in 8.4.29 8.3.38; do
    src="$HOME/Sites/php/php-src-$version"
    mkdir "$work/src-$version"
    git -C "$src" archive "php-$version" | tar -xf - -C "$work/src-$version"
    (
        cd "$work/src-$version"
        ./buildconf --force
        CFLAGS=-O1 ./configure --prefix="$work/php-$version" \
            --disable-all --enable-cli --disable-cgi --disable-phpdbg \
            --enable-tokenizer --enable-opcache --disable-opcache-jit \
            --enable-bcmath=shared --enable-calendar=shared
        make -j2
        make install
    )
    (
        export PATH="$work/php-$version/bin:$PATH"
        cargo test --offline --locked --release -j 1 --test extensions \
            decimal_and_calendar -- --nocapture
        python3 -B compatibility/extensions/smoke.py build --shared-pair "$work/pair-$version"
    )
    python3 -B compatibility/extensions/smoke.py check "$work/pair-$version"
done
```

The `--shared-pair` build omits intl and fails unless both additional modules are shared.
On macOS arm64, private PHP 8.3.38 and 8.4.29 passed the moved directory test
and standalone checks with their install prefixes temporarily moved away.
Both recovered after independent corruption of each cached module. Both
Homebrew versions passed the default standalone check with shared intl and
built-in BCMath and Calendar. Execution on a separate Mac remains unverified.
