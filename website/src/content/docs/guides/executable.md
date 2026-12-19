---
title: Build a CLI executable
---

Choose the embedded runtime on macOS or Linux to run without installing PHP on the destination. Build on a matching OS and CPU. Both options below run CLI programs only. For HTTP, [build a web executable](../web/#export-one-executable).

## Embedded runtime

[Install the phpc SDK](https://github.com/nWidart/phpc/blob/main/docs/sdk.md) and open a [phpc checkout](https://github.com/nWidart/phpc) for the example. Choose a fresh output name.

```sh
phpc compile examples/demo.php -o demo
PHPC_TRACE=1 ./demo
```

Expect two native calls and one fallback. Copy only the executable to a compatible host and repeat the test. Linux still requires compatible system libraries. Check [available extensions and system dependencies](https://github.com/nWidart/phpc/blob/main/docs/embedded.md#runtime-profile).

For an installed Composer project, [check the audit](../audit/) first. Replace the entry path below.

```sh
phpc standalone --embedded --composer /path/to/bin/console console
```

To [limit the final file size](https://github.com/nWidart/phpc/blob/main/docs/embedded.md#limit-the-final-executable-size), put `--binary-budget=BYTES` immediately after `--embedded` or `--web`. Add `--raw-modules=TRACE` alongside it to prioritize modules loaded by a representative run. Every module remains available.

## macOS launcher

Use the launcher if you need a physical file tree or shared extensions. Install Rust, Apple command line tools and a matching PHP CLI, `php-config` and `opcache.so`. From the phpc checkout with phpc on PATH, run

```sh
phpc standalone examples/demo.php target/demo-mac
./target/demo-mac
```

First launch extracts PHP to a private cache and starts a child process. Allow execution in the temporary directory. Review [cache behavior](https://github.com/nWidart/phpc/blob/main/docs/standalone.md) and runtime licenses before distribution.
