---
title: Binding guards in generated C
---

A linked file can be present in a bundle before PHP executes its declarations.
When a kernel inlines a call that needs a runtime binding check, the
[backend](https://github.com/nWidart/phpc/blob/main/src/backend.rs) records the check as it emits the call site.
It combines those requirements across all selected kernels in the module.

- A function lookup adds `phpc_bound`.
- A static method lookup adds `phpc_static_bound`.
- Either lookup adds one copy of `phpc_wrapper` before the lookup helpers.

A module with neither lookup omits all three definitions from `native.c`.
A declaration alone does not request a helper. If an ambiguous binding
forces unconditional fallback, the backend stops emitting checks for that
kernel. Earlier checks still have their helpers.

Zend still supplies the live function and class tables. The guards check
the target wrapper without invoking it or triggering autoload. On a miss,
the original PHP body runs, including any error or autoload side effect.
JSON readers, Laravel features and VM loaders keep their own selection rules.

Run `cargo test --locked --bin phpc build_emits_only_the_binding_guards`
to check all four combinations. The [test](https://github.com/nWidart/phpc/blob/main/src/backend/tests.rs) compiles
each generated module, compares output with stock PHP and checks the trace
before and after loading the dependency.
