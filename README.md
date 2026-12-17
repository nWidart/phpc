# php-hybrid

A Rust prototype that compiles small PHP functions to checked native arithmetic and leaves dynamic execution to Zend. You can run a source tree, build a reusable PHP entry with a native extension, package compiled Zend modules, or create a standalone macOS CLI.

## Try it

Tested on macOS arm64 with Rust 1.99, PHP CLI 8.4.29 and 8.3.38 (NTS), matching `php-config` and Apple command line tools. The CLI uses `php -n` and requires the tokenizer in that mode. Make sure `cc` can find the SDK. Bundle tests also need OPcache. Install Composer 2 for the offline autoload test.

~~~sh
cargo build --release
php -n examples/demo.php
target/release/phpc inspect examples/demo.php
PHPC_TRACE=1 target/release/phpc run examples/demo.php
cargo test --locked
~~~

Both the direct call and dynamically selected multiply print 42. The last call overflows. Zend evaluates the original expression and enforces the declared return type. Set `PHPC_TRACE` before launch to see dispatch on stderr.

~~~text
phpc_native_0 native
phpc_native_1 native
phpc_native_0 fallback
~~~

## What gets compiled

PHP validates and tokenizes UTF-8 input without executing it. Rust recognizes consecutive functions immediately after `declare(strict_types=1);` and an optional first namespace declaration. Both bracketed and unbracketed namespaces work. Each function takes two plain integer parameters and returns one addition, subtraction or multiplication of those parameters. Recognition stops at the first other declaration or statement.

The `inspect` command prints the selected functions as JSON. Each record maps a trace label to a qualified name, one-based declaration line, checked operation, operands and the half-open byte range Zend evaluates on overflow. An empty array means Zend handles everything.

The generated extension returns null on overflow. The PHP wrapper calls a fully qualified helper in a namespace derived from the entry's SHA-256 digest. This example shortens the generated namespace for display.

~~~php
return \Phpc_abc123\phpc_native_0($a, $b) ?? $a + $b;
~~~

Application code can still declare a global function named `phpc_native_0`. The extension and its actual functions remain visible to reflection. Zend handles binding, argument checks, dynamic calls, includes and return checks.

## Choose a launch mode

**Build a standalone macOS executable (experimental).** The single file includes PHP, OPcache, the linked non-system libraries, native extension and compiled Zend modules. Copy the executable by itself to a compatible host. First launch extracts the runtime to a private cache. See [standalone usage and limits](docs/standalone.md).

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

This creates a directory containing a manifest, native extension and compiled Zend modules. The original source can be removed. The runtime still requires phpc, PHP and OPcache. Only run trusted bundles. See [bundle usage and limits](docs/bundles.md) for explicit sibling modules, virtual paths, integrity checks and the [offline Composer example](examples/composer/README.md).

## Performance and roadmap

Only the entry script receives native kernels. On the [local release benchmark](benchmarks/results.md), calling the extension for each tiny operation cost more than stock PHP. The [dispatch experiment](benchmarks/dispatch/README.md) isolates the added calls. The [startup measurements](benchmarks/results.md#standalone-startup) separate first extraction from repeat launches. The [roadmap](docs/plan.md) tracks compatibility, runtime distribution and application packaging.
