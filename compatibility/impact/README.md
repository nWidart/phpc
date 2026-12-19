# PHPT impact observation

This pilot asks which reviewed tests called a changed compiler function.
It never selects CI jobs, edits a baseline or supplies a census verdict.
The denominator is the three pinned fixtures in [predict.py](predict.py),
each in run and relocatable VM modes. There is no embedded, SDK, upstream
or whole-census coverage here.

## Run locally

Use a trusted checkout and trusted toolchains. Install the
[project prerequisites](../../CONTRIBUTING.md#set-up), Python 3.10+,
Clang with its profile runtime and matching llvm-profdata and llvm-cov
(Xcode tools on macOS), plus Rust's llvm-tools-preview component.
Run from the repository root.

```sh
rustup component add llvm-tools-preview
python3 -B -m unittest discover -s compatibility/impact
python3 -B compatibility/impact/observe.py > impact.json
```

The default pair is HEAD^ and HEAD. To replay a longer interval, use
`--base "$(git rev-parse HEAD~3)"`. Only full first-parent commit IDs are
accepted. Both compiler builds use committed snapshots, locked dependencies
and two Cargo jobs. The current checkout provides the same PHPT runner and
observer for both snapshots. The runner must see the pinned fixture hashes
at both revisions. Changes to reviewed inputs require a new review.

[PHPT impact observation](../../.github/workflows/impact.yml) samples the
latest first-parent change on main daily at 04:43 UTC. Manual dispatch on
main accepts the same optional base. Days can repeat or omit commits.
Download the 14-day `phpt-impact` artifact for each observation. Deduplicate
by revision pair, toolchain, runtime and cohort before combining results.

## Read the report

Both ordinary builds run the entire pilot before instrumentation. Each
case then runs twice on the base, once with Rust source coverage on the
phpc binary and once with a private cc wrapper that instruments ephemeral
C extensions. PHP, dependencies and the SDK are outside the target.
The passes use separate profile directories and LLVM tools. Positive
controls require Rust compile_extension and C vm_prepare. Web builds and
embedded C must stay absent.

Schema 1 identifies functions by repository file and inclusive line span
at the base revision. It merges instantiations and functions that share
a span. A hit means LLVM recorded an entry, including initialization and
probes. It does not prove execution of every line or native PHP admission.
C attribution requires a unique exact block in a checked-in template.
Generated kernels, ambiguous matches and external code contribute only
gap counts. Counters for gaps count function records before deduplication.

The reverse index lists test names per hit. Provenance includes both
revision IDs across the report, fixture hashes, mode names and digests of
the compiler builds, runner, PHP runtime and tool versions. Predictions
union the tests for all functions containing each changed old-side hunk.
Unseen spans, hunks that change line counts, unrelated paths, stale provenance
and missing evidence fall back to the full pilot. Instrumentation failure
returns a nonzero exit with the ordinary comparison when available.
An incomplete ordinary run or changed fixture produces no comparison.

A regression is a strict case PASS becoming FAIL. Review failures separately
for infrastructure causes. A missed regression is absent from the predicted
set. Recall is null for fallback observations and runs without regressions.
For eligible runs, divide total caught regressions by total regressions.
No threshold for changing CI selection has been established.

## Trust boundary

The observer accepts no uploaded index, profiles, artifacts or arbitrary
test paths. It regenerates evidence for each observation. Use only reviewed
history because builds and tests execute code. A private temporary directory
holds snapshots, generated C, binaries and raw profiles. The observer deletes
it on normal exit and handled failures. A hard kill can leave temporary
files behind. Never upload that directory. The report excludes raw symbols,
absolute paths, compiler diagnostics, environment values and test streams.

## Local pilot

On 2026-12-19, macOS arm64 with PHP 8.4.29 and rustc 1.99.0 ran
`166daa8` against `25a5195`. All three cases passed both ordinary builds
and both coverage passes. The measured base index contained these distinct
source spans per test.

| PHPT | Rust | C | Unmapped native.c records | External C records |
| --- | ---: | ---: | ---: | ---: |
| arithmetic.phpt | 100 | 25 | 3 | 28 |
| loops.phpt | 122 | 25 | 3 | 30 |
| strings.phpt | 60 | 23 | 1 | 21 |

The release changed Cargo metadata, so the observer predicted all three
cases. No regressions occurred. Recall remains unknown. The synthetic
miss control in [test_impact.py](test_impact.py) checks that catching
one of two regressions reports the omitted PHPT and 0.5 recall.
