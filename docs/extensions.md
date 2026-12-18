# Explicit PHP extensions

Use a trusted PHP CLI installation and matching `php-config` on PATH. The compiler runs PHP with `-n` so locally configured INI files do not select modules. Without an explicit selection the previous commands and bundle formats are unchanged.

## Inspect and select

```sh
cargo build --offline --locked --release -j 2
phpc="$PWD/target/release/phpc"
"$phpc" extensions
modules=pdo,pdo_sqlite,sqlite3,mbstring,openssl,curl,intl
"$phpc" run --extensions "$modules" tests/fixtures/extensions.php
```

The JSON inventory lists PHP's executable, version, default extension directory and each supported module. A **built-in** module is already available in `php -n`. A **shared** module has passed a real load probe. **Missing** means there is no corresponding module file. **Incompatible** means a candidate exists but its probe failed, for example because of a module API mismatch or an unresolved library. Inspect the reported diagnostic. Inventory can load native code, so use only trusted installations.

Use `--extensions` immediately after `run`, `discover`, `pack` or `standalone`, before any other options. The list is case insensitive, rejects duplicate or unknown names and takes the seven names shown above. Selecting `pdo_sqlite` implies `pdo` and loads it first. The separate `sqlite3` API has its own selection. Built-ins always remain enabled. Selection makes them required. There is no automatic Composer installation or extension inference. For example, `phpc discover --extensions intl path/to/main.php` checks Composer requirements with intl loaded. The same selection works before `--composer` and `--composer-vm` on standalone builds. Reusable `build` output still relies on the caller's PHP invocation.

The default directory comes from `php -n -r 'echo ini_get("extension_dir");'`. On Homebrew, `php-config --extension-dir` may point at a different PECL directory. To try a specific trusted directory, use `phpc extensions --extension-dir DIR` or put `--extension-dir DIR` immediately after the selection list. This only changes ordinary module lookup. OPcache remains a separately loaded Zend extension. The compiler accepts ASCII letters, digits, spaces and `/_-.@` in shared module directory paths. Use a matching CLI and headers. For explicit packages the compiler checks the PHP version against `php-config --version`, then also checks the actual relocated modules. PHP startup warnings, a failing process or a missing requested module fail the probe.

## Move a package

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

Each run should print `42 CAFÉ ok offline é 12,345`. The [fixture](../tests/fixtures/extensions.php) executes SQL in both in-memory APIs, uppercases UTF-8, encrypts and decrypts with OpenSSL, reads a local file through curl and uses ICU normalization and number formatting. It uses no network services.

- [Directory bundles](bundles.md) still require phpc and the original PHP and OPcache builds. Formats 4, 5 and 6 correspond to the existing virtual, local and file-backed layouts with explicit requirements. The manifest records ordered requirements, the shared subset and SHA-256 digests of the packaged modules and libraries. Built-ins add no files. The loader checks the host and copies only verified content to a private directory before probing or loading packaged code. The same modules participate in compilation, file-backed relocation and execution. As with other bundles, the manifest detects damage and supplies no proof of origin.
- [Standalone executables](standalone.md) embed the PHP executable and its dependencies. Shared modules and their linked non-system libraries join the same relocated, signed and verified runtime cache. The build reuses common libraries across the PHP and extension dependency graphs. Cache damage triggers private extraction. A startup check in the generated native module stops the application if PHP failed to register a selected shared extension.

## Verified scope and reproduction

On macOS arm64 with PHP 8.4.29 and 8.3.38 NTS, both installations provided PDO, pdo_sqlite, sqlite3, mbstring, OpenSSL and curl as built-ins. Only **intl** exercised dynamic loading and independent module packaging. Its dependency graph included four ICU libraries. The integration test deletes the source, launches a renamed executable with an empty PATH under sandbox-exec denying Homebrew and /usr/local reads, then damages the cached extension and runs again. The directory test removes and corrupts the module and a linked library. The shared-module tests require a macOS installation with a separate intl.so and skip that path if intl is built in or absent.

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

The final command should fail before producing output. Packaging shared modules currently requires single-architecture macOS Mach-O inputs and the Apple tools described in the standalone guide. Other operating systems, separate clean Macs, universal binaries and shared variants of the six local built-ins remain unverified. Only linked libraries are followed. Runtime-loaded plugins, certificates, external configuration and databases remain application or host responsibilities. These tests establish offline operation only.
