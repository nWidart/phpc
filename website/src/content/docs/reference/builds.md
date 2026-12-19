---
title: Build formats
description: Compare the phpc build formats, the command for each and what the destination needs.
---

phpc can run a script from source, build a reusable directory, pack compiled Zend modules, or produce a single executable. This page compares them. The source-build examples below use `target/release/phpc`.

| Goal | Command | Destination needs |
| --- | --- | --- |
| Try a script | [run](../../tutorials/first-compile/) | Source and build tools on each run |
| Reuse a directory | [build](../commands/) | Matching PHP and application files |
| Package a project | [build --composer](../../guides/composer/) | Matching PHP and external app state |
| Distribute Zend bytecode | [pack](../../guides/bundles/) | phpc, matching PHP and OPcache |
| Preview a Composer app | [serve](../../guides/web/) | Local SDK and installed dependencies |
| Serve HTTP from one file | [build --web](../../tutorials/first-page/) | Compatible system libraries and external app state |
| Serve Laravel with Blade | [build --web --trust-laravel](../../guides/laravel/) | Compatible libraries, application key and writable state |
| Run a Linux container | [Docker starter](../../guides/docker/) | Docker, runtime settings and a state volume |
| Run one file on macOS or Linux | [compile](../../guides/executable/) | Compatible system libraries |
| Run one file on macOS | [standalone](../../guides/executable/#macos-launcher) | Writable, executable temporary space |

## Try a script

`phpc run script.php [args...]` runs a script from the source tree. It preserves the supplied path, working directory and CLI arguments.

A one-shot hook supplies the rewritten buffer on the original entry handle without inserting newlines. Ordinary includes use PHP's loader. Keep the entry stable while the compiler builds its snapshot. Zend-only scripts run directly. Scripts with embedded payloads using `__halt_compiler()` stay in Zend to preserve offsets.

The destination needs the source and build tools on each run. See [Compile your first script](../../tutorials/first-compile/).

## Reuse a directory

`build` writes generated PHP that you can reuse. Choose a new output directory.

~~~sh
target/release/phpc build examples/demo.php dist
php -n -d "extension=$PWD/dist/native.so" dist/main.php add
~~~

A script build with no eligible functions is Zend-only and emits just `main.php`. Run it directly with PHP.

The demo can move with its extension after deleting the input. File constants, reflection and script-relative lookups now refer to the output location. Supply dependencies and assets in the expected layout.

The destination needs matching PHP and the application files. See [CLI commands and variables](../commands/).

## Package a project

`build --composer` packages a project.

The destination needs matching PHP and external app state. See [Package a Composer project](../../guides/composer/).

## Distribute Zend bytecode

`pack` is experimental. It creates a directory containing a manifest, native extension and compiled Zend modules. The original source can be removed.

The following commands need a matching PHP CLI and OPcache shared extension.

~~~sh
target/release/phpc pack examples/demo.php demo.vm
PHPC_TRACE=1 target/release/phpc exec demo.vm add
~~~

Use [`pack --files`](../../guides/bundles/#move-an-application-with-its-resources) to include readable sources and selected assets for programs that depend on the filesystem. Use `pack --local` to keep the original paths. Only run trusted bundles.

The destination needs phpc, matching PHP and OPcache. See [Pack Zend bytecode](../../guides/bundles/). See [bundle usage and limits](../../guides/bundles/) for explicit sibling modules, virtual paths, integrity checks and the [offline Composer example](https://github.com/nWidart/phpc/blob/main/examples/composer/README.md).

## Preview a Composer app

Use [`phpc serve`](../../guides/web/) to preview an installed Composer project.

The destination needs the local SDK and installed dependencies. See [Serve a Composer app](../../guides/web/).

## Serve HTTP from one file

To export a single executable on macOS or Linux, [build with `phpc build --web -o ./site`](../../guides/web/#export-one-executable). The web executable includes its own [Rust HTTP server](../web/). Run `./site` to start the Rust listener and PHP workers. It starts two PHP workers by default.

The destination needs compatible system libraries and external app state. See [Serve your first page](../../tutorials/first-page/).

## Serve Laravel with Blade

`build --web --trust-laravel` builds the web executable for a Laravel app with Blade. [Review the app and prepare Blade](../../guides/laravel/) first.

The destination needs compatible libraries, the application key and writable state. See [Serve a Laravel app](../../guides/laravel/).

## Run a Linux container

The [Docker starters](../../guides/docker/#start-an-existing-app-with-compose) build and run the web executable with only Docker on the host.

The destination needs Docker, runtime settings and a state volume. See [Deploy with Docker Compose](../../guides/docker/).

## Run one file on macOS or Linux

This format embeds Zend and loads modules from memory on macOS or Linux. The [linked runtime](../../guides/executable/) runs PHP, OPcache and native code inside one executable without extracting a runtime or writing bytecode to disk. Build the pinned PHP 8.4.29 toolchain once and set `PHPC_EMBED_RUNTIME` as described in the guide.

With the [phpc SDK](../../guides/sdk/), run `phpc compile script.php -o app` for one CLI script.

~~~sh
target/release/phpc standalone --embedded --auto-extensions examples/demo.php target/demo-linked
target/release/phpc standalone --embedded --composer path/to/console.php target/console-linked
~~~

Use [automatic extension selection](../../guides/executable/#select-extensions-per-application) to link the extensions detected in application code and Composer metadata. Omit the flag for the full SDK profile. For ordinary CLI, directory bundles and the macOS launcher, use [explicit shared modules](../../guides/extensions/). The [reviewed upstream suite](https://github.com/nWidart/phpc/blob/main/compatibility/upstream/README.md) adds 90 PHP 8.4.29 tests.

The destination needs compatible system libraries. See [Build a CLI executable](../../guides/executable/).

## Run one file on macOS

`standalone` builds a standalone macOS executable. It is experimental. The single file includes PHP, OPcache, the linked non-system libraries, native extension and compiled Zend modules.

~~~sh
target/release/phpc standalone examples/demo.php target/my-demo
PHPC_TRACE=1 ./target/my-demo add
~~~

Copy the executable by itself to a compatible host. First launch extracts the runtime to a private cache.

The destination needs writable, executable temporary space. See [the macOS launcher](../../guides/executable/#macos-launcher) and [standalone usage and limits](../../guides/executable/#macos-launcher).

## Compatibility

Use PHP 8.3 or 8.4 NTS. The embedded toolchain pins PHP 8.4.29 NTS. Match PHP minor version, OS and CPU architecture for generated extensions.

Both standalone formats target CLI entries. Build for the target OS and architecture. Use a Linux builder for Docker.
