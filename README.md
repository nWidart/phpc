# php-hybrid

A Rust prototype for ahead-of-time compilation of small parts of PHP applications. The first experiment asks whether one script can call native arithmetic from ordinary PHP functions and let Zend handle dynamic dispatch and overflow.

## Try it

Tested on macOS with Rust 1.99, PHP CLI 8.4.29, matching `php-config` and Apple command line tools. The CLI uses `php -n` for a predictable configuration and needs the tokenizer available in that mode. Make sure `cc` can find the SDK.

```sh
php -n examples/demo.php
PHPC_TRACE=1 cargo run -- run examples/demo.php
cargo test
```

The example calls `add(40, 2)`, dynamically selects `multiply(6, 7)`, then tries `add(PHP_INT_MAX, 1)`. The first two calls print 42. The last call lets Zend enforce the return type after the sum becomes a float. The extension writes its dispatch decisions to stderr when PHPC_TRACE is set.

```text
phpc_native_0 native
phpc_native_1 native
phpc_native_0 fallback
```

To inspect and reuse a build, choose a new output directory. The second invocation below selects addition at runtime.

```sh
cargo run -- build examples/demo.php dist
php -n -d "extension=$PWD/dist/native.so" dist/main.php
php -n -d "extension=$PWD/dist/native.so" dist/main.php add
```

## What runs where

1. PHP parses and tokenizes a UTF-8 script without executing it.
2. Rust recognizes consecutive top-level functions immediately after `declare(strict_types=1);`. Each must take two plain `int` parameters and return an `int` from one addition, subtraction or multiplication of those parameters. Recognition stops at the first other declaration or statement.
3. The host C compiler builds the generated helpers in `native.c` as a PHP extension named `native.so`. Checked arithmetic returns null on overflow. The rewritten PHP function uses that result to decide whether to evaluate the original expression.

```php
return \phpc_native_0($a, $b) ?? $a + $b;
```

4. Zend owns function binding, argument checks, dynamic calls, includes and return checks. The two commands differ in which file PHP sees as the entry point.

## File identity and includes

**`run` uses the original script path.** PHP starts in the caller's working directory with the supplied script name and arguments. For a hybrid script, a one-shot extension hook gives Zend the rewritten source buffer on the original entry file handle. The wrapper inserts no newlines. The hook restores the previous compiler before compiling the entry, so includes use PHP's normal loader. The source tree stays untouched. If no function qualifies, PHP runs the original file directly after tokenization.

Tests compare `run` with `php -n` for `__FILE__`, `__DIR__`, `__LINE__`, CLI arguments, included files, function reflection and an overflow exception trace. From a different working directory they exercise a sibling require, a nested require, `require_once __FILE__`, competing filenames, `./` and `__DIR__` paths. Scripts with `__halt_compiler()` stay entirely in Zend because inserting bytes would shift the embedded payload offset.

**`build` uses the generated `main.php` as its entry point.** A self-contained script like the demo can run after moving the output directory and deleting the input. Load `native.so` from its new location with the matching PHP runtime. A Zend-only build emits just `main.php`, runnable with `php -n dist/main.php`. File constants, reflection and script-relative lookups now refer to the output location. The build does not copy included files, Composer dependencies or assets. Supply them in the expected layout or use `run` against the source tree.

## Current limits

Only the entry script is optimized. Keep it stable during `run` because hybrid execution uses a snapshot taken before C compilation while file reads and includes see live disk contents. The hook depends on Zend internals and has been tested with the PHP CLI configuration above. The extension and its helpers are visible to PHP. The prefix `phpc_native_` is reserved across the application, including dynamically constructed names and included code.

The build still contains PHP source and needs a matching PHP installation. PHP compiles the VM portion at launch. The native call adds overhead and no speedup has been measured.

See the [implementation plan](docs/plan.md) for compatibility tests, persisted bytecode and standalone packaging.
