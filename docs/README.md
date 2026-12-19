# phpc documentation

Start with the [documentation site](../website/README.md). [Install phpc](../website/src/content/docs/getting-started/install.md), then [compile your first script](../website/src/content/docs/tutorials/first-compile.md). The pages below cover implementation details and test fixtures.

Most commands in these docs run from a clone of the repository and call `target/release/phpc`. If you installed phpc with `cargo install`, call `phpc` instead.

## Examples

Each example runs from a clone.

- [Framework fixtures](../examples/frameworks/README.md): a Symfony Console app and a Laravel app, built and relocated.
- [Checkout CLI](../examples/checkout/README.md): JSON orders priced in one native call, with a batch mode.
- [Offline Composer app](../examples/composer/README.md): a Composer project packed as compiled modules.
- [Blade templates](../examples/templates/README.md): precompile Laravel views for a build that ships no PHP source.

## How-to guides

- [Build and run a web app with Docker](docker.md).
- [Serve a compiled PHP application](web.md) with the Rust HTTP server.
- [Build a Composer application](composer.md), including the experimental Laravel options.
- [Ship an application without PHP source](source-free.md).
- [Build one executable with the embedded runtime](embedded.md) on macOS or Linux.
- [Build an executable with the macOS launcher](standalone.md).
- [Pack compiled Zend modules](bundles.md).
- [Choose PHP extensions](extensions.md).

## Reference

- [Command reference](cli.md): commands, flags and environment variables.
- [Launch modes](launch-modes.md): how `run`, `build`, `pack` and `standalone` differ.

## Explanation

- [How phpc works](how-it-works.md): what gets compiled and how fallback to PHP works.
- [Function discovery](function-discovery.md): how phpc finds functions after unsupported code.
- [Branches, type inference and linked functions](linked-calls.md): cross-file inlining and integer range analysis.
- [Guarded integer unions](guarded-unions.md) explains how `is_int` narrows `int|string` parameters.
- [Integer reductions](integer-reductions.md): `foreach` loops over integers, arrays and objects.
- [Roadmap](plan.md): design notes and what comes next.

## Testing

- [PHP language parity](../compatibility/README.md): runs PHPT tests against stock PHP and phpc.
- [Benchmarks](../benchmarks/README.md): all measured results and how to reproduce them.
