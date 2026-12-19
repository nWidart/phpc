# Native time in ten CLI fixtures

**Result:** Across four locked Composer programs, the largest median share of entry time inside successful native handlers was 0.0130% by default (Guzzle request targets) and 0.0099% with the cost model (Monolog). A single million-iteration loop occupied 85.75% and 85.21% respectively. The 514 tiny calls in the default dynamic batch occupied just 2.32%. Call counts alone tell us little about where time goes. These instrumented shares do not establish acceleration.

**Setup:** On 19 December 2026, one release build of [c583911](https://github.com/nWidart/phpc/commit/c5839112021bdd3edadb6ee28e4b533dbb4d744b) ran both policies on a 16-core Apple M3 Max with PHP 8.4.29 NTS. Two passes in opposite order gave 80 ordinary/probed pairs per fixture and policy, 1,600 pairs in all. Median CPU idle was 73%.

**Status:** Current. Diagnostic baseline for fresh CLI processes. No compiler or policy changes.

## What the controls show

- The [arithmetic](../../arithmetic.php) and [dynamic](../../dynamic.php) batches do the same 257 iterations and produce the same checksum. Both policies run arithmetic as one native batch. The cost model leaves both dynamic closures in PHP. The median default dynamic total of 3,208.5 ns over 514 calls is about 6.2 ns per call, close to the 5.84 ns median empty clock interval. The probe cannot resolve useful work at that scale.
- The [loop](../timing/loop.php) makes one successful call to sum a million integers. The [zero control](../timing/zero.php) uses a PHP function with a helper-like name. It produced no events. One additional dispatch separates the lowest and highest shares.
- [Overflow](../apps/control.php) triggered one failed attempt per entry. Its recorded duration was zero in 47/80 default and 58/80 cost-model samples. Short intervals can fall between clock ticks. The [checkout](../../../examples/checkout/checkout.php) control ran a valid order and malformed JSON. Both policies recorded a median 125 ns for the failed outer attempt plus one skipped decoder. The replay count adds no second attempt.
- The [locked programs](../apps/README.md) format import logs, parse a controller, serve a partial download and check three request targets. PHP-Parser selected no helpers. Monolog retained two calls. The cost model removed the Guzzle calls, leaving the full measured entry in the remainder. The measurements cannot tell how much of that remainder could run natively.

## Inside the entry

Each duration cell shows **p50 / p95 / maximum** across 80 samples, pooling the two passes for the same fixture and policy. A lone zero means all 80 values were zero. Counts are **successes / failures / skipped decoders** per entry, identical in every repetition. “Cost” means `PHPC_COST_MODEL=1`. The share is the median of each sample’s successful handler time divided by its own window. We use the midpoint median and nearest-rank p95 (76th of 80). Independent percentiles need not add up.

| Fixture | Policy | Counts | Success ns | Failed ns | Success % | Window µs | Remainder µs |
|---|---|---:|---:|---:|---:|---:|---:|
| arithmetic | default | 1/0/0 | 208/292/375 | 0 | 0.1812 | 108.3/153.3/280.3 | 108.1/153/280.1 |
| arithmetic | cost | 1/0/0 | 208/250/334 | 0 | 0.1789 | 103.8/142.6/214.4 | 103.6/142.3/214.1 |
| dynamic | default | 514/0/0 | 3208.5/3915/4465 | 0 | 2.3217 | 133.4/193.5/312.4 | 130.3/190/309.2 |
| dynamic | cost | 0/0/0 | 0 | 0 | 0.0000 | 117.1/148.5/178.1 | 117.1/148.5/178.1 |
| loop | default | 1/0/0 | 562917/594708/618792 | 0 | 85.7488 | 658.9/726.8/816.8 | 94.4/149.3/234.7 |
| loop | cost | 1/0/0 | 565146/612333/746875 | 0 | 85.2119 | 673.1/734.9/957.2 | 98.6/149.8/210.4 |
| zero | default | 0/0/0 | 0 | 0 | 0.0000 | 71.5/125.5/164.2 | 71.5/125.5/164.2 |
| zero | cost | 0/0/0 | 0 | 0 | 0.0000 | 73.2/122.8/357.8 | 73.2/122.8/357.8 |
| control | default | 2/1/0 | 42/166/209 | 0/42/42 | 0.0064 | 660.9/790.9/862.6 | 660.8/790.8/862.3 |
| control | cost | 1/1/0 | 41/42/125 | 0/42/42 | 0.0045 | 650.9/807/954.4 | 650.8/806.9/954.3 |
| replay | default | 1/1/1 | 917/1292/2291 | 125/167/209 | 0.5652 | 159.5/207.4/312.2 | 158.3/206.2/309.9 |
| replay | cost | 1/1/1 | 958/1250/8417 | 125/167/167 | 0.5600 | 164.4/223.5/258.6 | 163.3/222.3/257.5 |
| monolog | default | 2/0/0 | 250/499/1166 | 0 | 0.0094 | 2454.4/3027.8/3263.1 | 2454.2/3027.5/3261.9 |
| monolog | cost | 2/0/0 | 250/459/666 | 0 | 0.0099 | 2474.1/2954.8/3060.3 | 2473.8/2954.4/3060.1 |
| php-parser | default | 0/0/0 | 0 | 0 | 0.0000 | 5916.4/6517/7512.1 | 5916.4/6517/7512.1 |
| php-parser | cost | 0/0/0 | 0 | 0 | 0.0000 | 5694/6314.2/6527.9 | 5694/6314.2/6527.9 |
| psr7 | default | 1/0/0 | 125/333/417 | 0 | 0.0044 | 3019.9/3622.3/3985.5 | 3019.8/3622/3985.1 |
| psr7 | cost | 0/0/0 | 0 | 0 | 0.0000 | 3072.6/3603.7/3857.8 | 3072.6/3603.7/3857.8 |
| targets | default | 6/0/0 | 334.5/542/1000 | 0 | 0.0130 | 2690.2/3218.9/3302.5 | 2689.9/3217.9/3301.8 |
| targets | cost | 0/0/0 | 0 | 0 | 0.0000 | 2608.8/3142/3343.2 | 2608.8/3142/3343.2 |

The [probe](../timing/probe.h) brackets the entry require, including loading, autoloading, execution and output. For the matched batches it also includes the invocation and checksum output. A handler interval includes parameter parsing, inlined work and return construction. A failed interval stops at the fallback sentinel. The remainder equals the window minus both kinds of handler time and includes wrappers, dispatch, probe bookkeeping, skipped decoders and any PHP fallback. **Guard-only time and PHP replay time remain unknown** (`guard_only_ns` and `php_fallback_ns` are null throughout).

## Process time and observer overhead

All times below are **milliseconds**, again p50 / p95 / maximum. Both ordinary and probed wall times cover Python environment setup through child exit, pipe capture and output checks. Outside time is probed wall minus the entry window. It includes process launch, module loading, shutdown, harness work, probe calibration and reporting. The signed delta is probed minus ordinary wall **within each pair**. Scheduling, cache state and observer effects all contribute. The last columns give the minimum delta and number of negative pairs out of 80.

| Fixture | Policy | Ordinary | Probed | Outside | Signed delta | Min delta | Negative |
|---|---|---:|---:|---:|---:|---:|---:|
| arithmetic | default | 55.26/57.96/59.52 | 55.10/59.58/202.25 | 55.00/59.48/202.10 | 0.07/3.58/148.61 | -5.57 | 39 |
| arithmetic | cost | 54.73/58.73/65.11 | 54.99/58.91/221.76 | 54.89/58.78/221.62 | 0.20/4.58/165.77 | -10.52 | 37 |
| dynamic | default | 55.83/61.66/66.40 | 56.28/62.00/200.56 | 56.14/61.88/200.39 | 0.07/5.32/142.04 | -4.45 | 40 |
| dynamic | cost | 53.73/56.85/60.35 | 53.38/57.57/264.46 | 53.27/57.40/264.29 | -0.06/2.91/208.85 | -5.85 | 43 |
| loop | default | 55.34/60.32/64.13 | 55.51/60.95/247.14 | 54.85/60.28/246.45 | 0.11/2.63/191.92 | -7.52 | 38 |
| loop | cost | 56.76/62.14/65.07 | 57.28/64.28/109.29 | 56.60/63.55/108.63 | 0.15/5.33/56.27 | -8.64 | 35 |
| zero | default | 53.94/58.51/60.66 | 54.97/61.24/93.29 | 54.90/61.08/93.22 | 0.41/7.10/38.40 | -3.30 | 34 |
| zero | cost | 55.36/61.98/68.32 | 55.71/68.14/102.30 | 55.62/67.78/102.13 | 0.40/11.34/43.81 | -7.24 | 34 |
| control | default | 53.45/57.07/63.56 | 53.30/60.22/223.98 | 52.64/59.60/223.11 | 0.10/5.65/169.49 | -8.35 | 37 |
| control | cost | 53.48/58.29/65.36 | 53.67/57.90/211.19 | 53.01/57.15/210.38 | 0.05/2.65/157.12 | -6.78 | 39 |
| replay | default | 53.09/56.57/65.09 | 53.30/56.67/213.13 | 53.11/56.46/212.81 | -0.01/2.64/161.06 | -10.20 | 41 |
| replay | cost | 54.00/56.43/59.30 | 53.87/58.01/94.01 | 53.72/57.83/93.79 | 0.08/3.78/40.32 | -5.07 | 39 |
| monolog | default | 56.82/59.43/62.42 | 56.74/61.04/303.74 | 54.14/58.32/301.34 | 0.01/2.57/246.44 | -2.74 | 40 |
| monolog | cost | 56.95/59.84/60.93 | 56.71/59.78/95.65 | 54.30/57.00/92.75 | 0.34/2.85/36.98 | -6.48 | 34 |
| php-parser | default | 60.30/63.56/70.67 | 60.39/65.16/92.33 | 54.26/58.90/86.75 | 0.45/3.48/33.87 | -10.45 | 32 |
| php-parser | cost | 58.79/62.61/71.80 | 59.54/63.38/96.52 | 53.57/57.35/90.52 | 0.43/3.02/41.26 | -8.61 | 32 |
| psr7 | default | 57.23/60.98/65.31 | 57.22/61.29/240.45 | 54.24/58.35/237.32 | 0.15/3.02/180.80 | -5.21 | 35 |
| psr7 | cost | 57.22/60.03/66.56 | 57.46/60.23/91.46 | 54.42/56.81/87.91 | 0.24/2.66/34.81 | -7.40 | 34 |
| targets | default | 57.79/60.91/61.81 | 57.25/61.58/233.21 | 54.49/58.89/230.23 | 0.12/3.13/177.48 | -5.06 | 36 |
| targets | cost | 56.87/59.38/60.38 | 57.24/59.45/132.30 | 54.64/56.78/129.63 | 0.39/3.21/73.44 | -3.61 | 30 |

### First launches and stalls

The ordinary module had already loaded for trace preflight. The first timed pair was the first use of each disposable probe module and always ran ordinary first. All 17 probed launches over 100 ms occurred in that first pair. The worst was default Monolog at 303.74 ms, with 301.34 ms outside the entry and a +246.44 ms delta. The longest entry was default PHP-Parser at 7.51 ms. The clocks do not identify the cause of the launch stalls.

Pooling fixtures only to describe launch noise gives the following p50 / p95 / maximum in ms. The final row is a sensitivity check on the later pairs. Dropping the second pair as well restores equal order counts. Every launch used a fresh process, with no warm in-process requests.

| Pair positions per build | Pairs | Ordinary | Probed | Outside | Signed delta |
|---|---:|---:|---:|---:|---:|
| First | 40 | 55.44/60.25/60.75 | 96.60/247.14/303.74 | 94.89/246.45/301.34 | 40.23/191.92/246.44 |
| 2–40 | 1,560 | 55.71/61.16/71.80 | 55.89/61.46/97.07 | 54.30/58.60/96.38 | 0.14/3.19/34.46 |
| 3–40 | 1,520 | 55.70/61.10/71.80 | 55.87/61.41/97.07 | 54.27/58.58/96.38 | 0.12/3.13/34.46 |

Across all pairs, 729 deltas were negative. In positions 3–40 the median delta was +0.09 ms ordinary-first and +0.16 ms probe-first (760 each). After each window, 10,000 empty clock pairs measured a per-process mean empty interval of 5.84/6.57/10.51 ns and loop cost per pair of 14.24/15.93/61.75 ns across processes (p50/p95/maximum). No calibration or wall delta was subtracted from handler times.

## Repeatability

Pass A followed the table order, default first. Pass B reversed both fixtures and policies and rebuilt the modules. Each cell below gives **pass A / pass B medians**, 40 pairs per pass. Within each build the harness alternated which child ran first, giving 20 ordinary-first and 20 probe-first pairs. The loop share moved by 0.63 percentage points under default, larger than the difference between policies in either pass. On the silent zero control, ordinary cost-model wall time moved from 51.60 to 57.78 ms with no dispatch change. The apparent cost-model advantage in ordinary dynamic wall time shrank from 5.24 to 0.94 ms. These repeats show the scale of drift on this host. They provide no reliable policy speed ranking.

| Fixture | Policy | Success % | Window µs | Ordinary ms | Signed delta ms |
|---|---|---:|---:|---:|---:|
| arithmetic | default | 0.1779 / 0.1822 | 110.4 / 107.2 | 55.73 / 54.16 | 0.14 / -0.03 |
| arithmetic | cost | 0.1801 / 0.1773 | 99.9 / 105.5 | 56.19 / 53.77 | 0.16 / 0.20 |
| dynamic | default | 2.3217 / 2.3405 | 134.2 / 132.0 | 56.91 / 55.57 | 0.30 / -0.12 |
| dynamic | cost | 0.0000 / 0.0000 | 113.8 / 122.6 | 51.67 / 54.63 | 0.24 / -0.43 |
| loop | default | 86.05 / 85.42 | 648.5 / 664.1 | 54.57 / 56.40 | -0.05 / 0.34 |
| loop | cost | 85.56 / 85.07 | 664.8 / 676.6 | 56.29 / 56.80 | 0.08 / 0.36 |
| zero | default | 0.0000 / 0.0000 | 69.7 / 75.4 | 51.32 / 56.17 | 0.43 / 0.29 |
| zero | cost | 0.0000 / 0.0000 | 70.0 / 75.6 | 51.60 / 57.78 | 0.47 / 0.12 |
| control | default | 0.0066 / 0.0064 | 658.9 / 664.4 | 53.91 / 53.39 | 0.26 / 0.03 |
| control | cost | 0.0000 / 0.0054 | 636.0 / 668.7 | 51.88 / 55.74 | 0.23 / -0.02 |
| replay | default | 0.5489 / 0.5899 | 159.5 / 159.4 | 51.99 / 54.37 | 0.29 / -0.22 |
| replay | cost | 0.5627 / 0.5490 | 162.7 / 166.8 | 53.43 / 54.30 | -0.41 / 0.38 |
| monolog | default | 0.0092 / 0.0095 | 2375.6 / 2670.4 | 53.90 / 57.87 | 0.08 / -0.20 |
| monolog | cost | 0.0093 / 0.0113 | 2387.4 / 2614.5 | 54.00 / 57.60 | 0.08 / 0.38 |
| php-parser | default | 0.0000 / 0.0000 | 5587.0 / 6066.7 | 56.89 / 61.51 | 0.38 / 0.74 |
| php-parser | cost | 0.0000 / 0.0000 | 5564.1 / 5942.0 | 56.32 / 60.69 | 0.38 / 0.54 |
| psr7 | default | 0.0054 / 0.0043 | 2992.6 / 3023.3 | 56.73 / 57.88 | 0.31 / 0.05 |
| psr7 | cost | 0.0000 / 0.0000 | 3080.9 / 3052.1 | 57.23 / 57.19 | 0.40 / 0.09 |
| targets | default | 0.0124 / 0.0131 | 2828.7 / 2587.0 | 58.15 / 56.68 | 0.04 / 0.38 |
| targets | cost | 0.0000 / 0.0000 | 2616.0 / 2593.5 | 57.19 / 56.54 | 0.77 / 0.26 |

## Environment and checks

- The reserved run lasted from 10:11:31 to 10:15:06 UTC on macOS 27.2.1 arm64, 128 GiB RAM. Compiler builds for other work and loader benchmarks were scheduled separately. Desktop processes stayed active. Load averages (1/5/15 minutes) were 5.72/8.09/9.61 at start, 8.23/8.62/9.66 between passes and 8.55/8.55/9.51 at end. The 214 one-second `iostat` intervals, excluding the initial since-boot line, showed 35–82% idle and one-minute load of 7.07–10.61. This includes the harness’s own module builds between sample blocks.
- Rust 1.99.0, Apple Clang 21.0.0, Python 3.15.3, Composer 2.10.3, matching PHP and `php-config` 8.4.29. The [lock](../apps/composer.lock) pins Monolog 3.14.0, PHP-Parser 5.10.0 and Guzzle PSR-7 3.7.0. The runner installed cached dependencies offline and checked package versions and distribution references.
- Release binary SHA-256 `2fc85343260108913333d6fcbe76ffdbe569a03862d4b6d15b5ce65b9506c24c`. Lock SHA-256 `79ffd6a000adf4ee312cbe492b4bd9cceb430d442ed6e4b48831cfde30ea841c`. Both documents passed [schema validation](schema.json) and matched on those hashes, entry and stock stdout hashes, symbols and ordered trace hashes. Raw pairs and load samples stay private.
- The [#133 harness](attribute.py) cleared inherited `PHPC_*` settings and built each entry with `phpc build --composer`. It compiled the disposable probe with `cc -O2 -fPIC` and macOS bundle flags. Children used `php -n -d display_errors=stderr` with no OPcache, JIT or Xdebug. Stock PHP served as the output oracle only. Stock and traced preflights can warm filesystem caches. There was no additional warmup.
- All 3,200 measured children exited successfully and matched stock stdout byte for byte. Only ordinary preflights set `PHPC_TRACE=1`. The harness checked ordered preflight traces against independent expectations and timed counts by helper ID. It cannot verify timed event order. Both partitions and signed differences reconciled in every sample. No samples were discarded from the main tables.
- Outside timing, appending extra output to either overflow process produced `stock stdout mismatch`. Removing the fallback line from its captured trace produced `unexpected dispatch sequence`. Zeroing the failed count and time in the captured probe record produced `helper dispatch mismatch`. The [tests](test_attribute.py) also require the original overflow error and checkout response and error.

## Reproduce

Use the [harness prerequisites](README.md) and a populated Composer cache at the tested revision. From the repository root, run the following in a quiet window. The reversal after pass B restores schema order for storage while preserving every pair in execution order. To record load separately, run `iostat -w 1` during both passes.

```sh
export CARGO_BUILD_JOBS=2 RUST_TEST_THREADS=2
cargo build --release --locked
umask 077
OUT="$(mktemp -d)" || exit 1
export OUT
python3 -B - <<'PY'
import json, os, sys
from pathlib import Path
sys.path.insert(0, "benchmarks/coverage/attribution")
import attribute as a

for name in ("forward", "reverse"):
    if name == "reverse":
        a.ENTRIES = a.ENTRIES[::-1]
        a.MODES = a.MODES[::-1]
    data = a.matrix(a.COMPILER, 40)
    if name == "reverse":
        data["cases"].reverse()
        for case in data["cases"]:
            case["builds"].reverse()
    Path(os.environ["OUT"], name + ".json").write_text(json.dumps(data, indent=2))
PY
python3 -B benchmarks/coverage/attribution/test_attribute.py -v
```

To check a row, combine only matching samples from the two documents. This prints the median successful share in percent and p50, p95 and maximum for each duration in the original nanoseconds.

```sh
python3 -B - <<'PY'
import json, os
from pathlib import Path
from statistics import median

runs = [json.loads(Path(os.environ["OUT"], name + ".json").read_text())
        for name in ("forward", "reverse")]
for cases in zip(*(run["cases"] for run in runs)):
    assert cases[0]["entry"] == cases[1]["entry"]
    for a, b in zip(*(case["builds"] for case in cases)):
        assert a["policy"] == b["policy"]
        rows = a["samples"] + b["samples"]
        assert len(rows) == 80
        print(cases[0]["entry"], a["policy"], median(r["native_share"] for r in rows) * 100)
        for key in ("native_ns", "failed_attempt_ns", "window_ns", "remainder_ns",
                    "uninstrumented_wall_ns", "instrumented_wall_ns",
                    "outside_window_ns", "observer_delta_ns"):
            values = sorted(r[key] for r in rows)
            print(key, median(values), values[75], values[-1])
PY
```
