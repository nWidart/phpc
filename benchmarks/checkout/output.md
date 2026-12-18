# JSON response encoding and output writes

**Result:** For 50,000 orders the native response with buffered output took 117.34 ms at p50 vs 578.36 ms for plain PHP with immediate writes. Grouping writes gave the larger gain: buffering cut the native response median by 17.6%, while native encoding cut a further 3.1%. Host load was high, and the standalone p95 rose from 346 to 389 ms with buffering.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS. Compiler and CLI at `8c0bd84`, previous build from `14af91c`. Busy host.\
**Status:** Current.

The [checkout program](../../examples/checkout/README.md) emits one JSON line per order. The new response helper shares the decoder and pricing calculation, formats the signed total with Zend's integer formatter and writes the result into a single string. PHP writes that string only after the helper succeeds. The opt-in buffered mode accumulates complete lines until the block reaches 64 KiB, then writes the block. EOF flushes any remainder. Keep immediate writes for request-response protocols.

## End-to-end results

The [batch driver](batch.md) ran 50,000 orders with a trailing metadata property on every order. The producer sent up to 64 KiB per pipe write. Each launch consumed 37,374,488 bytes and returned 1,107,807 bytes. The measured compiler and CLI are at `8c0bd84`. The previous build is from `14af91c`. PHP 8.4.29 NTS ran on macOS arm64 with 16 logical CPUs.

Each case ran 20 times in fresh processes. Launch order reversed each round. The default and buffered variants of each current build ran adjacent to each other. All 380 timed launches passed, with complete expected output in order, exit zero and no stderr. Untimed dispatch checks passed. p50 and p95 use nearest rank. Throughput divides total orders by total elapsed time. The standalone includes runtime verification after first extraction. Its single first launch took 2.50 s including the workload.

**Host load was high and variable.** The one-minute load average changed from 84.64 to 289.44. The longest timed process took 3.34 s. The standalone median improved with buffering, but its p95 increased from 346 to 389 ms. These are observations on a shared machine. Use the paired runs to compare modes and avoid extrapolating small differences or comparing absolute times with historical runs.

Pricing compiles just the pricing calculation. Decoder adds JSON input and validation but leaves response encoding in PHP. Response also compiles the JSON line. All variants use the same PHP writer except the previous build, which used its original one-write-per-record code. JIT means PHP's tracing JIT.

| Case | p50 ms | p95 ms | Max ms | Orders/s |
|---|---:|---:|---:|---:|
| Previous plain build, immediate | 156.64 | 1507.75 | 1761.88 | 148,846 |
| Plain PHP, immediate | 578.36 | 1503.00 | 1698.14 | 62,281 |
| Plain PHP, buffered | 544.24 | 1440.13 | 2059.56 | 67,105 |
| Plain + pricing, immediate | 524.36 | 1317.81 | 1352.13 | 71,922 |
| Plain + pricing, buffered | 478.56 | 889.60 | 1008.56 | 90,489 |
| Plain + decoder, immediate | 151.92 | 298.72 | 349.52 | 282,384 |
| Plain + decoder, buffered | 121.06 | 269.23 | 301.68 | 339,290 |
| Plain + response, immediate | 142.39 | 222.02 | 700.61 | 279,795 |
| Plain + response, buffered | 117.34 | 153.99 | 169.82 | 417,129 |
| PHP tracing JIT, immediate | 530.75 | 1357.49 | 1362.79 | 72,237 |
| PHP tracing JIT, buffered | 447.13 | 1081.56 | 1102.78 | 94,005 |
| JIT + pricing, immediate | 469.75 | 864.25 | 1218.74 | 86,345 |
| JIT + pricing, buffered | 422.91 | 644.65 | 3341.05 | 83,747 |
| JIT + decoder, immediate | 143.46 | 475.20 | 1478.68 | 215,449 |
| JIT + decoder, buffered | 112.44 | 627.34 | 1407.99 | 231,812 |
| JIT + response, immediate | 131.73 | 860.44 | 1519.46 | 203,900 |
| JIT + response, buffered | 104.22 | 381.03 | 384.75 | 338,451 |
| Standalone, immediate | 150.25 | 345.65 | 782.93 | 262,631 |
| Standalone, buffered | 108.31 | 388.74 | 550.86 | 315,863 |

