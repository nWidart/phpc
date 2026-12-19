---
title: Launch modes
---

phpc can run a script from source, build a reusable directory, pack compiled Zend modules, or produce a single executable. This page compares them. With the [phpc SDK](../../guides/sdk/), run `phpc compile script.php -o app` for one CLI script. The source-build examples below use `target/release/phpc`.

**Serve a web app.** Use [`phpc serve`](../../guides/preview/) to preview an installed Composer project. To export a single executable on macOS or Linux, [build with `phpc build --web -o ./site`](../../guides/web-builds/). Run `./site` to start the Rust listener and PHP workers. For Laravel, [review the app and prepare Blade](../../guides/laravel/) first. The [Docker starters](../../guides/docker/#start-an-existing-app-with-compose) build and run the executable with only Docker on the host.

**Embed Zend and load modules from memory on macOS or Linux.** The [linked runtime](../../guides/executable/) runs PHP, OPcache and native code inside one executable without extracting a runtime or writing bytecode to disk. Build the pinned PHP 8.4.29 toolchain once and set `PHPC_EMBED_RUNTIME` as described in the guide.

~~~sh
target/release/phpc standalone --embedded --auto-extensions examples/demo.php target/demo-linked
target/release/phpc standalone --embedded --composer path/to/console.php target/console-linked
~~~

Use [automatic extension selection](../../guides/executable/#select-extensions-per-application) to link the extensions detected in application code and Composer metadata. Omit the flag for the full SDK profile. For ordinary CLI, directory bundles and the macOS launcher, use [explicit shared modules](../../guides/explicit-extensions/). The [reviewed upstream suite](https://github.com/nWidart/phpc/blob/main/compatibility/upstream/README.md) adds 90 PHP 8.4.29 tests.

**Build a standalone macOS executable (experimental).** The single file includes PHP, OPcache, the linked non-system libraries, native extension and compiled Zend modules. Copy the executable by itself to a compatible host. First launch extracts the runtime to a private cache. See [standalone usage and limits](../../guides/executable/#macos-launcher).

~~~sh
target/release/phpc standalone examples/demo.php target/my-demo
PHPC_TRACE=1 ./target/my-demo add
~~~

**Run from the source tree.** `phpc run script.php [args...]` preserves the supplied path, working directory and CLI arguments. A one-shot hook supplies the rewritten buffer on the original entry handle without inserting newlines. Ordinary includes use PHP's loader. Keep the entry stable while the compiler builds its snapshot. Zend-only scripts run directly. Scripts with embedded payloads using `__halt_compiler()` stay in Zend to preserve offsets.

**Reuse generated PHP.** Choose a new output directory.

~~~sh
target/release/phpc build examples/demo.php dist
php -n -d "extension=$PWD/dist/native.so" dist/main.php add
~~~

A Zend-only build emits just `main.php`. The demo can move with its extension after deleting the input. File constants, reflection and script-relative lookups now refer to the output location. Supply dependencies and assets in the expected layout.

**Run compiled modules (experimental).** The following commands need a matching PHP CLI and OPcache shared extension.

~~~sh
target/release/phpc pack examples/demo.php demo.vm
PHPC_TRACE=1 target/release/phpc exec demo.vm add
~~~

This creates a directory containing a manifest, native extension and compiled Zend modules. The original source can be removed. The runtime still requires phpc, PHP and OPcache. Use [`pack --files`](../../guides/compiled-bundles/#move-an-application-with-its-resources) to include readable sources and selected assets for programs that depend on the filesystem. Use `pack --local` to keep the original paths. Only run trusted bundles. See [bundle usage and limits](../../guides/compiled-bundles/) for explicit sibling modules, virtual paths, integrity checks and the [offline Composer example](https://github.com/nWidart/phpc/blob/main/examples/composer/README.md).
