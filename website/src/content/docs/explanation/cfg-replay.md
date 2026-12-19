---
title: When a graph can restart PHP
---

The [graph](https://github.com/nWidart/phpc/blob/main/src/ir/cfg.rs) starts after the wrapper guards for one
integer or array builder body. Restarting means discarding the private state
and running the original body from the beginning with its original arguments.
Replay is safe only while every path to the exit has been silent.

For the opt-in [bounded reduction](../bounded-reduction/) the graph covers
only the loop. Its two inputs are live values at loop entry. This lowering
requires graph verification before emitting the helper. Other lowerings use
the graph in tests only.

## What counts as an effect

| Graph operation | Restart contract |
| --- | --- |
| Local assignments, inlined exits and joins, counter updates, masks and branches | Only private values change. The inclusive loop bound has a separate branch to replay at the maximum integer. |
| String length and array iteration | Read guarded data and advance a private cursor. |
| Row, byte, field, property, table, constant and array reads | Require a check. Decline before a warning, hook, autoload or other PHP action. |
| Addition, subtraction, multiplication and integer division | Require a check. PHP decides the result or exception on failure. |
| Interrupt poll | Test the pending flag. Leave delivery and possible callbacks to PHP. |
| Keyed and indexed stores, table rollover and checked append | The result and intermediate array stay private. Failure discards both, including earlier iterations. Only return publishes a result. |

The [verifier](https://github.com/nWidart/phpc/blob/main/src/ir/cfg/effects.rs) checks which instructions must end
a block with a failure edge. It records a reason on each edge that may follow
a visible action. A single such predecessor blocks restart after a join.
The worklist follows back edges too, so a callback inside a loop can block
the next poll without affecting an earlier entry guard. Each edge can become
blocked once. The verifier checks every edge into the shared replay exit,
including branches. It does not prune paths using SSA ranges.

## Limits and controls

The parser and runtime must establish private ownership, safe bindings and
silent guards. The graph has no representation for aliases, user callbacks,
property hook bodies, diagnostic delivery, exception unwinding or resumption
partway through PHP. Synthetic barriers stand for visible writes, dynamic
calls, hooks, possible diagnostics and unknown effects. They block restart
on both success and failure and are rejected even on return-only paths.
No source operation lowers to a barrier.

Run `cargo test --locked --bin phpc ir::cfg::effects` for the
[controls](https://github.com/nWidart/phpc/blob/main/src/ir/cfg/effects/tests.rs). They compare graph execution
with stock PHP for array construction and byte reads. A late division by
zero exposes the discarded buffer in the test machine. PHP handles negative
offsets and can reenter the reader through a warning handler on invalid
offsets. These tests inspect the restart decision. They do not execute the
production fallback, model signal timing or authorize removing guards.