In plain mode buffering beat immediate output in 18 of 20 rounds for the native response. In the standalone it won 15 of 20. With buffering held constant, the plain native response beat the decoder with PHP encoding in 14 of 20 rounds.

The larger and more consistent gain came from grouping writes. With the new encoder, median plain time dropped 17.6% when buffering was enabled. Switching from PHP encoding to native encoding with buffered output reduced median time by 3.1%. The spread here makes the size of that smaller effect uncertain.

## Separating encoding and writes

[Stage timings](stages.py) use temporary instrumented copies. The decoder control measures PHP array construction, `json_encode` and LF concatenation together. The response build times the entire call from raw JSON to the final result string. Write time measures PHP `fwrite` calls including pipe waits. Call counts are at the PHP level. Other time includes framing, grouping, object destruction, control flow and timers. Loop measurements exclude process startup and shutdown.

The workload used 10,000 orders without extra properties and a bulk input pipe. All 96 diagnostic processes passed across the eight variants and two output modes. One-minute load changed from 43.10 to 57.45 for immediate output and 57.45 to 84.64 for buffered output. Each cell is an independent median in milliseconds across six samples, except the final column. The write count was identical in all six samples. Timers themselves affect these measurements.

| Case | Output | Input | Decode and price | Encode | Combined response | Write | Other | Loop | Calls |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Plain + decoder | Immediate | 3.63 | 5.57 | 1.49 | – | 6.52 | 2.30 | 21.54 | 10,000 |
| Plain + response | Immediate | 3.12 | – | – | 6.41 | 5.56 | 1.82 | 18.18 | 10,000 |
| JIT + decoder | Immediate | 2.16 | 5.12 | 1.21 | – | 5.54 | 2.26 | 17.54 | 10,000 |
| JIT + response | Immediate | 2.64 | – | – | 5.59 | 5.29 | 1.27 | 15.98 | 10,000 |
| Plain + decoder | Buffered | 2.44 | 5.61 | 1.31 | – | 0.30 | 1.73 | 11.56 | 4 |
| Plain + response | Buffered | 2.42 | – | – | 6.16 | 0.32 | 1.16 | 9.98 | 4 |
| JIT + decoder | Buffered | 2.76 | 5.13 | 1.12 | – | 0.34 | 1.42 | 10.94 | 4 |
| JIT + response | Buffered | 8.79 | – | – | 6.48 | 0.42 | 1.14 | 16.63 | 4 |

A separate [single-document test](cli.py) used one 64-item cart. Plain PHP took 77.71/95.51/95.57 ms at p50/p95/max. The cached executable took 75.30/95.50/101.84 ms. All 40 timed processes passed, load 35.53 to 43.10. The first launch with extraction took 1.97 seconds. Single-document mode always writes immediately.

## Reproduce

From the repository root, use the [benchmark toolchain](../methodology.md). The optional previous-build control requires local commit `14af91c`. Omit that build and the `--baseline` argument to measure only the current implementation.

~~~sh
out=$(mktemp -d)
mkdir "$out/previous"
git archive 14af91c | tar -xf - -C "$out/previous"
cargo build --release --locked --manifest-path "$out/previous/Cargo.toml" --target-dir "$out/tools"
"$out/tools/release/phpc" build "$out/previous/examples/checkout/checkout.php" "$out/baseline"
cargo build --release --locked
target/release/phpc standalone examples/checkout/checkout.php "$out/checkout"
python3 benchmarks/checkout/batch.py --compare-output --input bulk --sizes 50000 \
    --extra-every 1 --baseline "$out/baseline" --standalone "$out/checkout" > "$out/wall.json"
python3 benchmarks/checkout/stages.py --input bulk > "$out/immediate.json"
python3 benchmarks/checkout/stages.py --input bulk --buffered > "$out/buffered.json"
python3 benchmarks/checkout/cli.py "$out/checkout" > "$out/cli.json"
~~~
