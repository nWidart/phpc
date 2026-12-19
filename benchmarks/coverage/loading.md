# Embedded module costs and integer property reads

**Result:** Trace selection reduced median PHP-Parser launch time from 9.37 to 8.29 ms and increased executable size from 14.48 to 15.67 MB. Simple property getters lost to PHP. Longer loops won.

**Setup:** macOS arm64, PHP 8.4.29 NTS. The reference used `533edfb`. The locked applications use Monolog 3.14.0, PHP-Parser 5.10.0 and Guzzle PSR-7 3.7.0. The original run date and exact candidate revision were not recorded.

**Status:** Historical. See the [later module study](module-startup.md) and [method study](method-calls.md) for separate runs.

Measurements on macOS arm64 with PHP 8.4.29 NTS. The process benchmark uses the embedded CLI. The method benchmark uses the installed CLI with `php -n` and times calls inside a running process. These answer different questions.

## Repeated process launches

[modules.py](modules.py) built the same three [Composer workloads](apps/README.md) with the same automatic extension selection and resource policy. The reference was the release compiler from `533edfb`. The current builds used default compression, no compression, or a trace collected from a separate copy of the compressed executable. Training used the measured workload. The trace selects which images to store uncompressed, so an infrequently used path might see less benefit.

All 12 executables ran from new locations with an empty PATH after removal of the temporary source and vendor tree. Every variant matched stock stdout, exit status, expected diagnostics, VM module order and native dispatch counts. There were 480 timed launches, 40 per variant and workload, with alternating order and rotating starting positions. There were zero failures. One-minute host load ranged from 11.0 to 11.7 on 16 logical CPUs.

Each cell gives the median / p95 / maximum wall time in ms for one complete process, including shutdown. The OS file cache was left warm. First launches are recorded separately and ranged from 151 to 379 ms. Those single observations include OS effects and are too noisy to establish a first-launch improvement.

| Application | Reference | Current default | Trace-selected | All raw |
| --- | ---: | ---: | ---: | ---: |
| Monolog | 8.58 / 10.84 / 11.58 | 8.61 / 10.16 / 10.85 | 7.91 / 9.17 / 9.53 | 7.87 / 9.38 / 10.00 |
| PHP-Parser | 9.46 / 10.60 / 12.43 | 9.37 / 11.71 / 11.89 | 8.29 / 8.82 / 10.48 | 8.31 / 8.81 / 10.19 |
| PSR-7 | 8.77 / 10.05 / 10.16 | 8.63 / 9.32 / 9.45 | 7.89 / 8.99 / 9.98 | 7.92 / 8.69 / 8.85 |

The default retained compression and avoided eagerly constructing directories. It won only 20, 22 and 25 of the 40 pairs against the reference. The stronger repeatable gain came from skipping decompression. The next table compares trace selection to the **current default**. Savings are medians of within-round differences. Sizes are decimal MB for the whole executable.

| Application | Saved per launch | Wins | Default | Selected | All raw |
| --- | ---: | ---: | ---: | ---: | ---: |
| Monolog | 0.49 ms | 35/40 | 14.48 | 14.81 | 20.29 |
| PHP-Parser | 1.12 ms | 39/40 | 14.48 | 15.67 | 20.29 |
| PSR-7 | 0.66 ms | 38/40 | 14.48 | 14.96 | 20.31 |

A separate instrumented pass ran each current configuration 40 times per application. The median time inside the OPcache compile hook fell from 799 to 268 µs for 30 Monolog modules, 1,827 to 790 µs for 45 PHP-Parser modules, and 1,043 to 367 µs for 30 PSR-7 modules. All three applications materialized zero directory listings. Median filesystem setup was under 3 µs. The driver requires the traced and all-raw builds to load exactly the same uncompressed byte count. The current reader still copies and checks each loaded image. Process setup, path resolution and executing PHP code lie outside this timer.

## Property reads

[properties.py](properties.py) validates native dispatch separately from timing. It alternates stock PHP with a reusable build of [the same class](properties.php), using 30 rounds. Every timed batch has 20,000 calls after 1,024 warmups. Each sample is the mean ns per call within a batch. All checksums and traces matched. One-minute load moved from 10.9 to 10.8.

| Method | PHP median / p95 / max | Native median / p95 / max | Native wins |
| --- | ---: | ---: | ---: |
| Getter | 11.23 / 12.88 / 24.67 | 23.08 / 25.33 / 25.45 | 1/30 |
| One iteration | 26.99 / 30.10 / 30.37 | 36.31 / 40.08 / 40.80 | 0/30 |
| 16 iterations | 154.08 / 161.63 / 161.96 | 49.93 / 51.93 / 52.29 | 30/30 |
| 128 iterations | 1,059.31 / 1,095.38 / 1,096.59 | 151.15 / 157.35 / 163.44 | 30/30 |

The [guarded read](../../website/src/content/docs/explanation/function-discovery.md) runs on the first visit to each read site. Its result can be reused within the method's effect-free loop. A preliminary build that checked property metadata on every iteration lost to PHP on all ten 128-iteration samples. The native helper still adds overhead to small methods. This benchmark uses two ordinary integer properties on one initialized instance and excludes JIT, web traffic, application startup and replay.

## Reproduce

Install the [embedded SDK](../../website/src/content/docs/guides/toolchain.md) and the [locked dependencies](apps/README.md) first. The original reference was a local build. Use a compatible reference compiler for a new comparison. The following commands use the main branch as an example.

~~~sh
base=$(mktemp -d)
git archive origin/main | tar -xf - -C "$base"
(cd "$base" && cargo build --release --locked)
cargo build --release --locked
export PHPC_EMBED_RUNTIME="$PWD/target/embedded/full/install"
PHPC_MODULE_PROFILE=1 python3 -B benchmarks/coverage/modules.py \
  --reference "$base/target/release/phpc" --phpc target/release/phpc \
  --rounds 40 > "$base/modules.json"
python3 -B benchmarks/coverage/properties.py --rounds 30 > "$base/properties.json"
~~~

The JSON reports retain samples and paired results. [Module storage options](../../website/src/content/docs/guides/toolchain.md) also work on explicit module builds. Linux performance and other SDK versions have not been tested for these changes.
