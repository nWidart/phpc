# WordPress bootstrap and front page

**Partial result.** A relocated embedded CLI installed WordPress 7.1.5 on
SQLite and rendered the same front page as stock PHP with no active plugins.
The full distribution failed strict packaging. After removing 102 static
assets from the disposable copy, plugin discovery still failed because
WordPress reads headers from PHP source. [The runner](check.py) exits **1**
for these known failures. It does not count matching HTML after a warning
as parity.

## Acquire the pinned inputs

Run from the repository root with Python 3.9+ including SQLite, curl, a C
toolchain, Rust and the [embedded SDK](https://nwidart.github.io/phpc/guides/embedded/). Use a
trusted SDK with PDO and PDO SQLite available under `php -n`. No server,
MySQL, WordPress installation or existing database is needed.

This is the only network step. To reuse an offline cache, set `inputs` to
a directory containing the same three files and skip the downloads.

~~~sh
set -eu
umask 077
mkdir -p compatibility/.build
inputs=$(mktemp -d "$PWD/compatibility/.build/wp.XXXXXXXX")
curl -qfsS https://downloads.wordpress.org/release/wordpress-7.1.5.zip \
    -o "$inputs/wordpress-7.1.5.zip"
curl -qfsS https://downloads.wordpress.org/plugin/sqlite-database-integration.3.2.1.zip \
    -o "$inputs/sqlite-database-integration.3.2.1.zip"
curl -qfsS https://getcomposer.org/download/2.10.3/composer.phar \
    -o "$inputs/composer.phar"
~~~

The runner checks SHA-256 against its pins before extracting an archive or
running Composer. For the recorded run, all 3,783 core files matched the
[WordPress en_US checksums](https://api.wordpress.org/core/checksums/1.0/?version=7.1.5&locale=en_US)
(MD5) and all 41 SQLite Database Integration files matched the
[plugin checksums](https://downloads.wordpress.org/plugin-checksums/sqlite-database-integration/3.2.1.json)
(SHA-256). Composer 2.10.3 uses the [Doctrine fixture's pin](../doctrine/README.md).
The pins identify the tested downloads. They do not provide independent
signatures.

## Run offline

Keep the input directory from the previous step. With Cargo dependencies
cached, substitute the SDK's installation path below.

~~~sh
CARGO_BUILD_JOBS=2 cargo build --offline --locked
export PHPC_EMBED_RUNTIME="$PWD/target/php-embedded/install"
fixture=compatibility/applications/wordpress
python3 -B "$fixture/test_check.py"
python3 -B "$fixture/check.py" "$inputs" --phpc target/debug/phpc
~~~

The [inventory tests](test_check.py) need no downloads or SDK. For the site
probe, expect exit 1 after the reduced checks. The full inventory has known
blockers, so a successful reduced run cannot establish parity. Exit 2 reports
a setup failure or an unexpected result, including a missing or additional
blocker. The runner deletes temporary projects, databases and executables
on normal exit. The input directory stays intact.

- The runner checks the SDK SQLite driver before installation. It moves the
  plugin's unchanged `db.copy` to `wp-content/db.php` and uses `DB_PATH` in
  a private state directory. The [site configuration](wp-config.php) blocks
  HTTP and mail through WordPress hooks, disables cron and file modifications,
  and derives salts from a fresh secret. The admin password is random.
  The check executes trusted code with the caller's permissions.
- [Composer](composer.json) mirrors the staged site as one local path package
  so discovery includes PHP and resources. Packagist, plugins, scripts and
  network access for Composer are disabled. WordPress uses its own loader.
- Before Composer runs, the probe inventories the staged WordPress tree,
  including the SQLite integration, drop-in and fixtures. It separates PHP
  modules and scans all remaining files for the byte pair `<?`. The matches
  must equal the five original [asset probe](../asset-classification/README.md)
  paths in `ASSETS` plus [97 additional paths](short-tag-assets.txt).
  The full audit must match every blocker and reason, every site module and
  every readable site resource. Only then does the probe remove the pinned
  matches from the disposable Composer mirror. The reduced audit must retain
  the same modules and readable resources with no blockers or exclusions.
- The [CLI entry](main.php) runs separate install, render and activation
  processes. It calls `wp_install`, publishes a front page and requests `/`
  through WordPress's `index.php`. The theme renders the post and a template
  part. Discovery uses `get_plugins('/fixture')`. Activation writes an option
  that the dynamically included filter reads on the next request.
- Stock SDK PHP runs first on the complete site, then again on the reduced
  site if needed. The runner checks fixed exit codes and both output streams.
  Python independently reopens each SQLite database read-only and checks
  the published page, theme, active plugin list and activation option.
- After audit, `standalone --embedded --composer` builds with the default
  extension registry. The runner moves the executable and deletes the build
  tree, including both copies of the site. It runs with an empty PATH in
  fresh state, then separately with a SQLite backup of the stock-activated
  site. The backup transfers no application files. The SQLite drop-in can
  create its own directory protection files in external state.

## Observed limits

The following results use macOS arm64, the PHP 8.4.29 v2 SDK, SQLite 3.54.0
and phpc at `a3840b0`.

1. Strict audit still rejected three bundled theme fonts, `customize-loader.js`
   and `vips/worker.min.js`. At `f8b343a` these were the only five blockers.
   The [short-tag check](https://nwidart.github.io/phpc/guides/source-free/#audit-and-build) also
   blocked 50 WOFF2, 28 WebP, 12 PNG, five JavaScript and two SVG files.
   All 102 came from the core ZIP. A match can be incidental or part of an
   XML declaration. It does not establish that the file executes PHP.
   The reduced build retained all 1,565 modules and 2,175 readable resources
   across the application and dependencies. It rendered `Hello from SQLite`
   in the same HTML as stock. It cannot serve or verify the omitted assets.
2. On stock PHP the plugin activated and the next page contained
   `Hello from SQLite!`. On the moved binary, `get_plugins` reached
   `get_file_data` in `wp-includes/functions.php:7038`. Reading the first
   8 KiB of the compiled plugin failed. Discovery returned no named plugin,
   the entry exited 5 before activation, and the database remained inactive.
3. With the stock-activated database, `wp-settings.php` also read the
   plugin header during bootstrap. The warning preceded the expected HTML.
   A separate VM trace confirmed the SQLite drop-in, plugin, dynamic include,
   template loader and both theme files executed. This case verifies behavior
   after stock activation only.

The check covers CLI requests and the fixture theme. It does not test HTTP
serving, admin screens, MySQL, automatic extension selection or native
compilation of WordPress methods.

## Isolate the header read

[The two-module probe](header.php) needs only the compiler and SDK. It
checks file metadata and performs the same bounded read without loading
WordPress, Composer or a database. Stock prints `header found`. The moved
binary sees the file but emits a stream warning and exits 5, consistent
with the [virtual path contract](https://nwidart.github.io/phpc/guides/source-free/#logical-paths).

~~~sh
(
    set -eu
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    mkdir "$work/build"
    cp -R "$fixture/header.php" "$fixture/plugin" "$work/build/"
    "$PHPC_EMBED_RUNTIME/bin/php" -n "$work/build/header.php"
    target/debug/phpc standalone --embedded "$work/build/header.php" \
        "$work/build/probe" plugin/fixture.php
    mv "$work/build/probe" "$work/moved"
    rm -rf "$work/build"
    cd "$work"
    env -i PATH="" HOME="$PWD" TMPDIR="$PWD" ./moved
)
~~~
