# Local release baseline

**Result:** Stock PHP ran the arithmetic warm batches faster in all three modes, for example 0.394 ms vs 0.726 ms at p50 with tracing JIT. The dynamic control stayed within 3% of stock. The updated standalone launcher started in 55.04 ms at the median, level with 55.81 ms for the stock PHP CLI and down from 99.76 ms for the earlier launcher.\
**Setup:** macOS arm64, 16 logical CPUs, PHP 8.4.29 NTS, commit `78f0472`.\
**Status:** Historical: superseded by [Whole-loop results](loops.md).

The run used the [default runner](methodology.md). These are reusable builds. They exclude the experimental bundle loader. One-minute load averages went from 13.20 to 11.24. All 24 rows passed with zero failures. Each row has 20 samples, so p99 is also the maximum. OS caches may be warm.

The arithmetic build took 268 ms and produced 51,286 runtime bytes plus generated C. The dynamic-only build took 61 ms and emitted 411 bytes of PHP. Trace preflight verified multiply and add on the native path and silence for the dynamic control.

## Warm batches

Each sample covers 50,000 iterations. Times are milliseconds. Throughput is millions of iterations per second across all measured batches. The paired columns show stock PHP followed by the reusable build.

| Workload | Mode | p50 | p95 | p99 | Throughput |
|---|---|---:|---:|---:|---:|
| arithmetic | plain | 1.027 / 2.004 | 1.238 / 2.657 | 1.492 / 2.720 | 47.107 / 23.663 |
| arithmetic | opcache | 0.913 / 1.902 | 1.052 / 3.454 | 1.069 / 4.693 | 53.997 / 22.948 |
| arithmetic | jit | 0.394 / 0.726 | 0.480 / 0.782 | 0.521 / 0.863 | 123.630 / 68.016 |
| dynamic | plain | 1.771 / 1.766 | 1.915 / 2.319 | 2.772 / 2.431 | 27.170 / 27.461 |
| dynamic | opcache | 1.731 / 1.752 | 1.852 / 1.872 | 1.868 / 1.891 | 28.681 / 28.343 |
| dynamic | jit | 0.573 / 0.556 | 0.626 / 0.656 | 0.790 / 0.760 | 84.483 / 86.759 |

## Fresh CLI processes

Times in milliseconds include startup, one iteration and shutdown. Stock PHP is first in each pair.

| Workload | Mode | p50 | p95 | p99 |
|---|---|---:|---:|---:|
| arithmetic | plain | 55.052 / 57.795 | 61.281 / 60.573 | 74.027 / 64.373 |
| arithmetic | opcache | 59.427 / 60.812 | 87.744 / 77.949 | 89.979 / 78.444 |
| arithmetic | jit | 59.148 / 61.088 | 64.033 / 65.360 | 67.768 / 65.843 |
| dynamic | plain | 55.868 / 55.606 | 80.846 / 60.877 | 87.242 / 93.989 |
| dynamic | opcache | 58.066 / 58.224 | 62.227 / 59.926 | 62.282 / 61.952 |
| dynamic | jit | 58.912 / 58.349 | 62.338 / 61.772 | 69.153 / 63.913 |

Stock PHP finished the arithmetic batches faster in all three modes. The dynamic control's warm medians stayed within 3% of stock. The longest cold sample was a 94 ms control launch. The OPcache arithmetic build reached 4.69 ms in its slowest warm batch. With this sample size and host load, repeat before interpreting small differences. The next performance experiment should reduce calls across the PHP and native boundary.

## Standalone startup

The release demo built from PHP 8.4.29 on macOS arm64 was 49,453,408 bytes. Three runs with separate empty temporary directories took 2.79, 2.29 and 2.51 seconds. These include first extraction and runtime loading. OS file caches were uncontrolled.

The following measurements use 20 fresh processes per case sharing a temporary directory after one discarded warmup each. Launch order alternated. The earlier prototype reused PHP and dylibs but wrote a new native extension on every run. The updated launcher verifies and reuses both runtime and extension. VM modules are always staged afresh. Times include process startup, the demo, output capture and shutdown.

| Case | Median ms | p95 ms | Max ms |
|---|---:|---:|---:|
| Stock PHP CLI | 55.81 | 60.84 | 62.73 |
| Earlier launcher | 99.76 | 131.67 | 132.57 |
| Updated launcher | 55.04 | 59.28 | 60.74 |

One-minute load fell from 22.71 to 20.46 on 16 logical CPUs. All outputs and exit codes matched and stderr was empty. Treat the two 55 ms medians as comparable. The [dispatch benchmark](dispatch/README.md) separately measures the work inside an already running process.

```sh
target/release/phpc standalone examples/demo.php target/startup-demo
python3 benchmarks/standalone.py target/startup-demo
```

Pass `--previous path/to/previous-demo` to include an earlier build. Run without other builds for less contention. The script aborts on unexpected results.
