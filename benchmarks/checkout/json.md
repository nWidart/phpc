# Native JSON decoding, validation and checkout

**Result:** For 50,000 matching orders the reusable build took 240.13 ms at the median, down from 416.23 ms with only pricing compiled and 446.37 ms in plain PHP. At one order per process, startup dominated. When every order carried an extra field, replay made the full build 6.3% slower than pricing alone.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, compiler `017cf83`.\
**Status:** Historical: superseded by [Input and extra JSON properties](input.md).

The checkout PHP source is unchanged. Moving the decoder and validation into the same native call accounted for most of the gain.

The original commands below assume the driver at commit `0bc7adf`.

## Reproduce

Run from the repository root with the [batch toolchain and methodology](batch.md). Use a new executable path. The tracing JIT in these measurements is PHP's own OPcache JIT. The compiler emits ahead-of-time native code in both modes.

~~~sh
cargo build --release --locked
target/release/phpc standalone examples/checkout/checkout.php target/my-batch
python3 benchmarks/checkout/batch.py --sizes 1 10000 50000 --standalone target/my-batch > /tmp/checkout.json
for n in 7 1; do
    python3 benchmarks/checkout/batch.py --sizes 10000 --extra-every "$n" --standalone target/my-batch > "/tmp/extra-$n.json"
done
python3 benchmarks/checkout/stages.py > /tmp/stages.json
python3 benchmarks/checkout/cli.py target/my-batch > /tmp/single.json
~~~

Compiler `017cf83`, macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS. The batch runs used 20 fresh processes per case in alternating order after a trace preflight. All 700 timed batch processes passed, with exact stdout, empty stderr and zero exit status. The standalone rows include verification of an already extracted cache. First launches are separate. p95 is the second slowest observation and max is the slowest. These figures describe this machine and input distribution.

## Matching inputs

One-minute host load went from 9.46 to 9.32. The large batch contained 1,062,438 item lines in 36,674,488 bytes. All orders in the full build and the standalone passed the native decoder. The pricing control executed PHP decoding and validation on the same input.

| Orders | Implementation | p50 ms | p95 ms | Max ms | Orders/s |
|---:|---|---:|---:|---:|---:|
| 1 | Plain PHP | 55.98 | 58.04 | 58.37 | 18 |
| 1 | Plain + pricing | 57.35 | 59.55 | 60.00 | 17 |
| 1 | Plain + JSON and pricing | 56.87 | 57.94 | 60.38 | 18 |
| 1 | PHP tracing JIT | 58.63 | 60.68 | 61.19 | 17 |
| 1 | JIT + pricing | 59.41 | 61.84 | 62.99 | 17 |
| 1 | JIT + JSON and pricing | 60.43 | 62.72 | 63.56 | 17 |
| 1 | Standalone | 54.86 | 58.28 | 59.33 | 18 |
| 10,000 | Plain PHP | 133.48 | 137.33 | 137.68 | 74,581 |
| 10,000 | Plain + pricing | 127.77 | 131.16 | 134.13 | 78,069 |
| 10,000 | Plain + JSON and pricing | 93.45 | 99.19 | 99.78 | 106,021 |
| 10,000 | PHP tracing JIT | 126.12 | 130.35 | 138.20 | 78,793 |
| 10,000 | JIT + pricing | 125.05 | 126.66 | 128.34 | 80,034 |
| 10,000 | JIT + JSON and pricing | 97.53 | 99.29 | 99.99 | 102,226 |
| 10,000 | Standalone | 92.06 | 96.25 | 96.87 | 107,916 |
| 50,000 | Plain PHP | 446.37 | 457.00 | 463.70 | 111,654 |
| 50,000 | Plain + pricing | 416.23 | 420.98 | 430.08 | 119,883 |
| 50,000 | Plain + JSON and pricing | 240.13 | 244.53 | 249.60 | 207,825 |
| 50,000 | PHP tracing JIT | 391.31 | 398.89 | 413.52 | 127,332 |
| 50,000 | JIT + pricing | 380.76 | 385.57 | 388.62 | 131,212 |
| 50,000 | JIT + JSON and pricing | 242.54 | 245.06 | 245.38 | 206,691 |
| 50,000 | Standalone | 237.47 | 243.70 | 245.97 | 209,285 |

