---
title: How native calls work
---

phpc reads a PHP file without executing it. It generates a PHP extension for eligible functions and leaves a wrapper in PHP. Zend still checks arguments, resolves calls and enforces return types.

## Which functions qualify?

Start with a UTF-8 file containing `declare(strict_types=1);`. Good candidates include integer arithmetic, a counted loop, or a read-only `foreach` over integers, array fields or plain objects. Some methods of named classes and a [specific JSON checkout pattern](https://github.com/nWidart/phpc/tree/main/examples/checkout) also qualify.

Writes to arrays, dynamic calls inside the function and other side effects keep it in Zend. Later functions can still qualify independently.

```sh
PHPC_INSPECT_SKIPS=1 phpc inspect script.php
```

An empty JSON array means Zend handles everything. Check stderr for skipped functions. An `inline_only` method still runs in PHP when called directly. Its body can become part of a larger native method, such as a loop calling a pricing helper on `$this`. The compiler checks the receiver before using that shortcut. Subclass overrides still run through Zend.

## Why keep the original body?

A compiled loop may encounter a missing field or overflow halfway through. It can discard its private state and let Zend run the original body from the beginning. That preserves PHP’s warnings and errors. A late fallback can cost nearly two passes.

[Trigger an overflow](../../tutorials/fallback/) or explore [function discovery](https://github.com/nWidart/phpc/blob/main/docs/function-discovery.md), [cross-file calls](https://github.com/nWidart/phpc/blob/main/docs/linked-calls.md) and [integer reductions](https://github.com/nWidart/phpc/blob/main/docs/integer-reductions.md).

## How is compatibility tested?

The [PHPT suite](https://github.com/nWidart/phpc/tree/main/compatibility) compares behavior with stock PHP. Passing a test doesn’t prove the function ran natively. Use `PHPC_TRACE=1` to check the actual call.
