---
title: Control module storage and executable size
description: Store selected VM modules uncompressed and cap the size of an embedded CLI or web executable.
---

An [embedded executable](../executable/) stores each compiled PHP file as a VM module. Two build options control how phpc stores them. Both are optional, and both work with `phpc standalone --embedded` and `phpc build --web`.

| Option | Effect |
| --- | --- |
| `--raw-modules[=TRACE]` | Stores the traced modules, or all modules, uncompressed |
| `--binary-budget=BYTES` | Caps the total file size and spends spare space on uncompressed modules |

The examples run from a [phpc checkout](https://github.com/nWidart/phpc) with an [installed SDK](../../getting-started/install/).

## Choose which VM modules to store uncompressed

By default, the builder compresses each VM image independently when it saves
space. Use `--raw-modules=TRACE` to skip compression for the modules named in
a trace. Use `--raw-modules` alone to store every VM image uncompressed.
Place either option immediately after `--embedded`, before `--auto-extensions`,
`-d` or `--composer`.

Capture a representative run of a trusted application with native tracing
off. Keep the trace and outputs outside the application tree. This example
keeps just the entry from the [inventory example](https://github.com/nWidart/phpc/blob/main/examples/inventory/main.php)
so that `stock.php` still uses the default storage policy.

```sh
out=$(mktemp -d)
app=examples/inventory/main.php
phpc standalone --embedded "$app" "$out/packed" stock.php
env -u PHPC_TRACE PHPC_VM_TRACE=1 "$out/packed" 2>"$out/modules.trace"
grep -Fx 'phpc_vm main.php' "$out/modules.trace" >"$out/entry.trace"
phpc standalone --embedded --raw-modules="$out/entry.trace" \
  "$app" "$out/selected" stock.php
"$out/selected"
```

To select every observed module, pass the clean trace directly. Each line
must be `phpc_vm ` followed by an exact module name relative to the virtual
root, up to 1,013 bytes. Without a budget, repeated names count once. The input
must be a nonempty regular file of at most 8 MiB and 100,000 lines, including
duplicates. Blank lines, application diagnostics, resources and unknown
names fail the build before it publishes an executable. If the inventory
changes, capture a new trace or omit the option to restore the default.

All modules remain available, including ones the traced run never loaded.
Resources stay read-only. Raw images contain compiled bytecode and can
expose string literals. The reader still copies and checks each image
before relocation. The executable needs neither the trace nor the original
source tree at launch.

## Limit the final executable size

Use `--binary-budget=BYTES` to spend spare space on uncompressed VM images.
The limit is the **total file size** in positive decimal bytes. It includes
the linked runtime, native code, extensions, VM images, resources, public
assets, linker padding and any signature generated during linking. Later
signing or other packaging steps can change the size.

For example, allow up to 64 KiB more than the packed inventory example above:

```sh
limit=$(( $(wc -c < "$out/packed") + 65536 ))
phpc standalone --embedded --binary-budget="$limit" \
  --raw-modules="$out/modules.trace" "$app" "$out/budgeted" stock.php
test "$(wc -c < "$out/budgeted")" -le "$limit"
"$out/budgeted"
```

Put `--binary-budget=BYTES` immediately after `--embedded`. The same options
work immediately after [`build --web`](../web/#build-option-order). Keep both storage options together, in
either order, before extension options and settings. Without a trace, the
builder uses static priorities. With a trace, only observed modules compete
for space and repeated loads add weight. Keep the repetitions when combining
traces from representative runs. The builder rejects a budget combined with
bare `--raw-modules`, which forces every module to stay raw.

The builder links a compressed baseline first. If it already exceeds the
cap, the build reports its size and publishes nothing. Otherwise the builder
ranks candidates by weight times uncompressed bytes divided by extra
bytes required. It takes the highest ratios that fit and checks whether
one large module alone would save more estimated work. This heuristic
estimates bytes spared from decompression. Actual speed depends on the
workload. Images that could not be compressed already count toward the
baseline and stay raw.

The builder checks the linked file after each selection and can reduce the
allowance to account for linker overhead. It performs at most three extra
links, reusing compiled modules and resources. After two oversized links
it reserves up to 16 KiB (at most one eighth of the remaining allowance)
for alignment on the final attempt. If no selection fits, the
compressed baseline is used. The build prints the selected and candidate
counts and final byte size. All modules remain executable, including those
absent from training.

### Static priorities without training

For example, build a CLI application with a total limit of 32 MiB.

```sh
phpc standalone --embedded --binary-budget=33554432 \
  examples/inventory/main.php "$out/automatic" stock.php
```

With no trace, every compressible module competes for space. The builder
starts at the entry point with weight 64. Recognized literal includes,
Composer eager files and class declarations that require parents,
interfaces or traits carry their caller's weight. A named `new` or `::`
reference reduces it by a factor of four, to 16 for the first such hop and
4 for the second. Deeper or unmatched modules receive weight 1. The strongest
path wins, even with cycles. These weights are heuristics. For example, an
include inside a conditional may never run.

Explicit module lists use rooted includes within the supplied inventory.
Composer builds also use [class maps and PSR-4](../composer-reachability/).
Analysis reads tokens without running PHP application code. The separate
`--trust-laravel` step still boots the staged application to compile views.
A real trace replaces these estimates with observed counts. Prefer a trace
for applications that select classes or files dynamically.
