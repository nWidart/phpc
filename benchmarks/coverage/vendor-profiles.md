# First and repeat Composer calls

**Result:** PHP-Parser took 5,554 µs on first invocation and 135.83 µs on repeat. These instrumented samples identify costs within stock PHP and cannot establish compiler gains.

**Setup:** macOS arm64, PHP 8.4.29, Monolog 3.14.0, PHP-Parser 5.10.0 and Guzzle PSR-7 3.7.0. No compiler was used. The original run date was not recorded.

**Status:** Historical. These figures describe the original experiment. The recovered code has only been checked for correctness.

[The timing driver](timings.py) runs the three original workloads under stock PHP. It wraps each entry's top-level work in a temporary function after Composer bootstrap. Each fresh process runs that function once, then repeats it 20 times. It checks every output against the original entry and every call count against a separate untimed observer. The [timing extension](profile.c) buffers at most 65,536 frames per CLI process and writes them at shutdown. Exceeding capacity, losing frames or observing time totals that do not reconcile fails the run. This diagnostic assumes synchronous CLI execution.

Self time subtracts nested named PHP functions, methods and closures. It includes internal functions, include work, PHP's own execution and some instrumentation overhead. First invocation excludes process startup and bootstrap. Repeat samples average the 20 subsequent calls within each process. The JSON contains per-process samples, medians, nearest-rank p95, maxima and host load. Observer overhead is substantial for small calls and recursion. Use these results to choose experiments, not to predict throughput.

Local PHP 8.4.29 `-n` on macOS arm64, 20 processes per entry and 1,260 checked invocations. No failures. One-minute load moved from 22.8 to 21.7. Times below are microseconds.

| Workload | First median | Repeat median | Highest repeat vendor self time | Self median | Self p95 | Self max |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| Monolog | 2,011 | 16.67 | `NormalizerFormatter::normalize` | 1.73 | 1.83 | 1.94 |
| PHP-Parser | 5,554 | 135.83 | `ParserAbstract::doParse` | 38.95 | 41.47 | 41.76 |
| PSR-7 | 2,627 | 28.00 | `UriParser::parse` | 1.39 | 1.73 | 1.73 |

Composer's file-inclusion closure had the largest self time on every first invocation. This includes loading and compiling newly included files. On repeat, PHP-Parser also spent a median 25.47 µs per workload building its token map. The largest PSR-7 costs were spread across several calls. Compiling a tiny predicate alone is unlikely to remove much of that work.


## Reproduce

Install the [locked dependencies](apps/README.md) and run `python3 -B benchmarks/coverage/timings.py --rounds 20 --repeats 20` from the repository root. See [vendor execution](vendor.md) for a later study.
