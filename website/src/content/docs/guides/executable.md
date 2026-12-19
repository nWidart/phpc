---
title: Build a CLI executable
description: Compile a PHP script or a Composer command into one executable that runs without PHP installed.
---

`phpc compile` turns a PHP command-line program into one executable for macOS or Linux. The file contains PHP 8.4.29, OPcache, your compiled PHP files and the native functions phpc generated. The destination needs no PHP installation.

Before you start, check three things.

- [Install phpc](../../getting-started/install/) and run `phpc doctor`. It must print `OK  phpc compile`. If it prints `SKIP` or an error, [repair the installation](../../getting-started/check/) first.
- Build on the OS and CPU that will run the program. Neither option on this page cross-compiles. For a Linux executable from a Mac, [compile with Docker](../docker/#compile-a-linux-executable).
- This page covers CLI programs only. For HTTP, [build a web executable](../web/#export-one-executable).

## Compile one script

Give the script and a new output name.

```sh
phpc compile app.php -o app
./app
```

phpc prints `Built embedded executable app`. It never overwrites a file. If the output exists, the build stops with `phpc: output already exists`.

To see native calls and fallbacks, try the demo from a [phpc checkout](https://github.com/nWidart/phpc).

```sh
phpc compile examples/demo.php -o demo
PHPC_TRACE=1 ./demo
```

Expect two native calls and one fallback.

Arguments after the executable name pass unchanged to PHP, including strings such as `-r`.

## Add more PHP files

`phpc compile` accepts one script and no options. It is the short form of `phpc standalone --embedded`. Use the long form for anything more. Give the entry, the new output name, then each additional PHP or INC file as a path relative to the entry's directory.

```sh
phpc standalone --embedded app/main.php my-app lib/helper.php
```

Only the entry and the listed files are packaged. Each of them can receive [native kernels and guarded cross-file calls](../../explanation/linked-calls/).

To trace both native calls and module loads, run the demo with two trace variables.

```sh
phpc standalone --embedded examples/demo.php demo-linked
PHPC_TRACE=1 PHPC_VM_TRACE=1 ./demo-linked
```

## Compile a Composer command

Use `--composer` for an entry such as `bin/console` in an installed Composer project. phpc discovers the dependencies, so you list no files.

Install production dependencies first. Then [check the audit](../audit/) and resolve its blockers. Replace the entry path with yours.

```sh
phpc audit bin/console
phpc standalone --embedded --composer bin/console console
```

Composer builds use the [strict source-free policy](../audit/). It includes automatic discovery, native application methods across files and PHP templates. Discovery and build artifacts remain local. Keep secrets and writable framework state outside the packaged tree.

To include [precompiled Blade templates](https://github.com/nWidart/phpc/blob/main/examples/templates/README.md), use `--embedded --composer --policy /path/to/policy.json` before the entry and output.

## Set PHP options

The executable runs PHP with `-n`, so it reads no `php.ini`. Set options at build time with `-d name=value`. Both compilation and execution use these settings.

```sh
phpc standalone --embedded -d precision=5 -d zend.assertions=1 app.php app
```

| Setting | Accepted values |
| --- | --- |
| `precision`, `serialize_precision` | Canonical integers from -1 to 100 |
| `zend.assertions` | -1 to 1 |
| `memory_limit` | Positive decimal bytes up to 268435456, or whole MiB up to 256 with an M or m suffix, such as `-d memory_limit=16M` |
| `zend.enable_gc`, `assert.exception`, `zend.exception_ignore_args` | `0` or `1` |
| `zend.exception_string_param_max_len` | A decimal integer from 0 to 1000000. It controls the length of strings shown in traces |
| `error_reporting` | A decimal mask from -1 to 2147483647 |

A memory limit must also accommodate PHP startup and compilation. Expressions such as `E_ALL & ~E_NOTICE` are outside the profile. The PHPT driver reports unsupported values before linking.

## Select extensions per application

The default keeps all SDK extensions to preserve availability for dynamic programs. Add `--auto-extensions` to generate a smaller PHP module table for each application. Optional repeated `--extension NAME` arguments follow it.

```sh
phpc standalone --embedded --auto-extensions examples/demo.php small-demo
phpc standalone --embedded --auto-extensions --extension pdo_sqlite \
  --composer project/console.php small-command
```

The build prints the selection, for example `Selected PHP extensions: date, hash, json, pcre, random, reflection, spl, standard`.

The [scanner](https://github.com/nWidart/phpc/blob/main/src/embedded/extensions.php) runs on the full build CLI without executing the application. It matches PHP symbols and simple literal names against the installed functions, constants and classes. It scans every selected module, including precompiled templates, and recognizes literal SQLite and MySQL PDO connection strings. Composer builds merge production `ext-*` requirements from the root and installed packages, respecting providers and replacements. A missing declared or manual requirement stops the build and identifies its origin. Composer version constraints still need to be verified during installation.

The base registry includes date, hash, JSON, PCRE, random, reflection, SPL and standard. Core, OPcache and phpc are intrinsic. Required extension dependencies are added recursively. The compiler preserves upstream registration order, links a matching build-time PHP producer, checks its loaded extensions and links the same registry into the final app. The linker can omit unreferenced objects. A smaller module count does not guarantee every underlying library can be removed.

This is conservative static selection. Names in dead code, vendor packages, strings or unrelated methods can retain extra extensions. Variable function names, generated code, environment-selected database drivers and external includes can require additional ones. Pin these explicitly or retain the default profile. The selection cannot install an extension absent from the SDK. It does not interpret `require-dev` as a production requirement. Use a production Composer installation.

## Option order

Options have a fixed order. Put each one you use in this position.

```text
phpc standalone --embedded [--binary-budget=BYTES] [--raw-modules[=TRACE]]
  [--auto-extensions [--extension NAME ...]] [-d name=value ...]
  [--composer [--policy FILE]] <script.php> <new-executable> [relative-module.php ...]
```

The two storage options trade file size against decompression work at load. See [control module storage and executable size](../module-storage/).

## Copy the executable to another machine

Copy only the executable to a host with the same OS and CPU architecture, then repeat your test there. The host needs no PHP, phpc, Composer or source tree.

System libraries remain dynamically linked. Linux still requires compatible system libraries. Check the [runtime libraries for each system](../sdk/#deploy-and-upgrade) and the [extensions in the runtime profile](../toolchain/#runtime-profile). Review licenses before you redistribute the runtime.

## Limits

- The executable is tied to the build platform and PHP ABI.
- It offers no confidentiality. Strings, metadata and data resources remain inspectable.
- It is not a sandbox. Real files outside the virtual namespace, dynamic includes and application writes remain possible.
- `PHP_BINARY` names the application. It cannot serve as a general PHP interpreter for subprocesses.

[How single-file executables work](../../explanation/embedded-runtime/#runtime-boundaries) explains each boundary.

## macOS launcher

The launcher is an older, experimental format for macOS. Use it if you need a physical file tree or shared extensions from an installed PHP. Otherwise use the [embedded build above](#compile-one-script).

`phpc standalone` without `--embedded` produces one executable for the build machine's architecture. It embeds PHP CLI, OPcache, their linked non-system libraries, the generated extension and the selected compiled Zend modules. The app starts the included PHP runtime as a child process. No PHP, Composer, Rust, Homebrew or phpc command is needed on the target.

### Build and run

Install Rust, Apple command line tools and a trusted PHP installation with a matching PHP CLI, `php-config` and `opcache.so`. The macOS build uses rustc (edition 2024), cc, otool, install_name_tool and codesign. Use a new output filename. From the phpc checkout with phpc on PATH, run

```sh
phpc standalone examples/demo.php target/demo-mac
./target/demo-mac
```

First launch extracts PHP to a private cache. The application needs a writable temporary directory that permits execution. Review [cache behavior](../../explanation/embedded-runtime/#what-happens-at-launch) and runtime licenses before distribution.

From a clone, build phpc first.

```sh
cargo build --release --locked
target/release/phpc standalone examples/demo.php target/my-demo
PHPC_TRACE=1 ./target/my-demo add
```

For Composer applications, `phpc standalone --composer path/to/entry output` discovers dependencies and packages a physical tree of PHP sources and assets. Use `--composer-vm` to replace eligible vendor classes with compiled Zend modules or add [`--no-source`](../audit/) to require compiled application and autoload files too. See [Composer mode](../composer/) for native method selection, credential exclusions and its extra project cache.

For multiple VM modules, list each dependency relative to the entry script's directory.

```sh
phpc standalone path/to/main.php target/my-cli lib/math.php
./target/my-cli --flag "two words"
```

Only listed modules are embedded. The [virtual paths and autoloading rules](../bundles/#virtual-paths-and-autoloading) apply, including the need for explicit paths such as `__DIR__ . '/lib/math.php'`. See the [Composer example](https://github.com/nWidart/phpc/blob/main/examples/composer/README.md) for a class map. Only eligible functions in the entry script receive native kernels.

The launcher has [its own verification record and limits](../../explanation/embedded-runtime/#verification-and-limits).

## If a build fails

| Message | Fix |
| --- | --- |
| `phpc: output already exists` | Choose a new output name or remove the old file. |
| `use the phpc SDK binary or set PHPC_EMBED_RUNTIME to a private PHP install directory` | The `phpc` you ran has no SDK. [Install the SDK](../../getting-started/install/) and run its `phpc`. |
| `invalid phpc SDK` | The SDK failed its integrity check. [Check the installation](../../getting-started/check/) and reinstall the SDK. |
| A missing extension or `ext-*` requirement | The SDK lacks that extension. See the [extension requirements](../sdk/#check-extension-requirements). |

For any other failure, run `phpc doctor` and fix its first error.
