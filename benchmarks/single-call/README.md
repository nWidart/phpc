# Single-call overhead

This directory holds a harness and its methodology. [`run.py`](run.py) builds [`fixture.php`](fixture.php) with a release `phpc` and times it against stock PHP with `php -n` in plain, OPcache and tracing JIT modes. Smoke runs on a busy host checked correctness only. Do not cite their timings. Each measured run is a separate dated report with its own Result, Setup and Status headings and a website record.

- [19 December 2026](2026-12-19.md): a native hit on `clamp()` cost 4.3 to 6.0 ns more than a stock call without JIT and 1.3 ns more with it. Ordinary calls cost the same as in stock PHP.

The harness separates three costs of one PHP call to a function that phpc compiles:

- **First process invocation:** wall time of a fresh PHP process that loads the fixture, makes one call and exits.
- **First call:** `hrtime` around the first call in that fresh process.
- **Warm per-call cost:** batches of calls after warmup in a longer-lived process.

## Cases

[`fixture.php`](fixture.php) defines two functions. phpc compiles `clamp()` as one guarded native call. It leaves `sign()` in Zend. Each case runs against stock PHP (`stock`, the original source with no extension) and against the phpc build (`build`, its `main.php` with its `native.so`).

| Case | Call | Result | `build` path |
|---|---|---:|---|
| `native` | `clamp(2, 3)` | 5 | Native code returns the result. |
| `fallback` | `clamp(PHP_INT_MAX, 1)` | 100 | The checked addition overflows, the guard fails and Zend reruns the body. |
| `ordinary` | `sign(2, 3)` | 1 | Plain Zend call with the extension loaded. |
| `none` | no call | | Cold only: process startup and fixture loading without a call. |

The fallback returns an ordinary value with no exception. Stock PHP computes the same 100 from a float sum, so the case prices the guard miss and the Zend rerun.

## Checks before timing

- `phpc inspect` must select exactly `clamp`. The harness reads its trace ID from the plan. A compiler that selects more or fewer functions stops the run.
- `phpc build` must produce `main.php` and `native.so`.
- Each PHP mode is probed. Plain is required. OPcache and JIT are skipped with an `unsupported` reason when PHP cannot enable them. The SDK PHP, for example, has no JIT. Every run checks that OPcache is enabled and caching the fixture, and that JIT is on, as requested.
- **Dispatch proof.** For each variant and case, one traced process runs the first call and two batches of 257 calls with `PHPC_TRACE=1`. stderr must match exactly: 515 `phpc_native_N native` lines for `build/native`, 515 `fallback` lines for `build/fallback`, and nothing for `ordinary`, `none` and every `stock` case. `proof` in the JSON records the counts. A second untraced process checks results at the full batch size. Any mismatch fails that mode before timing.
- **Output.** Every process, including warmups, must exit 0 with empty stderr. Its first call must return the expected value, and every batch checksum must match for the case and the control loop. Stock PHP and the build share these expected values, so a passing run returns the same results as stock PHP.

Timed runs never set `PHPC_TRACE`. The harness removes every inherited `PHPC_*` variable from the compiler and PHP environment.

## What is timed

- **Cold**: `--cold` rounds. Each round launches every variant and case once (`none`, `native`, `fallback`, `ordinary`). Python's `perf_counter_ns` measures from `subprocess.run` start to exit, including process creation, PHP startup, extension loading, compiling the fixture and driver, one call, JSON output and shutdown. OS file caches may be warm. Each cold process also reports `first_call_ns`, the `hrtime` interval around its single call.
- **Warm**: `--rounds` processes per variant and case. Each process makes its first call, discards `--warmups` batches and measures `--samples` batches of `--calls` calls. Each batch follows a control batch in the same process. The control has the same loop and accumulation without a call. `net_ns_per_call` subtracts the control from the paired case batch. Loading, checks and JSON output fall outside the timed batches.
- **Timer**: each process takes 64 back-to-back `hrtime` reads after 8 untimed ones. The summary reports the median read and the smallest nonzero step (`timer_tick_ns`). On Apple Silicon the step is about 41 ns. Single first-call samples are therefore quantized to that step.
- **Order**: every round rotates the starting unit and reverses every other round, so each variant and case visits each position. Stock and build run in separate processes, so `build_minus_stock_p50` compares unpaired medians.
- **Host**: the report records 1, 5 and 15-minute load averages before cold runs, between cold and warm runs and after warm runs, for every mode.

## Reading the JSON

`--output` receives the full report, created with mode 0600. The harness refuses a path inside the repository. Keep this file private: it contains raw samples, absolute paths and binary digests. stdout gets the same report without `raw` and `order`. Publish from that summary.

