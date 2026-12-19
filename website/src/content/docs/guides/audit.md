---
title: Check for PHP source
---

Run an audit before packaging an installed Composer project without PHP source. Replace the entry path with yours. For Laravel web apps, use the [Laravel inventory and Blade preparation](../laravel/#check-what-will-ship).

```sh
phpc audit bin/console
```

**A successful exit can still mean the build is blocked.** Read these JSON fields in order.

1. Review `warnings` for dependencies discovery missed.
2. Resolve every item in `plan.blocked`. For Blade views, [precompile the templates](https://github.com/nWidart/phpc/tree/main/examples/templates).
3. Check `plan.modules` for scripts and `plan.resources` for files that remain readable. Remove secrets.

If you use a [resource policy](https://github.com/nWidart/phpc/blob/main/docs/source-free.md), pass the same policy to both commands. For example, on macOS with the [launcher prerequisites](../executable/#macos-launcher), run

```sh
phpc audit --policy policy.json bin/console
phpc standalone --composer-vm --no-source --policy policy.json bin/console ../my-console
```

Test the executable away from the original project. Bytecode can still reveal strings and logic.
