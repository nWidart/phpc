---
title: Build the embedded toolchain from source
description: Build the pinned PHP toolchain for embedded executables, select it with PHPC_EMBED_RUNTIME and run its tests.
---

Most users need none of this. The [phpc SDK](../../getting-started/install/) is the same toolchain, prebuilt for CLI and HTTP, and its `phpc` finds it without any variable. Build from source to work on phpc itself or to test a target without a published SDK.

:::note
Commands that call `target/release/phpc` run from a clone of the repository.
:::

## Build the toolchain once

Build natively on each target. Verified hosts are macOS arm64 and Debian 12 arm64 with glibc. The builder also accepts Linux x86-64, which still needs a verification run. The toolchain records its OS, architecture and PHP version. Existing macOS v1 installations still support the fixed profile. Rebuild in a new directory for the extension registry.

### macOS

Use Apple command line tools, Cargo, Python 3, Git, GNU autoconf, Bison, re2c, pkg-config, Homebrew OpenSSL 3 and Oniguruma under `/opt/homebrew`. Supply a trusted local php-src repository containing tag `php-8.4.29`, commit `7d70f887545452179c543abf44c97d643498f62d`. The [builder](https://github.com/nWidart/phpc/blob/main/experiments/embedded/build.py) exports that exact revision into a new directory and leaves the original checkout untouched. Choose a simple absolute path without spaces. Keep the installation in place because php-config uses absolute header paths.

```sh
cargo build --release --locked
python3 experiments/embedded/build.py /path/to/php-src target/php-embedded
export PHPC_EMBED_RUNTIME="$PWD/target/php-embedded/install"
"$PHPC_EMBED_RUNTIME/bin/php" -n -m
```

### Linux

Use a native Rust toolchain supporting edition 2024, Python 3.9+, Git and the same pinned php-src checkout. For Debian 12, install the following build dependencies and run the same builder in an unused directory.

```sh
apt-get install build-essential pkg-config autoconf bison re2c git python3 \
  libxml2-dev libonig-dev libssl-dev libsqlite3-dev zlib1g-dev
cargo build --release --locked
PHPC_JOBS=4 python3 experiments/embedded/build.py /path/to/php-src target/php-linux
export PHPC_EMBED_RUNTIME="$PWD/target/php-linux/install"
target/release/phpc standalone --embedded --auto-extensions examples/demo.php target/my-demo
ldd target/my-demo
env -i PATH= PHPC_TRACE=1 ./target/my-demo
```

To check a Linux demo in isolation, mount only the executable into a matching Debian container. A successful run traces the VM entry, two native calls and one overflow fallback.

```sh
docker run --rm --network none --read-only --user 65534:65534 \
  -v "$PWD/target/my-demo:/app:ro" -e PATH= -e PHPC_TRACE=1 \
  -e PHPC_VM_TRACE=1 debian:bookworm /app
```

For tests, put `$PHPC_EMBED_RUNTIME/bin` first on PATH and install Composer 2. Run `ldd` only on trusted output. The ELF includes PHP, OPcache, generated code and VM images, and relies on the target's dynamic loader and system libraries. The demo ran as an unprivileged user in a separate read-only Debian container with networking disabled. It needed libc, libm and zlib. The relocated Symfony CLI ran in a second Debian container with libxml2 and libonig5 installed, without PHP or Composer. Other selections may require libssl, libcrypto, libsqlite3 or their dependencies. Deploy to a compatible glibc userland. No musl or fully static build has been verified.

### Manual Linux x86-64 check

Run [Reviewed PHP on Linux x86-64](https://github.com/nWidart/phpc/blob/main/.github/workflows/embedded-linux.yml)
from the Actions tab on `main`. This job runs only on manual dispatch. The
[Debian builder](https://github.com/nWidart/phpc/blob/main/experiments/embedded/linux.Dockerfile) compiles the
locked release compiler, fetches the exact PHP commit from the SDK builder
and builds the SDK and demo offline. Both container images use pinned
multi-platform digests. The package repositories still supply build tools.

The clean Debian container receives only the demo, with an empty PATH,
read-only filesystem, unprivileged user and no network. Output and exit
status must match the SDK CLI. The trace must show the VM entry, both native
calls and the overflow fallback. A separate restricted container uses a
writable temporary filesystem for the [90 reviewed PHPTs](https://github.com/nWidart/phpc/blob/main/compatibility/upstream/README.md).
It receives no host mounts, credentials or network. The job checks the SDK
identity and requires 90 strict matches in each mode. Only the path-free
report is uploaded. A manual run on the native runner is needed to verify
x86-64 support.

## Runtime profile

The build produces a normal CLI and shared OPcache for generating bytecode, plus a static library for linking applications. The compiler selects that CLI and its php-config for embedded builds. The [available profile](https://github.com/nWidart/phpc/blob/main/experiments/embedded/configure.sh) includes mbstring, OpenSSL, XML, sessions, fileinfo, PDO and SQLite. Add `--web` to `build.py` for curl and PDO MySQL via mysqlnd. On Debian this also needs `libcurl4-openssl-dev` when building and `libcurl4` when running a curl application. Neither profile includes intl or GD. Review discovery warnings and test the code paths you need. The builder does not bundle external data such as CA stores or OpenSSL providers. Review licenses and distribution requirements before shipping any runtime.

## Run the embedded tests

These commands check the embedded runtime. For the launcher, see its [verification and limits](../../explanation/embedded-runtime/#verification-and-limits).

```sh
cargo test --locked --test embedded --test embedded_storage --test source_free --test extensions --test virtual_glob
python3 -B compatibility/phpt.py --embedded --auto-extensions --jobs 2
python3 -B compatibility/upstream/run.py --php-src /path/to/php-src --auto-extensions
```

Set PHPC_EMBED_RUNTIME first. The Rust integration tests skip the linked cases when it is absent. The [CLI test](https://github.com/nWidart/phpc/blob/main/tests/embedded.rs) deletes the sources, moves the app, checks its PID, arguments, streams, shutdown, exit 23, included paths and native overflow replay. A copy with damaged VM bytes (re-signed locally on macOS) must fail before its entry runs. The [Composer cases](https://github.com/nWidart/phpc/blob/main/tests/source_free.rs) cover PSR-4 autoloading, reflection, resource policy, SQLite, binary resources and empty caches.

The explanation records the [earlier verification results](../../explanation/embedded-runtime/#verification-results).

## Run the web worker tests

Run the callback tests with the v2 SDK and Composer 2. They exercise both
registries without a network connection and skip if `PHPC_EMBED_RUNTIME`
is unset.

```sh
export PATH="$PHPC_EMBED_RUNTIME/bin:$PATH"
cargo test --locked --bin phpc web_worker
```

The explanation describes the [internal web worker](../../explanation/embedded-runtime/#internal-web-worker) these tests exercise.