First standalone launches with extraction took 2.20, 2.40, 2.37 seconds respectively for 1, 10,000 and 50,000 orders. Each was measured once. In a separate single-document run with 64 items (20 launches each, load 8.97 to 8.73), plain PHP took 55.96/61.98/63.24 ms at p50/p95/max. The cached executable took 54.70/57.23/58.82 ms. All 40 launches passed. Its first launch took 2.02 seconds.

## Extra fields and replay

The same valid orders now have an ignored field after all the normal data on selected records. This is a late miss. PHP must decode the whole record again and then calls the native pricing loop. The standalone and reusable builds verified both dispatches on each such record. Compare within each table because input bytes and load vary across runs.

### Every seventh order (1,428 replays, load 8.51 to 8.40)

| Orders | Implementation | p50 ms | p95 ms | Max ms | Orders/s |
|---:|---|---:|---:|---:|---:|
| 10,000 | Plain PHP | 136.90 | 140.59 | 141.62 | 73,035 |
| 10,000 | Plain + pricing | 130.06 | 135.57 | 135.86 | 76,281 |
| 10,000 | Plain + JSON and pricing | 93.73 | 98.34 | 103.37 | 105,952 |
| 10,000 | PHP tracing JIT | 128.53 | 134.56 | 136.71 | 77,523 |
| 10,000 | JIT + pricing | 127.68 | 132.44 | 133.15 | 78,027 |
| 10,000 | JIT + JSON and pricing | 98.09 | 104.10 | 104.41 | 101,091 |
| 10,000 | Standalone | 91.82 | 101.06 | 102.48 | 107,288 |

### Every order (10,000 replays, load 8.40 to 10.10)

| Orders | Implementation | p50 ms | p95 ms | Max ms | Orders/s |
|---:|---|---:|---:|---:|---:|
| 10,000 | Plain PHP | 140.61 | 148.00 | 150.50 | 70,650 |
| 10,000 | Plain + pricing | 133.53 | 144.32 | 145.41 | 73,955 |
| 10,000 | Plain + JSON and pricing | 141.99 | 146.34 | 151.75 | 70,253 |
| 10,000 | PHP tracing JIT | 133.31 | 138.37 | 144.66 | 74,607 |
| 10,000 | JIT + pricing | 133.86 | 141.26 | 143.90 | 74,425 |
| 10,000 | JIT + JSON and pricing | 138.49 | 147.00 | 151.33 | 71,720 |
| 10,000 | Standalone | 132.65 | 137.67 | 146.57 | 74,909 |

With one late miss in seven, median time for the full plain build was 27.9% lower than for pricing alone. When every record missed, the full build took 6.3% longer than pricing alone in plain mode and 3.5% longer with JIT. For a stream of valid orders with extra metadata, replay can cost more than the pricing optimization saves. Malformed input and early misses have different costs.

## Inside the loop

[Stage timings](stages.py) instrument temporary scripts with monotonic clock reads. For the full build the timer surrounds the entire call to `priceOrder`, preserving its eligibility. The other scripts time decode, validation and pricing separately. Input measures `fgets` including waits on the pipe. Output covers encoding and writing. Other time includes framing, destruction, bookkeeping and timers. Independent medians in milliseconds for six runs of 10,000 orders may not sum exactly. All 36 runs passed, load 9.50 to 10.10. Use uninstrumented timings above for end-to-end comparisons.

| Implementation | Input | Decode | Validate | Price | Combined | Output | Other | Loop |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Plain PHP | 1.89 | 45.00 | 10.78 | 10.76 | – | 7.56 | 5.39 | 81.95 |
| Plain + pricing | 2.02 | 44.87 | 10.77 | 3.26 | – | 7.08 | 5.34 | 73.32 |
| Plain + JSON and pricing | 23.06 | – | – | – | 6.23 | 5.53 | 1.24 | 36.13 |
| PHP tracing JIT | 1.71 | 43.34 | 5.63 | 5.44 | – | 6.96 | 4.70 | 68.04 |
| JIT + pricing | 1.77 | 43.07 | 5.49 | 2.88 | – | 6.83 | 4.79 | 65.15 |
| JIT + JSON and pricing | 24.36 | – | – | – | 6.10 | 5.42 | 1.37 | 37.27 |

In plain mode pricing alone left about 45 ms in JSON decoding and 11 ms in validation. The combined call took 6.23 ms. Once that work shrank, reading the input pipe occupied 23.06 ms of a 36.13 ms loop. This measures the driver and pipe as well as PHP stream reads. A file-backed control would help isolate the cost of waiting for the producer.
