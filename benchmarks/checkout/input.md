# Input and extra JSON properties

**Result:** With an unused `"note":"gift"` field on every order, the new reader cut median time for 50,000 orders from 480.98 ms to 132.95 ms, 72.4% less. Without extra fields, file input ended 2.82 ms slower than the previous build. The producer mattered most: a writer sending up to 64 KiB at a time took 130.87 ms vs 230.20 ms for Python's default pipe.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS. Builds `0bc7adf` (previous) and `265ec50` (current). Input controls from `14af91c`.\
**Status:** Historical: superseded by [JSON response encoding and output writes](output.md).

The previous reader replayed an entire order in PHP on seeing an unused field. The new reader checks each ignored value without allocating decoded objects. [Supported fields and fallback rules](../../examples/checkout/README.md#native-dispatch) apply in both single-document and batch modes.

## Separate input delivery from PHP read size

Measurements used macOS arm64 with 16 logical CPUs and PHP 8.4.29 NTS. The application and compiler versions are `0bc7adf` (previous) and `265ec50` (current). The middle control uses the current compiler with the previous script, which leaves PHP's read size at its default. The current script sets the read chunk size to 64 KiB. All three builds run with `php -n` and the corresponding generated extension. Each process receives the same 50,000-order fixture and writes one response per order.

The [control runner](inputs.py) alternates launch order over 20 rounds per case. All 220 timed launches passed, with exact stdout, empty stderr and zero exit status. Untimed trace checks verify native dispatch and the previous build's replay on ordinary metadata. One-minute load went from 12.91 to 11.05. Times include process startup, I/O and shutdown. p95 is the second slowest observation. One redirected input run with the default read size took 198 ms, well above the 145 ms p95 for that case.

### Without extra fields

| Case | p50 ms | p95 ms | Max ms | Orders/s |
|---|---:|---:|---:|---:|
| File, previous | 128.27 | 131.73 | 134.38 | 387,756 |
| File, current compiler, default reads | 136.16 | 145.01 | 198.10 | 359,234 |
| File, current | 131.09 | 136.35 | 139.27 | 379,601 |
| Bulk pipe, previous | 132.98 | 136.65 | 136.86 | 375,143 |
| Bulk pipe, current compiler, default reads | 139.55 | 143.44 | 147.26 | 357,277 |
| Bulk pipe, current | 130.87 | 134.99 | 135.78 | 380,142 |
| Default pipe, previous | 233.79 | 238.36 | 239.03 | 213,307 |
| Default pipe, current compiler, default reads | 230.62 | 233.85 | 236.74 | 216,347 |
| Default pipe, current | 230.20 | 233.00 | 246.09 | 216,356 |

Changing only the PHP read size reduced median time by 8.68 ms for the bulk pipe and 5.07 ms for file input. The more flexible parser added some work compared with the previous compiler. The complete change left file input 2.82 ms slower than the previous build on this fixture, and the two bulk pipe medians were within 2%. Treat differences of this size cautiously.

The biggest difference came from the producer. With the current build, switching the same bytes from Python's default pipe to a writer sending up to 64 KiB at a time took median time from 230.20 ms to 130.87 ms. The default `subprocess.run(input=...)` on this host uses a 512-byte pipe write limit. The benchmark keeps that mode for continuity. A real producer can write multiple records at once when possible. A sender waiting for a response should flush each request.

### Extra field on every order, bulk pipe

| Case | p50 ms | p95 ms | Max ms | Orders/s |
|---|---:|---:|---:|---:|
| Previous | 480.98 | 487.38 | 488.67 | 103,862 |
| Current | 132.95 | 135.01 | 136.05 | 375,887 |

The median fell 72.4%. This includes the read-size change. The same producer fed both builds. At this revision, escaping a property name caused replay, even when it decoded to an unused name. The [later reader](fallback.md) handles escaped names directly.

## Time inside the stream loop

A separate instrumented run measured 10,000 orders without extras. Cells are independent medians in milliseconds for six fresh processes per mode. The table shows the plain native case. All 108 diagnostic launches passed across stock, pricing only and full builds with and without PHP's tracing JIT. One-minute load went from 11.05 to 9.34. Timers perturb execution and medians may not sum exactly.

| Input | Read | Decode, validate and price | Encode and write | Other | Loop |
|---|---:|---:|---:|---:|---:|
| Default pipe | 20.75 | 7.43 | 5.15 | 1.23 | 34.59 |
| Bulk pipe | 1.44 | 7.54 | 5.70 | 1.09 | 15.63 |
| File | 1.80 | 7.57 | 5.71 | 1.09 | 16.15 |

The read timer includes waits in `fgets`. With a bulk producer or file, the combined decoder and pricing call and the per-line output cost both exceeded the time spent reading.

## Standalone and stock PHP with metadata

A separate run used 50,000 orders with the extra field on every order, delivered by the bulk pipe. All 140 timed processes and all trace checks passed. One-minute load went from 9.34 to 8.26. The standalone row includes verified cache reuse. Its first run took 2.55 seconds with extraction and processing, measured once. PHP's tracing JIT is part of OPcache. The generated extension uses ahead-of-time compiled C.

| Case | p50 ms | p95 ms | Max ms | Orders/s |
|---|---:|---:|---:|---:|
| Plain PHP | 479.43 | 488.83 | 511.79 | 103,949 |
| Plain + pricing | 438.65 | 445.42 | 448.81 | 114,568 |
| Plain + JSON and pricing | 135.16 | 139.31 | 145.72 | 369,234 |
| PHP tracing JIT | 406.08 | 413.67 | 413.76 | 123,360 |
| JIT + pricing | 390.58 | 395.67 | 397.09 | 128,390 |
| JIT + JSON and pricing | 132.72 | 136.85 | 142.26 | 374,386 |
| Standalone | 130.25 | 136.52 | 139.94 | 381,226 |

The standalone also matched PHP on valid nested metadata, escaped names, invalid surrogates and recovery when sandboxed with Homebrew access denied and an empty PATH. A separate clean Mac remains untested.

## Reproduce

These historical commands assume the compiler and checkout from `265ec50` and the input controls from `14af91c`. Run them on `14af91c` to reproduce the original trace expectations. The [response comparison](output.md) covers the current encoder.

From the repository root, use the [benchmark toolchain and methodology](batch.md). The optional controls use trusted local builds with the same PHP ABI. Use a fresh directory for the outputs.

~~~sh
out=$(mktemp -d)
cargo build --release --locked
target/release/phpc build examples/checkout/checkout.php "$out/current"
target/release/phpc standalone examples/checkout/checkout.php "$out/checkout"
python3 benchmarks/checkout/batch.py --input bulk --sizes 50000 --extra-every 1 \
    --standalone "$out/checkout" > "$out/metadata.json"
python3 benchmarks/checkout/batch.py --input file --sizes 1 32 --rounds 2 \
    --extra-every 7 --escaped-extra --standalone "$out/checkout" > "$out/escaped.json"
for mode in pipe bulk file; do
    python3 benchmarks/checkout/stages.py --input "$mode" > "$out/stages-$mode.json"
done

# Build the previous compiler and script separately for the controls.
mkdir "$out/previous"
git archive 0bc7adf | tar -xf - -C "$out/previous"
cargo build --release --locked --manifest-path "$out/previous/Cargo.toml" --target-dir "$out/tools"
old="$out/previous/examples/checkout/checkout.php"
"$out/tools/release/phpc" build "$old" "$out/old"
target/release/phpc build "$old" "$out/default-reader"
python3 benchmarks/checkout/inputs.py "$out/old" "$out/default-reader" "$out/current" > "$out/controls.json"
~~~
