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

4. Zend runs the generated `main.php`, including function binding, argument checks, dynamic calls and return checks. If no function qualifies, the build emits only `main.php`. Run it with `php -n dist/main.php`.

## Current limits

This is a single-script experiment. The build still contains PHP source and needs a matching PHP installation. The VM portion is compiled by PHP at launch. File paths, relative includes, reflection, dynamically constructed helper names and loaded extensions can differ from a normal run. The prefix `phpc_native_` is reserved. The native call adds overhead and no speedup has been measured.

See the [implementation plan](docs/plan.md) for compatibility tests, persisted bytecode and standalone packaging.
