---
title: Build a CLI executable
description: Build one executable for a PHP CLI program with the embedded runtime on macOS or Linux, or with the macOS launcher.
---

Choose the embedded runtime on macOS or Linux to run without installing PHP on the destination. Build on a matching OS and CPU. Both options below run CLI programs only. For HTTP, [build a web executable](../web/#export-one-executable).

:::note
Commands that call `target/release/phpc` run from a clone of the repository. If you installed phpc, call `phpc` instead.
:::

## Embedded runtime

[Install the phpc SDK](../../getting-started/install/) and open a [phpc checkout](https://github.com/nWidart/phpc) for the example. Choose a fresh output name.

```sh
phpc compile examples/demo.php -o demo
PHPC_TRACE=1 ./demo
```

Expect two native calls and one fallback. Copy only the executable to a compatible host and repeat the test. Linux still requires compatible system libraries. Check [available extensions and system dependencies](../embedded/#runtime-profile).

For an installed Composer project, [check the audit](../audit/) first. Replace the entry path below.

```sh
phpc standalone --embedded --composer /path/to/bin/console console
```

To [limit the final file size](../embedded/#limit-the-final-executable-size), put `--binary-budget=BYTES` immediately after `--embedded` or `--web`. Add `--raw-modules=TRACE` alongside it to prioritize modules loaded by a representative run. Every module remains available.

## macOS launcher

Use the launcher if you need a physical file tree or shared extensions. For a single-process build with in-memory modules and resources, see the [embedded PHP toolchain](../embedded/). The following instructions cover the extracting launcher.

The experimental standalone command produces one executable for the build machine's architecture. It embeds PHP CLI, OPcache, their linked non-system libraries, the generated extension and the selected compiled Zend modules. The app starts the included PHP runtime as a child process. No PHP, Composer, Rust, Homebrew or phpc command is needed on the target.

### Build and run

Install Rust, Apple command line tools and a trusted PHP installation with a matching PHP CLI, `php-config` and `opcache.so`. The macOS build uses rustc (edition 2024), cc, otool, install_name_tool and codesign. Use a new output filename. From the phpc checkout with phpc on PATH, run

```sh
phpc standalone examples/demo.php target/demo-mac
./target/demo-mac
```

First launch extracts PHP to a private cache. The application needs a writable temporary directory that permits execution. Review [cache behavior](#what-happens-at-launch) and runtime licenses before distribution.

From a clone, build phpc first.

```sh
cargo build --release --locked
target/release/phpc standalone examples/demo.php target/my-demo
PHPC_TRACE=1 ./target/my-demo add
```

For Composer applications, `phpc standalone --composer path/to/entry output` discovers dependencies and packages a physical tree of PHP sources and assets. Use `--composer-vm` to replace eligible vendor classes with compiled Zend modules or add [`--no-source`](../audit/) to require compiled application and autoload files too. See [Composer mode](../composer/) for native method selection, credential exclusions and its extra project cache. The remaining instructions describe explicit compiled VM modules.

For multiple VM modules, list each dependency relative to the entry script's directory.

```sh
target/release/phpc standalone path/to/main.php target/my-cli lib/math.php
./target/my-cli --flag "two words"
```

Only listed modules are embedded. The [virtual paths and autoloading rules](../compiled-bundles/#virtual-paths-and-autoloading) apply, including the need for explicit paths such as `__DIR__ . '/lib/math.php'`. See the [Composer example](https://github.com/nWidart/phpc/blob/main/examples/composer/README.md) for a class map. Only eligible functions in the entry script receive native kernels.

### What happens at launch

The build follows the Mach-O dependency graph and rewrites load commands on private copies. Apple system libraries remain external. Each staged binary is ad hoc signed. The compiler builds the VM cache with the relocated runtime. It uses macOS zlib to compress each runtime file and application file independently, keeping files smaller than 256 bytes or larger than 4 GiB minus one byte and any file that would grow in raw form. The native extension and the Composer VM index stay raw. The compiler stores VM modules as independently compressed records inside one archive. The generated launcher links to system zlib and uses CommonCrypto for SHA-256. No external extraction tool is needed.

Extracted runtime files and application resources retain their original bytes. The Composer VM archive stays compressed on disk. A request for a missing OPcache file expands just that record. Its stored size and exact output size come from the verified index. An invalid stream or a length mismatch stops loading.

Under the user's temporary directory, the application keeps two private caches named `phpc-runtime-<digest>` and `phpc-native-<digest>`. The first holds the runtime and libraries, the second the application's native extension. Each launch checks ownership, permissions, file types, directory entries, lengths and contents. Raw files are compared byte for byte. Compressed payloads have SHA-256 digests of the original 256 KiB blocks embedded in the launcher. Every block, including the final partial block, is checked on extraction and on reuse. A warmed OPcache file is checked against the corresponding embedded block hashes. Verification reads the entire cache and uses a 256 KiB buffer per file worker. No timestamps or mutable cache manifest are trusted. A damaged or unexpected cache causes a fresh private extraction for that launch. The app leaves the suspect directory alone. Removing these caches while the application is stopped forces a fresh extraction. Use a private TMPDIR when testing isolated starts.

When multiple processes find a missing runtime, project or extension cache, one launcher creates a private sibling directory ending in `.installing` and publishes its completed tree by rename. Other launchers wait up to three seconds for that tree, then fall back to independent extraction. Each still checks all metadata and bytes before reuse. An untrusted marker, including a symlink, never authorizes reuse. A crash can leave an empty marker behind. It has no effect while the cache exists. Set `PHPC_CACHE_TRACE=1` to see which trees were published, verified or used privately. See [concurrent startup measurements](../../benchmarks/reports/laravel-lifecycle/).

Explicit VM builds stage all listed modules in a separate private directory and remove that directory on normal exit. Composer VM builds reuse a private `phpc-modules-<digest>` cache. The launcher tries to lock it through child exit and verifies all existing entries against the embedded index and block digests. The PHP child adds missing modules only when requested. A busy, damaged or unexpected module cache triggers private staging for that invocation. Forced termination can leave scratch directories behind. You can delete the cache when the application is stopped. The launcher passes through arguments, working directory, standard streams and exit codes. The PHP process checks the Zend system ID before entering the application. When MIBS is unset, the launcher sets it to an empty string so Net-SNMP skips the build machine's default MIB list. Supply your own SNMP data and configuration if needed.

Runtime, project and module checks can overlap. Large projects use up to four file workers after checking the directory tree. All checks finish before PHP starts. Set `PHPC_STARTUP_TRACE=1` to see three consecutive intervals in microseconds.

- `runtime_us` runs from launcher setup until the runtime and native extension are ready.
- `application_us` counts the remaining time until spawning PHP. Add this to `runtime_us` to compare total preparation across versions. The individual fields no longer isolate runtime and application verification.
- `child_us` covers the child process including framework boot, module staging, the workload and PHP shutdown.

These intervals exclude final scratch cleanup and process creation of the launcher itself. See the [matched archive comparison](../../benchmarks/reports/compact/).

### Verification and limits

- Verified locally on macOS arm64 with single-architecture PHP 8.4.29 and 8.3.38 NTS. The integration test moves the executable, deletes the source tree, clears PATH and denies reads from /opt/homebrew and /usr/local with sandbox-exec. It checks include resolution, native dispatch, overflow fallback, arguments, working directory, nonzero exit, cache damage and no overwrite. A separate local Composer run also denied access to the repository.
- This is local isolation evidence. A separate clean Mac, older OS versions, universal Mach-O binaries and public distribution have not been verified. The launcher and runtime have local signatures only. Distribution signing, notarization and third-party notices remain open.
- Optional dynamically loaded plugins, external data files, certificates, application assets and writable state are outside the dependency scan. Embedded bytecode can reveal literals. Use trusted inputs and keep secrets outside the executable.
- The [startup benchmark](../../benchmarks/reports/results/#standalone-startup) separates extraction from repeated launches. The current general-purpose PHP distribution brings many libraries. A smaller runtime is a priority for reducing first-launch cost.
