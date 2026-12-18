---
title: Build a CLI executable
---

Choose the embedded runtime on macOS or Linux to run without installing PHP on the destination. Build on a matching OS and CPU. Both options below run CLI programs only.

## Embedded runtime

From a [phpc checkout](https://github.com/nWidart/phpc), install the [macOS or Linux build dependencies](https://github.com/nWidart/phpc/blob/main/docs/embedded.md#build-the-toolchain-once). Supply a trusted php-src clone containing the `php-8.4.29` tag. Use an absolute path without spaces.

```sh
cargo build --release --locked
python3 experiments/embedded/build.py /path/to/php-src target/php-embedded
export PHPC_EMBED_RUNTIME="$PWD/target/php-embedded/install"
```

Keep the toolchain in place. In each new shell, repeat the export from the checkout root. Build the demo with a fresh output name.

```sh
target/release/phpc standalone --embedded --auto-extensions examples/demo.php target/demo-linked
PHPC_TRACE=1 ./target/demo-linked
```

Expect two native calls and one fallback. Copy only the executable to a compatible host and repeat the test. Linux still requires compatible system libraries. Check [available extensions and system dependencies](https://github.com/nWidart/phpc/blob/main/docs/embedded.md#runtime-profile).

For an installed Composer project, [check the audit](../audit/) first. Replace the entry path below.

```sh
target/release/phpc standalone --embedded --composer /path/to/bin/console target/console
```

## macOS launcher

Use the launcher if you need a physical file tree or shared extensions. Install Rust, Apple command line tools and a matching PHP CLI, `php-config` and `opcache.so`. From the phpc checkout with phpc on PATH, run

```sh
phpc standalone examples/demo.php target/demo-mac
./target/demo-mac
```

First launch extracts PHP to a private cache and starts a child process. Allow execution in the temporary directory. Review [cache behavior](https://github.com/nWidart/phpc/blob/main/docs/standalone.md) and runtime licenses before distribution.