- `tools` records the PHP binary, its SHA-256 and `php -v`, the `php-config` used for the build, and the `phpc` path, digest and version. `checkout` records the revision and whether the tree was dirty. `fixture_sha256` and `driver_sha256` identify the workload.
- `build` records the inspect plan, build time, artifact sizes and the `native.so` digest.
- `modes.<mode>.summary.cold.<variant>/<case>` holds `process_ns` and `first_call_ns`. `summary.warm` holds `ns_per_call`, `control_ns_per_iteration` and `net_ns_per_call`. Each lists `n` and nearest-rank `p50`, `p95`, `p99` and `p100` (maximum), plus `failures`.
- A failed or timed-out process (120 s) loses its samples and adds an entry to `raw.*.errors`. Check `failed`, each mode's `failures`, `preflight_error` and `unsupported` before using numbers. The exit status is nonzero when anything failed, except an unsupported OPcache or JIT mode.
- Warm values are batch averages per call, not single-call latencies. Batch `p100` shows slow batches. It cannot isolate one stalled call.

## Smoke check

Run from the repository root. The smoke run checks the harness, not performance.

```sh
cargo build --release --locked -j 2
python3 -B benchmarks/single-call/test_run.py
python3 -B benchmarks/single-call/run.py --output "$(mktemp -d)/smoke.json" \
  --cold 2 --rounds 2 --warmups 1 --samples 2 --calls 2000 > /dev/null; echo "exit $?"
```

`test_run.py` checks ordering, percentiles, trace expectations, report validation and private output. When `php` and `target/release/phpc` exist (or `PHPC_BINARY`), it also runs the harness end to end and confirms that a wrong trace ID stops the run before timing.

## Quiet measurement

Run these steps only when the coordinator confirms an otherwise idle host. Use one checkout, one compiler build and one PHP build for every compared run.

```sh
git status --short   # must be empty
git rev-parse HEAD
cargo build --release --locked -j 2
private=~/phpc-private/single-call/$(date +%Y%m%d-%H%M%S)
mkdir -p -m 700 "$private"
uptime | tee "$private/uptime-before.txt"
# Homebrew or system PHP
python3 -B benchmarks/single-call/run.py --cold 60 --rounds 20 \
  --output "$private/php.json" > "$private/php-summary.json"
echo "exit $?"
# phpc SDK PHP; it has no JIT
python3 -B benchmarks/single-call/run.py --cold 60 --rounds 20 --modes plain,opcache \
  --php-bin /path/to/sdk/install/bin \
  --output "$private/sdk.json" > "$private/sdk-summary.json"
echo "exit $?"
uptime | tee "$private/uptime-after.txt"
```

`--php-bin` puts that directory first on `PATH`, so the build uses its `php-config` and the runs use its `php`. With the default counts, one run of all three modes took under two minutes on a busy 16-core M3 Max. Repeat the full command at least twice in separate sessions before claiming a difference. Treat differences smaller than the spread between those sessions as noise.

To publish, write a dated report beside this README. Follow [AGENTS.md](../../AGENTS.md#write-benchmark-reports) and [Add a benchmark](../../website/README.md#add-a-benchmark). Link it from the [benchmark index](../README.md). Use only the summary JSON. Keep raw samples private.

## Existing probes

The harness reuses their methods. It does not import them, because each fixes a different PHP, fixture or timing boundary.

- [`run.py`](../run.py) and [`warm.php`](../warm.php): mode probes, OPcache and JIT verification, exact-trace preflight and alternating order. They use `php` from `PATH` and the arithmetic loop fixture. They have no first-call, control-loop or fallback case.
- [`dispatch/compare.py`](../dispatch/compare.py): historical wrapper dispatch inside one arithmetic loop. It reports per-iteration batch averages only.
- [`coverage/method_calls.py`](../coverage/method_calls.py) with [`free_calls.php`](../coverage/free_calls.php): warm per-call cost across permutations, with exact native traces. Its timing includes loop overhead and has no cold, first-call or guard-fallback case.
- [`startup.py`](../startup.py), [`coverage/module_startup.py`](../coverage/module_startup.py) and [`coverage/arena_loader.py`](../coverage/arena_loader.py): executable and framework startup. They time whole applications, not one call.

## Limitations

- One fixture, one native function shape and one guard (integer overflow). Other guards, argument types, methods and closures can cost more or less.
- CLI only. No web server, FrankenPHP or embedded executable. Each OPcache process starts with an empty cache.
- Cold wall time includes Python's process-launch overhead, which is the same for every case.
- The first call in a process includes PHP's first-execution costs, which stock PHP also pays. Compare `build` with `stock`, not with zero.
- JIT being on does not prove that it compiled any particular function.
