# Install a web SDK

Use one **experimental web SDK** per target. It contains phpc, the Rust server, PHP 8.4.29 NTS, OPcache, PHP headers and the link inputs for the full and selected profiles. A plain application build needs a C toolchain. It needs no Rust, PHP source checkout or separately installed PHP. Use Composer 2 to install a Composer application's dependencies.

## Choose a target

Build on the OS and architecture that will run the app. A Mac binary cannot run in a Linux container. For a container, build inside a matching Linux environment. The Linux SDKs target Debian 12 with glibc.

| Host | Set `target` to | Application build prerequisites |
| --- | --- | --- |
| macOS Apple Silicon | `aarch64-apple-darwin` | Xcode command line tools including the macOS SDK |
| Linux amd64 | `x86_64-unknown-linux-gnu` | Debian packages below |
| Linux arm64 | `aarch64-unknown-linux-gnu` | Same Debian packages |

```sh
apt-get update
apt-get install -y --no-install-recommends build-essential libcurl4-openssl-dev \
  libxml2-dev libonig-dev libssl-dev libsqlite3-dev zlib1g-dev ca-certificates
```

## Download and verify

Choose a trusted [release](https://github.com/nWidart/phpc/releases) that lists the web SDK and its companion checksum. The ordinary `phpc-<tag>-<target>` archive is the compiler alone. Before a release is available, a successful [Web SDK run](https://github.com/nWidart/phpc/actions/workflows/web-sdk.yml) provides the same pair inside the `phpc-web-sdk-<target>` artifact. Use only a trusted revision. A checksum detects damage but cannot establish who supplied both files.

Set `tag` to that release tag, including the leading `v`, and `target` from the table. Use a new directory without spaces. The following example uses the GitHub CLI on Linux arm64 with a release tag in `$tag`.

```sh
set -eu
target=aarch64-unknown-linux-gnu
name="phpc-web-sdk-${tag}-$target"
gh release download "$tag" -R nWidart/phpc -p "$name.tar.gz" -p "$name.tar.gz.sha256"
if command -v sha256sum >/dev/null; then
    sha256sum -c "$name.tar.gz.sha256"
else
    shasum -a 256 -c "$name.tar.gz.sha256"
fi
tar -xzf "$name.tar.gz"
export PHPC_EMBED_RUNTIME="$PWD/$name"
unset PHPC_SERVER_LIB
export PATH="$PHPC_EMBED_RUNTIME/bin:$PATH"
php -n -r 'echo PHP_VERSION, " ", implode(", ", PDO::getAvailableDrivers()), PHP_EOL;'
```

Expect `8.4.29 mysql, sqlite`. For an Actions artifact, unpack its outer zip and start at the checksum step with `name` set to the archive name minus `.tar.gz`. Keep the SDK outside the application. The packaged `php-config` provides SDK paths and PHP identity for phpc. It isn't a general PHP extension development kit.

[Build a page](web.md#try-a-page) or run these commands in the root of an installed Composer application.

```sh
phpc build --web -o ../site
../site --port 8080
```

## Check extension requirements

Both web profiles check production `ext-*` requirements from Composer discovery against the SDK's PHP. Providers and replacements count. Use Composer to check version constraints. A missing requirement names the extension and the package that needs it. The default profile links every module. `--auto-extensions` [scans the packaged code](embedded.md#select-extensions-per-application), adds dependencies and checks the linked bytecode producer's registry. A smaller profile can still require system libraries at link time.

The SDK includes curl, PDO SQLite and PDO MySQL with mysqlnd. The scanner recognizes literal `mysql:` and `sqlite:` prefixes. Direct `new PDO(...)` and `PDO::connect(...)` calls with an unavailable literal driver such as `pgsql:` stop the build. With a variable DSN the diagnostic lists the available and selected drivers. Check your deployment configuration. A scan can miss aliases, generated calls and framework settings, or retain code from unused branches.

For a [trusted Laravel app](laravel-web.md) using MySQL and curl, review the inventory before letting phpc boot the app to compile Blade. Pin both extensions when selecting modules.

```sh
phpc audit --laravel public/index.php
phpc build --web --auto-extensions --extension curl --extension pdo_mysql \
  --trust-laravel public/index.php -o ../mysql-site
```

Pin every driver the deployed app can select or keep the full profile. An override cannot add an absent driver. A PostgreSQL, SQL Server, GD or intl requirement needs a different runtime. See [Laravel web builds](laravel-web.md) for resource policies and runtime state.

## Deploy and upgrade

Copy the executable to a compatible system. Provide application state, credentials, CA roots and external services separately. Include any required OpenSSL providers. Check trusted outputs with `otool -L ./site` on macOS and `ldd ./site` on Linux.

- macOS uses the system libcurl, XML, iconv, SQLite, resolver and zlib libraries as needed. The SDK links OpenSSL and Oniguruma statically. Check the minimum OS with `vtool -show-build` on the SDK tools and your app.
- A Debian 12 runtime covering the full profile needs `ca-certificates libcurl4 libxml2 libonig5 libssl3 libsqlite3-0 zlib1g` and their dependencies, including the system C runtime. mysqlnd needs no separate MySQL client library. No PHP, compiler or SDK needs to travel with the app.

Keep the SDK's `licenses/` directory with redistributed binaries. It contains acknowledgments, PHP and Zend licenses, PHP's redistribution notes, bundled library notices, phpc and Rust dependency licenses, and the static macOS library licenses where applicable. Review those terms and the licenses for your application, Composer packages and any system libraries or data you redistribute.

For upgrades, unpack the new archive alongside the old one. Switch both `PHPC_EMBED_RUNTIME` and the compiler on PATH, unset `PHPC_SERVER_LIB`, reinstall compatible dependencies and rebuild into a fresh output. Test the moved app before switching traffic. Keep the previous executable and SDK for rollback. Never combine files across releases. Format v3 checks `sdk.json`, the target, compiler, PHP ABI, ordered registry, versioned server archive, private site entry point and SHA-256 digests before building. Private v1/v2 CLI installations retain their existing layouts.

## Reproduce the release checks

Maintainers use the [private builder prerequisites](embedded.md#build-the-toolchain-once), plus `libcurl4-openssl-dev` on Debian. Run from a single phpc checkout with an unused output path. The [packager](../experiments/embedded/package.py) builds both locked Rust crates and uses the pinned PHP export. It normalizes archive metadata for a given payload. The toolchain, system packages and PHP build paths can affect the binaries.

```sh
mkdir -p target
PHPC_JOBS=2 python3 -B experiments/embedded/build.py --web /path/to/php-src target/php-sdk
python3 -B experiments/embedded/package.py target/php-sdk dist
python3 -B experiments/embedded/smoke.py target/apps --build-from dist
python3 -B experiments/embedded/smoke.py target/apps
```

Use one archive per `dist` directory. The [release workflow](../.github/workflows/release.yml) requires [native package, consumer and relocation jobs](../.github/workflows/web-sdk.yml) on each target before publication. The [smoke check](../experiments/embedded/smoke.py) verifies the archive, moves the SDK, rejects mixed inputs, builds apps, then runs the moved executables with an empty PATH. It checks system libraries, a zero-native page, native dispatch and overflow replay, curl reading a local file, PDO MySQL reaching a missing socket and a CLI SQLite query.

Local verification covered **macOS 27.2.1 arm64** on the build Mac with Homebrew and /usr/local reads denied at runtime, and **Debian 12.15 arm64** in separate build, consumer and runtime containers. On that Mac, both full and selected builds of the Laravel 13.46 fixture returned JSON and Blade responses. A temporary route read a local file with curl and queried a disposable MySQL 8.4 server through Laravel. This did not test remote TLS or production deployment. A fresh Mac, Linux amd64 and musl were unverified locally. Consult the checks for the exact revision you download.
