---
title: When compilation helps
---

A whole loop can do thousands of operations in one native call. A tiny function pays the same cost to enter the extension for just a few operations. Even an empty order can be slower than plain PHP.

## Startup changes the result

One CLI invocation includes process startup. A batch spreads that cost across many orders. The macOS launcher also extracts its runtime on first use. Measure cold launches separately from repeat runs.

## Frameworks spend time elsewhere

Most Laravel and Symfony code stays in Zend. Packaging alone rarely speeds up a typical app. The experimental Laravel flags target specific container and middleware operations on [reviewed framework revisions](https://github.com/nWidart/phpc/blob/main/docs/composer.md#supported-laravel-sources).

Use the [benchmark graphs](../../reference/benchmarks/) to pick a comparable workload. Check traces first, then time a reusable build with tracing off. Keep the PHP version, JIT settings, inputs and process lifetime the same.
