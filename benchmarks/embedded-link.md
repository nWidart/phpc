# Embedded CLI build cost

**Result:** With `--auto-extensions`, compiling the registry once per build cut
median standalone build time from 983 to 910 ms on integer foreach, 977 to
872 ms on generators and 962 to 913 ms on JSON. The candidate won 14 of 18
pairs. The slowest JSON build rose by about 8 ms. First launches were mixed.

The [reviewed PHPT census](../compatibility/ci/reviewed.py) runs
`phpt.py --baseline sdk --embedded` without `--auto-extensions`. It uses
the full SDK registry and the existing SDK PHP producer. There is no
`selected.c` to compile, so this change does not speed up that census.
The full-registry measurements below tested a separate, rejected change.

**Setup:** On 19 December 2026, we compared `25a5195` with `d477b79` on a 16-core
Apple M3 Max, macOS 27.2.1 arm64, Apple Clang 21.0.0, Rust 1.99.0 release,
private v2 PHP 8.4.29 NTS SDK. One-minute load ranged from 5.06 to 6.16.
We ran one build at a time with other coordinated builds paused.

**Status:** Current. These are local CLI probes with no framework. Linux,
packaged SDK verification costs, web builds and a full PHPT census remain
unmeasured.

## Independent builds

Each invocation of `phpc standalone --embedded --auto-extensions` scans its
own sources and generates a new registry in a private temporary directory.
Previously both the PHP bytecode producer and the final link compiled
`selected.c`. Now both consume the same freshly compiled `selected.o` at
`-O2`. Budget retries can use it again within that invocation. No object
survives into the next build. The producer still checks the loaded extensions
against the selection. The full registry path skips this step as before.

We extracted the FILE section of each bundled PHPT as `main.php`. Each pair
used fresh directories, alternating which compiler went first. After one
warmup pair per fixture, we measured six pairs from process creation through
compiler exit, including publication. The first pair below is the warmup,
with no filesystem cache flush. Times are milliseconds, parent / candidate.
With six samples, nearest-rank p95 equals the worst stall.

| PHPT | First build | Build p50 | Build p95/max | Faster pairs | Launch p50 | Launch p95/max |
|---|---:|---:|---:|---:|---:|---:|
| integer-foreach | 945 / 1086 | 983 / 910 | 1211 / 944 | 5/6 | 212 / 244 | 309 / 289 |
| generators | 941 / 861 | 977 / 872 | 1080 / 938 | 5/6 | 223 / 220 | 265 / 293 |
| json | 931 / 890 | 962 / 913 | 1018 / 1027 | 4/6 | 217 / 238 | 253 / 308 |

Launch measures the first execution of each new binary through exit, after
deleting the source and moving the executable into an empty working directory
with an empty environment. Integer foreach and JSON took longer at the median.
No warm execution speedup is established. Sizes matched within each pair
(6,126,168 bytes for integer foreach and 6,125,928 for the others).
All 66 builds and executions including warmups and profiles succeeded with
empty stderr and stdout byte-identical to the SDK's `php -n` on execution.
The earlier experiment below also passed all 128 such checks.

A separate relocated integer-foreach run with `PHPC_TRACE=1` recorded three
native calls and two fallbacks, with unchanged output. The compatibility
runner passed all five selected fixtures (the three above, arithmetic and
closures) in run, VM and embedded modes against SDK PHP. The registry rebuild
test changed the source at the same path from bcmath to mbstring, rejected
an intervening syntax error and verified both tools after deleting the source.

## Where the time went

In a separate pass, zsh wrappers timed the system compiler driver and linker
with wall clocks. After one warmup pair per fixture, we pooled three pairs
per fixture for these phase medians in milliseconds. Linker times are nested
inside driver times. Medians do not add.

| Phase | Parent driver | Candidate driver | Parent ld | Candidate ld |
|---|---:|---:|---:|---:|
| Compile registry separately | — | 110 | — | — |
| Build PHP producer | 204 | 101 | 55 | 55 |
| Build native.so | 236 | 224 | 30 | 28 |
| Build final executable | 388 | 291 | 56 | 56 |
| Per-build sum | 835 | 737 | 142 | 142 |

Time outside the drivers rose from 252 to 301 ms at the median. This includes
PHP processes, generation, packaging and wrapper overhead. Profiled build
medians were essentially flat on generators and JSON. Use the uninstrumented
pairs for build latency. All three links remain. Further reducing the roughly
142 ms in the linker would require separate evidence and must preserve
independent builds and the producer's registry checks.

## Rejected experiment

An earlier local build combined registry reuse with compiling the disposable
producer extension (`native.so`) at `-O0`. The shipped executable still used
`-O2`. Against the same parent, ten alternating pairs after one warmup gave
the following uninstrumented build times in milliseconds. This block ran
separately, with one-minute load from 5.60 to 9.70. Each cell gives p50 and
the nearest-rank p95, which is also the maximum here.

| Fixture | Parent | Combined | Faster pairs |
|---|---:|---:|---:|
| Integer foreach, auto | 1032 / 1097 | 967 / 1053 | 7/10 |
| Generators, auto | 1018 / 1092 | 950 / 1039 | 7/10 |
| JSON, auto | 1017 / 1093 | 953 / 1116 | 8/10 |
| Integer foreach, full registry | 666 / 717 | 739 / 793 | 0/10 |

The full registry needs no generated selection object, so only the optimization
level changed there. Four additional profiled pairs after warmup showed higher
median time outside the compiler drivers (211 to 257 ms on the full registry,
249 to 379 ms on auto integer foreach). These probes do not isolate the cause.
We kept `-O2` throughout. The rejected build was an uncommitted variant of
`25a5195` with the registry change and the temporary extension flag, SHA-256
`560df3aa1da496f2deacae28420ed92956e7c682da5ea7752afa3964fa981723`.

## Reproduce

Use two release builds from the revisions above, the same private SDK for both
and the [macOS runner](embedded-link.py) from this report. For each revision
run `cargo build --release --locked -j 2` and copy `target/release/phpc` to a
separate path outside the SDK. Then run from the repository root.

```sh
export PHPC_EMBED_RUNTIME=/absolute/path/to/install
python3 benchmarks/embedded-link.py /path/to/parent /path/to/candidate > samples.jsonl
python3 compatibility/phpt.py --phpc /path/to/candidate --embedded --baseline sdk --auto-extensions integer-foreach.phpt generators.phpt json.phpt
```

Group records by fixture, candidate and profile. Exclude iteration zero for
each group. The phase log records completion order, so each linker line
belongs to the compiler driver immediately following it.
